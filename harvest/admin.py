from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html

from post.admin import TAG_FIELDS, open_link, short_text
from post.tagging import auto_tag

from .models import DeletedPost, HarvestedPost, HarvestedPostMedia


class HarvestedPostMediaInline(admin.TabularInline):
    model = HarvestedPostMedia
    extra = 0


@admin.register(HarvestedPost)
class HarvestedPostAdmin(admin.ModelAdmin):
    list_display = ["published_at", "author", "source", short_text, "classification", "tag_summary", "waiting_reason", open_link, "delete_button"]
    list_editable = ["classification"]  # picking Hazard or Impact here and saving approves the post
    search_fields = ["text", "author", "external_id"]
    date_hierarchy = "published_at"
    list_select_related = ["source"]
    filter_horizontal = TAG_FIELDS
    readonly_fields = ["status", "auto_approved", "harvested_at", "reviewed_by", "reviewed_at", "approved_post", "raw"]
    inlines = [HarvestedPostMediaInline]
    actions = ["action_approve", "action_reject", "action_auto_tag", "action_soft_delete"]
    fieldsets = [
        (None, {"fields": ["source", "external_id", "kind", "url", "author", "published_at", "harvested_at"]}),
        ("Content", {"fields": ["classification", "media_type", "text", "screenshot"]}),
        ("Engagement", {"fields": ["likes", "comments", "shares"], "classes": ["collapse"]}),
        ("Tags", {"fields": TAG_FIELDS}),
        ("Review", {"fields": ["status", "auto_approved", "reviewed_by", "reviewed_at", "approved_post", "notes"]}),
        ("Original record", {"fields": ["raw"], "classes": ["collapse"]}),
    ]

    # The list page shows pending posts in the main (editable) table, then read-only
    # tables of approved and rejected posts underneath.
    DONE_LIMIT = 100

    def get_queryset(self, request):
        qs = super().get_queryset(request).prefetch_related("hazard_categories", "impact_categories")
        if self._is_list_page(request):
            qs = qs.filter(status=HarvestedPost.Status.PENDING)
        return qs

    @staticmethod
    def _is_list_page(request):
        match = getattr(request, "resolver_match", None)
        return bool(match) and match.url_name == "harvest_harvestedpost_changelist"

    def changelist_view(self, request, extra_context=None):
        done = (
            HarvestedPost.objects.select_related("source", "post", "reviewed_by")
            .prefetch_related("hazard_categories", "impact_categories")
            .order_by("-reviewed_at")
        )
        search = request.GET.get("q", "").strip()
        if search:
            done, _ = self.get_search_results(request, done, search)
        sections = []
        for status, title in [(HarvestedPost.Status.APPROVED, "Approved"), (HarvestedPost.Status.REJECTED, "Rejected")]:
            items = done.filter(status=status)
            total = items.count()
            if status == HarvestedPost.Status.REJECTED and not total:
                continue
            sections.append({
                "title": title, "status": status, "total": total,
                "items": items[: self.DONE_LIMIT], "limit": self.DONE_LIMIT,
            })
        extra_context = {
            **(extra_context or {}),
            "done_sections": sections,
            "deleted_count": HarvestedPost.objects.filter(status=HarvestedPost.Status.DELETED).count(),
        }
        return super().changelist_view(request, extra_context)

    # Deleting moves posts to the Deleted list instead of erasing them.
    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Hazard / impact")
    def tag_summary(self, obj):
        names = [c.name for c in obj.hazard_categories.all()] + [c.name for c in obj.impact_categories.all()]
        return ", ".join(names) or "—"

    @admin.display(description="")
    def delete_button(self, obj):
        # The pending table sits inside the admin's own form, so this submits that form to the delete URL.
        return format_html(
            '<button type="submit" class="button delete-btn" formaction="{}" '
            "onclick=\"return confirm('Move this post to Deleted? You can restore it from Deleted posts.');\">Delete</button>",
            reverse("admin:harvest_harvestedpost_move_to_deleted", args=[obj.pk]),
        )

    @admin.display(description="Why not auto-approved")
    def waiting_reason(self, obj):
        return obj.auto_approval_blocker() or "—"

    @admin.display(description="Approved post")
    def approved_post(self, obj):
        if not obj.post_id:
            return "—"
        return format_html('<a href="{}">{}</a>', reverse("admin:post_post_change", args=[obj.post_id]), obj.post)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)

        class ApproveForm(form):
            def clean(self):
                data = super().clean()
                if "_approve" in request.POST and not data.get("classification"):
                    self.add_error("classification", "Choose Hazard or Impact before approving.")
                return data

        return ApproveForm

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        obj = form.instance
        if not change:
            obj.process_new(request.user)
            return
        if "_soft_delete" in request.POST:
            obj.soft_delete(request.user)
        elif "_unapprove" in request.POST:
            obj.unapprove()
        elif "_reject" in request.POST:
            obj.reject(request.user)
        elif "_approve" in request.POST:
            obj.approve(request.user)
        elif self._picked(form, obj):
            # Choosing Hazard or Impact on a pending post approves it and moves it to posts.
            obj.approve(request.user)
            request._picked_approved = True
            self.message_user(
                request, f"“{obj}” marked {obj.get_classification_display()}, approved and moved to posts.",
                messages.SUCCESS,
            )

    @staticmethod
    def _picked(form, obj):
        return (
            "classification" in form.changed_data
            and bool(obj.classification)
            and obj.status == HarvestedPost.Status.PENDING
        )

    def response_change(self, request, obj):
        if getattr(request, "_picked_approved", False):
            return HttpResponseRedirect(reverse("admin:harvest_harvestedpost_changelist"))
        for button, verb in [("_soft_delete", "moved to Deleted"), ("_unapprove", "sent back to pending review"), ("_reject", "rejected"),
                             ("_approve", "approved and moved to posts")]:
            if button in request.POST:
                self.message_user(request, f"“{obj}” {verb}.", messages.SUCCESS)
                return HttpResponseRedirect(reverse("admin:harvest_harvestedpost_changelist"))
        return super().response_change(request, obj)

    def get_urls(self):
        return [
            path(
                "<path:object_id>/back-to-pending/",
                self.admin_site.admin_view(self.back_to_pending_view),
                name="harvest_harvestedpost_back_to_pending",
            ),
            path("bulk-done/", self.admin_site.admin_view(self.bulk_done_view), name="harvest_harvestedpost_bulk_done"),
            path(
                "<path:object_id>/move-to-deleted/",
                self.admin_site.admin_view(self.move_to_deleted_view),
                name="harvest_harvestedpost_move_to_deleted",
            ),
            *super().get_urls(),
        ]

    def back_to_pending_view(self, request, object_id):
        """Button in the Approved / Rejected tables: send one item back to pending review."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        item = get_object_or_404(HarvestedPost, pk=object_id)
        if not self.has_change_permission(request, item):
            raise PermissionDenied
        if item.status == HarvestedPost.Status.PENDING:
            self.message_user(request, f"“{item}” is already pending review.", messages.INFO)
        else:
            item.unapprove()
            self.message_user(request, f"“{item}” sent back to pending review.", messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:harvest_harvestedpost_changelist"))

    def move_to_deleted_view(self, request, object_id):
        """Delete button in the Approved / Rejected tables."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        item = get_object_or_404(HarvestedPost, pk=object_id)
        if not self.has_change_permission(request, item):
            raise PermissionDenied
        item.soft_delete(request.user)
        self.message_user(request, f"“{item}” moved to Deleted.", messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:harvest_harvestedpost_changelist"))

    def bulk_done_view(self, request):
        """Buttons above the Approved / Rejected tables: act on the ticked rows."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not self.has_change_permission(request):
            raise PermissionDenied
        op = request.POST.get("op")
        items = list(HarvestedPost.objects.filter(
            pk__in=request.POST.getlist("ids"),
            status__in=[HarvestedPost.Status.APPROVED, HarvestedPost.Status.REJECTED],
        ))
        if op not in ("delete", "unapprove") or not items:
            self.message_user(request, "Tick the posts first.", messages.WARNING)
        elif op == "delete":
            for item in items:
                item.soft_delete(request.user)
            self.message_user(request, f"{len(items)} moved to Deleted.", messages.SUCCESS)
        else:
            for item in items:
                item.unapprove()
            self.message_user(request, f"{len(items)} sent back to pending review.", messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:harvest_harvestedpost_changelist"))

    @admin.action(description="Delete selected (move to Deleted)")
    def action_soft_delete(self, request, queryset):
        items = list(queryset)
        for item in items:
            item.soft_delete(request.user)
        self.message_user(request, f"{len(items)} moved to Deleted.", messages.SUCCESS)

    @admin.action(description="Approve selected (move to posts)")
    def action_approve(self, request, queryset):
        approved, missing = 0, []
        for item in queryset:
            try:
                item.approve(request.user)
                approved += 1
            except ValidationError:
                missing.append(str(item))
        if approved:
            self.message_user(request, f"{approved} approved and moved to posts.", messages.SUCCESS)
        if missing:
            self.message_user(
                request, f"{len(missing)} not approved because Hazard or Impact is not chosen: " + "; ".join(missing),
                messages.WARNING,
            )

    @admin.action(description="Reject selected")
    def action_reject(self, request, queryset):
        for item in queryset:
            item.reject(request.user)
        self.message_user(request, f"{queryset.count()} rejected.", messages.SUCCESS)

    @admin.action(description="Auto-tag selected from keywords")
    def action_auto_tag(self, request, queryset):
        for item in queryset:
            auto_tag(item)
        self.message_user(request, f"Auto-tagged {queryset.count()} posts.", messages.SUCCESS)


@admin.register(DeletedPost)
class DeletedPostAdmin(admin.ModelAdmin):
    """The Deleted list: restore posts to pending review, or delete them permanently."""

    list_display = ["deleted_at", "published_at", "author", "source", "classification", short_text, "deleted_by", open_link, "restore_button"]
    list_display_links = ["deleted_at"]
    search_fields = ["text", "author", "external_id"]
    list_select_related = ["source", "deleted_by"]
    ordering = ["-deleted_at"]
    actions = ["action_restore"]
    fieldsets = HarvestedPostAdmin.fieldsets[:-2] + [
        ("Deleted", {"fields": ["status", "deleted_by", "deleted_at", "notes"]}),
        ("Original record", {"fields": ["raw"], "classes": ["collapse"]}),
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).filter(status=HarvestedPost.Status.DELETED)

    # View only: restore it to edit it again.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        if "delete_selected" in actions:
            func, name, _ = actions["delete_selected"]
            actions["delete_selected"] = (func, name, "Delete selected permanently")
        return actions

    def delete_model(self, request, obj):
        obj.purge()

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            obj.purge()

    @admin.display(description="")
    def restore_button(self, obj):
        # The list sits inside the admin's own form, so this submits that form to the restore URL.
        return format_html(
            '<button type="submit" class="button" formaction="{}" style="padding:4px 10px">Restore</button>',
            reverse("admin:harvest_deletedpost_restore", args=[obj.pk]),
        )

    def get_urls(self):
        return [
            path("<path:object_id>/restore/", self.admin_site.admin_view(self.restore_view), name="harvest_deletedpost_restore"),
            *super().get_urls(),
        ]

    def restore_view(self, request, object_id):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not self.has_view_permission(request) or not request.user.has_perm("harvest.change_harvestedpost"):
            raise PermissionDenied
        item = get_object_or_404(HarvestedPost, pk=object_id, status=HarvestedPost.Status.DELETED)
        item.restore()
        self.message_user(request, f"“{item}” restored to pending review.", messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:harvest_deletedpost_changelist"))

    @admin.action(description="Restore selected to pending review")
    def action_restore(self, request, queryset):
        items = list(queryset)
        for item in items:
            item.restore()
        self.message_user(request, f"{len(items)} restored to pending review.", messages.SUCCESS)
