from django.db import models


# Store drug information retrieved from openFDA
class DrugInfoCache(models.Model):

    drug_name = models.CharField(
        max_length=255,
        unique=True
    )

    data = models.JSONField()

    fetched_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return self.drug_name


class ClinicalPrescription(models.Model):
    """Links a pharmacy prescription to its clinical consultation."""

    prescription = models.OneToOneField(
        "pharmacy.Prescription",
        on_delete=models.CASCADE,
        related_name="clinical_record",
    )
    consultation = models.OneToOneField(
        "consultations.Consultation",
        on_delete=models.PROTECT,
        related_name="clinical_prescription",
    )

    def __str__(self):
        return f"Clinical prescription {self.prescription_id}"


class ClinicalPrescriptionItem(models.Model):
    """Clinical fields not present on the shared pharmacy item model."""

    prescription_item = models.OneToOneField(
        "pharmacy.PrescriptionItem",
        on_delete=models.CASCADE,
        related_name="clinical_details",
    )
    dosage = models.CharField(max_length=100)
    frequency = models.CharField(max_length=100)
    duration_days = models.PositiveIntegerField()
    instructions = models.TextField(blank=True, default="")

    def __str__(self):
        return f"Clinical details for prescription item {self.prescription_item_id}"
