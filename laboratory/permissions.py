from accounts.permissions import HasRolePermission


class LaboratoryOrderPermission(HasRolePermission):
    """Database-backed permission for a laboratory order operation."""

    required_permissions = {
        "POST": ("laboratory", "order_create"),
        "GET": ("laboratory", "order_view"),
        "PATCH": ("laboratory", "order_update_status"),
    }

    def has_permission(self, request, view):
        required = getattr(view, "required_permissions", None)
        if required is None:
            view.required_permissions = self.required_permissions
        return super().has_permission(request, view)


class LaboratoryReportPermission(HasRolePermission):
    required_permissions = {
        "POST": ("laboratory", "report_upload"),
        "GET": ("laboratory", "report_download"),
    }

    def has_permission(self, request, view):
        required = getattr(view, "required_permissions", None)
        if required is None:
            view.required_permissions = self.required_permissions
        return super().has_permission(request, view)
