from django.contrib import admin

from .models import Medicine, Prescription, PrescriptionItem, StockTransaction


@admin.register(Medicine)
class MedicineAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "name",
        "manufacturer",
        "batch_number",
        "price",
        "stock_quantity",
        "low_stock_threshold",
        "expiry_date",
    ]
    list_filter = ["manufacturer", "expiry_date"]
    search_fields = ["name", "manufacturer", "batch_number"]


@admin.register(StockTransaction)
class StockTransactionAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "medicine",
        "pharmacist",
        "transaction_type",
        "quantity_changed",
        "previous_stock",
        "new_stock",
        "created_at",
    ]
    list_filter = ["transaction_type", "created_at"]
    search_fields = ["medicine__name", "pharmacist__email", "notes"]


class PrescriptionItemInline(admin.TabularInline):
    model = PrescriptionItem
    extra = 1


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "patient_name",
        "doctor_name",
        "status",
        "dispensed_by",
        "dispensed_at",
        "created_at",
    ]
    list_filter = ["status", "created_at"]
    search_fields = ["patient_name", "doctor_name", "notes"]
    inlines = [PrescriptionItemInline]
