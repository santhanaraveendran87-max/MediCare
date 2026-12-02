from rest_framework.permissions import BasePermission


# Reusable patient permission checker
class PatientPermission(BasePermission):

    message = "You do not have permission to perform this action."

    action = None

    def has_permission(self, request, view):

        user = request.user

        # Check authentication
        if not user.is_authenticated:
            return False

        # Check active user
        if not user.is_active:
            return False

        # Check active role
        if not user.role or not user.role.is_active:
            return False

        # Check dynamically assigned permission
        return user.role.permissions.filter(
            module="patients",
            action=self.action
        ).exists()


# Register patients
class CanRegisterPatient(PatientPermission):

    action = "create"


# View patients
class CanViewPatient(PatientPermission):

    action = "view"


# Update patients
class CanUpdatePatient(PatientPermission):

    action = "update"