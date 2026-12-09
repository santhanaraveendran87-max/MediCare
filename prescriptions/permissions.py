from rest_framework.permissions import BasePermission

from accounts.permissions import HasRolePermission, IsPharmacistOrAdmin


class PrescriptionIntegrationPermission(BasePermission):
    """Allow pharmacy staff or database-authorized clinical users."""

    def has_permission(self, request, view):
        if (
            request.method == "GET"
            and IsPharmacistOrAdmin().has_permission(request, view)
        ):
            return True
        return HasRolePermission().has_permission(request, view)
