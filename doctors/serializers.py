from rest_framework import serializers
from .models import Doctor
from .models import Doctor, DoctorSchedule
from rest_framework import serializers
from django.utils import timezone

from .models import Doctor, DoctorSchedule, DoctorLeave


class DoctorDashboardSerializer(serializers.Serializer):
    doctor_id = serializers.IntegerField()
    doctor_name = serializers.CharField()
    today_appointments = serializers.ListField(
        child=serializers.DictField(),
        allow_null=True,
    )
    today_appointment_count = serializers.IntegerField(allow_null=True)
    weekly_completed_appointment_count = serializers.IntegerField(allow_null=True)
    average_rating = serializers.FloatField(allow_null=True)
    statistics_status = serializers.DictField()


class DoctorSerializer(serializers.ModelSerializer):

    # Get details from the related User model
    first_name = serializers.CharField(
        source="user.first_name",
        read_only=True
    )

    last_name = serializers.CharField(
        source="user.last_name",
        read_only=True
    )

    email = serializers.EmailField(
        source="user.email",
        read_only=True
    )

    class Meta:

        model = Doctor

        fields = [
            "id",
            "user",
            "first_name",
            "last_name",
            "email",
            "specialization",
            "qualification",
            "experience_years",
            "consultation_fee",
            "is_available",
            "created_at",
            "updated_at"
        ]

        read_only_fields = [
            "id",
            "created_at",
            "updated_at"
        ]

    # Validate consultation fee
    def validate_consultation_fee(self, value):

        if value < 0:
            raise serializers.ValidationError(
                "Consultation fee cannot be negative."
            )

        return value

    # Validate experience
    def validate_experience_years(self, value):

        if value < 0:
            raise serializers.ValidationError(
                "Experience cannot be negative."
            )

        return value

    # Validate specialization
    def validate_specialization(self, value):

        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Specialization is required."
            )

        return value

    # Validate qualification
    def validate_qualification(self, value):

        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Qualification is required."
            )

        return value

    # Validate user account
    def validate_user(self, value):

        if not value.is_active:
            raise serializers.ValidationError(
                "The user account is inactive."
            )

        if not self.instance and Doctor.objects.filter(user=value).exists():
            raise serializers.ValidationError(
                "A doctor profile already exists for this user."
            )

        # Prevent changing the linked user
        if self.instance and self.instance.user_id != value.id:
            raise serializers.ValidationError(
                "The linked user cannot be changed."
            )

        return value


# Serialize doctor working schedules
class DoctorScheduleSerializer(serializers.ModelSerializer):

    doctor_name = serializers.CharField(
        source="doctor.user.get_full_name",
        read_only=True
    )

    day_name = serializers.CharField(
        source="get_day_of_week_display",
        read_only=True
    )

    class Meta:

        model = DoctorSchedule

        fields = [
            "id",
            "doctor",
            "doctor_name",
            "day_of_week",
            "day_name",
            "start_time",
            "end_time",
            "slot_duration",
            "is_active"
        ]

        read_only_fields = ["id"]

    # Get doctor name from existing User model
    def get_doctor_name(self, obj) -> str:

        return (
            f"{obj.doctor.user.first_name} "
            f"{obj.doctor.user.last_name}"
        )

    # Validate working hours
    def validate(self, attrs):

        instance = self.instance

        doctor = attrs.get(
            "doctor",
            getattr(instance, "doctor", None)
        )

        day = attrs.get(
            "day_of_week",
            getattr(instance, "day_of_week", None)
        )

        start_time = attrs.get(
            "start_time",
            getattr(instance, "start_time", None)
        )

        end_time = attrs.get(
            "end_time",
            getattr(instance, "end_time", None)
        )

        slot_duration = attrs.get(
            "slot_duration",
            getattr(instance, "slot_duration", 30)
        )

        request = self.context.get("request")
        if (
            request
            and request.user.is_authenticated
            and not request.user.is_superuser
            and hasattr(request.user, "doctor_profile")
            and doctor != request.user.doctor_profile
        ):
            raise serializers.ValidationError({
                "doctor": "You can only manage your own schedule."
            })

        # Prevent changing the linked doctor
        if instance and doctor != instance.doctor:

            raise serializers.ValidationError({
                "doctor": "The linked doctor cannot be changed."
            })

        # Validate start and end time
        if start_time and end_time:

            if end_time <= start_time:

                raise serializers.ValidationError({
                    "end_time":
                    "End time must be after start time."
                })

            start_minutes = (
                start_time.hour * 60
                + start_time.minute
                + start_time.second / 60
            )

            end_minutes = (
                end_time.hour * 60
                + end_time.minute
                + end_time.second / 60
            )

            working_minutes = end_minutes - start_minutes

            # Validate appointment duration
            if slot_duration <= 0:

                raise serializers.ValidationError({
                    "slot_duration":
                    "Slot duration must be greater than zero."
                })

            if slot_duration > working_minutes:

                raise serializers.ValidationError({
                    "slot_duration":
                    "Slot duration cannot exceed working hours."
                })

        # Prevent duplicate weekly schedules
        schedules = DoctorSchedule.objects.filter(
            doctor=doctor,
            day_of_week=day
        )

        if instance:
            schedules = schedules.exclude(pk=instance.pk)

        if schedules.exists():

            raise serializers.ValidationError({
                "day_of_week":
                "A schedule already exists for this doctor and day."
            })

        return attrs


# Serialize doctor leave records
class DoctorLeaveSerializer(serializers.ModelSerializer):

    doctor_name = serializers.SerializerMethodField()

    class Meta:

        model = DoctorLeave

        fields = [
            "id",
            "doctor",
            "doctor_name",
            "leave_date",
            "reason",
            "created_at"
        ]

        read_only_fields = [
            "id",
            "created_at"
        ]

    # Get doctor name
    def get_doctor_name(self, obj) -> str:

        return (
            f"{obj.doctor.user.first_name} "
            f"{obj.doctor.user.last_name}"
        )

    # Prevent past leave dates
    def validate_leave_date(self, value):

        if value < timezone.localdate():

            raise serializers.ValidationError(
                "Leave date cannot be in the past."
            )

        return value

    # Prevent duplicate leave records
    def validate(self, attrs):
        instance = self.instance
        doctor = attrs.get("doctor", getattr(instance, "doctor", None))
        leave_date = attrs.get(
            "leave_date",
            getattr(instance, "leave_date", None),
        )

        if instance and doctor != instance.doctor:
            raise serializers.ValidationError({
                "doctor": "The linked doctor cannot be changed."
            })

        request = self.context.get("request")
        if (
            request
            and request.user.is_authenticated
            and not request.user.is_superuser
            and hasattr(request.user, "doctor_profile")
            and doctor != request.user.doctor_profile
        ):
            raise serializers.ValidationError({
                "doctor": "You can only manage your own leave records."
            })

        if doctor is None or leave_date is None:
            return attrs

        if DoctorLeave.objects.filter(
            doctor=doctor,
            leave_date=leave_date
        ).exclude(pk=getattr(instance, "pk", None)).exists():

            raise serializers.ValidationError({
                "leave_date":
                "Leave already exists for this doctor on this date."
            })

        return attrs