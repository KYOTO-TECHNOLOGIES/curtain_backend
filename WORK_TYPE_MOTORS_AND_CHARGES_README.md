# Work Type Motors and Charges

Motors and control charges keep one global price. Each work type turns those options on and chooses which global rows it includes.

Migration: `catalog/migrations/0002_work_type_motor_charge_inclusion.py`

---

## Before

- `MotorType` and `ChargeTemplate` were separate catalog lists. A work type did not point at them.
- `WorkType.features` was a free-form JSON object. Nothing checked that a quotation motor belonged to that work type.
- Charge rows only had `name`, `price`, and a free-text `unit`.

## After

Prices stay on the global rows:

- Motor price: `MotorType.price_per_m2`
- Charge price: `ChargeTemplate.price`

A work type stores two things:

1. **Feature flags** in `features`. These say the option exists for that work type.
2. **Selections** in `motors` and `charges` (many-to-many). These say which global rows are included.

Fabric, model, and item prices are unchanged. They still belong to the work type through Fabric Type, then Model, then Item.

---

## Feature flags

`GET /api/catalog/work-types/` always returns these five keys:

| Key | UI label |
|-----|----------|
| `motor` | Motor / Control Types |
| `charges` | Control & Charges |
| `images` | Item Images |
| `draw` | Opening Direction (1 way / 2 way) |
| `pelmet` | Pelmet (per metre) |

Missing keys are returned as `false`. Extra keys already stored on a work type are kept.

`GET /api/catalog/work-types/?feature=motor` returns work types whose saved `features.motor` is `true`.

---

## Motors

Create and edit motors on the global list. The price is per m² for every work type that includes that motor.

```http
POST /api/catalog/motors/
```

```json
{
  "name": "American Battery Motor",
  "price_per_m2": "180.00"
}
```

`GET /api/catalog/motors/` returns the full global list.

`GET /api/catalog/motors/?work_type=1` returns only the motors included on that work type. The list is empty when `features.motor` is off, or when no motors have been selected yet.

Include motors by sending their ids with the motor flag on:

```http
PATCH /api/catalog/work-types/1/
```

```json
{
  "features": { "motor": true },
  "motor_ids": [1, 2]
}
```

Sending `motor_ids` while `motor` is false returns `400`. Turning `motor` off clears the selection.

The work type response includes both the ids and the priced rows:

```json
{
  "id": 1,
  "name": "Curtain&Blinds",
  "pricing_unit": "m2",
  "features": {
    "motor": true,
    "charges": true,
    "images": true,
    "draw": true,
    "pelmet": true
  },
  "motor_ids": [1],
  "motors": [
    { "id": 1, "name": "American Battery Motor", "price_per_m2": "180.00" }
  ],
  "charge_ids": [3, 4],
  "charges": []
}
```

A partial `features` update merges with the flags already saved. A partial update that omits `motor_ids` leaves the current motor selection in place, unless `motor` is turned off.

---

## Control charges

Charge prices are also global. A work type includes a charge only when the matching feature is on.

```http
POST /api/catalog/charges/
```

```json
{
  "name": "Manual Control",
  "price": "60.00",
  "unit": "m2",
  "kind": "manual",
  "description": "Charged per m² when the control type is Manual"
}
```

`kind` values: `manual`, `motorized`, `alexa`, `pelmet`, `other`. Existing rows default to `other`.

`unit` values: `m2`, `m`, `flat`. Older spellings such as `/m²` and `/m` are stored as `m2` and `m`.

| Kind | Needs this flag |
|------|-----------------|
| `pelmet` | `pelmet` |
| every other kind | `charges` |

```http
PATCH /api/catalog/work-types/1/
```

```json
{
  "features": { "charges": true, "pelmet": true },
  "charge_ids": [1, 2, 3, 4]
}
```

`GET /api/catalog/charges/?work_type=1` returns the charges included on that work type. Pelmet charges are omitted when `pelmet` is off. Other charges are omitted when `charges` is off.

Optional filters on the global list: `search`, `unit`, `kind`.

---

## Quotations

Creating or updating a quotation checks each surface against the work type.

- `features.motor` saved as `false`: a motorized surface is rejected.
- The work type has one or more selected motors: `motor_type` must be one of those ids.
- `features.pelmet` saved as `false`: `pelmet_enabled` is rejected.
- `features.charges` saved as `false`: Alexa / smart integration is rejected.
- `features.draw` saved as `false`: an opening direction other than `one_way` is rejected.

A work type that has never saved a flag still allows that option. Saving features through the API writes all five flags, so later quotations follow the flags.

The motor line price still comes from the global `MotorType.price_per_m2` when the surface is saved. Fabric, Alexa, pelmet, and add-on amounts on the quotation are unchanged.

---

## Files

- `catalog/models.py` — feature flags, `WorkType.motors`, `WorkType.charges`, charge `kind` and `description`
- `catalog/serializers.py` — `motor_ids`, `charge_ids`, and the include/clear rules
- `catalog/views.py` — `?work_type=` and `?feature=` filters
- `catalog/features.py` — quotation checks
- `quotations/serializers.py` — runs those checks on create and update
- `catalog/admin.py` — work type admin can pick motors and charges
