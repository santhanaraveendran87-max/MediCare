from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class DoctorReview(models.Model):

    appointment = models.OneToOneField(
        "appointments.Appointment",
        on_delete=models.CASCADE,
        related_name="review",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="doctor_review_rating_1_to_5",
            )
        ]

    def __str__(self):
        return f"Review {self.pk} ({self.rating}/5)"
