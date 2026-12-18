from django.db import models


class Country(models.Model):
    short_name = models.CharField(max_length=10, unique=True)
    long_name = models.CharField(max_length=255)
    west_bound_longitude = models.FloatField()
    east_bound_longitude = models.FloatField()
    south_bound_latitude = models.FloatField()
    north_bound_latitude = models.FloatField()
    crs = models.CharField(max_length=50, default="EPSG:4326")

    class Meta:
        verbose_name_plural = "countries"
        ordering = ["long_name"]

    def __str__(self):
        return self.long_name
