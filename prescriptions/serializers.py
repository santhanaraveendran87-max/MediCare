from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from common.serializers import PersonSummarySerializer

from pharmacy.models import Medicine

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


class ClinicalPrescriptionMedicineInputSerializer(serializers.Serializer):
    medicine = serializers.IntegerField(min_value=1)
    dosage = serializers.CharField(max_length=100, allow_blank=False, trim_whitespace=True)
    frequency = serializers.CharField(max_length=100, allow_blank=False, trim_whitespace=True)
    duration_days = serializers.IntegerField(min_value=1, max_value=3650)
    quantity = serializers.IntegerField(min_value=1)
    instructions = serializers.CharField(required=False, allow_blank=True, default="")


class ClinicalPrescriptionCreateSerializer(serializers.Serializer):
    medicines = ClinicalPrescriptionMedicineInputSerializer(many=True, allow_empty=False)
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_medicines(self, value):
        medicine_ids = [item["medicine"] for item in value]
        if len(medicine_ids) != len(set(medicine_ids)):
            raise serializers.ValidationError("A medicine cannot be prescribed twice.")
        return value


class DoctorMedicineSerializer(serializers.ModelSerializer):
    available_quantity = serializers.IntegerField(source="stock_quantity", read_only=True)
    is_available = serializers.SerializerMethodField()

    class Meta:
        model = Medicine
        fields = [
            "id",
            "name",
            "description",
            "manufacturer",
            "batch_number",
            "price",
            "available_quantity",
            "expiry_date",
            "is_available",
        ]
        read_only_fields = fields

    def get_is_available(self, obj) -> bool:
        return not obj.is_expired


class ClinicalPrescriptionItemSerializer(serializers.Serializer):
    medicine = serializers.IntegerField(source="medicine_id")
    medicine_name = serializers.CharField(source="medicine.name")
    quantity = serializers.IntegerField()
    dosage = serializers.CharField(source="clinical_details.dosage")
    frequency = serializers.CharField(source="clinical_details.frequency")
    duration_days = serializers.IntegerField(source="clinical_details.duration_days")
    instructions = serializers.CharField(source="clinical_details.instructions")
    dosage_instructions = serializers.CharField()
    unit_price = serializers.DecimalField(max_digits=10, decimal_places=2)


class ClinicalPrescriptionSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="prescription_id")
    patient = serializers.SerializerMethodField()
    doctor = serializers.SerializerMethodField()
    consultation_id = serializers.IntegerField()
    appointment_id = serializers.IntegerField(source="consultation.appointment_id")
    prescription_date = serializers.DateTimeField(source="prescription.created_at")
    status = serializers.CharField(source="prescription.status")
    notes = serializers.CharField(source="prescription.notes")
    items = ClinicalPrescriptionItemSerializer(
        source="prescription.items",
        many=True,
        read_only=True,
    )
    dispensed_by = serializers.IntegerField(source="prescription.dispensed_by_id", allow_null=True)
    dispensed_at = serializers.DateTimeField(source="prescription.dispensed_at", allow_null=True)

    @extend_schema_field(PersonSummarySerializer)
    def get_patient(self, obj):
        user = obj.prescription.patient
        return {"id": user.pk, "name": f"{user.first_name} {user.last_name}".strip(), "email": user.email}

    @extend_schema_field(PersonSummarySerializer)
    def get_doctor(self, obj):
        user = obj.prescription.doctor
        return {"id": user.pk, "name": f"{user.first_name} {user.last_name}".strip(), "email": user.email}
