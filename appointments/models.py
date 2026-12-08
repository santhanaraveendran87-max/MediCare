from django.db import models
from django.conf import settings
from django.db.models import Q, F


class Appointment(models.Model):

    # Appointment status choices
    class Status(models.TextChoices):

        BOOKED = "Booked", "Booked"

        CHECKED_IN = "Checked-in", "Checked-in"

        IN_CONSULTATION = (
            "In consultation",
            "In consultation"
        )

        COMPLETED = "Completed", "Completed"

        CANCELLED = "Cancelled", "Cancelled"

        NO_SHOW = "No-show", "No-show"

    # Patient who requires the appointment
    patient = models.ForeignKey(
        "patients.PatientProfile",
        on_delete=models.PROTECT,
        related_name="appointments"
    )

    # Doctor assigned to the appointment
    doctor = models.ForeignKey(
        "doctors.Doctor",
        on_delete=models.PROTECT,
        related_name="appointments"
    )

    # Appointment date
    date = models.DateField()

    # Appointment starting time
    start_time = models.TimeField()

    # Appointment ending time
    end_time = models.TimeField()

    # Daily queue token
    token_number = models.PositiveIntegerField()

    # Reason for consultation
    reason = models.TextField()

    # Current appointment status
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.BOOKED
    )

    # User who booked the appointment
    booked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="booked_appointments"
    )

    # Automatically store booking creation time
    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:

        ordering = [
            "date",
            "start_time"
        ]

        indexes = [
            models.Index(
                fields=["doctor", "date", "status"]
            ),
            models.Index(
                fields=["patient", "date", "status"]
            )
        ]

        constraints = [

            # End time must be after start time
            models.CheckConstraint(
                condition=Q(
                    end_time__gt=F("start_time")
                ),
                name="appointment_valid_time"
            ),

            # Token must be greater than zero
            models.CheckConstraint(
                condition=Q(token_number__gt=0),
                name="appointment_positive_token"
            ),

            # Unique token per doctor per day
            models.UniqueConstraint(
                fields=[
                    "doctor",
                    "date",
                    "token_number"
                ],
                name="unique_doctor_daily_token"
            ),

            # Prevent duplicate active slots
            models.UniqueConstraint(
                fields=[
                    "doctor",
                    "date",
                    "start_time"
                ],
                condition=~Q(
                    status__in=[
                        "Cancelled",
                        "No-show"
                    ]
                ),
                name="unique_active_doctor_slot"
            )
        ]

    def __str__(self):

        return (
            f"Appointment {self.id} - "
            f"{self.date} - "
            f"Token {self.token_number}"
        )