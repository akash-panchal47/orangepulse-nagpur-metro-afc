"""Role-based access control mixins, decorators, and DRF permissions."""

from functools import wraps
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission


def user_has_role(user, *roles):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser and 'ADMIN' in roles:
        return True
    return user.role in roles


def role_required(*roles):
    """Decorator enforcing authenticated user with one of the specified roles."""
    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not user_has_role(request.user, *roles):
                raise PermissionDenied('You do not have permission to access this page.')
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


class RoleRequiredMixin(LoginRequiredMixin):
    """CBV mixin enforcing role-based access."""
    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if self.allowed_roles and not user_has_role(request.user, *self.allowed_roles):
            raise PermissionDenied('You do not have permission to access this resource.')
        return super().dispatch(request, *args, **kwargs)


class IsPassenger(BasePermission):
    def has_permission(self, request, view):
        return user_has_role(request.user, 'PASSENGER')


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        return user_has_role(request.user, 'ADMIN')


class IsAFCOperator(BasePermission):
    def has_permission(self, request, view):
        return user_has_role(request.user, 'AFC_OPERATOR')


class IsOperatorOrAdmin(BasePermission):
    def has_permission(self, request, view):
        return user_has_role(request.user, 'AFC_OPERATOR', 'ADMIN')


def resolve_authorized_station(user, requested_station_id=None):
    """
    Resolve the station a user is authorized to operate on.
    Never trust a station_id supplied directly by an AFC_OPERATOR.
    """
    from stations.models import Station

    if not user or not user.is_authenticated:
        raise PermissionDenied('Authentication required.')

    if user_has_role(user, 'ADMIN'):
        if requested_station_id:
            station = Station.objects.filter(pk=requested_station_id, is_active=True).first()
            if not station:
                raise PermissionDenied('Selected station is invalid or inactive.')
            return station
        if user.assigned_station_id and user.assigned_station.is_active:
            return user.assigned_station
        return Station.objects.filter(is_active=True).order_by('station_id').first()

    if user_has_role(user, 'AFC_OPERATOR'):
        if not user.assigned_station_id or not user.assigned_station.is_active:
            raise PermissionDenied('No active station is assigned to your operator account.')
        if requested_station_id is not None and str(requested_station_id) != '' and str(requested_station_id) != str(user.assigned_station_id):
            raise PermissionDenied('You are only authorized to operate at your assigned station.')
        return user.assigned_station

    raise PermissionDenied('Insufficient role permissions for station operations.')
