from rest_framework import serializers

from .models import Department


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = (
            "id",
            "name",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_name(self, value):
        value = value.strip()
        departments = Department.objects.filter(name__iexact=value)
        if self.instance is not None:
            departments = departments.exclude(pk=self.instance.pk)
        if departments.exists():
            raise serializers.ValidationError(
                "A department with this name already exists."
            )
        return value
