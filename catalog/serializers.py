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
        fields = ["id", "name", "price_per_m2"]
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

    class Meta:
        model = Model
        fields = ["id", "fabric_type", "fabric_type_name", "name"]
        read_only_fields = ["id"]


class CatalogItemSerializer(serializers.ModelSerializer):
    model_name = serializers.CharField(source="model.name", read_only=True)

    class Meta:
        model = CatalogItem
        fields = ["id", "model", "model_name", "name", "price_per_unit", "image"]
        read_only_fields = ["id"]
