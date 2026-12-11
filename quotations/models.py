from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from decimal import Decimal
from .pricing import money
from .storage import fabric_photo_storage
import uuid


class Quotation(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending', 'Pending'),
        ('sent', 'Sent'),
        ('accepted', 'Accepted'),
        ('cancelled', 'Cancelled'),
    ]
    QUOTE_TYPE_CHOICES = [
        ('b2c', 'B2C (Retail)'),
        ('b2b', 'B2B (Trade)'),
    ]

    id = models.CharField(max_length=20, primary_key=True)
    customer = models.ForeignKey('customers.Customer', on_delete=models.CASCADE, related_name='quotations')
    appointment = models.ForeignKey('appointments.Appointment', on_delete=models.SET_NULL, null=True, related_name='quotations')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    quote_type = models.CharField(max_length=10, choices=QUOTE_TYPE_CHOICES, default='b2c')
    show_price_breakdown = models.BooleanField(default=True)
    work_type = models.ForeignKey('catalog.WorkType', on_delete=models.PROTECT, related_name='quotations')

    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    vat = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    discount_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0'), validators=[MinValueValidator(0), MaxValueValidator(100)])
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    valid_until = models.DateField()
    issued_date = models.DateField(auto_now_add=True)
    sent_date = models.DateTimeField(null=True, blank=True)
    sent_via = models.CharField(max_length=20, choices=[('email', 'Email'), ('whatsapp', 'WhatsApp'), ('sms', 'SMS')], blank=True)

    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='quotations_prepared')
    accepted_date = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.id:
            last = Quotation.objects.order_by('id').last()
            if last:
                num = int(last.id.split('-')[1]) + 1
            else:
                num = 90214
            self.id = f"QT-{num}"
        super().save(*args, **kwargs)

    def recalc_totals(self):
        """Calculate subtotal, vat, discount, total from children"""
        total_raw = Decimal('0')
        for area in self.areas.all():
            for surface in area.surfaces.all():
                if hasattr(surface, 'spec'):
                    total_raw += surface.spec.line_item_total or Decimal('0')
        
        self.subtotal = money(total_raw)
        self.discount_amount = money((self.subtotal * self.discount_percentage) / Decimal('100'))
        net = self.subtotal - self.discount_amount
        self.vat = money(net * Decimal('0.05'))
        self.total = money(net + self.vat)
        self.save(update_fields=['subtotal', 'discount_amount', 'vat', 'total'])

    def __str__(self):
        return self.id

    class Meta:
        db_table = 'quotations'
        ordering = ['-issued_date']


class QuotationArea(models.Model):
    quotation = models.ForeignKey(Quotation, on_delete=models.CASCADE, related_name='areas')
    area_type = models.CharField(max_length=100)
    display_name = models.CharField(max_length=200)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = 'quotation_areas'
        ordering = ['sort_order']

    def __str__(self):
        return self.display_name


class QuotationSurface(models.Model):
    SURFACE_TYPE_CHOICES = [
        ('window_curtain_path', 'Window (Curtain Path)'),
        ('wall_to_wall_track', 'Wall-to-Wall Track'),
        ('bay_window', 'Bay Window'),
        ('sliding_door', 'Sliding Door'),
    ]
    OPENING_DIRECTION_CHOICES = [
        ('one_way', 'One Way'),
        ('two_way', 'Two Way'),
    ]

    area = models.ForeignKey(QuotationArea, on_delete=models.CASCADE, related_name='surfaces')
    work_type = models.ForeignKey('catalog.WorkType', on_delete=models.PROTECT, null=True, blank=True, related_name='quotation_surfaces')
    surface_name = models.CharField(max_length=100, default='Surface 01')
    # Legacy type codes remain valid alongside customer-entered descriptions.
    surface_type = models.CharField(max_length=100)
    width_cm = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(0)])
    height_cm = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(0)])
    calculated_area_m2 = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal('0'), editable=False)
    opening_direction = models.CharField(max_length=20, choices=OPENING_DIRECTION_CHOICES, default='one_way')
    special_requirements = models.TextField(blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    @property
    def effective_work_type(self):
        return self.work_type or self.area.quotation.work_type

    def save(self, *args, **kwargs):
        width = Decimal(str(self.width_cm or 0))
        height = Decimal(str(self.height_cm or 0))
        self.calculated_area_m2 = (width / Decimal('100')) * (height / Decimal('100'))
        super().save(*args, **kwargs)

    class Meta:
        db_table = 'quotation_surfaces'
        ordering = ['sort_order']

    def __str__(self):
        return f"{self.area.display_name} - {self.surface_name}"


class FabricPhoto(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ImageField(storage=fabric_photo_storage, upload_to='fabric_photos/%Y/%m/')
    mime_type = models.CharField(max_length=32)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class SurfaceFabric(models.Model):
    spec = models.ForeignKey('SurfaceSpec', on_delete=models.CASCADE, related_name='fabrics')
    code = models.CharField(max_length=200, blank=True)
    name = models.CharField(max_length=200, blank=True)
    photo = models.ForeignKey(FabricPhoto, on_delete=models.PROTECT, null=True, blank=True, related_name='fabrics')
    sort_order = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(2)])

    class Meta:
        ordering = ['sort_order', 'id']
        constraints = [
            models.UniqueConstraint(fields=['spec', 'sort_order'], name='unique_surface_fabric_position'),
            models.CheckConstraint(condition=models.Q(sort_order__gte=0, sort_order__lte=2), name='surface_fabric_position_zero_to_two'),
        ]


class SurfaceSpec(models.Model):
    surface = models.OneToOneField(QuotationSurface, on_delete=models.CASCADE, related_name='spec')

    # Fabric/Item details
    fabric_type = models.ForeignKey('catalog.FabricType', on_delete=models.PROTECT, null=True, blank=True)
    model = models.ForeignKey('catalog.Model', on_delete=models.PROTECT, null=True, blank=True)
    catalog_item = models.ForeignKey('catalog.CatalogItem', on_delete=models.PROTECT, null=True, blank=True)
    fabric_code = models.CharField(max_length=200, blank=True)
    unit_price_per_m2 = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'), validators=[MinValueValidator(0)])
    fabric_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    # Motorization
    motor_control_type = models.CharField(max_length=20, choices=[('manual', 'Manual'), ('motorized', 'Motorized')], default='manual')
    motor_type = models.ForeignKey('catalog.MotorType', on_delete=models.PROTECT, null=True, blank=True)
    motor_price_per_unit = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    motor_quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(9999)])
    motor_pricing_unit = models.CharField(max_length=4, choices=[('m2', 'Per m²'), ('unit', 'Per motor')], default='m2')
    motor_charge_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    # Manual control charge
    manual_control_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    # IDs of ChargeTemplate rows selected for this surface. The templates stay
    # authoritative for names, units and prices.
    selected_charge_ids = models.JSONField(default=list, blank=True)
    # Template metadata and calculated amounts are snapshots; only quantity is input.
    charge_lines = models.JSONField(default=list, blank=True)
    # Optional B2B rates: fabric, motor, alexa/pelmet (legacy), charge:<template id>.
    price_overrides = models.JSONField(default=dict, blank=True)

    # Smart/Alexa
    smart_integration = models.BooleanField(default=False)
    alexa_quantity = models.PositiveIntegerField(default=0)
    alexa_unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    alexa_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    # Pelmet
    pelmet_enabled = models.BooleanField(default=False)
    pelmet_width_cm = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('0'))
    pelmet_price_per_metre = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    pelmet_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    # Add-on custom charge
    addon_label = models.CharField(max_length=100, blank=True)
    addon_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    # Line item total (calculated)
    line_item_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    def save(self, *args, **kwargs):
        """Calculate each monetary line once, using the same units as the builder."""
        surface = self.surface
        quotation = surface.area.quotation
        work_type = surface.effective_work_type
        area_m2 = Decimal(str(surface.width_cm)) * Decimal(str(surface.height_cm)) / Decimal('10000')
        width_m = Decimal(str(surface.width_cm)) / Decimal('100')
        if work_type.pricing_unit == 'flat':
            fabric_quantity = Decimal('1')
        elif work_type.pricing_unit == 'm':
            fabric_quantity = width_m
        else:
            fabric_quantity = area_m2
        self.price_overrides = self.price_overrides if quotation.quote_type == 'b2b' else {}

        def rate(key, default):
            return money(self.price_overrides.get(key, default))

        catalog_price = self.catalog_item.price_per_unit if self.catalog_item_id else self.unit_price_per_m2
        self.unit_price_per_m2 = rate('fabric', catalog_price)
        self.fabric_total = money(fabric_quantity * self.unit_price_per_m2)
        motor_price = self.motor_type.price_per_m2 if self.motor_type_id else self.motor_price_per_unit
        self.motor_price_per_unit = rate('motor', motor_price)
        motor_measure = Decimal('1') if self.motor_pricing_unit == 'unit' else area_m2
        self.motor_charge_total = money(motor_measure * self.motor_price_per_unit * self.motor_quantity) if self.motor_control_type == 'motorized' and self.motor_type_id else Decimal('0.00')

        selected_ids = {int(value) for value in self.selected_charge_ids or []}
        previous_lines = {int(line['id']): line for line in self.charge_lines or []}
        charges = list(work_type.charges.filter(id__in=selected_ids)) if selected_ids else []
        self.selected_charge_ids = [charge.id for charge in charges]
        control_kind = 'motorized' if self.motor_control_type == 'motorized' else 'manual'
        lines = []
        for charge in charges:
            if charge.kind in ('manual', 'motorized') and charge.kind != control_kind:
                continue
            if charge.kind == 'alexa' and not self.smart_integration:
                continue
            if charge.kind == 'pelmet' and not self.pelmet_enabled:
                continue
            quantity = int(previous_lines.get(charge.id, {}).get('quantity', 1))
            price = rate(f'charge:{charge.id}', charge.price)
            if charge.kind == 'alexa':
                quantity = self.alexa_quantity
                billable = Decimal(str(quantity))
                self.alexa_unit_price = price
            elif charge.kind == 'pelmet':
                quantity = 1
                billable = Decimal(str(self.pelmet_width_cm)) / Decimal('100')
                self.pelmet_price_per_metre = price
            else:
                measure = area_m2 if charge.unit == 'm2' else width_m if charge.unit == 'm' else Decimal('1')
                billable = measure * quantity
            lines.append({
                'id': charge.id, 'name': charge.name, 'kind': charge.kind,
                'unit': charge.unit, 'price': str(price), 'quantity': quantity,
                'billable_quantity': str(billable), 'total': str(money(billable * price)),
            })

        def line_total(kind):
            return sum((Decimal(line['total']) for line in lines if line['kind'] == kind), Decimal('0.00'))

        # Keep rates on legacy quotations that predate template selections.
        if selected_ids or previous_lines:
            self.manual_control_total = line_total(control_kind)
            self.alexa_total = line_total('alexa')
            self.pelmet_total = line_total('pelmet')
            self.addon_amount = line_total('other')
            self.addon_label = ', '.join(line['name'] for line in lines if line['kind'] == 'other')[:100]
        else:
            self.manual_control_total = money(self.manual_control_total) if control_kind == 'manual' else Decimal('0.00')
            self.alexa_unit_price = rate('alexa', self.alexa_unit_price)
            self.pelmet_price_per_metre = rate('pelmet', self.pelmet_price_per_metre)
            self.alexa_total = money(Decimal(str(self.alexa_quantity)) * self.alexa_unit_price) if self.smart_integration else Decimal('0.00')
            self.pelmet_total = money(Decimal(str(self.pelmet_width_cm)) / Decimal('100') * self.pelmet_price_per_metre) if self.pelmet_enabled else Decimal('0.00')
            self.addon_amount = money(self.addon_amount)
        self.charge_lines = lines
        self.line_item_total = money(self.fabric_total + self.motor_charge_total + self.manual_control_total + self.alexa_total + self.pelmet_total + self.addon_amount)
        super().save(*args, **kwargs)

    class Meta:
        db_table = 'surface_specs'
