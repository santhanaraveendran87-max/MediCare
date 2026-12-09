from datetime import date
from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from rest_framework import serializers

from .models import Medicine, Prescription, PrescriptionItem, StockTransaction


class MedicineSerializer(serializers.ModelSerializer):
    is_low_stock = serializers.BooleanField(read_only=True)
    is_expired = serializers.BooleanField(read_only=True)
    is_expiring_soon = serializers.BooleanField(read_only=True)
    days_until_expiry = serializers.IntegerField(read_only=True)

    class Meta:
        model = Medicine
        fields = [
            "id",
            "name",
            "generic_name",
            "description",
            "manufacturer",
            "batch_number",
            "price",
            "stock_quantity",
            "low_stock_threshold",
            "expiry_date",
            "is_low_stock",
            "is_expired",
            "is_expiring_soon",
            "days_until_expiry",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "is_low_stock",
            "is_expired",
            "is_expiring_soon",
            "days_until_expiry",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            "stock_quantity": {"required": True},
        }

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Medicine name cannot be empty.")
        if len(value) < 2:
            raise serializers.ValidationError("Medicine name must contain at least 2 characters.")
        return value

    def validate_description(self, value):
        if value is not None:
            value = value.strip()
        return value

    def validate_manufacturer(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Manufacturer name cannot be empty.")
        if len(value) < 2:
            raise serializers.ValidationError("Manufacturer name must contain at least 2 characters.")
        return value

    def validate_batch_number(self, value):
        return value.strip()

    def validate_price(self, value):
        if value <= 0:
            raise serializers.ValidationError("Medicine price must be greater than zero.")
        return value

    def validate_stock_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Stock quantity must be greater than zero.")
        return value

    def validate_low_stock_threshold(self, value):
        if value <= 0:
            raise serializers.ValidationError("Low stock threshold must be greater than zero.")
        return value

    def validate_expiry_date(self, value):
        if not isinstance(value, date):
            raise serializers.ValidationError("Enter a valid expiry date.")
        return value


class StockAdjustmentSerializer(serializers.Serializer):
    ACTION_CHOICES = [
        ("restock", "Restock"),
        ("deduct", "Deduct"),
        ("set", "Set Exact Stock"),
        ("expired_removal", "Expired Removal"),
    ]

    action = serializers.ChoiceField(choices=ACTION_CHOICES)
    quantity = serializers.IntegerField(
        min_value=1,
        error_messages={"min_value": "Quantity must be greater than zero."},
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["quantity"] <= 0:
            raise serializers.ValidationError(
                {"quantity": "Quantity must be greater than zero."}
            )
        attrs["notes"] = attrs.get("notes", "").strip()
        return attrs


class StockTransactionSerializer(serializers.ModelSerializer):
    medicine_name = serializers.CharField(source="medicine.name", read_only=True)
    pharmacist_email = serializers.EmailField(
        source="pharmacist.email",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = StockTransaction
        fields = [
            "id",
            "medicine",
            "medicine_name",
            "pharmacist",
            "pharmacist_email",
            "transaction_type",
            "quantity_changed",
            "previous_stock",
            "new_stock",
            "notes",
            "created_at",
        ]
        read_only_fields = fields


class StockAdjustmentResponseSerializer(serializers.Serializer):
    medicine = MedicineSerializer()
    transaction = StockTransactionSerializer()


class PrescriptionItemSerializer(serializers.ModelSerializer):
    medicine_name = serializers.CharField(source="medicine.name", read_only=True)
    manufacturer = serializers.CharField(source="medicine.manufacturer", read_only=True)
    available_stock = serializers.IntegerField(source="medicine.stock_quantity", read_only=True)
    dosage = serializers.SerializerMethodField()
    frequency = serializers.SerializerMethodField()
    duration = serializers.SerializerMethodField()
    instructions = serializers.SerializerMethodField()
    unit_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
    )
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = PrescriptionItem
        fields = [
            "id",
            "medicine",
            "medicine_name",
            "manufacturer",
            "available_stock",
            "quantity",
            "dosage",
            "frequency",
            "duration",
            "instructions",
            "dosage_instructions",
            "unit_price",
            "line_total",
        ]
        read_only_fields = fields

    def _clinical_details(self, obj):
        try:
            return obj.clinical_details
        except ObjectDoesNotExist:
            return None

    def get_dosage(self, obj) -> str:
        details = self._clinical_details(obj)
        return details.dosage if details is not None else ""

    def get_frequency(self, obj) -> str:
        details = self._clinical_details(obj)
        return details.frequency if details is not None else ""

    def get_duration(self, obj) -> str:
        details = self._clinical_details(obj)
        return f"{details.duration_days} days" if details is not None else ""

    def get_instructions(self, obj) -> str:
        details = self._clinical_details(obj)
        return details.instructions if details is not None else ""

    def get_line_total(self, obj) -> str:
        price = obj.unit_price if obj.unit_price is not None else obj.medicine.price
        return f"{price * obj.quantity:.2f}"


class PrescriptionDispenseInputSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_notes(self, value):
        return value.strip()


class LowStockWarningSerializer(serializers.Serializer):
    medicine_id = serializers.IntegerField()
    medicine_name = serializers.CharField()
    remaining_stock = serializers.IntegerField()
    low_stock_threshold = serializers.IntegerField()


class PharmacyAlertCountsSerializer(serializers.Serializer):
    low_stock_count = serializers.IntegerField()
    out_of_stock_count = serializers.IntegerField()
    expiring_soon_count = serializers.IntegerField()
    expired_count = serializers.IntegerField()
    pending_prescriptions_count = serializers.IntegerField()


class PharmacyAlertsSummarySerializer(serializers.Serializer):
    window_days = serializers.IntegerField()
    summary = PharmacyAlertCountsSerializer()
    low_stock_medicines = MedicineSerializer(many=True)
    expiring_medicines = MedicineSerializer(many=True)
    expired_medicines = MedicineSerializer(many=True)


class PrescriptionSerializer(serializers.ModelSerializer):
    items = PrescriptionItemSerializer(many=True, read_only=True)
    total_amount = serializers.SerializerMethodField()
    patient_id = serializers.SerializerMethodField()
    consultation_id = serializers.SerializerMethodField()
    appointment_id = serializers.SerializerMethodField()
    dispensed_by_email = serializers.EmailField(
        source="dispensed_by.email",
        read_only=True,
        allow_null=True,
    )
    invoice_id = serializers.SerializerMethodField()
    invoice_number = serializers.SerializerMethodField()

    class Meta:
        model = Prescription
        fields = [
            "id",
            "patient",
            "patient_id",
            "patient_name",
            "doctor",
            "doctor_name",
            "consultation_id",
            "appointment_id",
            "status",
            "notes",
            "items",
            "total_amount",
            "dispensed_by",
            "dispensed_by_email",
            "dispensed_at",
            "invoice_id",
            "invoice_number",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def _clinical_record(self, obj):
        try:
            return obj.clinical_record
        except ObjectDoesNotExist:
            return None

    def get_consultation_id(self, obj) -> int | None:
        record = self._clinical_record(obj)
        return record.consultation_id if record is not None else None

    def get_appointment_id(self, obj) -> int | None:
        record = self._clinical_record(obj)
        return record.consultation.appointment_id if record is not None else None

    def get_patient_id(self, obj) -> int | None:
        if obj.patient_id is None:
            return None
        profile = getattr(obj.patient, "patient_profile", None)
        return profile.pk if profile is not None else obj.patient_id

    def _get_active_invoice(self, obj):
        for inv in obj.invoices.all():
            if inv.status != "void":
                return inv
        return None

    def get_invoice_id(self, obj) -> int | None:
        invoice = self._get_active_invoice(obj)
        return invoice.pk if invoice is not None else None

    def get_invoice_number(self, obj) -> str | None:
        invoice = self._get_active_invoice(obj)
        return invoice.invoice_number if invoice is not None else None

    def get_total_amount(self, obj) -> str:
        total = Decimal("0.00")
        for item in obj.items.all():
            price = item.unit_price if item.unit_price is not None else item.medicine.price
            total += price * item.quantity
        return f"{total:.2f}"


class PrescriptionDispenseResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    prescription = PrescriptionSerializer()
    low_stock_warnings = LowStockWarningSerializer(many=True)
