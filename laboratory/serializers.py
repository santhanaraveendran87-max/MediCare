from rest_framework import serializers
from .models import LabTest


# Laboratory test serializer
class LabTestSerializer(serializers.ModelSerializer):

    class Meta:

        model = LabTest

        fields = [
            "id",
            "name",
            "price",
            "description"
        ]

        read_only_fields = ["id"]

    # Validate laboratory test price
    def validate_price(self, value):

        if value < 0:
            raise serializers.ValidationError(
                "Price cannot be negative"
            )

        return value

    # Validate laboratory test name
    def validate_name(self, value):

        value = value.strip()
        duplicates = LabTest.objects.filter(name__iexact=value)
        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():

            raise serializers.ValidationError(
                "Laboratory test already exists"
            )

        return value