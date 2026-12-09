from decimal import Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from pharmacy.models import Prescription

from .models import Invoice, InvoiceItem, Payment
from .services import recalculate_invoice_totals


class InvoiceItemSerializer(serializers.ModelSerializer):
    category = serializers.CharField(source="item_type", read_only=True)
    medicine_name = serializers.SerializerMethodField()

    class Meta:
        model = InvoiceItem
        fields = [
            "id",
            "item_type",
            "category",
            "medicine",
            "medicine_name",
            "prescription_item",
            "description",
            "manufacturer",
            "quantity",
            "unit_price",
            "total_price",
        ]
        read_only_fields = fields

    def get_medicine_name(self, obj) -> str:
        return obj.medicine.name if obj.medicine_id else obj.description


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
    category = serializers.CharField(source="item_type", read_only=True)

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


class PaymentSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source="invoice.invoice_number", read_only=True)
    recorded_by_email = serializers.EmailField(
        source="recorded_by.email",
        read_only=True,
        allow_null=True,
    )
    received_by_name = serializers.SerializerMethodField()
    received_by = serializers.IntegerField(
        source="recorded_by_id",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Payment
        fields = [
            "id",
            "invoice",
            "invoice_number",
            "amount",
            "payment_method",
            "transaction_reference",
            "recorded_by",
            "recorded_by_email",
            "received_by",
            "received_by_name",
            "notes",
            "paid_at",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField(allow_blank=True))
    def get_received_by_name(self, obj):
        user = obj.recorded_by
        if user is None:
            return ""
        return f"{user.first_name} {user.last_name}".strip()


class PaymentReadSerializer(PaymentSerializer):
    pass


class InvoiceSerializer(serializers.ModelSerializer):
    patient_id = serializers.SerializerMethodField()
    patient_name = serializers.SerializerMethodField()
    doctor_name = serializers.SerializerMethodField()
    invoice_date = serializers.DateTimeField(source="issued_at", read_only=True)
    grand_total = serializers.DecimalField(
        source="amount",
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )
    items = InvoiceItemSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    created_by_email = serializers.EmailField(
        source="created_by.email",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Invoice
        fields = [
            "id",
            "invoice_number",
            "invoice_date",
            "patient",
            "patient_user",
            "patient_id",
            "patient_name",
            "doctor_name",
            "appointment",
            "prescription",
            "subtotal",
            "tax_amount",
            "discount_amount",
            "grand_total",
            "amount",
            "status",
            "payment_status",
            "notes",
            "items",
            "payments",
            "created_by",
            "created_by_email",
            "issued_at",
            "paid_at",
        ]
        read_only_fields = [
            "id",
            "invoice_number",
            "invoice_date",
            "patient",
            "patient_user",
            "patient_id",
            "patient_name",
            "doctor_name",
            "appointment",
            "prescription",
            "subtotal",
            "grand_total",
            "amount",
            "status",
            "payment_status",
            "items",
            "payments",
            "created_by",
            "created_by_email",
            "issued_at",
            "paid_at",
        ]

    def get_patient_id(self, obj) -> int | None:
        if obj.patient_id is not None:
            return obj.patient_id
        return obj.patient_user_id

    def get_patient_name(self, obj) -> str:
        if obj.patient_name:
            return obj.patient_name
        if obj.patient_id is not None:
            user = obj.patient.user
            return f"{user.first_name} {user.last_name}".strip() or user.email
        if obj.patient_user_id is not None:
            user = obj.patient_user
            return f"{user.first_name} {user.last_name}".strip() or user.email
        if obj.prescription_id is not None:
            return obj.prescription.patient_name
        return ""

    def get_doctor_name(self, obj) -> str:
        if obj.prescription_id is not None:
            return obj.prescription.doctor_name
        if obj.appointment_id is not None:
            doc_user = obj.appointment.doctor.user
            return f"Dr. {doc_user.first_name} {doc_user.last_name}".strip()
        return ""

    def validate(self, attrs):
        if self.instance is not None and self.instance.is_paid:
            raise serializers.ValidationError(
                "Paid invoices cannot be edited or deleted."
            )
        return attrs

    def update(self, instance, validated_data):
        tax_amount = validated_data.pop("tax_amount", None)
        discount_amount = validated_data.pop("discount_amount", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if tax_amount is not None or discount_amount is not None:
            instance = recalculate_invoice_totals(
                instance,
                tax_amount=tax_amount,
                discount_amount=discount_amount,
            )
        return instance


class InvoiceGenerateSerializer(serializers.Serializer):
    prescription_id = serializers.PrimaryKeyRelatedField(
        queryset=Prescription.objects.all(),
        source="prescription",
    )
    tax_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default=Decimal("0.00"),
        min_value=Decimal("0.00"),
    )
    discount_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default=Decimal("0.00"),
        min_value=Decimal("0.00"),
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class RecordPaymentSerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(choices=Payment.Method.choices)
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        min_value=Decimal("0.01"),
    )
    transaction_reference = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="",
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class RecordPaymentResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    invoice = InvoiceSerializer()
    payment = PaymentSerializer()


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
    patient_phone = serializers.SerializerMethodField()
    items = InvoiceItemReadSerializer(many=True, read_only=True)
    payments = PaymentReadSerializer(many=True, read_only=True)

    @extend_schema_field(serializers.CharField())
    def get_patient_name(self, obj):
        if obj.patient_id is not None:
            user = obj.patient.user
            return f"{user.first_name} {user.last_name}".strip()
        return obj.patient_name

    @extend_schema_field(serializers.CharField(allow_blank=True))
    def get_patient_phone(self, obj):
        if obj.patient_id is not None:
            return obj.patient.user.phone or ""
        if obj.patient_user_id is not None:
            return obj.patient_user.phone or ""
        return ""

    class Meta:
        model = Invoice
        fields = [
            "id",
            "invoice_number",
            "patient",
            "patient_name",
            "patient_phone",
            "appointment",
            "prescription",
            "consultation_fee",
            "laboratory_charges",
            "medicine_charges",
            "subtotal",
            "tax_amount",
            "discount_amount",
            "amount",
            "status",
            "payment_status",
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
        min_value=Decimal("0.01"),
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
