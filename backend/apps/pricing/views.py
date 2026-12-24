from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.catalog.itemjobs import new_job
from apps.workspaces.mixins import WorkspaceScopedMixin
from apps.workspaces.permissions import WorkspaceRolePermission

from .models import PriceChange, PriceRule, RepricerSetting
from .serializers import PriceChangeSerializer, PriceRuleSerializer


class PriceRuleViewSet(WorkspaceScopedMixin, viewsets.ModelViewSet):
    queryset = PriceRule.objects.select_related("channel_account", "variant")
    serializer_class = PriceRuleSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("channel_account"):
            qs = qs.filter(channel_account_id=self.request.query_params["channel_account"])
        return qs.order_by("channel_account_id", "variant_id")

    def perform_create(self, serializer):
        rule = serializer.save(workspace=self.request.workspace)
        audit.log(self.request.user, self.request.workspace, "price_rule.create", rule)

    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        """Reprice everything this rule covers from the master prices. Returns a job ID (jobs/{id})."""
        rule = self.get_object()
        job = new_job(request.workspace, request.user, "price_rule")
        from .tasks import apply_rule_task
        transaction.on_commit(lambda: apply_rule_task.delay(job.pk, rule.pk))
        audit.log(request.user, request.workspace, "price_rule.apply", rule)
        return Response({"job_id": job.pk}, status=202)


class PriceChangeViewSet(WorkspaceScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """PC-7: the log of every price change."""
    queryset = PriceChange.objects.select_related("variant", "channel_account", "user")
    serializer_class = PriceChangeSerializer
    filter_backends = [filters.OrderingFilter]
    ordering = ["-id"]

    def get_queryset(self):
        qs, p = super().get_queryset(), self.request.query_params
        for key, field in (("channel_account", "channel_account_id"), ("variant", "variant_id"), ("source", "source")):
            if p.get(key):
                qs = qs.filter(**{field: p[key]})
        return qs


class RepricerPauseView(APIView):
    """PC-7: one switch for all repricing in the workspace. GET shows it; POST {"paused": true|false} changes it."""
    permission_classes = [WorkspaceRolePermission]

    @staticmethod
    def _state(ws):
        s = RepricerSetting.objects.filter(workspace=ws).first()
        return {"paused": bool(s and s.paused), "paused_at": s.paused_at if s else None}

    def get(self, request):
        return Response(self._state(request.workspace))

    def post(self, request):
        paused = request.data.get("paused", True)
        if not isinstance(paused, bool):
            raise ValidationError({"paused": "true or false."})
        s, _ = RepricerSetting.objects.get_or_create(workspace=request.workspace)
        s.paused, s.paused_by, s.paused_at = paused, request.user, timezone.now() if paused else None
        s.save()
        audit.log(request.user, request.workspace, "repricer.pause" if paused else "repricer.resume")
        return Response(self._state(request.workspace))


class PriceImportView(APIView):
    """PC-8: CSV of cost, price, minimum and maximum per SKU. Returns a job ID (jobs/{id}) with a result for each row."""
    permission_classes = [WorkspaceRolePermission]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "bulk"

    def post(self, request):
        f = request.FILES.get("file")
        if not f:
            raise ValidationError({"file": "Upload a CSV file."})
        if f.size > settings.MAX_IMPORT_BYTES:
            raise ValidationError({"file": "File is too large."})
        try:
            text = f.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationError({"file": "File must be UTF-8 text."})
        job = new_job(request.workspace, request.user, "price_import")
        from .tasks import price_import_task
        transaction.on_commit(lambda: price_import_task.delay(job.pk, text))
        return Response({"job_id": job.pk}, status=202)


class BuyBoxView(APIView):
    """Buy Box monitor: how many of our Amazon offers hold the Buy Box, and which ones lost it (newest loss first)."""
    permission_classes = [WorkspaceRolePermission]

    def get(self, request):
        from .models import BuyBoxState
        rows = BuyBoxState.objects.filter(workspace=request.workspace)
        count = lambda st: rows.filter(state=st).count()
        won, lost, none = count("won"), count("lost"), count("none")
        checked = won + lost + none
        items = rows.exclude(state="won").select_related("listing_variant__variant", "listing_variant__listing__product").order_by("-lost_since")[:50]
        return Response({
            "checked": checked, "won": won, "lost": lost, "none": none,
            "win_rate": round(100 * won / checked, 1) if checked else None,
            "last_checked": rows.order_by("-checked_at").values_list("checked_at", flat=True).first(),
            "items": [{"sku": r.listing_variant.channel_sku or r.listing_variant.variant.sku,
                       "title": (r.listing_variant.listing.content or {}).get("title") or r.listing_variant.listing.product.title,
                       "state": r.state, "my_price": r.my_price, "box_price": r.box_price, "lowest_price": r.lowest_price,
                       "offers": r.offers, "lost_since": r.lost_since} for r in items]})
