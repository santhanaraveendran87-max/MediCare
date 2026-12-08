from datetime import date
from decimal import Decimal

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
        if value < 0:
            raise serializers.ValidationError("Stock quantity cannot be negative.")
        return value

    def validate_low_stock_threshold(self, value):
        if value < 0:
            raise serializers.ValidationError("Low stock threshold cannot be negative.")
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
    quantity = serializers.IntegerField(min_value=0)
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        action = attrs["action"]
        quantity = attrs["quantity"]
        if action in {"restock", "deduct", "expired_removal"} and quantity < 1:
            raise serializers.ValidationError(
                {"quantity": f"Quantity must be at least 1 for '{action}'."}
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
    available_stock = serializers.IntegerField(source="medicine.stock_quantity", read_only=True)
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
            "available_stock",
            "quantity",
            "dosage_instructions",
            "unit_price",
            "line_total",
        ]
        read_only_fields = ["id", "medicine_name", "available_stock", "unit_price", "line_total"]

    def validate_quantity(self, value):
        if value < 1:
            raise serializers.ValidationError("Quantity must be at least 1.")
        return value

    def validate_dosage_instructions(self, value):
        return value.strip()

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
    items = PrescriptionItemSerializer(many=True)
    total_amount = serializers.SerializerMethodField()
    dispensed_by_email = serializers.EmailField(
        source="dispensed_by.email",
        read_only=True,
        allow_null=True,
    )
    patient_name = serializers.CharField(max_length=150, required=False, allow_blank=True)

    class Meta:
        model = Prescription
        fields = [
            "id",
            "patient",
            "patient_name",
            "doctor",
            "doctor_name",
            "status",
            "notes",
            "items",
            "total_amount",
            "dispensed_by",
            "dispensed_by_email",
            "dispensed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "total_amount",
            "dispensed_by",
            "dispensed_by_email",
            "dispensed_at",
            "created_at",
            "updated_at",
        ]

    def get_total_amount(self, obj) -> str:
        total = Decimal("0.00")
        for item in obj.items.all():
            price = item.unit_price if item.unit_price is not None else item.medicine.price
            total += price * item.quantity
        return f"{total:.2f}"

    def validate_status(self, value):
        if self.instance is None and value != Prescription.Status.PENDING:
            raise serializers.ValidationError("New prescriptions must start with 'pending' status.")
        if self.instance is not None and value == Prescription.Status.DISPENSED:
            raise serializers.ValidationError(
                "Use the dispense endpoint to mark a prescription as dispensed."
            )
        return value

    def validate(self, attrs):
        if self.instance is not None and self.instance.status != Prescription.Status.PENDING:
            raise serializers.ValidationError(
                f"Cannot modify a prescription that is already {self.instance.status}."
            )

        patient = attrs.get("patient", getattr(self.instance, "patient", None))
        patient_name = attrs.get(
            "patient_name",
            getattr(self.instance, "patient_name", ""),
        )
        if patient_name is not None:
            patient_name = patient_name.strip()

        if not patient_name and patient is not None:
            full_name = f"{patient.first_name} {patient.last_name}".strip()
            patient_name = full_name or patient.email

        if not patient_name:
            raise serializers.ValidationError(
                {"patient_name": "Patient name or patient user is required."}
            )
        attrs["patient_name"] = patient_name

        doctor = attrs.get("doctor", getattr(self.instance, "doctor", None))
        doctor_name = attrs.get(
            "doctor_name",
            getattr(self.instance, "doctor_name", ""),
        )
        if doctor_name is not None:
            doctor_name = doctor_name.strip()
        if not doctor_name and doctor is not None:
            full_name = f"{doctor.first_name} {doctor.last_name}".strip()
            doctor_name = full_name or doctor.email
        attrs["doctor_name"] = doctor_name

        items = attrs.get("items")
        if self.instance is None and not items:
            raise serializers.ValidationError(
                {"items": "At least one medicine item is required."}
            )
        if items is not None:
            if len(items) == 0:
                raise serializers.ValidationError(
                    {"items": "At least one medicine item is required."}
                )
            seen_medicines = set()
            for item in items:
                med_id = item["medicine"].id
                if med_id in seen_medicines:
                    raise serializers.ValidationError(
                        {"items": f"Duplicate medicine '{item['medicine'].name}' in prescription."}
                    )
                seen_medicines.add(med_id)

        return attrs

    def create(self, validated_data):
        items_data = validated_data.pop("items")
        with transaction.atomic():
            prescription = Prescription.objects.create(**validated_data)
            PrescriptionItem.objects.bulk_create(
                [
                    PrescriptionItem(
                        prescription=prescription,
                        medicine=item["medicine"],
                        quantity=item["quantity"],
                        dosage_instructions=item.get("dosage_instructions", ""),
                        unit_price=item["medicine"].price,
                    )
                    for item in items_data
                ]
            )
        return prescription

    def update(self, instance, validated_data):
        items_data = validated_data.pop("items", None)
        with transaction.atomic():
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance.save()

            if items_data is not None:
                instance.items.all().delete()
                PrescriptionItem.objects.bulk_create(
                    [
                        PrescriptionItem(
                            prescription=instance,
                            medicine=item["medicine"],
                            quantity=item["quantity"],
                            dosage_instructions=item.get("dosage_instructions", ""),
                            unit_price=item["medicine"].price,
                        )
                        for item in items_data
                    ]
                )
        return instance


class PrescriptionDispenseResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    prescription = PrescriptionSerializer()
    low_stock_warnings = LowStockWarningSerializer(many=True)
