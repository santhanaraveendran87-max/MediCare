from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from common.serializers import PersonSummarySerializer
from consultations.models import Consultation

from .models import LabOrder, LabTest
from .validators import validate_lab_order_status_transition, validate_lab_report_pdf


# Laboratory test serializer
class LabTestSerializer(serializers.ModelSerializer):

    class Meta:

        model = LabTest

        fields = [
            "id",
            "name",
            "test_code",
            "category",
            "sample_type",
            "preparation_instructions",
            "requires_fasting",
            "estimated_turnaround_minutes",
            "requires_sample",
            "price",
            "description",
            "is_active",
        ]

        read_only_fields = ["id"]

    # Validate laboratory test price
    def validate_price(self, value):

        if value < 0:
            raise serializers.ValidationError(
                "Price cannot be negative"
            )

        return value

    def validate_name(self, value):
        value = value.strip()
        duplicates = LabTest.objects.filter(name__iexact=value)
        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(
                "Laboratory test already exists"
            )
        return value

    def validate_test_code(self, value):
        value = value.strip().upper()
        duplicates = LabTest.objects.filter(test_code__iexact=value)
        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError("Laboratory test code already exists")
        return value


class LabOrderCreateSerializer(serializers.Serializer):
    laboratory_tests = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )
    priority = serializers.ChoiceField(choices=LabOrder.Priority.choices, required=False)
    clinical_instructions = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_laboratory_tests(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "A laboratory test cannot be ordered more than once."
            )
        tests = list(LabTest.objects.filter(pk__in=value, is_active=True))
        found = {test.pk for test in tests}
        missing = [test_id for test_id in value if test_id not in found]
        if missing:
            raise serializers.ValidationError({
                "laboratory_tests": f"Unknown laboratory test IDs: {missing}."
            })
        return tests

    def validate(self, attrs):
        consultation_id = self.context["view"].kwargs["consultation_id"]
        try:
            consultation = Consultation.objects.select_related(
                "appointment__doctor__user",
                "appointment__patient__user",
            ).get(pk=consultation_id)
        except Consultation.DoesNotExist as error:
            raise serializers.ValidationError({
                "consultation": "Consultation not found."
            }) from error

        request = self.context["request"]
        if consultation.appointment.doctor.user_id != request.user.pk:
            raise serializers.ValidationError({
                "consultation": (
                    "The consultation does not belong to the requesting doctor."
                )
            })

        existing = set(
            LabOrder.objects.filter(
                consultation=consultation,
                lab_test__in=attrs["laboratory_tests"],
            ).values_list("lab_test_id", flat=True)
        )
        if existing:
            raise serializers.ValidationError({
                "laboratory_tests": (
                    "One or more selected tests were already ordered for this "
                    "consultation."
                )
            })
        attrs["consultation"] = consultation
        return attrs
class LabTestSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = LabTest
        fields = ["id", "name", "description"]


class LabOrderSerializer(serializers.ModelSerializer):
    patient = serializers.SerializerMethodField()
    doctor = serializers.SerializerMethodField()
    consultation_id = serializers.IntegerField(read_only=True)
    laboratory_test = LabTestSummarySerializer(source="lab_test", read_only=True)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    report_available = serializers.BooleanField(read_only=True)

    class Meta:
        model = LabOrder
        fields = [
            "id",
            "patient",
            "doctor",
            "consultation_id",
            "laboratory_test",
            "priority",
            "clinical_instructions",
            "price",
            "status",
            "ordered_at",
            "report_available",
            "completed_at",
            "completed_by",
            "report_uploaded_at",
        ]
        read_only_fields = fields

    @extend_schema_field(PersonSummarySerializer)
    def get_patient(self, obj):
        user = obj.patient.user
        return {
            "id": obj.patient.pk,
            "name": f"{user.first_name} {user.last_name}".strip(),
            "email": user.email,
        }

    @extend_schema_field(PersonSummarySerializer)
    def get_doctor(self, obj):
        user = obj.doctor.user
        return {
            "id": obj.doctor.pk,
            "name": f"{user.first_name} {user.last_name}".strip(),
            "email": user.email,
        }


class LabOrderBatchResponseSerializer(serializers.Serializer):
    orders = LabOrderSerializer(many=True)


class LabOrderStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=LabOrder.Status.choices)

    def validate_status(self, value):
        order = self.context["order"]
        new_status = validate_lab_order_status_transition(order.status, value)
        if new_status == LabOrder.Status.COMPLETED and not order.report:
            raise serializers.ValidationError(
                "A PDF report must be uploaded before completing the order."
            )
        return new_status


class LabReportUploadSerializer(serializers.Serializer):
    report = serializers.FileField()

    def validate_report(self, value):
        return validate_lab_report_pdf(value)

    def validate(self, attrs):
        order = self.context["order"]
        if order.status == LabOrder.Status.COMPLETED:
            raise serializers.ValidationError(
                "Completed laboratory reports cannot be replaced."
            )
        if order.status != LabOrder.Status.IN_PROGRESS:
            raise serializers.ValidationError(
                "Laboratory reports can only be uploaded for in-progress orders."
            )
        if order.report:
            raise serializers.ValidationError(
                "A report already exists for this laboratory order."
            )
        return attrs
