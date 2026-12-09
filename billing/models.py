import uuid
from decimal import Decimal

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

    class PaymentStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"

    invoice_number = models.CharField(
        max_length=16,
        unique=True,
        default=generate_invoice_number,
        editable=False,
    )
    patient = models.ForeignKey(
        "patients.PatientProfile",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
    )
    patient_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pharmacy_invoices",
    )
    patient_name = models.CharField(max_length=150, blank=True, default="")
    appointment = models.ForeignKey(
        "appointments.Appointment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
    )
    prescription = models.ForeignKey(
        "pharmacy.Prescription",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_invoices",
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
    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    tax_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    discount_amount = models.DecimalField(
        max_digits=12,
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
    payment_status = models.CharField(
        max_length=10,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    notes = models.TextField(blank=True, default="")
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
            models.UniqueConstraint(
                fields=["prescription"],
                condition=models.Q(prescription__isnull=False)
                & ~models.Q(status="void"),
                name="unique_active_invoice_per_prescription",
            ),
        ]

    @property
    def is_paid(self) -> bool:
        return (
            self.status == self.Status.PAID
            or self.payment_status == self.PaymentStatus.PAID
        )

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

    def save(self, *args, **kwargs):
        if self.status == self.Status.PAID:
            self.payment_status = self.PaymentStatus.PAID
        elif self.payment_status != self.PaymentStatus.PAID:
            self.payment_status = self.PaymentStatus.PENDING
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.invoice_number} - {self.status}"


class InvoiceItem(models.Model):
    class ItemType(models.TextChoices):
        MEDICINE = "medicine", "Medicine"
        CONSULTATION = "consultation", "Consultation"
        LABORATORY = "laboratory", "Laboratory"
        OTHER = "other", "Other"

    Category = ItemType

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="items",
    )
    item_type = models.CharField(
        max_length=20,
        choices=ItemType.choices,
        default=ItemType.MEDICINE,
    )
    medicine = models.ForeignKey(
        "pharmacy.Medicine",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoice_items",
    )
    prescription_item = models.ForeignKey(
        "pharmacy.PrescriptionItem",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoice_items",
    )
    description = models.CharField(max_length=255)
    manufacturer = models.CharField(max_length=150, blank=True, default="")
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

    @property
    def category(self):
        return self.item_type

    @category.setter
    def category(self, value):
        self.item_type = value

    def save(self, *args, **kwargs):
        self.total_price = (Decimal(self.quantity) * Decimal(self.unit_price)).quantize(
            Decimal("0.01")
        )
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.description} x {self.quantity} ({self.total_price})"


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
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    payment_method = models.CharField(
        max_length=20,
        choices=Method.choices,
    )
    transaction_reference = models.CharField(max_length=100, blank=True, default="")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_payments",
    )
    notes = models.TextField(blank=True, default="")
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

    @property
    def received_by(self):
        return self.recorded_by

    def __str__(self):
        return f"{self.invoice.invoice_number} - {self.payment_method} ({self.amount})"
