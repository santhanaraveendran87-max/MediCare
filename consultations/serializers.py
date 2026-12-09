from rest_framework import serializers
from django.utils import timezone
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from common.serializers import PersonSummarySerializer
from .models import Consultation


# Validate consultation details
class ConsultationInputSerializer(serializers.Serializer):

    symptoms = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True
    )

    diagnosis = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True
    )

    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default=""
    )

    follow_up_date = serializers.DateField(
        required=False,
        allow_null=True,
        default=None
    )

    # Prevent past follow-up dates
    def validate_follow_up_date(self, value):

        if value is not None and value < timezone.localdate():
            raise serializers.ValidationError(
                "Follow-up date cannot be in the past."
            )

        return value


class ConsultationSerializer(serializers.ModelSerializer):
    patient = serializers.SerializerMethodField()
    doctor = serializers.SerializerMethodField()
    appointment_id = serializers.IntegerField(read_only=True)
    appointment_status = serializers.CharField(source="appointment.status", read_only=True)

    class Meta:
        model = Consultation
        fields = [
            "id", "appointment_id", "appointment_status", "patient", "doctor",
            "symptoms", "diagnosis", "notes", "follow_up_date",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "appointment_id", "appointment_status", "patient", "doctor",
            "created_at", "updated_at",
        ]

    @staticmethod
    def _user_details(user):
        name = " ".join(part for part in (user.first_name, user.last_name) if part).strip()
        return {"id": user.pk, "name": name or user.email, "email": user.email}

    @extend_schema_field(PersonSummarySerializer)
    def get_patient(self, obj):
        return self._user_details(obj.appointment.patient.user)

    @extend_schema_field(PersonSummarySerializer)
    def get_doctor(self, obj):
        return self._user_details(obj.appointment.doctor.user)


class PatientMedicalHistoryEventSerializer(serializers.Serializer):
    type = serializers.ChoiceField(
        choices=("appointment", "consultation", "prescription", "laboratory_order"),
    )
    id = serializers.IntegerField()
    date = serializers.DateField()
    status = serializers.CharField(required=False)
    symptoms = serializers.CharField(required=False)
    diagnosis = serializers.CharField(required=False)
    notes = serializers.CharField(required=False)
    report_available = serializers.BooleanField(required=False)


class PatientMedicalHistoryResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PatientMedicalHistoryEventSerializer(many=True)
