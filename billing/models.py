from decimal import Decimal
import uuid

from django.conf import settings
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
    consultation_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    laboratory_charges = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    medicine_charges = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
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
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_invoices",
    )
    issued_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-issued_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(consultation_fee__gte=0),
                name="invoice_consultation_fee_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(laboratory_charges__gte=0),
                name="invoice_laboratory_charges_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(medicine_charges__gte=0),
                name="invoice_medicine_charges_non_negative",
            ),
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


class InvoiceItem(models.Model):
    class Category(models.TextChoices):
        CONSULTATION = "consultation", "Consultation"
        LABORATORY = "laboratory", "Laboratory"
        MEDICINE = "medicine", "Medicine"
        OTHER = "other", "Other"

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="items",
    )
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
    )
    description = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    total_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.invoice.invoice_number}: {self.description} ({self.total_price})"


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        UPI = "upi", "UPI"
        NET_BANKING = "net_banking", "Net Banking"
        INSURANCE = "insurance", "Insurance"

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    payment_method = models.CharField(
        max_length=20,
        choices=Method.choices,
    )
    transaction_reference = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )
    notes = models.TextField(blank=True, default="")
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_payments",
    )
    paid_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gte=0),
                name="payment_amount_non_negative",
            ),
            models.UniqueConstraint(
                fields=["invoice"],
                name="unique_payment_per_invoice",
            ),
        ]

    def __str__(self):
        return f"Payment {self.pk} for {self.invoice.invoice_number} ({self.payment_method})"
