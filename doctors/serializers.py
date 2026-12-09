import re

from rest_framework import serializers
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field

from accounts.models import Role
from accounts.permissions import is_approved_active_user
from departments.models import Department
from appointments.models import Appointment

from .models import Doctor, DoctorSchedule, DoctorLeave


User = get_user_model()


class DoctorAccountCreateSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(max_length=15, trim_whitespace=True)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )
    role = serializers.CharField(source="role.name", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "first_name",
            "last_name",
            "email",
            "phone",
            "password",
            "role",
        ]
        read_only_fields = ["id", "role"]

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "A user with this email already exists."
            )
        return value

    def validate_phone(self, value):
        if not re.fullmatch(r"[6-9][0-9]{9}", value):
            raise serializers.ValidationError(
                "Enter a valid 10-digit Indian mobile number."
            )
        return value

    def validate(self, attrs):
        try:
            validate_password(
                attrs["password"],
                user=User(
                    email=attrs.get("email"),
                    first_name=attrs.get("first_name"),
                    last_name=attrs.get("last_name"),
                ),
            )
        except DjangoValidationError as error:
            raise serializers.ValidationError({
                "password": error.messages,
            }) from error
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        role = Role.objects.filter(
            name__iexact="Doctor",
            is_active=True,
        ).first()
        if role is None:
            raise serializers.ValidationError({
                "role": (
                    "The active Doctor role is unavailable. "
                    "Run the seed_roles management command first."
                ),
            })

        try:
            with transaction.atomic():
                return User.objects.create_user(
                    password=password,
                    role=role,
                    **validated_data,
                )
        except IntegrityError as error:
            if User.objects.filter(
                email__iexact=validated_data["email"],
            ).exists():
                raise serializers.ValidationError({
                    "email": "A user with this email already exists.",
                }) from error
            raise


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
    upcoming_appointments = serializers.ListField(child=serializers.DictField(), default=list)
    pending_consultations = serializers.IntegerField(default=0)
    pending_prescriptions = serializers.IntegerField(default=0)
    pending_laboratory_orders = serializers.IntegerField(default=0)
    completed_laboratory_reports = serializers.IntegerField(default=0)
    follow_ups = serializers.ListField(child=serializers.DictField(), default=list)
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

    department = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.filter(is_active=True),
        allow_null=True,
        required=False,
    )
    department_name = serializers.CharField(
        source="department.name",
        read_only=True,
        allow_null=True,
    )
    average_rating = serializers.SerializerMethodField()
    review_count = serializers.SerializerMethodField()

    class Meta:

        model = Doctor

        fields = [
            "id",
            "user",
            "first_name",
            "last_name",
            "email",
            "department",
            "department_name",
            "specialization",
            "qualification",
            "experience_years",
            "consultation_fee",
            "is_available",
            "average_rating",
            "review_count",
            "created_at",
            "updated_at"
        ]

        read_only_fields = [
            "id",
            "average_rating",
            "review_count",
            "created_at",
            "updated_at"
        ]

    @extend_schema_field(serializers.FloatField(allow_null=True))
    def get_average_rating(self, obj):
        rating = getattr(obj, "average_rating", None)
        return float(rating) if rating is not None else None

    @extend_schema_field(serializers.IntegerField())
    def get_review_count(self, obj):
        return getattr(obj, "review_count", 0)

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

        if not is_approved_active_user(value):
            raise serializers.ValidationError(
                "The user account must be active and approved."
            )

        if not value.role or not value.role.is_active or (
            value.role.name.casefold() != "doctor"
        ):
            raise serializers.ValidationError(
                "An active Doctor role is required for a doctor profile."
            )

        existing_profiles = Doctor.objects.filter(user=value)
        if self.instance:
            existing_profiles = existing_profiles.exclude(pk=self.instance.pk)
        if existing_profiles.exists():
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

        if instance:
            active = attrs.get("is_active", instance.is_active)
            future_appointments = Appointment.objects.filter(
                doctor=doctor,
                date__gte=timezone.localdate(),
            ).exclude(
                status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW],
            )
            conflicts = [
                appointment for appointment in future_appointments
                if appointment.date.weekday() == day
                and (
                    not active
                    or appointment.start_time < start_time
                    or appointment.end_time > end_time
                )
            ]
            if conflicts:
                raise serializers.ValidationError({
                    "schedule": "Existing future appointments conflict with this schedule change."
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

        if Appointment.objects.filter(
            doctor=doctor,
            date=leave_date,
        ).exclude(
            status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW],
        ).exists():
            raise serializers.ValidationError({
                "leave_date": "Existing active appointments conflict with this leave date.",
            })

        if DoctorLeave.objects.filter(
            doctor=doctor,
            leave_date=leave_date
        ).exclude(pk=getattr(instance, "pk", None)).exists():

            raise serializers.ValidationError({
                "leave_date":
                "Leave already exists for this doctor on this date."
            })

        return attrs
