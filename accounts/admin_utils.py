from accounts.services.audit import log_audit_event


class AuditAdminMixin:
    def save_model(self, request, obj, form, change):
        changed_fields = [
            field
            for field in form.changed_data
            if "password" not in field.casefold()
        ]
        super().save_model(request, obj, form, change)
        action = "admin_update" if change else "admin_create"
        details = (
            f"Changed fields: {', '.join(changed_fields)}"
            if changed_fields
            else ""
        )
        log_audit_event(
            actor=request.user,
            action=action,
            instance=obj,
            request=request,
            description=details,
            changes={"updated_fields": changed_fields},
        )

    def delete_model(self, request, obj):
        log_audit_event(
            actor=request.user,
            action="admin_delete",
            instance=obj,
            request=request,
            changes={"deleted": True},
        )
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset.iterator():
            log_audit_event(
                actor=request.user,
                action="admin_delete",
                instance=obj,
                request=request,
                changes={"deleted": True},
            )
        super().delete_queryset(request, queryset)
