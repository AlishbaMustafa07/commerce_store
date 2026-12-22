from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from apps.catalog.views import JobViewSet, ProductViewSet, VariantViewSet
from apps.channels.views import ChannelAccountViewSet
from apps.workspaces.views import WorkspaceViewSet

router = DefaultRouter()
router.register("workspaces", WorkspaceViewSet, basename="workspace")
router.register("channels", ChannelAccountViewSet, basename="channel")
router.register("products", ProductViewSet, basename="product")
router.register("variants", VariantViewSet, basename="variant")
router.register("jobs", JobViewSet, basename="job")

urlpatterns = [
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("", include("apps.accounts.urls")),
    path("", include(router.urls)),
]
