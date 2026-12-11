from django.db import models
from django.core.validators import MinValueValidator


# Flags a work type can turn on. Prices for motors and charges stay on the
# global MotorType / ChargeTemplate rows; these flags only say the option
# is available for this work type.
FEATURE_KEYS = ("motor", "charges", "images", "draw", "pelmet")


def normalize_features(raw):
    """Return the five work-type flags, plus any extra keys already stored."""
    raw = raw if isinstance(raw, dict) else {}
    normalized = {key: bool(raw.get(key, False)) for key in FEATURE_KEYS}
    for key, value in raw.items():
        if key not in normalized:
            normalized[key] = value
    return normalized


class WorkType(models.Model):
    PRICING_UNIT_CHOICES = [
        ('m2', 'Square Metre (m²)'),
        ('m', 'Running Metre (m)'),
        ('flat', 'Flat per surface'),
    ]
    name = models.CharField(max_length=50, unique=True)
    pricing_unit = models.CharField(max_length=4, choices=PRICING_UNIT_CHOICES, default='m2')
    features = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Which options this work type includes: "
            "motor (motor / control types), charges (control & charges), "
            "images (item images), draw (opening direction), pelmet."
        ),
    )
    motors = models.ManyToManyField(
        "MotorType",
        blank=True,
        related_name="work_types",
        db_table="catalog_work_type_motors",
        help_text="Global motors included on this work type. Prices stay on the motor.",
    )
    charges = models.ManyToManyField(
        "ChargeTemplate",
        blank=True,
        related_name="work_types",
        db_table="catalog_work_type_charges",
        help_text="Global control charges included on this work type. Prices stay on the charge.",
    )

    def __str__(self):
        return self.name

    def feature_enabled(self, key):
        features = self.features if isinstance(self.features, dict) else {}
        if key not in features:
            return None
        return bool(features[key])

    class Meta:
        db_table = 'catalog_work_types'
        ordering = ['name']


class FabricType(models.Model):
    work_type = models.ForeignKey(WorkType, on_delete=models.CASCADE, related_name='fabric_types')
    name = models.CharField(max_length=50)

    class Meta:
        db_table = 'catalog_fabric_types'
        unique_together = [['work_type', 'name']]

    def __str__(self):
        return f"{self.work_type.name} - {self.name}"


class Model(models.Model):
    work_type = models.ForeignKey(WorkType, on_delete=models.CASCADE, related_name='styles', null=True, blank=True)
    fabric_type = models.ForeignKey(FabricType, on_delete=models.SET_NULL, related_name='models', null=True, blank=True)
    name = models.CharField(max_length=50)

    @property
    def scope_id(self):
        return self.work_type_id or (self.fabric_type.work_type_id if self.fabric_type_id else None)

    def save(self, *args, **kwargs):
        if not self.work_type_id and self.fabric_type_id:
            self.work_type_id = self.fabric_type.work_type_id
        # Keep older clients working while the current catalogue uses the direct scope relation.
        if self.work_type_id and not self.fabric_type_id:
            self.fabric_type, _ = FabricType.objects.get_or_create(work_type_id=self.work_type_id, name=self.work_type.name)
        super().save(*args, **kwargs)

    class Meta:
        db_table = 'catalog_models'
        unique_together = [['fabric_type', 'name']]

    def __str__(self):
        return self.name


class CatalogItem(models.Model):
    model = models.ForeignKey(Model, on_delete=models.CASCADE, related_name='items')
    name = models.CharField(max_length=50)
    price_per_unit = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    image = models.ImageField(upload_to='catalog_items/', blank=True, null=True)

    class Meta:
        db_table = 'catalog_items'
        unique_together = [['model', 'name']]

    def __str__(self):
        return f"{self.model.name} - {self.name}"


class MotorType(models.Model):
    """Global motor / control type. The price is shared by every work type that includes it."""
    PRICING_UNIT_CHOICES = [('m2', 'Per m²'), ('flat', 'Flat per motor')]
    name = models.CharField(max_length=100, unique=True)
    price_per_m2 = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    pricing_unit = models.CharField(max_length=4, choices=PRICING_UNIT_CHOICES, default='m2')

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'catalog_motor_types'
        ordering = ['name']


class ChargeTemplate(models.Model):
    """Global control charge. The price is shared; work types choose which charges they include."""
    KIND_CHOICES = [
        ('manual', 'Manual control'),
        ('motorized', 'Motorized control'),
        ('alexa', 'Alexa integration'),
        ('pelmet', 'Pelmet'),
        ('other', 'Other'),
    ]
    UNIT_CHOICES = [
        ('m2', 'Per m²'),
        ('m', 'Per metre'),
        ('flat', 'Flat'),
    ]

    name = models.CharField(max_length=100, unique=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    unit = models.CharField(max_length=20, choices=UNIT_CHOICES, default='flat')
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='other')
    description = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"{self.name} ({self.price})"

    class Meta:
        db_table = 'catalog_charges'
        ordering = ['name']
