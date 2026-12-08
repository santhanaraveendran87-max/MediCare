from django.db import models


# Store drug information retrieved from openFDA
class DrugInfoCache(models.Model):

    drug_name = models.CharField(
        max_length=255,
        unique=True
    )

    data = models.JSONField()

    fetched_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return self.drug_name