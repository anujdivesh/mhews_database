from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("categories", views.CategoryViewSet)
router.register("countries", views.CountryViewSet)
router.register("sources", views.SourceViewSet)
router.register("media-types", views.MediaTypeViewSet)
router.register("hazard-categories", views.HazardCategoryViewSet)
router.register("hazard-keywords", views.HazardKeywordViewSet)
router.register("impact-categories", views.ImpactCategoryViewSet)
router.register("impact-keywords", views.ImpactKeywordViewSet)
router.register("posts", views.PostViewSet)
router.register("post-media", views.PostMediaViewSet)
router.register("harvested-posts", views.HarvestedPostViewSet)
router.register("harvested-post-media", views.HarvestedPostMediaViewSet)

urlpatterns = [
    path("", include(router.urls)),
    path("token/", obtain_auth_token, name="api-token"),
    path("auth/", include("rest_framework.urls")),
]
