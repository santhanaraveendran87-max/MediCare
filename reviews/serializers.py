from rest_framework import serializers

from .models import DoctorReview


class DoctorReviewCreateSerializer(serializers.Serializer):

    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=5000,
        default="",
    )

    def to_internal_value(self, data):
        unexpected = set(data.keys()) - {"rating", "comment"}
        if unexpected:
            raise serializers.ValidationError({
                key: "This value is derived from the appointment."
                for key in sorted(unexpected)
            })
        return super().to_internal_value(data)


class DoctorReviewReadSerializer(serializers.ModelSerializer):

    class Meta:
        model = DoctorReview
        fields = ["id", "rating", "comment", "created_at"]
        read_only_fields = fields
