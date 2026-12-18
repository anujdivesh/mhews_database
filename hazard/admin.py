from django.contrib import admin

from .models import HazardCategory, HazardKeyword


class HazardKeywordInline(admin.TabularInline):
    model = HazardKeyword
    extra = 1


@admin.register(HazardCategory)
class HazardCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "priority", "keyword_count"]
    list_filter = ["priority"]
    search_fields = ["name"]
    inlines = [HazardKeywordInline]

    @admin.display(description="Keywords")
    def keyword_count(self, obj):
        return obj.keywords.count()


@admin.register(HazardKeyword)
class HazardKeywordAdmin(admin.ModelAdmin):
    list_display = ["keyword", "hazard_category"]
    list_filter = ["hazard_category"]
    search_fields = ["keyword"]
