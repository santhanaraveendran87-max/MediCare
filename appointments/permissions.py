from rest_framework.permissions import BasePermission

from accounts.permissions import is_approved_active_user


def is_active_user(user):
    if not is_approved_active_user(user):
        return False
    if user.is_superuser:
        return True
    role = getattr(user, "role", None)
    return bool(role and role.is_active)


def has_role_permission(user, module, action):
    if not is_active_user(user):
        return False
    if user.is_superuser:
        return True
    return user.role.permissions.filter(
        module=module,
        action=action,
    ).exists()


def has_any_role_permission(user, *permissions):
    return any(
        has_role_permission(user, module, action)
        for module, action in permissions
    )


class IsActiveUser(BasePermission):

    def has_permission(self, request, view):
        return is_active_user(request.user)


class CanListAppointments(BasePermission):

    def has_permission(self, request, view):
        user = request.user
        if not is_active_user(user):
            return False
        if hasattr(user, "patient_profile"):
            return True
        if hasattr(user, "doctor_profile"):
            return has_any_role_permission(
                user,
                ("appointments", "view_own"),
                ("appointments", "view"),
            )
        return has_any_role_permission(
            user,
            ("appointments", "view"),
            ("appointments", "view_all"),
        )


class CanCreateAppointment(BasePermission):

    def has_permission(self, request, view):
        user = request.user
        if not is_active_user(user):
            return False

        patient_id = (
            request.data.get("patient")
            if hasattr(request.data, "get")
            else None
        )
        own_patient = getattr(user, "patient_profile", None)
        if own_patient and (
            patient_id is None or str(patient_id) == str(own_patient.pk)
        ):
            return True

        return has_any_role_permission(
            user,
            ("appointments", "create"),
            ("appointments", "book_for_patient"),
        )
