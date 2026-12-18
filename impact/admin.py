from django.contrib import admin

from .models import ImpactCategory, ImpactKeyword


class ImpactKeywordInline(admin.TabularInline):
    model = ImpactKeyword
    extra = 1


@admin.register(ImpactCategory)
class ImpactCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "keyword_count"]
    search_fields = ["name"]
    inlines = [ImpactKeywordInline]

    @admin.display(description="Keywords")
    def keyword_count(self, obj):
        return obj.keywords.count()


@admin.register(ImpactKeyword)
class ImpactKeywordAdmin(admin.ModelAdmin):
    list_display = ["keyword", "impact_category"]
    list_filter = ["impact_category"]
    search_fields = ["keyword"]
