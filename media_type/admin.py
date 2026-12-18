from django.contrib import admin

from .models import MediaType


@admin.register(MediaType)
class MediaTypeAdmin(admin.ModelAdmin):
    list_display = ["name", "code"]
    search_fields = ["name", "code"]
