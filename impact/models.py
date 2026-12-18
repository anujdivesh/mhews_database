from django.db import models


class ImpactCategory(models.Model):
    name = models.CharField(max_length=255, unique=True)

    class Meta:
        verbose_name_plural = "impact categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class ImpactKeyword(models.Model):
    impact_category = models.ForeignKey(
        ImpactCategory, on_delete=models.CASCADE, related_name="keywords"
    )
    keyword = models.CharField(max_length=255)

    class Meta:
        ordering = ["impact_category__name", "keyword"]
        constraints = [
            models.UniqueConstraint(
                fields=["impact_category", "keyword"],
                name="unique_keyword_per_impact_category",
            )
        ]

    def __str__(self):
        return self.keyword
