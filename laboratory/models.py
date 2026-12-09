import uuid

from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator
from django.db.models.functions import Lower


def lab_report_upload_path(instance, filename):
    return f"private/laboratory/reports/{uuid.uuid4().hex}.pdf"


def generate_lab_test_code():
    return f"LAB-{uuid.uuid4().hex[:10].upper()}"


# Store laboratory test details
class LabTest(models.Model):

    name = models.CharField(
        max_length=150,
        unique=True
    )
    test_code = models.CharField(
        max_length=30,
        unique=True,
        null=True,
        blank=True,
    )
    category = models.CharField(max_length=100, blank=True, default="")
    sample_type = models.CharField(max_length=100, blank=True, default="")
    preparation_instructions = models.TextField(blank=True, default="")
    requires_fasting = models.BooleanField(default=False)
    estimated_turnaround_minutes = models.PositiveIntegerField(null=True, blank=True)
    requires_sample = models.BooleanField(default=True)

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )

    description = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:

        ordering = ["name"]

        constraints = [

            # Prevent negative prices
            models.CheckConstraint(
                condition=models.Q(price__gte=0),
                name="lab_test_price_non_negative"
            ),

            # Prevent case-insensitive duplicate names
            models.UniqueConstraint(
                Lower("name"),
                name="unique_lab_test_name_ci"
            )
        ]

    def save(self, *args, **kwargs):
        if not self.test_code:
            self.test_code = generate_lab_test_code()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class LabOrder(models.Model):
    class Status(models.TextChoices):
        PENDING = "Pending", "Pending"
        IN_PROGRESS = "In Progress", "In Progress"
        COMPLETED = "Completed", "Completed"

    class Priority(models.TextChoices):
        ROUTINE = "Routine", "Routine"
        URGENT = "Urgent", "Urgent"

    consultation = models.ForeignKey(
        "consultations.Consultation",
        on_delete=models.PROTECT,
        related_name="lab_orders",
    )
    lab_test = models.ForeignKey(
        LabTest,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.ROUTINE,
    )
    clinical_instructions = models.TextField(blank=True, default="")
    report = models.FileField(
        upload_to=lab_report_upload_path,
        blank=True,
        null=True,
    )
    ordered_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="completed_lab_orders",
    )
    report_uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="uploaded_lab_reports",
    )
    report_uploaded_at = models.DateTimeField(blank=True, null=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Price captured when the order was created.",
    )

    class Meta:
        ordering = ["-ordered_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["consultation", "lab_test"],
                name="unique_lab_order_per_consultation_test",
            ),
        ]

    @property
    def patient(self):
        return self.consultation.patient

    @property
    def doctor(self):
        return self.consultation.doctor

    @property
    def report_available(self):
        return bool(self.report)

    def __str__(self):
        return f"Lab order {self.pk}: {self.lab_test.name}"
