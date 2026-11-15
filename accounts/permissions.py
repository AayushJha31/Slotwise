from rest_framework.permissions import BasePermission

from .models import User


class HasRole(BasePermission):
    """Base class: allow authenticated users whose role is in `allowed_roles` (and superusers)."""

    allowed_roles: tuple = ()

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and (user.is_superuser or user.role in self.allowed_roles)
        )


class IsPatient(HasRole):
    allowed_roles = (User.Role.PATIENT,)


class IsDoctor(HasRole):
    allowed_roles = (User.Role.DOCTOR,)


class IsReceptionist(HasRole):
    allowed_roles = (User.Role.RECEPTIONIST,)