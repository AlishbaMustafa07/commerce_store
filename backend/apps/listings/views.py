from django.db import transaction
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.audit import services as audit
from apps.catalog.itemjobs import new_job
from apps.catalog.models import Product
from apps.channels.models import ChannelAccount
from apps.workspaces.mixins import WorkspaceScopedMixin
from connectors import get_connector
from connectors.http import ChannelError

from . import actions, transfer
from .models import Listing, ListingStatus
from .tasks import bulk_task, transfer_task
from .serializers import ListingSerializer
from .validation import local_problems

MAX_BULK = 1000
MAX_PREVIEW = 200


class ListingViewSet(WorkspaceScopedMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                     mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Listing.objects.select_related("channel_account", "product").prefetch_related("variants__variant")
    serializer_class = ListingSerializer
    throttle_scope = None  # set per action (bulk, transfer)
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
        before = dict(serializer.instance.content or {})
        listing = serializer.save()
        audit.log(self.request.user, self.request.workspace, "listing.update", listing, before=before, after=listing.content)

    def perform_create(self, serializer):
        listing = serializer.save(workspace=self.request.workspace)
        audit.log(self.request.user, self.request.workspace, "listing.create", listing, after=listing.content)

    @action(detail=True, methods=["get"])
    def why(self, request, pk=None):
        """Why isn't this listing live? The real reason, in plain words, and what to do."""
        from .diagnosis import diagnose
        return Response(diagnose(self.get_object()))

    @action(detail=True, methods=["get"])
    def photos(self, request, pk=None):
        """Photo check against this channel's picture rules. Review only."""
        from .photos import check_images
        listing = self.get_object()
        urls = (listing.content or {}).get("images") or listing.product.images or []
        return Response(check_images(listing.channel_account.channel, urls))

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """AG-4: every change, approval and publish of this listing, with who did it."""
        from .approvals import listing_history
        return Response(listing_history(request, self.get_object()))

    @action(detail=True, methods=["post"])
    def validate(self, request, pk=None):
        """Every problem at once, before anything is sent (LI-6)."""
        listing = self.get_object()
        problems = local_problems(listing)
        if not problems:
            try:
                problems = get_connector(listing.channel_account.channel)(listing.channel_account).remote_problems(listing)
            except ChannelError as exc:
                problems = [f"Could not check with the channel: {exc}"]
        return Response({"ok": not problems, "problems": problems})

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        """Publish, or relist an ended listing. The work runs in the background; poll the listing."""
        listing = self.get_object()
        actions.start_publish(listing)
        audit.log(request.user, request.workspace, "listing.publish", listing)
        listing.refresh_from_db()
        return Response(self.get_serializer(listing).data, status=202)

    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        listing = self.get_object()
        actions.start_end(listing)
        listing.auto_relist = False  # ending it by hand means it should stay ended
        listing.save(update_fields=["auto_relist"])
        audit.log(request.user, request.workspace, "listing.end", listing)
        return Response(status=202)

    @staticmethod
    def _ids(value, field, limit=MAX_BULK):
        if not isinstance(value, list) or not value or len(value) > limit or not all(isinstance(i, int) and not isinstance(i, bool) for i in value):
            raise ValidationError({field: f"A list of 1 to {limit} IDs."})
        return list(dict.fromkeys(value))

    @action(detail=False, methods=["post"], throttle_classes=[ScopedRateThrottle], throttle_scope="bulk")
    def bulk(self, request):
        """LI-8: publish, update, end or relist many listings. Returns a job ID; jobs/{id} has a result for every listing."""
        action_name = request.data.get("action")
        if action_name not in actions.ACTIONS:
            raise ValidationError({"action": "Use publish, update, end or relist."})
        ids = self._ids(request.data.get("ids"), "ids")
        job = new_job(request.workspace, request.user, f"bulk_{action_name}")
        transaction.on_commit(lambda: bulk_task.delay(job.pk, action_name, ids))
        audit.log(request.user, request.workspace, f"listing.bulk_{action_name}", after={"count": len(ids)})
        return Response({"job_id": job.pk, "total": len(ids)}, status=202)

    @action(detail=False, methods=["post"], throttle_classes=[ScopedRateThrottle], throttle_scope="bulk")
    def transfer(self, request):
        """LI-7: copy listings (or products) to another channel. With preview=true nothing is created and each item shows
        what it would look like and what is missing. Otherwise returns a job ID."""
        target = ChannelAccount.objects.filter(pk=request.data.get("target_account"), workspace=request.workspace).first() \
            if str(request.data.get("target_account", "")).isdigit() else None
        if target is None:
            raise ValidationError({"target_account": "Choose a channel in this workspace."})
        transfer.check_target(target)
        preview, publish = request.data.get("preview") is True, request.data.get("publish") is True
        limit = MAX_PREVIEW if preview else MAX_BULK
        pairs = []
        if request.data.get("listings") is not None:
            ids = self._ids(request.data["listings"], "listings", limit)
            sources = {l.pk: l for l in Listing.objects.filter(workspace=request.workspace, pk__in=ids).prefetch_related("variants")}
            if len(sources) != len(ids):
                raise ValidationError({"listings": "Some listings were not found in this workspace."})
            if any(l.channel_account_id == target.pk for l in sources.values()):
                raise ValidationError({"target_account": "Choose a different channel than the one the listings are on."})
            pairs = [(sources[i].product_id, i) for i in ids]
        elif request.data.get("products") is not None:
            ids = self._ids(request.data["products"], "products", limit)
            pairs = [(i, None) for i in ids]
        else:
            raise ValidationError({"listings": "Send listings or products to copy."})
        if preview:
            products = {p.pk: p for p in Product.objects.filter(workspace=request.workspace, pk__in=[p for p, _ in pairs]).prefetch_related("variants")}
            sources = {l.pk: l for l in Listing.objects.filter(workspace=request.workspace, pk__in=[s for _, s in pairs if s]).prefetch_related("variants")}
            items = [transfer.preview_item(products[p], sources.get(s), target, request.workspace) if p in products
                     else {"product": p, "title": "", "status": "skip", "problems": ["Product not found."], "flags": []} for p, s in pairs]
            return Response({"items": items, "summary": {k: sum(1 for i in items if i["status"] == k) for k in ("ready", "needs_work", "skip")}})
        job = new_job(request.workspace, request.user, "transfer")
        transaction.on_commit(lambda: transfer_task.delay(job.pk, [list(p) for p in pairs], target.pk, publish))
        audit.log(request.user, request.workspace, "listing.transfer", target, after={"count": len(pairs), "publish": publish})
        return Response({"job_id": job.pk, "total": len(pairs)}, status=202)
