from django.db import models
from django.core.validators import MinValueValidator
from django.db.models.functions import Lower


# Store laboratory test details
class LabTest(models.Model):

    name = models.CharField(
        max_length=150,
        unique=True
    )

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )

    description = models.TextField()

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

    def __str__(self):
        return self.name