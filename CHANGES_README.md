# Curtain Master � Recent Backend Changes

Summary of changes applied after the inventory module was added (`7211620`).

---

## 1. Limit / Offset Pagination

**Settings** (`curtain_master/settings.py`):

- `DEFAULT_PAGINATION_CLASS = LimitOffsetPagination`
- `PAGE_SIZE = 20`

**Usage:** `?limit=20&offset=0`

**Paginated lists:** customers, appointments, quotations, orders, invoices, payments, activity logs, inventory (suppliers, items, movements, reorders, low-stock), users.

**Not paginated** (small reference / dropdown data): catalog work-types, fabric-types, models, items, motors, charges; roles & permissions.

**Response shape:**

```json
{
  "count": 100,
  "next": "...?limit=20&offset=20",
  "previous": null,
  "results": []
}
```

---

## 2. Accept Quotation ? Auto Create Order + Invoice

When a quotation becomes **accepted**, the backend now creates:

1. **Order** � `pending_production`, linked 1:1 to the quotation  
2. **Invoice** � `draft`, `total_amount` = quotation total, due in 14 days  

**Triggers:**

- `PATCH /api/quotations/{id}/accept/`
- `PATCH /api/quotations/{id}/status/` with `{"status": "accepted"}`

**Helper:** `orders/services.py` ? `ensure_order_and_invoice_for_accepted_quotation()` (idempotent).

Quotation detail responses include `order_id` and `invoice_id`.

Existing accepted quotations were backfilled with orders/invoices at deploy time earlier.

---

## 3. Search & Filter Query Params

| Endpoint | Search | Filters |
|----------|--------|---------|
| `/api/customers/` | name, phone, email, company, city | `city`, `country`, `is_active`, `created_by` |
| `/api/appointments/` | id, title, customer | `status`, `job_type`, `assigned_to`, `customer`, `date_from`, `date_to` |
| `/api/quotations/` | id, customer, company | `status`, `customer`, `appointment`, `work_type`, `prepared_by`, `quote_type`, `date_from`, `date_to` |
| `/api/orders/` | id, quote id, customer | `status`, `customer`, `quotation`, `date_from`, `date_to` |
| `/api/invoices/` | id, customer | `status`, `customer`, `order`, `date_from`, `date_to` |
| `/api/payments/` | ref, notes, invoice, customer | `invoice`, `customer`, `method`, `date_from`, `date_to` |
| `/api/activities/activity-logs/` | action, user, model | `content_type`, `object_id`, `user`, `action`, `date_from`, `date_to` |
| `/api/users/` | email, name | `role`, `is_active`, `is_staff` |
| Catalog | name | cascading `work_type` ? `fabric_type` ? `model` |
| Inventory movements / reorders | sku, name, notes | `item`, `supplier`, `status` / `movement_type`, dates |

---

## 4. Appointment Status Workflow

**New statuses** (removed `in_progress`, `completed`):

| Status | Meaning |
|--------|---------|
| `pending` | New appointment � waiting to be scheduled (default) |
| `scheduled` | Scheduled / salesman assigned |
| `rescheduled` | Date or time changed |
| `cancelled` | Customer/user cancelled |
| `quoted` | Quotation created for this appointment |

**Auto rules** (cancelled is never overwritten by auto actions):

| Action | Resulting status |
|--------|------------------|
| Create appointment | `pending` |
| Assign salesman (or create with assignee) | `scheduled` |
| Reschedule / change date-time | `rescheduled` |
| Cancel / soft-delete | `cancelled` |
| Create/link quotation to appointment | `quoted` |

`quoted` cannot be set manually via status API � it is automatic only.

**Files:**

- `appointments/models.py` � status choices  
- `appointments/services.py` � transition helpers  
- `appointments/migrations/0002_update_appointment_statuses.py` � data + schema migration  
- `appointments/views.py` � auto transitions  
- `quotations/serializers.py` / `views.py` � mark appointment `quoted`

**Migration mapping for old data:**

- `in_progress` ? `scheduled`
- `completed` + has quotation ? `quoted`
- `completed` without quotation ? `scheduled`

---

## 5. Deploy Notes

After pulling these changes:

```bash
cd /home/django_user/apps/uae_crtn && ./deploy/redeploy.sh
```

This runs: `migrate` ? `collectstatic` ? restart gunicorn ? reload nginx.

**Frontend notes:**

- List endpoints that were plain arrays now return `{ count, next, previous, results }`.
- Use the new appointment statuses in filters/UI.
- Accepting a quotation no longer requires a separate �create order� / �generate invoice� step (still available for edge cases).
