from rest_framework import serializers


# Validate drug search input
class DrugLookupSerializer(serializers.Serializer):

    name = serializers.CharField(
        max_length=255,
        required=True,
        allow_blank=False
    )

    def validate_name(self, value):

        # Normalize the drug name
        value = " ".join(value.split()).lower()

        if not value:
            raise serializers.ValidationError(
                "Drug name is required"
            )

        return value