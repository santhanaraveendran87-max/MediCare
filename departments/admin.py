from django.contrib import admin
from accounts.admin_utils import AuditAdminMixin
from .models import Department


@admin.register(Department)
class DepartmentAdmin(AuditAdminMixin, admin.ModelAdmin):
    list_display = ("name", "is_active", "created_at", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    ordering = ("name",)
    readonly_fields = ("created_at", "updated_at")
