from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from accounts.models import Role, User
from departments.models import Department
from doctors.models import Doctor


class StaffSelfRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )
    role = serializers.CharField(source="role.name", read_only=True)
    registration_status = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "password",
            "first_name",
            "last_name",
            "phone",
            "role",
            "registration_status",
        )
        read_only_fields = ("id", "role", "registration_status")

    def to_internal_value(self, data):
        protected_fields = {
            "role",
            "is_active",
            "is_staff",
            "is_superuser",
            "registration_status",
        }
        supplied_fields = (
            protected_fields.intersection(data.keys())
            if hasattr(data, "keys")
            else set()
        )
        if supplied_fields:
            raise serializers.ValidationError({
                field: "This value is managed by the server."
                for field in sorted(supplied_fields)
            })
        return super().to_internal_value(data)

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "A user with this email already exists."
            )
        return value

    def validate_password(self, value):
        user = User(
            email=self.initial_data.get("email", ""),
            first_name=self.initial_data.get("first_name", ""),
            last_name=self.initial_data.get("last_name", ""),
        )
        try:
            validate_password(value, user=user)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error
        return value

    def create(self, validated_data):
        role_name = self.context["registration_role"]
        role = Role.objects.filter(
            name__iexact=role_name,
            is_active=True,
        ).first()
        if role is None:
            raise serializers.ValidationError({
                "role": f"The active {role_name} role is unavailable."
            })

        password = validated_data.pop("password")
        try:
            with transaction.atomic():
                return User.objects.create_user(
                    password=password,
                    role=role,
                    is_active=False,
                    is_staff=False,
                    registration_status=User.RegistrationStatus.PENDING,
                    **validated_data,
                )
        except IntegrityError as error:
            if User.objects.filter(
                email__iexact=validated_data["email"],
            ).exists():
                raise serializers.ValidationError({
                    "email": "A user with this email already exists."
                }) from error
            raise


class DoctorSelfRegistrationSerializer(StaffSelfRegistrationSerializer):
    specialization = serializers.CharField(
        max_length=150,
        write_only=True,
    )
    qualification = serializers.CharField(
        max_length=200,
        write_only=True,
    )
    experience_years = serializers.IntegerField(
        min_value=0,
        write_only=True,
    )
    consultation_fee = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=0,
        write_only=True,
    )
    department = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.filter(is_active=True),
        allow_null=True,
        required=False,
        write_only=True,
    )

    class Meta(StaffSelfRegistrationSerializer.Meta):
        fields = StaffSelfRegistrationSerializer.Meta.fields + (
            "specialization",
            "qualification",
            "experience_years",
            "consultation_fee",
            "department",
        )

    def create(self, validated_data):
        profile_fields = (
            "specialization",
            "qualification",
            "experience_years",
            "consultation_fee",
            "department",
        )
        profile_data = {
            field: validated_data.pop(field)
            for field in profile_fields
            if field in validated_data
        }
        with transaction.atomic():
            user = super().create(validated_data)
            Doctor.objects.create(
                user=user,
                is_available=False,
                **profile_data,
            )
        return user


class ApprovedTokenObtainPairSerializer(TokenObtainPairSerializer):
    expected_role = None

    @classmethod
    def get_token(cls, user):
        if user.registration_status != User.RegistrationStatus.APPROVED:
            raise AuthenticationFailed("Account registration is not approved.")

        role = getattr(user, "role", None)
        if cls.expected_role is not None:
            is_admin_superuser = (
                cls.expected_role.casefold() == "admin"
                and user.is_superuser
            )
            has_expected_role = bool(
                role
                and role.is_active
                and role.name.casefold() == cls.expected_role.casefold()
            )
            if not (is_admin_superuser or has_expected_role):
                raise AuthenticationFailed("Invalid email or password.")
            if (
                cls.expected_role.casefold() == "admin"
                and not (user.is_staff or user.is_superuser)
            ):
                raise AuthenticationFailed("Invalid email or password.")
        elif role is not None and not role.is_active:
            raise AuthenticationFailed("Invalid email or password.")

        return super().get_token(user)


class PatientLoginSerializer(ApprovedTokenObtainPairSerializer):
    expected_role = "Patient"


class DoctorLoginSerializer(ApprovedTokenObtainPairSerializer):
    expected_role = "Doctor"


class ReceptionistLoginSerializer(ApprovedTokenObtainPairSerializer):
    expected_role = "Receptionist"


class LabTechnicianLoginSerializer(ApprovedTokenObtainPairSerializer):
    expected_role = "Lab Technician"


class PharmacistLoginSerializer(ApprovedTokenObtainPairSerializer):
    expected_role = "Pharmacist"


class AdminLoginSerializer(ApprovedTokenObtainPairSerializer):
    expected_role = "Admin"
