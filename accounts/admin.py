from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied

from .admin_utils import AuditAdminMixin
from .models import User, Role, Permission, AuditLog


@admin.register(User)
class UserAdmin(AuditAdminMixin, BaseUserAdmin):

    ordering = ["email"]

    list_display = [
        "email",
        "first_name",
        "last_name",
        "role",
        "registration_status",
        "is_active",
        "is_staff",
    ]

    list_filter = ["role", "is_active", "is_staff"]

    search_fields = ["email", "first_name", "last_name"]

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal Information", {
            "fields": ("first_name", "last_name", "phone", "role")
        }),
        ("Permissions", {
            "fields": ("registration_status", "is_active", "is_staff", "is_superuser",
                       "groups", "user_permissions")
        }),
    )

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": (
                "email",
                "first_name",
                "last_name",
                "password1",
                "password2",
                "role",
                "is_staff",
                "is_active",
            ),
        }),
    )


@admin.register(Role)
class RoleAdmin(AuditAdminMixin, admin.ModelAdmin):
    list_display = ("name", "is_active", "is_system", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    filter_horizontal = ("permissions",)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_system:
            return False
        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        if queryset.filter(is_system=True).exists():
            raise PermissionDenied("System roles cannot be deleted.")
        return super().delete_queryset(request, queryset)


@admin.register(Permission)
class PermissionAdmin(AuditAdminMixin, admin.ModelAdmin):
    list_display = ("module", "action")
    list_filter = ("module",)
    search_fields = ("module", "action", "description")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("user", "action", "model_name", "object_id", "created_at")
    list_filter = ("action", "model_name", "created_at")
    search_fields = ("description", "model_name", "object_id", "user__email")
    readonly_fields = (
        "user",
        "action",
        "model_name",
        "object_id",
        "description",
        "changes",
        "ip_address",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False