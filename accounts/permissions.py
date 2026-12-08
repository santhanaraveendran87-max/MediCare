from rest_framework.permissions import BasePermission

from accounts.models import User


def is_approved_active_user(user):
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and getattr(user, "registration_status", None)
        == User.RegistrationStatus.APPROVED
    )


def _has_active_role(user, *role_names):
    role = getattr(user, "role", None)
    if (
        not is_approved_active_user(user)
        or role is None
        or not role.is_active
    ):
        return False
    allowed = {name.casefold() for name in role_names}
    return role.name.casefold() in allowed


class IsAdminStaff(BasePermission):
    message = "Only admin staff can manage staff accounts."

    def has_permission(self, request, view):
        user = request.user
        if not is_approved_active_user(user):
            return False

        if user.is_superuser:
            return True

        return bool(user.is_staff and _has_active_role(user, "admin"))


class IsPharmacist(BasePermission):
    message = "Only active pharmacists can access this resource."

    def has_permission(self, request, view):
        user = request.user
        if not is_approved_active_user(user):
            return False

        if user.is_superuser:
            return True

        return _has_active_role(user, "pharmacist")


class IsPharmacistOrAdmin(BasePermission):
    message = "Only pharmacists or administrators can perform this action."

    def has_permission(self, request, view):
        user = request.user
        if not is_approved_active_user(user):
            return False

        if user.is_superuser:
            return True

        return _has_active_role(user, "pharmacist", "admin")

class HasRolePermission(BasePermission):
    message = "Your role does not have permission to perform this action."

    def has_permission(self, request, view):
        user = request.user
        if not is_approved_active_user(user):
            return False

        if user.is_superuser:
            return True

        role = getattr(user, "role", None)
        if role is None or not role.is_active:
            return False

        if request.method == "OPTIONS":
            return True

        required_permissions = getattr(view, "required_permissions", {})
        method = "GET" if request.method == "HEAD" else request.method
        required = required_permissions.get(method)

        if required is None:
            return False

        module, action = required
        return role.permissions.filter(module=module, action=action).exists()
