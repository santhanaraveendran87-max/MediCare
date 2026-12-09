from decimal import Decimal

from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .models import Invoice, InvoiceItem, Payment


class InvoiceItemInputSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=InvoiceItem.Category.choices)
    description = serializers.CharField(
        max_length=255,
        allow_blank=False,
        trim_whitespace=True,
    )
    quantity = serializers.IntegerField(min_value=1, default=1)
    unit_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
    )


class InvoiceItemReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = [
            "id",
            "category",
            "description",
            "quantity",
            "unit_price",
            "total_price",
        ]
        read_only_fields = fields


class PaymentReadSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(
        source="invoice.invoice_number",
        read_only=True,
    )
    received_by_name = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField())
    def get_received_by_name(self, obj):
        user = obj.received_by
        return f"{user.first_name} {user.last_name}".strip()

    class Meta:
        model = Payment
        fields = [
            "id",
            "invoice",
            "invoice_number",
            "amount",
            "payment_method",
            "transaction_reference",
            "notes",
            "received_by",
            "received_by_name",
            "paid_at",
        ]
        read_only_fields = fields


class InvoiceCreateSerializer(serializers.Serializer):
    patient = serializers.IntegerField(min_value=1, required=False)
    appointment = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )
    consultation_fee = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
    )
    laboratory_charges = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
    )
    medicine_charges = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
    )
    lab_test_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )
    prescription_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )
    items = InvoiceItemInputSerializer(
        many=True,
        required=False,
        default=list,
    )
    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )

    _server_managed_fields = {
        "id",
        "invoice_number",
        "amount",
        "status",
        "issued_at",
        "paid_at",
        "created_by",
    }

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            supplied = self._server_managed_fields.intersection(data.keys())
            if supplied:
                raise serializers.ValidationError({
                    field: "This value is managed by the server."
                    for field in sorted(supplied)
                })
        return super().to_internal_value(data)

    def validate(self, attrs):
        if attrs.get("patient") is None and attrs.get("appointment") is None:
            raise serializers.ValidationError({
                "patient": "Provide a patient or an appointment."
            })
        has_charges = any(
            key in attrs
            for key in (
                "consultation_fee",
                "laboratory_charges",
                "medicine_charges",
                "appointment",
            )
        ) or bool(attrs.get("lab_test_ids")) or (
            attrs.get("prescription_id") is not None
        ) or bool(attrs.get("items"))
        if not has_charges:
            raise serializers.ValidationError({
                "charges": (
                    "Provide at least one charge, item, lab test, "
                    "prescription, or appointment."
                )
            })
        return attrs

    def create(self, validated_data):
        from .services import create_invoice

        request = self.context["request"]
        return create_invoice(actor=request.user, **validated_data)


class InvoiceReadSerializer(serializers.ModelSerializer):
    patient_name = serializers.SerializerMethodField()
    patient_phone = serializers.CharField(
        source="patient.user.phone",
        read_only=True,
    )
    items = InvoiceItemReadSerializer(many=True, read_only=True)
    payments = PaymentReadSerializer(many=True, read_only=True)

    @extend_schema_field(serializers.CharField())
    def get_patient_name(self, obj):
        user = obj.patient.user
        return f"{user.first_name} {user.last_name}".strip()

    class Meta:
        model = Invoice
        fields = [
            "id",
            "invoice_number",
            "patient",
            "patient_name",
            "patient_phone",
            "appointment",
            "consultation_fee",
            "laboratory_charges",
            "medicine_charges",
            "amount",
            "status",
            "notes",
            "created_by",
            "issued_at",
            "paid_at",
            "items",
            "payments",
        ]
        read_only_fields = fields


class InvoicePaySerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(choices=Payment.Method.choices)
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
    )
    transaction_reference = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="",
    )
    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )


class PaymentCreateSerializer(InvoicePaySerializer):
    invoice = serializers.IntegerField(min_value=1)

    def create(self, validated_data):
        from .services import record_payment

        request = self.context["request"]
        invoice_id = validated_data.pop("invoice")
        return record_payment(
            invoice_id=invoice_id,
            actor=request.user,
            **validated_data,
        )
