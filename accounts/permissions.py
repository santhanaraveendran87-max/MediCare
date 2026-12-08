from rest_framework.permissions import BasePermission

class IsAdminStaff(BasePermission):
    message = "Only admin staff can manage llllllstaff accounts."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_staff:
            return False

        if user.is_superuser:
            return True

        role = getattr(user, "role", None)
        return bool(
            role
            and role.is_active
            and role.name.casefold() == "admin"
        )

class HasRolePermission(BasePermission):
    message = "Your role does not have permission to perform this action."

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        # Django superusers bypass role checks.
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
