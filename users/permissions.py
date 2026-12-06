from rest_framework.permissions import BasePermission
from .access import is_salesman


class CanManageUsers(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff and not is_salesman(request.user))


class IsAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return bool(request.user and request.user.is_authenticated)
        return bool(request.user and request.user.is_staff)


class IsAdminOrSelf(BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.user and request.user.is_staff and not is_salesman(request.user):
            return True
        return bool(request.user and request.user.is_authenticated and obj.pk == request.user.pk)
