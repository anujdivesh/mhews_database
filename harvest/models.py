from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from post.models import MediaContent, Post, PostContent, PostMedia
from post.tagging import auto_tag


class HarvestedPost(PostContent):
    """A post as it arrives from a source.

    It is approved on arrival when auto-tagging gives it a classification (Hazard or
    Impact). Otherwise it waits here for a person to review (see auto_approval_blocker).
    Approving copies it, with its tags and media, into the main Post table.
    Approved, rejected and deleted items stay here so the harvester never queues them again.
    Deleting moves an item to the Deleted list (DeletedPost), from where it can be restored
    or deleted permanently.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        DELETED = "deleted", "Deleted"

    harvested_at = models.DateTimeField("harvested (UTC)", auto_now_add=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_harvests"
    )
    reviewed_at = models.DateTimeField("reviewed (UTC)", null=True, blank=True)
    auto_approved = models.BooleanField(default=False, help_text="Approved automatically on arrival.")
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="deleted_harvests"
    )
    deleted_at = models.DateTimeField("deleted (UTC)", null=True, blank=True)
    post = models.OneToOneField(
        Post, on_delete=models.SET_NULL, null=True, blank=True, related_name="harvested_from",
        help_text="The approved post created from this item.",
    )

    class Meta(PostContent.Meta):
        verbose_name = "harvested post"

    @transaction.atomic
    def approve(self, user, auto=False):
        """Copy this item into Post (or refresh the copy if already approved). Returns the Post."""
        if not self.classification:
            raise ValidationError("Choose Hazard or Impact before approving.")
        values = {f: getattr(self, f) for f in self.CONTENT_FIELDS}
        values.update(harvested_at=self.harvested_at, approved_by=user, approved_at=timezone.now())
        if self.post_id:
            post = self.post
            for field, value in values.items():
                setattr(post, field, value)
            post.save()
            post.media.all().delete()
        else:
            post = Post.objects.create(**values)
        for field in self.TAG_FIELDS:
            getattr(post, field).set(getattr(self, field).all())
        PostMedia.objects.bulk_create(
            PostMedia(post=post, media_type_id=m.media_type_id, file=m.file, url=m.url, caption=m.caption)
            for m in self.media.all()
        )
        self.post = post
        self.auto_approved = auto
        self._mark(self.Status.APPROVED, user)
        return post

    @classmethod
    @transaction.atomic
    def for_post(cls, post):
        """The queue entry behind an approved post. A post made by hand in Posts gets one
        created from it, so it can be unapproved or deleted like a harvested one."""
        item = cls.objects.filter(post=post).first()
        if item:
            return item
        item = cls.objects.create(
            **{f: getattr(post, f) for f in cls.CONTENT_FIELDS},
            post=post, status=cls.Status.APPROVED, reviewed_by=post.approved_by, reviewed_at=post.approved_at,
        )
        for field in cls.TAG_FIELDS:
            getattr(item, field).set(getattr(post, field).all())
        return item

    def _take_back_post(self):
        """Copy the approved post's current content, tags and media back here (so edits
        made under Posts are kept), then delete the approved post."""
        if not self.post_id:
            return
        post = self.post
        for field in self.CONTENT_FIELDS:
            setattr(self, field, getattr(post, field))
        self.save(update_fields=self.CONTENT_FIELDS)
        for field in self.TAG_FIELDS:
            getattr(self, field).set(getattr(post, field).all())
        self.media.all().delete()
        HarvestedPostMedia.objects.bulk_create(
            HarvestedPostMedia(harvested_post=self, media_type_id=m.media_type_id, file=m.file, url=m.url, caption=m.caption)
            for m in post.media.all()
        )
        post.delete()
        self.post = None

    @transaction.atomic
    def unapprove(self):
        """Send an approved, rejected or deleted item back to pending review.
        If it was approved, its approved post is removed from Posts (edits are kept)."""
        self._take_back_post()
        self.auto_approved = False
        self.status, self.reviewed_by, self.reviewed_at = self.Status.PENDING, None, None
        self.deleted_by, self.deleted_at = None, None
        self.save(update_fields=["status", "reviewed_by", "reviewed_at", "post", "auto_approved", "deleted_by", "deleted_at"])

    def restore(self):
        """Bring a deleted item back to pending review."""
        self.unapprove()

    @transaction.atomic
    def soft_delete(self, user):
        """Move to the Deleted list. If it was approved, it is removed from Posts (edits are kept)."""
        self._take_back_post()
        self.auto_approved = False
        self.status, self.deleted_by, self.deleted_at = self.Status.DELETED, user, timezone.now()
        self.save(update_fields=["status", "post", "auto_approved", "deleted_by", "deleted_at"])

    @transaction.atomic
    def purge(self):
        """Delete permanently, with its uploaded files. A later harvest may bring it back."""
        files = [self.screenshot] + [m.file for m in self.media.all()]
        self._take_back_post()
        self.delete()
        for f in files:
            if f and f.storage.exists(f.name):
                f.storage.delete(f.name)

    def auto_approval_blocker(self):
        """Why this item cannot be approved automatically, or None if it can."""
        if not self.classification:
            return "No hazard or impact keyword found"
        return None

    def process_new(self, user=None, tag=True):
        """Run on a newly harvested post: auto-tag it, then approve it straight away
        unless auto_approval_blocker() gives a reason to leave it for a person."""
        if tag:
            auto_tag(self)
        if self.status == self.Status.PENDING and not self.auto_approval_blocker():
            self.approve(user, auto=True)

    def reject(self, user):
        self._mark(self.Status.REJECTED, user)

    def _mark(self, status, user):
        self.status, self.reviewed_by, self.reviewed_at = status, user, timezone.now()
        self.save(update_fields=["status", "reviewed_by", "reviewed_at", "post", "auto_approved"])


class HarvestedPostMedia(MediaContent):
    harvested_post = models.ForeignKey(HarvestedPost, on_delete=models.CASCADE, related_name="media")

    class Meta(MediaContent.Meta):
        verbose_name = "harvested post media"
        verbose_name_plural = "harvested post media"
        ordering = ["harvested_post", "id"]


class DeletedPost(HarvestedPost):
    """The Deleted list: harvested posts that were deleted, ready to restore or purge."""

    class Meta:
        proxy = True
        verbose_name = "deleted post"
