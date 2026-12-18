from django.db import models


class HazardCategory(models.Model):
    class Priority(models.TextChoices):
        HIGH = "high", "High"
        MEDIUM = "medium", "Medium"
        LOW = "low", "Low"

    name = models.CharField(max_length=255, unique=True)
    priority = models.CharField(
        max_length=10, choices=Priority.choices, default=Priority.MEDIUM
    )

    class Meta:
        verbose_name_plural = "hazard categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class HazardKeyword(models.Model):
    hazard_category = models.ForeignKey(
        HazardCategory, on_delete=models.CASCADE, related_name="keywords"
    )
    keyword = models.CharField(max_length=255)

    class Meta:
        ordering = ["hazard_category__name", "keyword"]
        constraints = [
            models.UniqueConstraint(
                fields=["hazard_category", "keyword"],
                name="unique_keyword_per_hazard_category",
            )
        ]

    def __str__(self):
        return self.keyword
