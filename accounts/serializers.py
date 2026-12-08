from django.contrib.auth.password_validation import validate_password as django_validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Role, User


def get_active_pharmacist_role():
    role, _ = Role.objects.get_or_create(
        name="Pharmacist",
        defaults={"description": "Handles medicine inventory and prescription dispensing."},
    )
    if not role.is_active:
        raise serializers.ValidationError({"role": "Pharmacist role is currently inactive."})
    return role


class BasePharmacistUserSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="role.name", read_only=True)
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "role",
            "is_active",
            "date_joined",
            "password",
        ]
        read_only_fields = ["id", "role", "date_joined"]

    def validate_email(self, value):
        email = value.strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return email

    def validate_first_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("First name cannot be empty.")
        return value

    def validate_last_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Last name cannot be empty.")
        return value

    def validate_phone(self, value):
        return value.strip()

    def validate_password(self, value):
        try:
            django_validate_password(value, user=self.instance)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def create(self, validated_data):
        pharmacist_role = get_active_pharmacist_role()
        password = validated_data.pop("password")
        return User.objects.create_user(
            password=password,
            role=pharmacist_role,
            **validated_data,
        )


class PharmacistRegistrationSerializer(BasePharmacistUserSerializer):
    class Meta(BasePharmacistUserSerializer.Meta):
        read_only_fields = ["id", "role", "is_active", "date_joined"]


class PharmacistSerializer(BasePharmacistUserSerializer):
    password = serializers.CharField(write_only=True, min_length=8, required=False)

    def validate(self, attrs):
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({"password": "Password is required when creating a pharmacist."})
        return attrs

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class PharmacistProfileSerializer(PharmacistSerializer):
    class Meta(PharmacistSerializer.Meta):
        read_only_fields = ["id", "role", "is_active", "date_joined"]
