from django.contrib import admin

from .models import Country


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ["long_name", "short_name", "crs"]
    search_fields = ["long_name", "short_name"]
