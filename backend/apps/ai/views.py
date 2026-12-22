import re
from urllib.parse import urlparse

from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.catalog.models import Product
from apps.channels.models import ChannelAccount
from apps.listings.models import Listing
from apps.workspaces.models import Role
from apps.workspaces.permissions import EDIT_ROLES, WorkspaceRolePermission

from . import services
from .services import AIError

MAX_IMAGES = 4


class AIView(APIView):
    """Writers can use the AI tools too. They only ever return proposals: saving one is a normal listing edit."""
    permission_classes = [WorkspaceRolePermission]
    write_roles = EDIT_ROLES | {Role.WRITER}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai"

    def get_object(self, model, pk, label):
        obj = model.objects.filter(pk=pk, workspace=self.request.workspace).first() if str(pk).isdigit() else None
        if obj is None:
            raise ValidationError({label: "Not found in this workspace."})
        return obj

    def run(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except AIError as exc:
            return Response({"detail": str(exc)}, status=exc.status)


def _current(listing=None, product=None):
    c = (listing.content if listing else {}) or {}
    return {"title": c.get("title") or (product.title if product else ""), "description": c.get("description") or (product.description if product else ""),
            "bullets": c.get("bullets") or (product.bullets if product else []), "attributes": c.get("attributes") or c.get("aspects") or {}}


def _image_urls(request, product):
    urls = []
    if request.data.get("photo_url"):
        urls.append(request.data["photo_url"])
    if request.data.get("use_images"):
        urls += [u for u in product.images if isinstance(u, str)]
    urls = list(dict.fromkeys(urls))[:MAX_IMAGES]
    for u in urls:
        p = urlparse(u) if isinstance(u, str) else None
        if not p or p.scheme != "https" or not p.netloc or len(u) > 2000:
            raise ValidationError({"photo_url": "Photos must be public https addresses."})
    return urls


class GenerateView(AIView):
    def post(self, request):
        listing = self.get_object(Listing, request.data.get("listing"), "listing") if request.data.get("listing") else None
        if listing:
            product, account = listing.product, listing.channel_account
        else:
            product = self.get_object(Product, request.data.get("product"), "product")
            account = self.get_object(ChannelAccount, request.data.get("channel_account"), "channel_account")
        notes = request.data.get("notes") or ""
        language = request.data.get("language") or "English"
        if not isinstance(notes, str) or len(notes) > 4000:
            raise ValidationError({"notes": "Up to 4000 characters."})
        if not isinstance(language, str) or not re.fullmatch(r"[A-Za-z][A-Za-z \-()]{1,39}", language):
            raise ValidationError({"language": "A language name such as German."})
        images = _image_urls(request, product)
        result = self.run(services.generate, request.workspace, product, account.channel, notes=notes, images=images, language=language)
        if isinstance(result, Response):
            return result
        audit.log(request.user, request.workspace, "ai.generate", product)
        return Response({**result, "current": _current(listing, product), "usage": services.usage_for(request.workspace)})


class ScoreView(AIView):
    def post(self, request):
        listing = self.get_object(Listing, request.data.get("listing"), "listing")
        content = {**_current(listing, listing.product), "brand": (listing.content or {}).get("brand") or listing.product.brand}
        result = self.run(services.score, request.workspace, listing.channel_account.channel, content)
        if isinstance(result, Response):
            return result
        return Response({**result, "usage": services.usage_for(request.workspace)})


class TranslateView(AIView):
    def post(self, request):
        listing = self.get_object(Listing, request.data.get("listing"), "listing")
        target = request.data.get("target_language") or ""
        if not isinstance(target, str) or not re.fullmatch(r"[A-Za-z][A-Za-z \-()]{1,39}", target):
            raise ValidationError({"target_language": "A language name such as German."})
        result = self.run(services.translate, request.workspace, listing.channel_account.channel, _current(listing, listing.product), target)
        if isinstance(result, Response):
            return result
        audit.log(request.user, request.workspace, "ai.translate", listing)
        return Response({**result, "current": _current(listing, listing.product), "usage": services.usage_for(request.workspace)})


class UsageView(APIView):
    permission_classes = [WorkspaceRolePermission]

    def get(self, request):
        return Response(services.usage_for(request.workspace))
