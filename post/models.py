from django.conf import settings
from django.db import models

from category.models import Category
from country.models import Country
from hazard.models import HazardCategory, HazardKeyword
from impact.models import ImpactCategory, ImpactKeyword
from media_type.models import MediaType
from source.models import Source


class PostContent(models.Model):
    """Fields shared by a harvested post (in review) and an approved post."""

    class Classification(models.TextChoices):
        HAZARD = "hazard", "Hazard"
        IMPACT = "impact", "Impact"

    class Kind(models.TextChoices):
        POST = "post", "Post"
        COMMENT = "comment", "Comment"

    # Where it came from
    source = models.ForeignKey(Source, on_delete=models.PROTECT, related_name="%(class)ss")
    external_id = models.CharField(
        max_length=255, null=True, blank=True,
        help_text="The item's id at the source (Sprout guid for Facebook). Stops the same post being stored twice.",
    )
    url = models.URLField(max_length=1000, blank=True)
    author = models.CharField(max_length=255, blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.POST)
    classification = models.CharField(
        max_length=10, choices=Classification.choices, blank=True, db_index=True,
        help_text="Is this post about a hazard or an impact? Required before approval.",
    )

    # What it says
    media_type = models.ForeignKey(
        MediaType, on_delete=models.PROTECT, related_name="%(class)ss",
        help_text="The post's main format. Facebook posts are Text; other sources may be Image or Video.",
    )
    text = models.TextField(blank=True)
    screenshot = models.FileField(upload_to="screenshots/%Y/%m/", blank=True, help_text="Picture of the post as it appeared.")
    published_at = models.DateTimeField("published (UTC)", help_text="When the source published it, in UTC.")

    # Engagement at harvest time (blank where the source has none)
    likes = models.PositiveIntegerField(null=True, blank=True)
    comments = models.PositiveIntegerField(null=True, blank=True)
    shares = models.PositiveIntegerField(null=True, blank=True)

    # Tags
    countries = models.ManyToManyField(Country, blank=True, related_name="%(class)ss")
    categories = models.ManyToManyField(
        Category, blank=True, related_name="%(class)ss", help_text="Alert, Warning, Forecast..."
    )
    hazard_categories = models.ManyToManyField(HazardCategory, blank=True, related_name="%(class)ss")
    hazard_keywords = models.ManyToManyField(HazardKeyword, blank=True, related_name="%(class)ss")
    impact_categories = models.ManyToManyField(ImpactCategory, blank=True, related_name="%(class)ss")
    impact_keywords = models.ManyToManyField(ImpactKeyword, blank=True, related_name="%(class)ss")

    notes = models.TextField(blank=True)
    raw = models.JSONField(null=True, blank=True, help_text="The original record from the source, unchanged.")

    TAG_FIELDS = ["countries", "categories", "hazard_categories", "hazard_keywords", "impact_categories", "impact_keywords"]
    CONTENT_FIELDS = [
        "source", "external_id", "url", "author", "kind", "media_type", "text", "screenshot",
        "published_at", "likes", "comments", "shares", "notes", "raw", "classification",
    ]

    class Meta:
        abstract = True
        ordering = ["-published_at"]
        constraints = [
            models.UniqueConstraint(fields=["source", "external_id"], name="%(app_label)s_%(class)s_unique_per_source"),
        ]
        indexes = [models.Index(fields=["published_at"], name="%(class)s_pub_idx")]

    def __str__(self):
        text = (self.text or "").strip()
        first = text.splitlines()[0] if text else "(no text)"
        return f"{self.published_at:%Y-%m-%d} {self.author}: {first[:60]}"


class MediaContent(models.Model):
    """An image or video attached to a post, stored as an uploaded file or a link."""

    media_type = models.ForeignKey(MediaType, on_delete=models.PROTECT, related_name="%(class)ss")
    file = models.FileField(upload_to="post_media/%Y/%m/", blank=True)
    url = models.URLField(max_length=1000, blank=True)
    caption = models.CharField(max_length=500, blank=True)

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(
                condition=~(models.Q(file="") & models.Q(url="")),
                name="%(app_label)s_%(class)s_has_file_or_url",
            )
        ]

    def __str__(self):
        return f"{self.media_type} {self.url or self.file.name}"


class Post(PostContent):
    """An approved post: reviewed, tagged and accepted into the database."""

    classification = models.CharField(
        max_length=10, choices=PostContent.Classification.choices, db_index=True,
        help_text="Is this post about a hazard or an impact?",
    )
    harvested_at = models.DateTimeField("harvested (UTC)", null=True, blank=True, help_text="When it was first harvested.")
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="approved_posts"
    )
    approved_at = models.DateTimeField("approved (UTC)", null=True, blank=True)

    class Meta(PostContent.Meta):
        pass


class PostMedia(MediaContent):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="media")

    class Meta(MediaContent.Meta):
        verbose_name = "post media"
        verbose_name_plural = "post media"
        ordering = ["post", "id"]
