from django.db import models


class Consultation(models.Model):
    """Clinical encounter attached to an existing appointment."""

    appointment = models.OneToOneField(
        "appointments.Appointment",
        on_delete=models.PROTECT,
        related_name="consultation",
    )
    symptoms = models.TextField()
    diagnosis = models.TextField()
    notes = models.TextField(blank=True, default="")
    follow_up_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def patient(self):
        return self.appointment.patient

    @property
    def doctor(self):
        return self.appointment.doctor

    def __str__(self):
        return f"Consultation {self.pk} for appointment {self.appointment_id}"

# Create your models here.
