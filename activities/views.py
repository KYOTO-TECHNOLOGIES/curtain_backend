from django.db.models import Q
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from users.access import accessible_customers, is_salesman, quotation_access

from .models import ActivityLog
from .serializers import ActivityLogSerializer


class ActivityLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ActivityLog.objects.select_related("user", "content_type").all()
    serializer_class = ActivityLogSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset()
        if is_salesman(self.request.user):
            from orders.models import Order
            queryset = queryset.filter(
                Q(content_type__app_label='customers', content_type__model='customer', object_id__in=accessible_customers(self.request.user).values('pk'))
                | Q(content_type__app_label='orders', content_type__model='order', object_id__in=Order.objects.filter(quotation_access(self.request.user, 'quotation__')).values('pk'))
            )
        params = self.request.query_params

        content_type = params.get("content_type")
        if content_type:
            queryset = queryset.filter(content_type__model=content_type)

        object_id = params.get("object_id")
        if object_id:
            queryset = queryset.filter(object_id=object_id)

        user = params.get("user")
        if user:
            queryset = queryset.filter(user_id=user)

        action = params.get("action")
        if action:
            queryset = queryset.filter(action__icontains=action)

        date_from = params.get("date_from")
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        date_to = params.get("date_to")
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)

        search = params.get("search", "")
        if search:
            queryset = queryset.filter(
                Q(action__icontains=search) |
                Q(user__email__icontains=search) |
                Q(user__full_name__icontains=search) |
                Q(content_type__model__icontains=search)
            )

        return queryset.order_by("-created_at")
