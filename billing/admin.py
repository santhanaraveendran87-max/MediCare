from django.contrib import admin
from accounts.admin_utils import AuditAdminMixin
from .models import Invoice


@admin.register(Invoice)
class InvoiceAdmin(AuditAdminMixin, admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "patient",
        "appointment",
        "amount",
        "status",
        "paid_at",
    )
    list_filter = ("status", "issued_at", "paid_at")
    search_fields = (
        "invoice_number",
        "patient__user__email",
        "patient__user__first_name",
        "patient__user__last_name",
    )
    readonly_fields = ("invoice_number", "issued_at")
