from django.contrib import admin

from accounts.admin_utils import AuditAdminMixin

from .models import Invoice, InvoiceItem, Payment


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0
    readonly_fields = ("total_price",)


@admin.register(Invoice)
class InvoiceAdmin(AuditAdminMixin, admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "patient_name",
        "patient",
        "prescription",
        "appointment",
        "subtotal",
        "tax_amount",
        "discount_amount",
        "consultation_fee",
        "laboratory_charges",
        "medicine_charges",
        "amount",
        "status",
        "payment_status",
        "paid_at",
    )
    list_filter = ("status", "payment_status", "issued_at", "paid_at")
    search_fields = (
        "invoice_number",
        "patient_name",
        "patient__user__email",
        "patient__user__first_name",
        "patient__user__last_name",
    )
    readonly_fields = ("invoice_number", "issued_at")
    inlines = [InvoiceItemInline]


@admin.register(Payment)
class PaymentAdmin(AuditAdminMixin, admin.ModelAdmin):
    list_display = (
        "id",
        "invoice",
        "payment_method",
        "amount",
        "transaction_reference",
        "recorded_by",
        "paid_at",
    )
    list_filter = ("payment_method", "paid_at")
    search_fields = ("invoice__invoice_number", "transaction_reference", "notes")
    readonly_fields = ("paid_at",)
