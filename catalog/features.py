"""Rules for which global motors and charges a work type includes."""

from .models import CatalogItem, FabricType, Model, normalize_features
from django.db.models import Q


def _as_int(value):
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def iter_surface_inclusion_errors(work_type, areas_data):
    """Yield reasons a quotation surface uses an option this work type does not include.

    A missing feature key is left alone so older work types keep their current
    behaviour. Once a key is saved as false, that option is blocked.
    When a work type has selected specific motors, only those motors are allowed.
    """
    if not isinstance(areas_data, list):
        return

    features = normalize_features(work_type.features)
    included_motor_ids = set(work_type.motors.values_list("id", flat=True))
    included_charge_ids = set(work_type.charges.values_list("id", flat=True))

    for area in areas_data:
        if not isinstance(area, dict):
            continue
        for surface in area.get("surfaces") or []:
            if not isinstance(surface, dict):
                continue
            spec = surface.get("spec") or {}
            if not isinstance(spec, dict):
                spec = {}
            label = surface.get("surface_name") or "Surface"

            fabric_id = _as_int(spec.get("fabric_type"))
            model_id = _as_int(spec.get("model"))
            item_id = _as_int(spec.get("catalog_item"))
            if fabric_id and not FabricType.objects.filter(
                id=fabric_id, work_type=work_type
            ).exists():
                yield f"{label}: choose a fabric included in work type '{work_type.name}'."
            if model_id and not Model.objects.filter(
                Q(work_type=work_type) | Q(work_type__isnull=True, fabric_type__work_type=work_type), id=model_id
            ).exists():
                yield f"{label}: choose a style included in the selected scope of work."
            if item_id and not CatalogItem.objects.filter(
                id=item_id, model_id=model_id
            ).exists():
                yield f"{label}: choose an option included in the selected style."

            motor_id = _as_int(spec.get("motor_type"))
            control = spec.get("motor_control_type") or "manual"
            uses_motor = bool(motor_id) or control == "motorized"
            if uses_motor and "motor" in features and not features.get("motor"):
                yield (
                    f"{label}: motors are not included in work type '{work_type.name}'."
                )
            elif uses_motor and motor_id not in included_motor_ids:
                yield (
                    f"{label}: choose a motor that is included in work type '{work_type.name}'."
                )

            if spec.get("pelmet_enabled") and "pelmet" in features and not features.get("pelmet"):
                yield f"{label}: pelmet is not included in work type '{work_type.name}'."

            alexa_qty = _as_int(spec.get("alexa_quantity")) or 0
            uses_charges = bool(spec.get("smart_integration")) or alexa_qty > 0
            selected_charge_ids = {
                charge_id
                for charge_id in (
                    _as_int(value) for value in spec.get("selected_charge_ids") or []
                )
                if charge_id is not None
            }
            if selected_charge_ids - included_charge_ids:
                yield (
                    f"{label}: choose charges included in work type '{work_type.name}'."
                )
            if selected_charge_ids:
                for charge in work_type.charges.filter(id__in=selected_charge_ids):
                    if charge.kind == 'pelmet' and not features.get('pelmet'):
                        yield f'{label}: pelmet charges are not included in this scope of work.'
                    elif charge.kind != 'pelmet' and not features.get('charges'):
                        yield f'{label}: charges are not included in this scope of work.'
            if (spec.get('addon_amount') or 0) and not features.get('charges'):
                yield f'{label}: additional charges are not included in this scope of work.'
            if uses_charges and "charges" in features and not features.get("charges"):
                yield (
                    f"{label}: control charges are not included in work type '{work_type.name}'."
                )

            direction = surface.get("opening_direction")
            if direction and direction != "one_way" and "draw" in features and not features.get("draw"):
                yield (
                    f"{label}: opening direction is not included in work type '{work_type.name}'."
                )
