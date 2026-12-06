# Quotation drafting changes

The React drafting page now previews area and surface totals, the quotation discount,
VAT, and final total. `show_price_breakdown` stores the user's choice to display area
and surface totals on the saved quotation. Charge itemization remains visible. Assignee fields come from the linked
appointment; `prepared_by` continues to identify the quotation creator.

## Pricing API

The existing `areas_data[].surfaces[].spec` payload accepts:

- `motor_quantity`: integer from 1 to 9,999; default 1.
- `motor_pricing_unit`: `m2` (default, existing pricing) or `unit` (per motor).
- `charge_lines`: quantities by template, for example `[{"id": 4, "quantity": 3}]`.
- `price_overrides`: B2B quotation rates, for example
  `{"fabric": "90.00", "motor": "100.00", "charge:4": "20.00"}`.

Only B2B quotations accept overrides. Rates must be nonnegative currency values.
`fabric` and `motor` override their respective rates; `charge:<template id>` overrides
a selected control, Alexa, pelmet, or other charge. `alexa` and `pelmet` are also
supported for older specifications without template selections. Catalog records
are never changed by a quotation price edit.

Charge names, units, effective rates, billable quantities, and totals are saved in
`charge_lines` for display. The server derives names and units from the catalog and
calculates totals itself. Other charges appear under Add-ons; pelmet appears as a
separate charge. Quantities, rates, and display settings survive duplication.

Fabric follows the work type's running-metre or square-metre unit. Motors priced per
m² and charges priced per m² use width × height regardless of the fabric's unit.
Per-motor pricing uses rate × count; per-m² motor pricing uses area × rate × count.
Each charge line rounds to two decimals. The percentage discount applies to the
subtotal, then the existing 5% VAT calculation applies to the discounted subtotal.

Create and update responses now include the same totals and details as retrieval.
The quotation and list responses include `assigned_to` and `assigned_to_name`;
areas include `subtotal` and `total_area_m2`.

## Deployment and verification

Apply migrations before starting the updated backend:

```sh
venv/bin/python manage.py migrate
```

Migration `0005_quotation_show_price_breakdown_and_more` adds the new fields with
backward-compatible defaults. It does not change saved quotation amounts. Opening
and saving an old quotation recalculates it using the corrected units.

Backend tests:

```sh
venv/bin/python manage.py test quotations orders --noinput
```

From `curtain_react`, using Node 22.12 or newer:

```sh
npm ci
npm run test:pricing
npm run build
```

Pricing tests cover B2B/B2C behavior, quantities, running metres, monetary rounding,
discount boundaries, charge removal, persistence, assignee, and duplication.
