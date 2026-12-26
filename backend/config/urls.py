from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import include, path, re_path
from django.views.static import serve
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("api/v1/", include("config.api_urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema")),
]


# One-port mode: when the frontend has been built (npm run build), Django serves it too, so the whole app is on one address.
FRONTEND_DIST = settings.BASE_DIR.parent / "frontend" / "dist"


def frontend(request, path=""):
    if path and (FRONTEND_DIST / path).is_file():
        return serve(request, path, document_root=FRONTEND_DIST)
    index = FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise Http404("Frontend is not built. Run: cd frontend && npm run build")
    return FileResponse(open(index, "rb"), content_type="text/html")


if FRONTEND_DIST.is_dir():
    urlpatterns += [re_path(r"^(?!api/|admin/|accounts/)(?P<path>.*)$", frontend)]
