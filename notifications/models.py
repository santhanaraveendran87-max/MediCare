from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Type(models.TextChoices):
        APPOINTMENT_BOOKED = "appointment_booked", "Appointment booked"
        APPOINTMENT_CANCELLED = "appointment_cancelled", "Appointment cancelled"
        APPOINTMENT_RESCHEDULED = (
            "appointment_rescheduled",
            "Appointment rescheduled",
        )
        APPOINTMENT_CHECKED_IN = (
            "appointment_checked_in",
            "Appointment checked-in",
        )
        INVOICE_CREATED = "invoice_created", "Invoice created"
        PAYMENT_RECEIVED = "payment_received", "Payment received"
        LAB_REPORT_READY = "lab_report_ready", "Lab report ready"
        GENERAL = "general", "General"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(
        max_length=40,
        choices=Type.choices,
        default=Type.GENERAL,
    )
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    related_appointment = models.ForeignKey(
        "appointments.Appointment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    related_invoice = models.ForeignKey(
        "billing.Invoice",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    related_lab_order = models.ForeignKey(
        "laboratory.LabOrder",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["recipient", "is_read", "-created_at"],
                name="notif_recipient_read_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "related_lab_order", "notification_type"],
                condition=models.Q(related_lab_order__isnull=False),
                name="unique_lab_order_notification",
            ),
        ]

    def __str__(self):
        state = "read" if self.is_read else "unread"
        return f"Notification #{self.pk} ({state}) -> {self.recipient_id}"
