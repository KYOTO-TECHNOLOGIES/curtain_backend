from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Invoice, Order


@transaction.atomic
def ensure_order_and_invoice_for_accepted_quotation(quotation, estimated_production_days=21):
    """
    Create Order + Invoice when a quotation is accepted.

    Idempotent: returns existing order/invoice if already created.
    """
    order, order_created = Order.objects.get_or_create(
        quotation=quotation,
        defaults={
            'customer': quotation.customer,
            'order_status': 'pending_production',
            'estimated_production_days': estimated_production_days,
        },
    )

    if hasattr(order, 'invoice'):
        invoice = order.invoice
        invoice_created = False
    else:
        invoice = Invoice.objects.create(
            order=order,
            customer=order.customer,
            total_amount=quotation.total or 0,
            due_date=timezone.now().date() + timedelta(days=14),
            payment_terms='Full payment on invoice',
            status='draft',
        )
        invoice_created = True

    return order, invoice, order_created, invoice_created
