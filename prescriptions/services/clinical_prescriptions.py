from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from consultations.models import Consultation
from pharmacy.models import Medicine, Prescription, PrescriptionItem

from ..models import ClinicalPrescription, ClinicalPrescriptionItem


def _full_name(user):
    return f"{user.first_name} {user.last_name}".strip() or user.email


def create_clinical_prescription(*, consultation_id, doctor, medicines, notes=""):
    with transaction.atomic():
        consultation = (
            Consultation.objects.select_for_update()
            .select_related(
                "appointment__doctor__user",
                "appointment__patient__user",
            )
            .filter(pk=consultation_id)
            .first()
        )
        if consultation is None:
            raise ValidationError({"consultation": "Consultation not found."})
        if consultation.appointment.doctor.user_id != doctor.pk:
            raise PermissionDenied(
                "The consultation does not belong to the requesting doctor."
            )
        if ClinicalPrescription.objects.filter(consultation=consultation).exists():
            raise ValidationError(
                {"consultation": "A prescription already exists for this consultation."}
            )

        medicine_ids = [item["medicine_id"] for item in medicines]
        available_medicines = {
            medicine.pk: medicine
            for medicine in Medicine.objects.select_for_update().filter(
                pk__in=medicine_ids,
                expiry_date__gte=timezone.localdate(),
            )
        }
        missing = [
            medicine_id
            for medicine_id in medicine_ids
            if medicine_id not in available_medicines
        ]
        if missing:
            raise ValidationError({
                "medicines": (
                    "Unknown or expired medicine IDs: "
                    f"{missing}."
                )
            })

        patient = consultation.appointment.patient.user
        doctor_user = consultation.appointment.doctor.user
        prescription = Prescription.objects.create(
            patient=patient,
            patient_name=_full_name(patient),
            doctor=doctor_user,
            doctor_name=_full_name(doctor_user),
            status=Prescription.Status.PENDING,
            notes=notes.strip(),
        )
        ClinicalPrescription.objects.create(
            prescription=prescription,
            consultation=consultation,
        )

        for item in medicines:
            medicine = available_medicines[item["medicine_id"]]
            prescription_item = PrescriptionItem.objects.create(
                prescription=prescription,
                medicine=medicine,
                quantity=item["quantity"],
                dosage_instructions=(
                    f"{item['dosage']}; {item['frequency']}; "
                    f"{item['duration_days']} days"
                ),
                unit_price=medicine.price,
            )
            ClinicalPrescriptionItem.objects.create(
                prescription_item=prescription_item,
                dosage=item["dosage"],
                frequency=item["frequency"],
                duration_days=item["duration_days"],
                instructions=item.get("instructions", "").strip(),
            )

    return prescription
