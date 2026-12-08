from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .models import Appointment


class AppointmentCreateSerializer(serializers.Serializer):

    doctor = serializers.IntegerField(min_value=1)
    patient = serializers.IntegerField(min_value=1, required=False)
    date = serializers.DateField()
    start_time = serializers.TimeField()
    reason = serializers.CharField(allow_blank=False, trim_whitespace=True)

    _server_managed_fields = {
        "id",
        "end_time",
        "token_number",
        "status",
        "booked_by",
        "created_at",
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

    def create(self, validated_data):
        from .services.booking import create_appointment

        request = self.context["request"]
        return create_appointment(
            actor=request.user,
            **validated_data,
        )


class AppointmentReadSerializer(serializers.ModelSerializer):

    patient_name = serializers.SerializerMethodField()
    patient_phone = serializers.CharField(
        source="patient.user.phone",
        read_only=True,
    )
    doctor_name = serializers.SerializerMethodField()
    booked_by_name = serializers.SerializerMethodField()
    booked_by_email = serializers.EmailField(
        source="booked_by.email",
        read_only=True,
    )

    @extend_schema_field(serializers.CharField())
    def get_patient_name(self, obj):
        user = obj.patient.user
        return f"{user.first_name} {user.last_name}".strip()

    @extend_schema_field(serializers.CharField())
    def get_doctor_name(self, obj):
        user = obj.doctor.user
        return f"{user.first_name} {user.last_name}".strip()

    @extend_schema_field(serializers.CharField())
    def get_booked_by_name(self, obj):
        user = obj.booked_by
        return f"{user.first_name} {user.last_name}".strip()

    class Meta:
        model = Appointment
        fields = [
            "id",
            "patient",
            "patient_name",
            "patient_phone",
            "doctor",
            "doctor_name",
            "date",
            "start_time",
            "end_time",
            "token_number",
            "reason",
            "status",
            "booked_by",
            "booked_by_name",
            "booked_by_email",
            "created_at",
        ]
        read_only_fields = fields


class RescheduleRequestSerializer(serializers.Serializer):

    date = serializers.DateField()
    start_time = serializers.TimeField()

    def to_internal_value(self, data):
        unexpected = set(data.keys()) - {"date", "start_time"}
        if unexpected:
            raise serializers.ValidationError({
                key: "This field cannot be changed during rescheduling."
                for key in sorted(unexpected)
            })
        return super().to_internal_value(data)


class AppointmentDateQuerySerializer(serializers.Serializer):

    date = serializers.DateField()


class AppointmentStatusSerializer(serializers.Serializer):

    status = serializers.ChoiceField(choices=Appointment.Status.choices)

    def to_internal_value(self, data):
        unexpected = set(data.keys()) - {"status"}
        if unexpected:
            raise serializers.ValidationError({
                key: "Only the appointment status may be changed here."
                for key in sorted(unexpected)
            })
        return super().to_internal_value(data)


class AvailableSlotSerializer(serializers.Serializer):

    start_time = serializers.TimeField()
    end_time = serializers.TimeField()


class AvailableSlotsResponseSerializer(serializers.Serializer):

    doctor_id = serializers.IntegerField()
    date = serializers.DateField()
    slot_duration_minutes = serializers.IntegerField(allow_null=True)
    total_slots = serializers.IntegerField()
    available_slots_count = serializers.IntegerField()
    available_slots = AvailableSlotSerializer(many=True)


class QueueItemSerializer(serializers.Serializer):

    appointment_id = serializers.IntegerField()
    patient_id = serializers.IntegerField()
    patient_name = serializers.CharField()
    patient_phone = serializers.CharField()
    doctor_id = serializers.IntegerField()
    doctor_name = serializers.CharField()
    token_number = serializers.IntegerField()
    start_time = serializers.TimeField()
    status = serializers.ChoiceField(choices=Appointment.Status.choices)


class ReceptionistDashboardSerializer(serializers.Serializer):

    date = serializers.DateField()
    appointments = serializers.DictField()
    billing = serializers.DictField()
    doctor_queues = serializers.ListField(child=serializers.DictField())


class DailyQueueResponseSerializer(serializers.Serializer):

    date = serializers.DateField()
    doctor_id = serializers.IntegerField(allow_null=True)
    total_appointments = serializers.IntegerField()
    summary = serializers.DictField()
    queue = QueueItemSerializer(many=True)
