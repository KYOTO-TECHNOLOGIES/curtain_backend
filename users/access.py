"""Shared access rules for customer contact information and linked sales records."""

from django.db.models import Q
from rest_framework.exceptions import PermissionDenied


def is_salesman(user):
    return bool(
        user and user.is_authenticated and not user.is_superuser
        and getattr(getattr(user, 'role', None), 'name', '').strip().casefold() in ('salesman', 'sales', 'salesperson', 'sales person')
    )


def quotation_access(user, prefix=''):
    return Q(**{f'{prefix}appointment__assigned_to': user}) | Q(**{
        f'{prefix}appointment__isnull': True, f'{prefix}prepared_by': user,
    })


def accessible_customers(user):
    from customers.models import Customer

    queryset = Customer.objects.all()
    if is_salesman(user):
        queryset = queryset.filter(
            Q(appointments__assigned_to=user)
            | Q(created_by=user, appointments__isnull=True)
            | Q(quotations__appointment__isnull=True, quotations__prepared_by=user)
        ).distinct()
    return queryset


def ensure_customer_access(user, customer):
    if customer and is_salesman(user) and not accessible_customers(user).filter(pk=customer.pk).exists():
        raise PermissionDenied('This customer is not available to your account.')


def validate_sales_relations(user, data):
    """A write must not bypass the restrictions on list and detail endpoints."""
    if not is_salesman(user):
        return
    ensure_customer_access(user, data.get('customer'))
    for field in ('quotation', 'order', 'invoice'):
        obj = data.get(field)
        if obj is None:
            continue
        quotation = obj if field == 'quotation' else obj.quotation if field == 'order' else obj.order.quotation
        if not type(quotation).objects.filter(quotation_access(user), pk=quotation.pk).exists():
            raise PermissionDenied('This sales record is not available to your account.')
