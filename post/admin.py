from django.contrib import admin, messages
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html

from .models import Post, PostMedia


class PostMediaInline(admin.TabularInline):
    model = PostMedia
    extra = 0


def short_text(obj):
    text = " ".join((obj.text or "").split())
    return text[:90] + ("…" if len(text) > 90 else "")


def open_link(obj):
    return format_html('<a href="{}" target="_blank" rel="noopener">open</a>', obj.url) if obj.url else ""


short_text.short_description = "Text"
open_link.short_description = "Link"

TAG_FIELDS = ["countries", "categories", "hazard_categories", "hazard_keywords", "impact_categories", "impact_keywords"]


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ["published_at", "author", "source", "classification", "media_type", short_text, "approved_at", open_link]
    search_fields = ["text", "author", "external_id"]
    date_hierarchy = "published_at"
    list_select_related = ["source", "media_type"]
    filter_horizontal = TAG_FIELDS
    readonly_fields = ["harvested_at", "approved_by", "approved_at", "raw"]
    inlines = [PostMediaInline]
    fieldsets = [
        (None, {"fields": ["source", "external_id", "kind", "url", "author", "published_at"]}),
        ("Content", {"fields": ["classification", "media_type", "text", "screenshot"]}),
        ("Engagement", {"fields": ["likes", "comments", "shares"], "classes": ["collapse"]}),
        ("Tags", {"fields": TAG_FIELDS}),
        ("Approval", {"fields": ["harvested_at", "approved_by", "approved_at", "notes"]}),
        ("Original record", {"fields": ["raw"], "classes": ["collapse"]}),
    ]
    actions = ["action_back_to_pending", "action_soft_delete"]

    # Deleting moves posts to the Deleted list (under Harvest) instead of erasing them.
    def has_delete_permission(self, request, obj=None):
        return False

    @staticmethod
    def _harvested(post):
        from harvest.models import HarvestedPost

        return HarvestedPost.for_post(post)

    def response_change(self, request, obj):
        if "_unapprove" in request.POST or "_soft_delete" in request.POST:
            harvested = self._harvested(obj)
            if "_soft_delete" in request.POST:
                harvested.soft_delete(request.user)
                self.message_user(request, f"“{harvested}” moved to Deleted.", messages.SUCCESS)
                return HttpResponseRedirect(reverse("admin:post_post_changelist"))
            harvested.unapprove()
            self.message_user(request, f"“{harvested}” sent back to pending review.", messages.SUCCESS)
            return HttpResponseRedirect(reverse("admin:harvest_harvestedpost_changelist"))
        return super().response_change(request, obj)

    @admin.action(description="Send selected back to pending review")
    def action_back_to_pending(self, request, queryset):
        posts = list(queryset)
        for post in posts:
            self._harvested(post).unapprove()
        self.message_user(request, f"{len(posts)} sent back to pending review.", messages.SUCCESS)

    @admin.action(description="Delete selected (move to Deleted)")
    def action_soft_delete(self, request, queryset):
        posts = list(queryset)
        for post in posts:
            self._harvested(post).soft_delete(request.user)
        self.message_user(request, f"{len(posts)} moved to Deleted.", messages.SUCCESS)
