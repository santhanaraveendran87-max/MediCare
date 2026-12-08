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


# Validate individual medicine details
class PrescriptionItemInputSerializer(serializers.Serializer):

    drug_name = serializers.CharField(
        max_length=255,
        required=True,
        allow_blank=False,
        trim_whitespace=True
    )

    dosage = serializers.CharField(
        max_length=100,
        required=True,
        allow_blank=False
    )

    frequency = serializers.CharField(
        max_length=100,
        required=True,
        allow_blank=False
    )

    duration_days = serializers.IntegerField(
        required=True,
        min_value=1
    )

    instructions = serializers.CharField(
        required=False,
        allow_blank=True,
        default=""
    )


# Validate prescription with multiple medicines
class PrescriptionInputSerializer(serializers.Serializer):

    medicines = PrescriptionItemInputSerializer(
        many=True,
        required=True,
        allow_empty=False
    )