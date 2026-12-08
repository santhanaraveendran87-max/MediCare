import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


def generate_invoice_number():
    return f"INV-{uuid.uuid4().hex[:12].upper()}"


class Invoice(models.Model):
    class Status(models.TextChoices):
        ISSUED = "issued", "Issued"
        PAID = "paid", "Paid"
        VOID = "void", "Void"

    invoice_number = models.CharField(
        max_length=16,
        unique=True,
        default=generate_invoice_number,
        editable=False,
    )
    patient = models.ForeignKey(
        "patients.PatientProfile",
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    appointment = models.ForeignKey(
        "appointments.Appointment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ISSUED,
    )
    issued_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-issued_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gte=0),
                name="invoice_amount_non_negative",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="paid", paid_at__isnull=False)
                    | ~models.Q(status="paid")
                ),
                name="paid_invoice_has_paid_at",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.appointment_id
            and self.patient_id
            and self.appointment.patient_id != self.patient_id
        ):
            raise ValidationError({
                "patient": "Invoice patient must match the appointment patient."
            })
        if self.status == self.Status.PAID and self.paid_at is None:
            raise ValidationError({
                "paid_at": "A paid invoice must have a payment timestamp."
            })

    def __str__(self):
        return f"{self.invoice_number} - {self.status}"
