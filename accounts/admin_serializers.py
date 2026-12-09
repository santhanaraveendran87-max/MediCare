from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts.models import AuditLog, Permission, Role, User


class PermissionSerializer(serializers.ModelSerializer):
    codename = serializers.SerializerMethodField()
    name = serializers.SerializerMethodField()

    class Meta:
        model = Permission
        fields = ("id", "codename", "name", "module", "action", "description")
        read_only_fields = ("id", "codename", "name")

    def get_codename(self, permission) -> str:
        return f"{permission.module}.{permission.action}"

    def get_name(self, permission) -> str:
        return permission.description or f"{permission.module}.{permission.action}"

    def validate(self, attrs):
        module = attrs.get("module", getattr(self.instance, "module", ""))
        action = attrs.get("action", getattr(self.instance, "action", ""))
        existing = Permission.objects.filter(
            module__iexact=module.strip(),
            action__iexact=action.strip(),
        )
        if self.instance is not None:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise serializers.ValidationError(
                "A permission with this module and action already exists."
            )
        attrs["module"] = module.strip()
        attrs["action"] = action.strip()
        return attrs


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Permission.objects.all(),
        required=False,
    )
    permission_details = PermissionSerializer(
        source="permissions",
        many=True,
        read_only=True,
    )

    class Meta:
        model = Role
        fields = (
            "id",
            "name",
            "description",
            "is_active",
            "is_system",
            "permissions",
            "permission_details",
            "created_at",
        )
        read_only_fields = ("id", "is_system", "created_at")

    def validate_name(self, value):
        value = value.strip()
        roles = Role.objects.filter(name__iexact=value)
        if self.instance is not None:
            roles = roles.exclude(pk=self.instance.pk)
        if roles.exists():
            raise serializers.ValidationError("A role with this name already exists.")
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        if (
            self.instance is not None
            and attrs.get("is_active") is False
            and request
            and getattr(request.user, "role_id", None) == self.instance.pk
        ):
            raise serializers.ValidationError({
                "is_active": "You cannot deactivate your own role."
            })
        return attrs


class StaffSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        required=False,
        trim_whitespace=False,
        style={"input_type": "password"},
    )
    role = serializers.PrimaryKeyRelatedField(
        queryset=Role.objects.filter(is_active=True).exclude(
            name__iexact="Patient",
        ),
    )
    role_name = serializers.CharField(source="role.name", read_only=True)
    is_staff = serializers.BooleanField(read_only=True)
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
            "role_name",
            "is_active",
            "is_staff",
            "registration_status",
            "date_joined",
        )
        read_only_fields = ("id", "is_staff", "date_joined")

    def validate_email(self, value):
        value = value.strip().lower()
        users = User.objects.filter(email__iexact=value)
        if self.instance is not None:
            users = users.exclude(pk=self.instance.pk)
        if users.exists():
            raise serializers.ValidationError(
                "A user with this email already exists."
            )
        return value

    def validate_password(self, value):
        try:
            validate_password(value, user=self.instance)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({
                "password": "This field is required when creating staff."
            })
        if (
            self.instance is not None
            and request
            and request.user.pk == self.instance.pk
        ):
            if attrs.get("is_active") is False and self.instance.is_active:
                raise serializers.ValidationError({
                    "is_active": "You cannot deactivate your own account."
                })
            if (
                "role" in attrs
                and attrs["role"].pk != self.instance.role_id
            ):
                raise serializers.ValidationError({
                    "role": "You cannot change your own role."
                })
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        return User.objects.create_user(
            password=password,
            is_staff=True,
            **validated_data,
        )

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class ProfileSerializer(serializers.ModelSerializer):
    role = serializers.CharField(
        source="role.name",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "role",
        )
        read_only_fields = ("id", "email", "role")


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        user = self.context["request"].user
        if not user.check_password(attrs["old_password"]):
            raise serializers.ValidationError({
                "old_password": "Old password is incorrect."
            })
        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({
                "new_password": error.messages
            }) from error
        return attrs


class LogoutRequestSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True)


class MessageResponseSerializer(serializers.Serializer):
    message = serializers.CharField()


class ErrorResponseSerializer(serializers.Serializer):
    error = serializers.CharField()


class DashboardPatientCountsSerializer(serializers.Serializer):
    total = serializers.IntegerField()


class DashboardAppointmentCountsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    booked = serializers.IntegerField()
    checked_in = serializers.IntegerField()
    in_consultation = serializers.IntegerField()
    completed = serializers.IntegerField()
    cancelled = serializers.IntegerField()
    no_show = serializers.IntegerField()


class DashboardRevenueSerializer(serializers.Serializer):
    paid_invoice_count = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)


class DashboardDepartmentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    doctor_count = serializers.IntegerField()
    appointment_count = serializers.IntegerField()


class DashboardDoctorSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    department = serializers.CharField(allow_null=True)
    completed_appointments = serializers.IntegerField()
    average_rating = serializers.FloatField(allow_null=True)


class AdminDashboardResponseSerializer(serializers.Serializer):
    month = serializers.CharField()
    patients = DashboardPatientCountsSerializer()
    appointments = DashboardAppointmentCountsSerializer()
    monthly_revenue = DashboardRevenueSerializer()
    department_statistics = DashboardDepartmentSerializer(many=True)
    top_doctors = DashboardDoctorSerializer(many=True)


class AuditLogSerializer(serializers.ModelSerializer):
    timestamp = serializers.DateTimeField(source="created_at", read_only=True)
    user_email = serializers.EmailField(
        source="user.email",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = AuditLog
        fields = (
            "id",
            "user",
            "user_email",
            "action",
            "model_name",
            "object_id",
            "description",
            "changes",
            "ip_address",
            "created_at",
            "timestamp",
        )
        read_only_fields = fields


class RolePermissionsSerializer(serializers.Serializer):
    permissions = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Permission.objects.all(),
    )


class AdminUserRoleSerializer(serializers.Serializer):
    role = serializers.PrimaryKeyRelatedField(
        queryset=Role.objects.filter(is_active=True),
    )


class AdminUserStatusSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()


class AdminUserListSerializer(serializers.ModelSerializer):
    role_name = serializers.CharField(
        source="role.name",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "role",
            "role_name",
            "is_active",
            "is_staff",
            "registration_status",
            "date_joined",
        )
        read_only_fields = fields


class DoctorRegistrationDetailsSerializer(serializers.Serializer):
    specialization = serializers.CharField()
    qualification = serializers.CharField()
    experience_years = serializers.IntegerField()
    consultation_fee = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
    )
    department = serializers.CharField(
        source="department.name",
        allow_null=True,
    )


class StaffRegistrationReviewSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="role.name", read_only=True)
    doctor_profile = DoctorRegistrationDetailsSerializer(
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "role",
            "doctor_profile",
            "registration_status",
            "date_joined",
        )
        read_only_fields = fields


class AdminDashboardQuerySerializer(serializers.Serializer):
    month = serializers.DateField(
        input_formats=["%Y-%m"],
        required=False,
    )
