import re

from django.db import transaction, IntegrityError
from django.utils import timezone
from django.contrib.auth.password_validation import (
    validate_password
)
from django.core.exceptions import (
    ValidationError as DjangoValidationError
)

from rest_framework import serializers
from rest_framework.exceptions import APIException

from accounts.models import User, Role
from .models import PatientProfile


# Error when the Patient role is unavailable
class PatientRoleUnavailable(APIException):

    status_code = 503
    default_detail = "Patient registration is temporarily unavailable."


class PatientRegistrationSerializer(serializers.ModelSerializer):

    # User model fields
    first_name = serializers.CharField(max_length=100)

    last_name = serializers.CharField(max_length=100)

    email = serializers.EmailField()

    password = serializers.CharField(
        write_only=True,
        min_length=8,
        trim_whitespace=False
    )

    phone = serializers.CharField(max_length=15)

    class Meta:

        model = PatientProfile

        fields = [
            "id",
            "first_name",
            "last_name",
            "email",
            "password",
            "phone",
            "dob",
            "gender",
            "blood_group",
            "address",
            "pincode",
            "city",
            "district",
            "state",
            "emergency_contact",
            "allergies",
        ]

        read_only_fields = ["id"]

    # Validate duplicate email
    def validate_email(self, value):

        value = value.strip().lower()

        if User.objects.filter(
            email__iexact=value
        ).exists():

            raise serializers.ValidationError(
                "A user with this email already exists."
            )

        return value

    # Validate phone number
    def validate_phone(self, value):

        if not re.fullmatch(r"[6-9][0-9]{9}", value):

            raise serializers.ValidationError(
                "Enter a valid 10-digit Indian mobile number."
            )

        return value

    # Validate emergency contact
    def validate_emergency_contact(self, value):

        if not re.fullmatch(r"[6-9][0-9]{9}", value):

            raise serializers.ValidationError(
                "Enter a valid 10-digit emergency contact number."
            )

        return value

    # Validate date of birth
    def validate_dob(self, value):

        if value > timezone.localdate():

            raise serializers.ValidationError(
                "Date of birth cannot be in the future."
            )

        return value

    # Validate pincode
    def validate_pincode(self, value):

        if not re.fullmatch(r"[1-9][0-9]{5}", value):

            raise serializers.ValidationError(
                "Enter a valid 6-digit Indian pincode."
            )

        return value

    # Validate password using Django validators
    def validate(self, attrs):

        # Temporary user for password similarity validation
        user = User(
            email=attrs.get("email"),
            first_name=attrs.get("first_name"),
            last_name=attrs.get("last_name")
        )

        try:

            validate_password(
                attrs["password"],
                user=user
            )

        except DjangoValidationError as error:

            raise serializers.ValidationError({
                "password": error.messages
            })

        return attrs

    # Create User and PatientProfile together
    def create(self, validated_data):

        try:

            with transaction.atomic():

                # Retrieve the active Patient role
                patient_role = Role.objects.get(
                    name="Patient",
                    is_active=True
                )

                # Extract User model fields
                first_name = validated_data.pop("first_name")
                last_name = validated_data.pop("last_name")
                email = validated_data.pop("email")
                password = validated_data.pop("password")
                phone = validated_data.pop("phone")

                # Create user with hashed password
                user = User.objects.create_user(
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    phone=phone,
                    role=patient_role
                )

                # Create patient profile
                patient = PatientProfile.objects.create(
                    user=user,
                    **validated_data
                )

                return patient

        except Role.DoesNotExist:

            raise PatientRoleUnavailable()

        except IntegrityError:

            if User.objects.filter(
                email__iexact=email
            ).exists():

                raise serializers.ValidationError({
                    "email": "A user with this email already exists."
                })

            raise

    # Customize the response
    def to_representation(self, instance):

        return {
            "id": instance.id,
            "user_id": instance.user.id,
            "first_name": instance.user.first_name,
            "last_name": instance.user.last_name,
            "email": instance.user.email,
            "phone": instance.user.phone,
            "role": instance.user.role.name,
            "dob": instance.dob.isoformat(),
            "gender": instance.gender,
            "blood_group": instance.blood_group,
            "address": instance.address,
            "pincode": instance.pincode,
            "city": instance.city,
            "district": instance.district,
            "state": instance.state,
            "emergency_contact": instance.emergency_contact,
            "allergies": instance.allergies,
        }

    # Patient management serializer
class PatientManagementSerializer(serializers.ModelSerializer):

    user_id = serializers.IntegerField(
        source="user.id",
        read_only=True
    )

    first_name = serializers.CharField(
        source="user.first_name",
        max_length=100
    )

    last_name = serializers.CharField(
        source="user.last_name",
        max_length=100
    )

    email = serializers.EmailField(
        source="user.email",
        read_only=True
    )

    phone = serializers.CharField(
        source="user.phone",
        max_length=15
    )

    role = serializers.CharField(
        source="user.role.name",
        read_only=True,
        allow_null=True
    )

    class Meta:

        model = PatientProfile

        fields = [
            "id",
            "user_id",
            "first_name",
            "last_name",
            "email",
            "phone",
            "role",
            "dob",
            "gender",
            "blood_group",
            "address",
            "pincode",
            "city",
            "district",
            "state",
            "emergency_contact",
            "allergies",
        ]

        read_only_fields = [
            "id",
            "user_id",
            "email",
            "role",
        ]

    # Validate phone number
    def validate_phone(self, value):

        if not re.fullmatch(r"[6-9][0-9]{9}", value):

            raise serializers.ValidationError(
                "Enter a valid 10-digit Indian mobile number."
            )

        return value

    # Validate emergency contact
    def validate_emergency_contact(self, value):

        if not re.fullmatch(r"[6-9][0-9]{9}", value):

            raise serializers.ValidationError(
                "Enter a valid emergency contact number."
            )

        return value

    # Validate date of birth
    def validate_dob(self, value):

        if value > timezone.localdate():

            raise serializers.ValidationError(
                "Date of birth cannot be in the future."
            )

        return value

    # Validate pincode
    def validate_pincode(self, value):

        if not re.fullmatch(r"[1-9][0-9]{5}", value):

            raise serializers.ValidationError(
                "Enter a valid 6-digit Indian pincode."
            )

        return value

    # Update User and PatientProfile together
    @transaction.atomic
    def update(self, instance, validated_data):

        # Separate User model fields
        user_data = validated_data.pop("user", {})

        user = instance.user

        # Update User fields
        for field, value in user_data.items():

            setattr(user, field, value)

        user.save()

        # Update PatientProfile fields
        for field, value in validated_data.items():

            setattr(instance, field, value)

        instance.save()

        return instance


class PincodeLookupRequestSerializer(serializers.Serializer):

    pincode = serializers.RegexField(
        regex=r"^[1-9][0-9]{5}$",
        error_messages={
            "invalid": "Enter a valid six-digit Indian pincode."
        },
    )


class PincodePostOfficeSerializer(serializers.Serializer):

    name = serializers.CharField(allow_null=True, required=False)
    branch_type = serializers.CharField(allow_null=True, required=False)
    delivery_status = serializers.CharField(allow_null=True, required=False)
    division = serializers.CharField(allow_null=True, required=False)
    district = serializers.CharField(allow_null=True, required=False)
    region = serializers.CharField(allow_null=True, required=False)
    state = serializers.CharField(allow_null=True, required=False)
    country = serializers.CharField(allow_null=True, required=False)
    pincode = serializers.CharField(allow_null=True, required=False)


class PincodeLookupDataSerializer(serializers.Serializer):

    pincode = serializers.CharField()
    city = serializers.CharField(allow_null=True)
    district = serializers.CharField(allow_null=True)
    state = serializers.CharField(allow_null=True)
    country = serializers.CharField(allow_null=True)
    post_offices = PincodePostOfficeSerializer(many=True)


class PincodeLookupResponseSerializer(serializers.Serializer):

    message = serializers.CharField()
    data = PincodeLookupDataSerializer()