from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response

from category.models import Category
from country.models import Country
from harvest.models import HarvestedPost, HarvestedPostMedia
from hazard.models import HazardCategory, HazardKeyword
from impact.models import ImpactCategory, ImpactKeyword
from media_type.models import MediaType
from post.models import Post, PostMedia
from post.tagging import auto_tag
from source.models import Source

from . import serializers as s



class PublicReadViewSet(viewsets.ModelViewSet):
    """Base for every API view: anyone can read (GET, HEAD, OPTIONS); creating,
    updating, deleting and every POST action (approve, reject, unapprove, restore,
    bulk) need a token or an admin login. Set here explicitly, not only in settings,
    so a settings change cannot open up writes."""

    permission_classes = [IsAuthenticatedOrReadOnly]


class CategoryViewSet(PublicReadViewSet):
    queryset = Category.objects.all()
    serializer_class = s.CategorySerializer


class CountryViewSet(PublicReadViewSet):
    queryset = Country.objects.all()
    serializer_class = s.CountrySerializer


class SourceViewSet(PublicReadViewSet):
    queryset = Source.objects.all()
    serializer_class = s.SourceSerializer


class MediaTypeViewSet(PublicReadViewSet):
    queryset = MediaType.objects.all()
    serializer_class = s.MediaTypeSerializer


class HazardCategoryViewSet(PublicReadViewSet):
    queryset = HazardCategory.objects.prefetch_related("keywords")
    serializer_class = s.HazardCategorySerializer


class HazardKeywordViewSet(PublicReadViewSet):
    queryset = HazardKeyword.objects.all()
    serializer_class = s.HazardKeywordSerializer


class ImpactCategoryViewSet(PublicReadViewSet):
    queryset = ImpactCategory.objects.prefetch_related("keywords")
    serializer_class = s.ImpactCategorySerializer


class ImpactKeywordViewSet(PublicReadViewSet):
    queryset = ImpactKeyword.objects.all()
    serializer_class = s.ImpactKeywordSerializer


class PostViewSet(PublicReadViewSet):
    """Approved posts."""

    queryset = Post.objects.prefetch_related("media", *s.TAG_FIELDS)
    serializer_class = s.PostSerializer

    @action(detail=True, methods=["post"])
    def unapprove(self, request, pk=None):
        """Remove this post from Posts and send it back to the review queue."""
        harvested = HarvestedPost.for_post(self.get_object())
        harvested.unapprove()
        return Response(s.HarvestedPostSerializer(harvested, context={"request": request}).data)

    def perform_destroy(self, instance):
        """DELETE moves the post to the Deleted list (see /api/harvested-posts/?status=deleted)."""
        HarvestedPost.for_post(instance).soft_delete(self.request.user)


class PostMediaViewSet(PublicReadViewSet):
    queryset = PostMedia.objects.all()
    serializer_class = s.PostMediaSerializer


class HarvestedPostViewSet(PublicReadViewSet):
    """Harvested posts. The list leaves out deleted ones; filter with
    ?status=pending|approved|rejected|deleted. DELETE moves a post to Deleted;
    DELETE ?permanent=true on a deleted post erases it."""

    queryset = HarvestedPost.objects.prefetch_related("media", *s.TAG_FIELDS)
    serializer_class = s.HarvestedPostSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        status_param = self.request.query_params.get("status")
        if status_param:
            return qs.filter(status=status_param)
        if self.action == "list":
            return qs.exclude(status=HarvestedPost.Status.DELETED)
        return qs

    def perform_destroy(self, instance):
        if self.request.query_params.get("permanent") == "true":
            if instance.status != HarvestedPost.Status.DELETED:
                raise ValidationError({"detail": "Delete it first (moves it to Deleted), then delete it permanently."})
            instance.purge()
        else:
            instance.soft_delete(self.request.user)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        """Bring a deleted post back to pending review."""
        item = self.get_object()
        if item.status != HarvestedPost.Status.DELETED:
            return Response({"detail": "Only deleted posts can be restored."}, status=status.HTTP_400_BAD_REQUEST)
        item.restore()
        return Response(self.get_serializer(item).data)

    def perform_create(self, serializer):
        item = serializer.save()
        item.process_new(self.request.user, tag=serializer.validated_data.get("auto_tag", True))

    def perform_update(self, serializer):
        was_pending = serializer.instance.status == HarvestedPost.Status.PENDING
        item = serializer.save()
        if serializer.validated_data.get("auto_tag", False):
            auto_tag(item)
        # A screenshot uploaded after the post was auto-approved goes to the approved post too.
        if item.post_id and "screenshot" in serializer.validated_data:
            item.post.screenshot = item.screenshot
            item.post.save(update_fields=["screenshot"])
        # Choosing Hazard or Impact on a pending post approves it and moves it to posts.
        if was_pending and serializer.validated_data.get("classification"):
            item.approve(self.request.user)

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """Send many posts at once. Body: a list of posts. Ones already harvested are skipped.
        Posts whose classification is detected are approved straight away."""
        if not isinstance(request.data, list):
            return Response({"detail": "Send a JSON list of posts."}, status=status.HTTP_400_BAD_REQUEST)
        created, existing, errors = [], 0, []
        for i, data in enumerate(request.data):
            source, external_id = data.get("source"), data.get("external_id")
            if external_id and HarvestedPost.objects.filter(source=source, external_id=external_id).exists():
                existing += 1
                continue
            serializer = self.get_serializer(data=data)
            if not serializer.is_valid():
                errors.append({"index": i, "external_id": external_id, "errors": serializer.errors})
                continue
            with transaction.atomic():
                self.perform_create(serializer)
            item = serializer.instance
            created.append({"id": item.id, "external_id": external_id, "status": item.status,
                            "classification": item.classification, "post": item.post_id})
        return Response(
            {"queued": len(created), "already_harvested": existing, "failed": len(errors),
             "created": created, "errors": errors},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """Copy this item into the approved posts and return the approved post."""
        try:
            post = self.get_object().approve(request.user)
        except DjangoValidationError as e:
            return Response({"classification": e.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(s.PostSerializer(post, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def unapprove(self, request, pk=None):
        """Send an approved or rejected item back to pending review (its approved post is removed)."""
        item = self.get_object()
        item.unapprove()
        return Response(self.get_serializer(item).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        item = self.get_object()
        item.reject(request.user)
        return Response(self.get_serializer(item).data)


class HarvestedPostMediaViewSet(PublicReadViewSet):
    queryset = HarvestedPostMedia.objects.all()
    serializer_class = s.HarvestedPostMediaSerializer
