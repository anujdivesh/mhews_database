from rest_framework import serializers

from category.models import Category
from country.models import Country
from hazard.models import HazardCategory, HazardKeyword
from impact.models import ImpactCategory, ImpactKeyword
from harvest.models import HarvestedPost, HarvestedPostMedia
from media_type.models import MediaType
from post.models import Post, PostMedia
from source.models import Source


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]


class CountrySerializer(serializers.ModelSerializer):
    class Meta:
        model = Country
        fields = [
            "id", "short_name", "long_name",
            "west_bound_longitude", "east_bound_longitude",
            "south_bound_latitude", "north_bound_latitude", "crs",
        ]


class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ["id", "name"]


class MediaTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = MediaType
        fields = ["id", "name", "code"]


class HazardKeywordSerializer(serializers.ModelSerializer):
    class Meta:
        model = HazardKeyword
        fields = ["id", "keyword", "hazard_category"]


class HazardCategorySerializer(serializers.ModelSerializer):
    keywords = serializers.SlugRelatedField(many=True, read_only=True, slug_field="keyword")

    class Meta:
        model = HazardCategory
        fields = ["id", "name", "priority", "keywords"]


class ImpactKeywordSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImpactKeyword
        fields = ["id", "keyword", "impact_category"]


class ImpactCategorySerializer(serializers.ModelSerializer):
    keywords = serializers.SlugRelatedField(many=True, read_only=True, slug_field="keyword")

    class Meta:
        model = ImpactCategory
        fields = ["id", "name", "keywords"]


TAG_FIELDS = ["countries", "categories", "hazard_categories", "hazard_keywords", "impact_categories", "impact_keywords"]
CONTENT_FIELDS = [
    "id", "source", "external_id", "url", "author", "kind", "classification", "media_type", "text", "screenshot",
    "published_at", "harvested_at", "likes", "comments", "shares", *TAG_FIELDS, "notes", "raw",
]


def _require_file_or_url(serializer, attrs):
    file = attrs.get("file", getattr(serializer.instance, "file", None))
    url = attrs.get("url", getattr(serializer.instance, "url", ""))
    if not file and not url:
        raise serializers.ValidationError("Give a file or a url.")
    return attrs


class PostMediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = PostMedia
        fields = ["id", "post", "media_type", "file", "url", "caption"]

    def validate(self, attrs):
        return _require_file_or_url(self, attrs)


class PostSerializer(serializers.ModelSerializer):
    """An approved post."""

    media = PostMediaSerializer(many=True, read_only=True)

    class Meta:
        model = Post
        fields = [*CONTENT_FIELDS, "approved_by", "approved_at", "media"]
        read_only_fields = ["harvested_at", "approved_by", "approved_at"]


class HarvestedPostMediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = HarvestedPostMedia
        fields = ["id", "harvested_post", "media_type", "file", "url", "caption"]

    def validate(self, attrs):
        return _require_file_or_url(self, attrs)


class NestedMediaSerializer(serializers.ModelSerializer):
    """Media sent along with a harvested post (links only)."""

    class Meta:
        model = HarvestedPostMedia
        fields = ["media_type", "url", "caption"]
        extra_kwargs = {"url": {"required": True, "allow_blank": False}}


class HarvestedPostSerializer(serializers.ModelSerializer):
    """A post waiting for review. Send media links in "media" when creating."""

    media = NestedMediaSerializer(many=True, required=False)
    auto_tag = serializers.BooleanField(
        write_only=True, required=False, default=True,
        help_text="Tag the post from its text after saving (default true).",
    )

    class Meta:
        model = HarvestedPost
        fields = [*CONTENT_FIELDS, "status", "auto_approved", "reviewed_by", "reviewed_at",
                  "deleted_by", "deleted_at", "post", "media", "auto_tag"]
        read_only_fields = ["harvested_at", "status", "auto_approved", "reviewed_by", "reviewed_at",
                            "deleted_by", "deleted_at", "post"]

    def create(self, validated_data):
        validated_data.pop("auto_tag", None)
        media = validated_data.pop("media", [])
        item = super().create(validated_data)
        HarvestedPostMedia.objects.bulk_create(HarvestedPostMedia(harvested_post=item, **m) for m in media)
        return item

    def update(self, instance, validated_data):
        validated_data.pop("auto_tag", None)
        validated_data.pop("media", None)  # edit media through /api/harvested-post-media/
        return super().update(instance, validated_data)
