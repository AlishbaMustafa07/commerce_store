import secrets

from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.audit import services as audit
from apps.channels.models import ConnectionStatus
from apps.workspaces.mixins import WorkspaceScopedMixin
from connectors import get_connector
from connectors.http import ChannelError
from sync.engine import enqueue

from .models import Listing, ListingStatus
from .serializers import ListingSerializer
from .validation import ebay_problems


class ListingViewSet(WorkspaceScopedMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                     mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Listing.objects.select_related("channel_account", "product").prefetch_related("variants__variant")
    serializer_class = ListingSerializer
    filter_backends = [filters.OrderingFilter]
    ordering = ["-id"]

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get("channel_account"):
            qs = qs.filter(channel_account_id=p["channel_account"])
        if p.get("product"):
            qs = qs.filter(product_id=p["product"])
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        return qs

    def perform_update(self, serializer):
        if serializer.instance.status == ListingStatus.PUBLISHING:
            raise ValidationError("This listing is being published. Try again in a moment.")
        serializer.save()

    def _ready_account(self, listing):
        if listing.channel_account.status != ConnectionStatus.CONNECTED:
            raise ValidationError("Reconnect this channel first.")

    @action(detail=True, methods=["post"])
    def validate(self, request, pk=None):
        """Every problem at once, before anything is sent (LI-6)."""
        listing = self.get_object()
        problems = ebay_problems(listing)
        if not problems:
            try:
                c = listing.content
                required = [a["name"] for a in get_connector("ebay")(listing.channel_account).category_aspects(c["category_id"]) if a["required"]]
                have = {k for k, v in (c.get("aspects") or {}).items() if any(str(x).strip() for x in (v if isinstance(v, list) else [v]))}
                option_map = c.get("option_aspects") or {}
                have |= {option_map.get(n, n) for lv in listing.variants.select_related("variant") for n in (lv.variant.options or {})}
                problems = [f"Item specific required: {n}" for n in required if n not in have]
            except ChannelError as exc:
                problems = [f"Could not check item specifics: {exc}"]
        return Response({"ok": not problems, "problems": problems})

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        """Publish, or relist an ended listing. The work runs in the background; poll the listing."""
        listing = self.get_object()
        self._ready_account(listing)
        if listing.status in (ListingStatus.PUBLISHING, ListingStatus.LIVE):
            raise ValidationError("This listing is already live or being published.")
        problems = ebay_problems(listing)
        if problems:
            raise ValidationError({"problems": problems})
        listing.status, listing.errors = ListingStatus.PUBLISHING, []
        listing.save(update_fields=["status", "errors"])
        enqueue(listing.channel_account, "publish", f"publish:{listing.pk}:{secrets.token_hex(4)}", {"listing_id": listing.pk})
        audit.log(request.user, request.workspace, "listing.publish", listing)
        listing.refresh_from_db()
        return Response(self.get_serializer(listing).data, status=202)

    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        listing = self.get_object()
        self._ready_account(listing)
        if listing.status != ListingStatus.LIVE:
            raise ValidationError("Only a live listing can be ended.")
        enqueue(listing.channel_account, "end_listing", f"end:{listing.pk}:{secrets.token_hex(4)}", {"listing_id": listing.pk})
        audit.log(request.user, request.workspace, "listing.end", listing)
        return Response(status=202)
