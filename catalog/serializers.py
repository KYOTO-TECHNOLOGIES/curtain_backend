from hashlib import sha256

from django.urls import reverse
from rest_framework import serializers

from .models import (
    FEATURE_KEYS,
    WorkType,
    FabricType,
    Model,
    CatalogItem,
    MotorType,
    ChargeTemplate,
    normalize_features,
)


UNIT_ALIASES = {
    "m2": "m2",
    "m²": "m2",
    "/m2": "m2",
    "/m²": "m2",
    "per m2": "m2",
    "per m²": "m2",
    "m": "m",
    "/m": "m",
    "per m": "m",
    "flat": "flat",
}


class MotorTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = MotorType
        fields = ["id", "name", "price_per_m2", "pricing_unit"]
        read_only_fields = ["id"]


class ChargeTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChargeTemplate
        fields = ["id", "name", "price", "unit", "kind", "description"]
        read_only_fields = ["id"]

    def validate_unit(self, value):
        key = (value or "").strip().lower()
        if key not in UNIT_ALIASES:
            raise serializers.ValidationError("Unit must be m2, m, or flat.")
        return UNIT_ALIASES[key]


class WorkTypeSerializer(serializers.ModelSerializer):
    motor_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=MotorType.objects.all(),
        source="motors",
        required=False,
    )
    charge_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=ChargeTemplate.objects.all(),
        source="charges",
        required=False,
    )
    motors = serializers.SerializerMethodField()
    charges = serializers.SerializerMethodField()

    class Meta:
        model = WorkType
        fields = [
            "id",
            "name",
            "pricing_unit",
            "features",
            "motor_ids",
            "motors",
            "charge_ids",
            "charges",
        ]
        read_only_fields = ["id"]

    def get_motors(self, obj):
        return MotorTypeSerializer(obj.motors.all(), many=True).data

    def get_charges(self, obj):
        return ChargeTemplateSerializer(obj.charges.all(), many=True).data

    def validate_features(self, value):
        if value in (None, ""):
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("Features must be an object of true/false flags.")
        cleaned = {}
        for key, flag in value.items():
            if not isinstance(key, str):
                raise serializers.ValidationError("Feature names must be strings.")
            if key in FEATURE_KEYS and not isinstance(flag, bool):
                raise serializers.ValidationError(f"Feature '{key}' must be true or false.")
            cleaned[key] = flag
        return cleaned

    def validate(self, attrs):
        current = {}
        if self.instance is not None and isinstance(self.instance.features, dict):
            current = self.instance.features
        if self.instance is None or "features" in attrs:
            incoming = attrs.get("features") or {}
            features = normalize_features({**current, **incoming})
            attrs["features"] = features
        else:
            features = current

        motors = attrs.get("motors")
        if motors and not features.get("motor"):
            raise serializers.ValidationError({
                "motor_ids": "Turn on the motor feature before selecting motors for this work type."
            })

        charges = attrs.get("charges")
        if charges:
            for charge in charges:
                if charge.kind == "pelmet" and not features.get("pelmet"):
                    raise serializers.ValidationError({
                        "charge_ids": (
                            f"'{charge.name}' is a pelmet charge. "
                            "Turn on pelmet for this work type first."
                        )
                    })
                if charge.kind != "pelmet" and not features.get("charges"):
                    raise serializers.ValidationError({
                        "charge_ids": (
                            "Turn on control & charges before selecting "
                            f"'{charge.name}' for this work type."
                        )
                    })
        return attrs

    def create(self, validated_data):
        motors = validated_data.pop("motors", None)
        charges = validated_data.pop("charges", None)
        instance = WorkType.objects.create(**validated_data)
        self._apply_links(instance, motors, charges)
        return instance

    def update(self, instance, validated_data):
        motors = validated_data.pop("motors", None)
        charges = validated_data.pop("charges", None)
        instance = super().update(instance, validated_data)
        self._apply_links(instance, motors, charges)
        return instance

    def _apply_links(self, instance, motors, charges):
        features = instance.features if isinstance(instance.features, dict) else {}
        if not features.get("motor"):
            instance.motors.clear()
        elif motors is not None:
            instance.motors.set(motors)

        if not features.get("charges") and not features.get("pelmet"):
            instance.charges.clear()
            return

        if charges is not None:
            allowed = [
                charge for charge in charges
                if (charge.kind == "pelmet" and features.get("pelmet"))
                or (charge.kind != "pelmet" and features.get("charges"))
            ]
            instance.charges.set(allowed)
            return

        if not features.get("pelmet"):
            pelmet_charges = list(instance.charges.filter(kind="pelmet"))
            if pelmet_charges:
                instance.charges.remove(*pelmet_charges)
        if not features.get("charges"):
            other_charges = list(instance.charges.exclude(kind="pelmet"))
            if other_charges:
                instance.charges.remove(*other_charges)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["features"] = normalize_features(instance.features)
        return data


class FabricTypeSerializer(serializers.ModelSerializer):
    work_type_name = serializers.CharField(source="work_type.name", read_only=True)

    class Meta:
        model = FabricType
        fields = ["id", "work_type", "work_type_name", "name"]
        read_only_fields = ["id"]


class ModelSerializer(serializers.ModelSerializer):
    fabric_type_name = serializers.CharField(source="fabric_type.name", read_only=True)
    work_type = serializers.PrimaryKeyRelatedField(queryset=WorkType.objects.all(), required=False)
    work_type_name = serializers.SerializerMethodField()

    def get_work_type_name(self, obj):
        scope = obj.work_type or (obj.fabric_type.work_type if obj.fabric_type_id else None)
        return scope.name if scope else ''

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['work_type'] = instance.scope_id
        return data

    def validate(self, attrs):
        scope = attrs.get('work_type')
        fabric = attrs.get('fabric_type')
        if scope is None:
            scope = fabric.work_type if fabric else getattr(self.instance, 'work_type', None)
        if scope is None and self.instance and self.instance.fabric_type_id:
            scope = self.instance.fabric_type.work_type
        if scope is None:
            raise serializers.ValidationError({'work_type': 'Choose a scope of work for this style.'})
        if fabric and fabric.work_type_id != scope.pk:
            raise serializers.ValidationError({'work_type': 'The style must belong to the selected scope of work.'})
        attrs['work_type'] = scope
        name = attrs.get('name', getattr(self.instance, 'name', ''))
        changed = not self.instance or name != self.instance.name or scope.pk != self.instance.scope_id
        if changed and Model.objects.filter(work_type=scope, name__iexact=name).exclude(pk=getattr(self.instance, 'pk', None)).exists():
            raise serializers.ValidationError({'name': 'A style with this name already exists in this scope of work.'})
        if self.instance and scope.pk != self.instance.scope_id:
            from quotations.models import SurfaceSpec
            from django.db.models import Q
            if SurfaceSpec.objects.filter(Q(model=self.instance) | Q(catalog_item__model=self.instance)).exists():
                raise serializers.ValidationError({'work_type': 'This style is used in quotations. Create a new style to use another scope.'})
            if 'fabric_type' not in attrs:
                attrs['fabric_type'] = None
        return attrs

    class Meta:
        model = Model
        fields = ["id", "work_type", "work_type_name", "fabric_type", "fabric_type_name", "name"]
        read_only_fields = ["id"]
        extra_kwargs = {'fabric_type': {'required': False, 'allow_null': True}}
        validators = []


class CatalogItemSerializer(serializers.ModelSerializer):
    model_name = serializers.CharField(source="model.name", read_only=True)
    work_type = serializers.IntegerField(source='model.scope_id', read_only=True)
    work_type_name = serializers.CharField(source='model.work_type.name', read_only=True, default='')

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.image:
            # Use the API proxy so images work on the frontend port as well.
            version = sha256(instance.image.name.encode()).hexdigest()[:12]
            url = f"{reverse('option-image', args=[instance.pk])}?v={version}"
            request = self.context.get('request')
            data['image'] = request.build_absolute_uri(url) if request else url
        return data

    class Meta:
        model = CatalogItem
        fields = ["id", "model", "model_name", "work_type", "work_type_name", "name", "price_per_unit", "image"]
        read_only_fields = ["id"]
