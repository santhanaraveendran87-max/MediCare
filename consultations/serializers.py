from rest_framework import serializers
from django.utils import timezone


# Validate consultation details
class ConsultationInputSerializer(serializers.Serializer):

    symptoms = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True
    )

    diagnosis = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True
    )

    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default=""
    )

    follow_up_date = serializers.DateField(
        required=False,
        allow_null=True,
        default=None
    )

    # Prevent past follow-up dates
    def validate_follow_up_date(self, value):

        if value is not None and value < timezone.localdate():
            raise serializers.ValidationError(
                "Follow-up date cannot be in the past."
            )

        return value