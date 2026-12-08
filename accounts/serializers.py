from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers

from .models import Role, User


class ReceptionistAccountSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        required=False,
        trim_whitespace=False,
        style={"input_type": "password"},
    )
    role = serializers.CharField(
        source="role.name",
        read_only=True,
    )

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
            "is_active",
            "date_joined",
        ]
        read_only_fields = ["id", "role", "date_joined"]

    def to_internal_value(self, data):
        forbidden_fields = {
            "role",
            "is_staff",
            "is_superuser",
            "groups",
            "user_permissions",
        }
        supplied_fields = (
            forbidden_fields.intersection(data.keys())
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
        existing_users = User.objects.filter(email__iexact=value)
        if self.instance is not None:
            existing_users = existing_users.exclude(pk=self.instance.pk)
        if existing_users.exists():
            raise serializers.ValidationError(
                "A user with this email already exists."
            )
        return value

    def validate(self, attrs):
        password = attrs.get("password")
        if self.instance is None and not password:
            raise serializers.ValidationError({
                "password": "This field is required when registering."
            })
        if self.instance is None and "is_active" in attrs:
            raise serializers.ValidationError({
                "is_active": (
                    "New receptionist accounts are active by default."
                )
            })
        if password:
            user = self.instance or User()
            for field in ("email", "first_name", "last_name"):
                if field in attrs:
                    setattr(user, field, attrs[field])
            try:
                validate_password(password, user=user)
            except DjangoValidationError as error:
                raise serializers.ValidationError({
                    "password": error.messages,
                }) from error
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        role = Role.objects.filter(
            name__iexact="Receptionist",
            is_active=True,
        ).first()
        if role is None:
            raise serializers.ValidationError({
                "role": (
                    "The active Receptionist role is unavailable. "
                    "Run the seed_roles management command first."
                ),
            })
        try:
            with transaction.atomic():
                return User.objects.create_user(
                    password=password,
                    role=role,
                    is_active=True,
                    is_staff=False,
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

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        try:
            with transaction.atomic():
                for field, value in validated_data.items():
                    setattr(instance, field, value)
                if password:
                    instance.set_password(password)
                instance.save()
        except IntegrityError as error:
            email = validated_data.get("email")
            if email and User.objects.filter(
                email__iexact=email,
            ).exclude(pk=instance.pk).exists():
                raise serializers.ValidationError({
                    "email": "A user with this email already exists.",
                }) from error
            raise
        return instance
