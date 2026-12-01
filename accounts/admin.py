from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User, Role, Permission, AuditLog


@admin.register(User)
class UserAdmin(BaseUserAdmin):

    ordering = ["email"]

    list_display = [
        "email",
        "first_name",
        "last_name",
        "role",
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
            "fields": ("is_active", "is_staff", "is_superuser",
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


admin.site.register(Role)
admin.site.register(Permission)
admin.site.register(AuditLog)