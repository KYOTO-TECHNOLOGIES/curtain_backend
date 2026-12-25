from rest_framework import serializers
from django.db import transaction
from decimal import Decimal
from .models import Quotation, QuotationArea, QuotationSurface, SurfaceSpec, SurfaceFabric, FabricPhoto
from .fabrics import SurfaceFabricSerializer, SurfaceFabricInputSerializer
from customers.models import Customer
from appointments.models import Appointment
from catalog.models import WorkType, FabricType, Model as CatalogModel, CatalogItem, MotorType
from users.access import ensure_customer_access, is_salesman


class SurfaceSpecSerializer(serializers.ModelSerializer):
    fabrics = serializers.SerializerMethodField()

    def get_fabrics(self, obj):
        fabrics = SurfaceFabricSerializer(obj.fabrics.all(), many=True, context=self.context).data
        if not fabrics and obj.fabric_code:
            return [{'code': obj.fabric_code, 'name': '', 'photo': None, 'photo_url': None, 'sort_order': 0}]
        return fabrics
    fabric_type_name = serializers.SerializerMethodField()
    model_name = serializers.SerializerMethodField()
    catalog_item_name = serializers.SerializerMethodField()
    motor_type_name = serializers.SerializerMethodField()
    selected_charges = serializers.SerializerMethodField()
    
    class Meta:
        model = SurfaceSpec
        fields = [
            'id', 'surface',
            'fabric_type', 'fabric_type_name',
            'model', 'model_name',
            'catalog_item', 'catalog_item_name',
            'fabric_code', 'fabrics',
            'unit_price_per_m2',
            'fabric_total',
            'motor_control_type',
            'motor_type', 'motor_type_name',
            'motor_price_per_unit', 'motor_quantity', 'motor_pricing_unit',
            'motor_charge_total',
            'manual_control_total',
            'selected_charge_ids', 'charge_lines', 'price_overrides',
            'selected_charges',
            'smart_integration',
            'alexa_quantity',
            'alexa_unit_price',
            'alexa_total',
            'pelmet_enabled',
            'pelmet_width_cm',
            'pelmet_price_per_metre',
            'pelmet_total',
            'addon_label',
            'addon_amount',
            'line_item_total'
        ]
        read_only_fields = [
            'id', 'fabric_total', 'motor_charge_total', 
            'manual_control_total', 'alexa_total', 'pelmet_total',
            'line_item_total'
        ]
    
    def get_fabric_type_name(self, obj):
        return obj.fabric_type.name if obj.fabric_type else None
    
    def get_model_name(self, obj):
        return obj.model.name if obj.model else None
    
    def get_catalog_item_name(self, obj):
        return obj.catalog_item.name if obj.catalog_item else None
    
    def get_motor_type_name(self, obj):
        return obj.motor_type.name if obj.motor_type else None

    def get_selected_charges(self, obj):
        if obj.charge_lines:
            return obj.charge_lines
        selected = set(obj.selected_charge_ids or [])
        work_type = obj.surface.effective_work_type
        return [
            {
                'id': charge.id,
                'name': charge.name,
                'kind': charge.kind,
                'unit': charge.unit,
                'price': str(charge.price),
            }
            for charge in work_type.charges.all()
            if charge.id in selected
        ]


class QuotationSurfaceSerializer(serializers.ModelSerializer):
    spec = SurfaceSpecSerializer(read_only=True)
    area_name = serializers.SerializerMethodField()
    work_type_name = serializers.CharField(source='effective_work_type.name', read_only=True)
    
    class Meta:
        model = QuotationSurface
        fields = [
            'id', 'area', 'area_name',
            'surface_name',
            'surface_type', 'work_type', 'work_type_name',
            'width_cm',
            'height_cm',
            'calculated_area_m2',
            'opening_direction',
            'special_requirements',
            'sort_order',
            'spec'
        ]
        read_only_fields = ['id', 'calculated_area_m2']
    
    def get_area_name(self, obj):
        return obj.area.display_name if obj.area else None


class QuotationAreaSerializer(serializers.ModelSerializer):
    surfaces = QuotationSurfaceSerializer(many=True, read_only=True)
    subtotal = serializers.SerializerMethodField()
    total_area_m2 = serializers.SerializerMethodField()

    def get_subtotal(self, obj):
        return str(sum((surface.spec.line_item_total for surface in obj.surfaces.all() if hasattr(surface, 'spec')), Decimal('0.00')))

    def get_total_area_m2(self, obj):
        return str(sum((surface.width_cm * surface.height_cm / Decimal('10000') for surface in obj.surfaces.all()), Decimal('0')))
    
    class Meta:
        model = QuotationArea
        fields = [
            'id', 'quotation',
            'area_type',
            'display_name',
            'sort_order',
            'surfaces', 'subtotal', 'total_area_m2'
        ]
        read_only_fields = ['id']


class QuotationAssigneeSerializer(serializers.ModelSerializer):
    assigned_to = serializers.IntegerField(source='appointment.assigned_to_id', read_only=True, default=None)
    assigned_to_name = serializers.SerializerMethodField()

    def get_assigned_to_name(self, obj):
        user = obj.appointment.assigned_to if obj.appointment_id else None
        return (user.full_name or user.email) if user else None


class QuotationListSerializer(QuotationAssigneeSerializer):
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.SerializerMethodField()
    appointment_id = serializers.SerializerMethodField()
    work_type_name = serializers.SerializerMethodField()
    prepared_by_name = serializers.SerializerMethodField()
    
    class Meta:
        model = Quotation
        fields = [
            'id', 'customer', 'customer_name', 'customer_phone',
            'appointment', 'appointment_id', 'assigned_to', 'assigned_to_name',
            'status', 'quote_type', 'show_price_breakdown',
            'work_type', 'work_type_name',
            'subtotal', 'vat', 'total',
            'discount_percentage', 'discount_amount',
            'valid_until', 'issued_date',
            'sent_date', 'sent_via',
            'prepared_by', 'prepared_by_name',
            'accepted_date',
            'created_at', 'updated_at'
        ]
    
    def get_customer_name(self, obj):
        return obj.customer.full_name if obj.customer else ''
    
    def get_customer_phone(self, obj):
        return obj.customer.phone if obj.customer else ''
    
    def get_appointment_id(self, obj):
        return obj.appointment.id if obj.appointment else None
    
    def get_work_type_name(self, obj):
        return obj.work_type.name if obj.work_type else ''
    
    def get_prepared_by_name(self, obj):
        return obj.prepared_by.full_name or obj.prepared_by.email if obj.prepared_by else None


class QuotationDetailSerializer(QuotationAssigneeSerializer):
    customer_name = serializers.SerializerMethodField()
    customer_phone = serializers.SerializerMethodField()
    customer_email = serializers.SerializerMethodField()
    customer_company_name = serializers.CharField(source='customer.company_name', read_only=True, default='')
    customer_address = serializers.SerializerMethodField()
    appointment_id = serializers.SerializerMethodField()
    work_type_name = serializers.SerializerMethodField()
    prepared_by_name = serializers.SerializerMethodField()
    prepared_by_email = serializers.SerializerMethodField()
    order_id = serializers.SerializerMethodField()
    invoice_id = serializers.SerializerMethodField()
    areas = QuotationAreaSerializer(many=True, read_only=True)
    
    class Meta:
        model = Quotation
        fields = [
            'id', 'customer', 'customer_name', 'customer_phone', 'customer_email',
            'customer_company_name', 'customer_address',
            'appointment', 'appointment_id', 'assigned_to', 'assigned_to_name',
            'status', 'quote_type', 'show_price_breakdown',
            'work_type', 'work_type_name',
            'subtotal', 'vat', 'total',
            'discount_percentage', 'discount_amount',
            'valid_until', 'issued_date',
            'sent_date', 'sent_via',
            'prepared_by', 'prepared_by_name', 'prepared_by_email',
            'accepted_date',
            'order_id', 'invoice_id',
            'created_at', 'updated_at',
            'areas'
        ]
    
    def get_customer_name(self, obj):
        return obj.customer.full_name if obj.customer else ''
    
    def get_customer_phone(self, obj):
        return obj.customer.phone if obj.customer else ''
    
    def get_customer_email(self, obj):
        return obj.customer.email if obj.customer else ''

    def get_customer_address(self, obj):
        if not obj.customer:
            return ''
        customer = obj.customer
        locality = ', '.join(part.strip() for part in [
            customer.city, customer.state, customer.postal_code, customer.country
        ] if part and part.strip())
        return '\n'.join(part.strip() for part in [
            customer.address_line_1, customer.address_line_2, locality
        ] if part and part.strip())
    
    def get_appointment_id(self, obj):
        return obj.appointment.id if obj.appointment else None
    
    def get_work_type_name(self, obj):
        return obj.work_type.name if obj.work_type else ''
    
    def get_prepared_by_name(self, obj):
        return obj.prepared_by.full_name or obj.prepared_by.email if obj.prepared_by else None
    
    def get_prepared_by_email(self, obj):
        return obj.prepared_by.email if obj.prepared_by else None

    def get_order_id(self, obj):
        return obj.order.id if hasattr(obj, 'order') else None

    def get_invoice_id(self, obj):
        if hasattr(obj, 'order') and hasattr(obj.order, 'invoice'):
            return obj.order.invoice.id
        return None


class ChargeLineInputSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=9999, default=1)


class SurfaceSpecInputSerializer(serializers.ModelSerializer):
    fabrics = SurfaceFabricInputSerializer(many=True, required=False, max_length=3)
    fabric_type = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    model = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    catalog_item = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    motor_type = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    selected_charge_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False)
    charge_lines = ChargeLineInputSerializer(many=True, required=False)
    price_overrides = serializers.DictField(child=serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0), required=False)

    class Meta:
        model = SurfaceSpec
        fields = [
            'fabric_type', 'model', 'catalog_item', 'fabric_code', 'fabrics', 'unit_price_per_m2',
            'motor_control_type', 'motor_type', 'motor_price_per_unit', 'motor_quantity',
            'motor_pricing_unit', 'selected_charge_ids', 'charge_lines', 'price_overrides',
            'smart_integration', 'alexa_quantity', 'alexa_unit_price', 'pelmet_enabled',
            'pelmet_width_cm', 'pelmet_price_per_metre', 'addon_label', 'addon_amount',
        ]

    def validate_price_overrides(self, value):
        for key in value:
            if key not in ('fabric', 'motor', 'alexa', 'pelmet') and not (key.startswith('charge:') and key[7:].isdigit() and int(key[7:]) > 0):
                raise serializers.ValidationError('Unknown price override.')
        return {key: str(rate) for key, rate in value.items()}

    def validate(self, data):
        if 'fabrics' in data:
            data['fabric_code'] = data['fabrics'][0].get('code', '') if data['fabrics'] else ''
        if data.get('motor_type') and 'motor_pricing_unit' not in data:
            unit = MotorType.objects.filter(pk=data['motor_type']).values_list('pricing_unit', flat=True).first()
            if unit:
                data['motor_pricing_unit'] = 'unit' if unit == 'flat' else 'm2'
        for field in ('motor_price_per_unit', 'alexa_unit_price', 'pelmet_width_cm', 'pelmet_price_per_metre', 'addon_amount'):
            if data.get(field, 0) < 0:
                raise serializers.ValidationError({field: 'Must be zero or greater.'})
        if data.get('smart_integration') and data.get('alexa_quantity', 0) < 1:
            raise serializers.ValidationError({'alexa_quantity': 'Choose at least one Alexa unit.'})
        ids = [line['id'] for line in data.get('charge_lines', [])]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError({'charge_lines': 'Select each charge only once.'})
        return data


class QuotationSurfaceInputSerializer(serializers.ModelSerializer):
    spec = SurfaceSpecInputSerializer(required=False)

    class Meta:
        model = QuotationSurface
        fields = ['surface_name', 'surface_type', 'work_type', 'width_cm', 'height_cm', 'opening_direction', 'special_requirements', 'sort_order', 'spec']


class QuotationAreaInputSerializer(serializers.ModelSerializer):
    surfaces = QuotationSurfaceInputSerializer(many=True, required=False)

    class Meta:
        model = QuotationArea
        fields = ['area_type', 'display_name', 'sort_order', 'surfaces']


class QuotationCreateUpdateSerializer(serializers.ModelSerializer):
    areas_data = QuotationAreaInputSerializer(many=True, write_only=True, required=False)
    areas = QuotationAreaSerializer(many=True, read_only=True)  # For response
    
    class Meta:
        model = Quotation
        fields = [
            'id', 'customer', 'appointment',
            'status', 'quote_type', 'show_price_breakdown',
            'work_type',
            'valid_until',
            'discount_percentage',
            'areas_data',
            'areas'
        ]
        read_only_fields = ['id', 'issued_date', 'created_at', 'updated_at']

    def _validate_appointment(self, data, lock=False):
        user = self.context['request'].user
        customer = data.get('customer', getattr(self.instance, 'customer', None))
        ensure_customer_access(user, customer)
        appointment = data.get('appointment', getattr(self.instance, 'appointment', None))
        if appointment:
            if lock:
                appointment = Appointment.objects.select_for_update().get(pk=appointment.pk)
            if is_salesman(user) and appointment.assigned_to_id != user.pk:
                raise serializers.ValidationError({'appointment': 'Choose an appointment assigned to you.'})
            if customer is None or appointment.customer_id != customer.pk:
                raise serializers.ValidationError({'customer': 'The customer must match the selected appointment.'})
            same_link = self.instance is not None and self.instance.appointment_id == appointment.pk
            if appointment.status == 'cancelled' and not same_link:
                raise serializers.ValidationError({'appointment': 'Cancelled appointments cannot receive quotations.'})
            existing = appointment.quotations.exclude(status='cancelled')
            if self.instance:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists() and data.get('status', getattr(self.instance, 'status', 'draft')) != 'cancelled':
                raise serializers.ValidationError({'appointment': 'An active quotation already exists for this appointment.'})
    
    def validate(self, data):
        self._validate_appointment(data)
        if data.get('discount_percentage') and data['discount_percentage'] > 100:
            raise serializers.ValidationError({
                'discount_percentage': 'Discount cannot exceed 100%.'
            })
        work_type = data.get('work_type') or getattr(self.instance, 'work_type', None)
        previous_scopes = {}
        previous_fabrics = {}
        if self.instance:
            for area in self.instance.areas.prefetch_related('surfaces__work_type', 'surfaces__spec__fabrics__photo'):
                for surface in area.surfaces.all():
                    if work_type and work_type.pk == self.instance.work_type_id:
                        previous_scopes[(area.display_name, surface.surface_name)] = surface.effective_work_type
                    if hasattr(surface, 'spec'):
                        previous_fabrics[(area.display_name, surface.surface_name)] = [
                            {'code': fabric.code, 'name': fabric.name, 'photo': fabric.photo}
                            for fabric in surface.spec.fabrics.all()
                        ]
        if work_type is not None and isinstance(data.get('areas_data'), list):
            for area in data['areas_data']:
                for surface in area.get('surfaces', []):
                    scope = surface.get('work_type') or previous_scopes.get((area.get('display_name'), surface.get('surface_name'))) or work_type
                    surface['work_type'] = scope
                    included = set(scope.charges.values_list('id', flat=True))
                    spec = surface.get('spec', {})
                    if 'fabrics' not in spec:
                        old_fabrics = previous_fabrics.get((area.get('display_name'), surface.get('surface_name')))
                        if old_fabrics:
                            spec['fabrics'] = old_fabrics
                            if 'fabric_code' in spec:
                                spec['fabrics'][0]['code'] = spec['fabric_code']
                    spec.setdefault('selected_charge_ids', [line['id'] for line in spec.get('charge_lines', [])])
                    line_ids = {line['id'] for line in spec.get('charge_lines', [])}
                    override_ids = {int(key[7:]) for key in spec.get('price_overrides', {}) if key.startswith('charge:')}
                    if (line_ids | override_ids) - included:
                        raise serializers.ValidationError({'areas_data': 'Choose charges included in the selected scope of work.'})
                    if line_ids - set(spec.get('selected_charge_ids', [])):
                        raise serializers.ValidationError({'areas_data': 'Quantities must belong to selected charges.'})
                    from catalog.features import iter_surface_inclusion_errors
                    inclusion_errors = list(iter_surface_inclusion_errors(scope, [{'surfaces': [surface]}]))
                    if inclusion_errors:
                        raise serializers.ValidationError({'areas_data': inclusion_errors})
        quote_type = data.get('quote_type', getattr(self.instance, 'quote_type', 'b2c'))
        for area in data.get('areas_data', []):
            for surface in area.get('surfaces', []):
                spec = surface.get('spec', {})
                if quote_type != 'b2b' and spec.get('price_overrides'):
                    raise serializers.ValidationError({'areas_data': 'Custom rates are available for B2B quotations only.'})
        return data

    def to_representation(self, instance):
        return QuotationDetailSerializer(instance, context=self.context).data

    @staticmethod
    def _surface_spec_data(spec_data):
        return {
            'fabric_type_id': spec_data.get('fabric_type'),
            'model_id': spec_data.get('model'),
            'catalog_item_id': spec_data.get('catalog_item'),
            'fabric_code': spec_data.get('fabric_code', ''),
            'unit_price_per_m2': spec_data.get('unit_price_per_m2', 0),
            'motor_control_type': spec_data.get('motor_control_type', 'manual'),
            'motor_type_id': spec_data.get('motor_type'),
            'motor_price_per_unit': spec_data.get('motor_price_per_unit', 0),
            'motor_quantity': spec_data.get('motor_quantity', 1),
            'motor_pricing_unit': spec_data.get('motor_pricing_unit', 'm2'),
            'price_overrides': spec_data.get('price_overrides', {}),
            'charge_lines': spec_data.get('charge_lines', []),
            'selected_charge_ids': spec_data.get('selected_charge_ids', [line['id'] for line in spec_data.get('charge_lines', [])]),
            'smart_integration': spec_data.get('smart_integration', False),
            'alexa_quantity': spec_data.get('alexa_quantity', 0),
            'alexa_unit_price': spec_data.get('alexa_unit_price', 0),
            'pelmet_enabled': spec_data.get('pelmet_enabled', False),
            'pelmet_width_cm': spec_data.get('pelmet_width_cm', 0),
            'pelmet_price_per_metre': spec_data.get('pelmet_price_per_metre', 0),
            'addon_label': spec_data.get('addon_label', ''),
            'addon_amount': spec_data.get('addon_amount', 0),
        }

    @classmethod
    def _create_surface_spec(cls, surface, spec_data):
        spec = SurfaceSpec.objects.create(surface=surface, **cls._surface_spec_data(spec_data))
        fabrics = spec_data.get('fabrics')
        if fabrics is None:
            fabrics = [{'code': spec.fabric_code, 'name': ''}] if spec.fabric_code else []
        for index, fabric in enumerate(fabrics):
            photo = fabric.get('photo')
            if photo:
                try:
                    photo = FabricPhoto.objects.select_for_update().get(pk=photo.pk)
                except FabricPhoto.DoesNotExist:
                    raise serializers.ValidationError({'fabrics': 'This photo is no longer available. Upload it again.'})
            SurfaceFabric.objects.create(spec=spec, code=fabric.get('code', ''), name=fabric.get('name', ''),
                                         photo=photo, sort_order=index)
        return spec
    
    @transaction.atomic
    def create(self, validated_data):
        self._validate_appointment(validated_data, lock=True)
        areas_data = validated_data.pop('areas_data', [])
        validated_data.pop('prepared_by', None)
        
        quotation = Quotation.objects.create(
            **validated_data,
            prepared_by=self.context['request'].user
        )
        
        for area_data in areas_data:
            area = QuotationArea.objects.create(
                quotation=quotation,
                area_type=area_data.get('area_type', ''),
                display_name=area_data.get('display_name', ''),
                sort_order=area_data.get('sort_order', 0)
            )
            
            surfaces_data = area_data.get('surfaces', [])
            for surface_data in surfaces_data:
                surface = QuotationSurface.objects.create(
                    area=area,
                    work_type=surface_data.get('work_type') or quotation.work_type,
                    surface_name=surface_data.get('surface_name', 'Surface 01'),
                    surface_type=surface_data.get('surface_type', 'window_curtain_path'),
                    width_cm=surface_data.get('width_cm', 0),
                    height_cm=surface_data.get('height_cm', 0),
                    opening_direction=surface_data.get('opening_direction', 'one_way'),
                    special_requirements=surface_data.get('special_requirements', ''),
                    sort_order=surface_data.get('sort_order', 0)
                )
                
                spec_data = surface_data.get('spec', {})
                if spec_data:
                    self._create_surface_spec(surface, spec_data)
        
        quotation.recalc_totals()
        if quotation.appointment_id:
            from appointments.services import mark_appointment_quoted
            mark_appointment_quoted(quotation.appointment)
        return quotation
    
    @transaction.atomic
    def update(self, instance, validated_data):
        self._validate_appointment(validated_data, lock=True)
        areas_data = validated_data.pop('areas_data', None)
        validated_data.pop('prepared_by', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        
        if areas_data is not None:
            instance.areas.all().delete()
            
            for area_data in areas_data:
                area = QuotationArea.objects.create(
                    quotation=instance,
                    area_type=area_data.get('area_type', ''),
                    display_name=area_data.get('display_name', ''),
                    sort_order=area_data.get('sort_order', 0)
                )
                
                surfaces_data = area_data.get('surfaces', [])
                for surface_data in surfaces_data:
                    surface = QuotationSurface.objects.create(
                        area=area,
                        work_type=surface_data.get('work_type') or instance.work_type,
                        surface_name=surface_data.get('surface_name', 'Surface 01'),
                        surface_type=surface_data.get('surface_type', 'window_curtain_path'),
                        width_cm=surface_data.get('width_cm', 0),
                        height_cm=surface_data.get('height_cm', 0),
                        opening_direction=surface_data.get('opening_direction', 'one_way'),
                        special_requirements=surface_data.get('special_requirements', ''),
                        sort_order=surface_data.get('sort_order', 0)
                    )
                    
                    spec_data = surface_data.get('spec', {})
                    if spec_data:
                        self._create_surface_spec(surface, spec_data)
        
        if areas_data is None and ('quote_type' in validated_data or 'work_type' in validated_data):
            for area in instance.areas.all():
                for surface in area.surfaces.all():
                    surface.save()
                    if hasattr(surface, 'spec'):
                        surface.spec.save()
        instance.recalc_totals()
        if instance.appointment_id:
            from appointments.services import mark_appointment_quoted
            mark_appointment_quoted(instance.appointment)
        return instance

class QuotationStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Quotation.STATUS_CHOICES, required=True)
    
    def validate(self, data):
        return data


class QuotationStatsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    by_status = serializers.DictField()
    total_value = serializers.DecimalField(max_digits=12, decimal_places=2)
    accepted_value = serializers.DecimalField(max_digits=12, decimal_places=2)
    pending_value = serializers.DecimalField(max_digits=12, decimal_places=2)
    this_month = serializers.IntegerField()
