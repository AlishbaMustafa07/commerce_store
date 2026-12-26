from decimal import Decimal, InvalidOperation

from rest_framework import serializers, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.workspaces.mixins import WorkspaceScopedMixin
from apps.workspaces.permissions import WorkspaceRolePermission

from . import services
from .models import FxRate


class ReportView(APIView):
    permission_classes = [WorkspaceRolePermission]

    def range(self, request):
        try:
            return services.parse_range(request.query_params, request.workspace.time_zone)
        except ValueError as exc:
            raise ValidationError(str(exc))

    def group_by(self, request):
        g = request.query_params.get("group_by", "channel")
        if g not in ("channel", "sku", "date", "order"):
            raise ValidationError({"group_by": "Use channel, sku, date or order."})
        return g

    @staticmethod
    def render(rows, warnings, start, end, group_by, request, with_costs=True):
        return Response({"start": start, "end": end, "group_by": group_by, "currency": request.workspace.currency,
                         "rows": rows, "totals": services.totals(rows, with_costs), "warnings": warnings})


class SalesReport(ReportView):
    """RP-1: orders, units and sales by channel, SKU or date."""
    def get(self, request):
        start, end, tz = self.range(request)
        g = self.group_by(request)
        groups, warnings = services.collect(request.workspace, start, end, tz, request.query_params.get("channel"), g)
        return self.render(services.finish(groups, with_costs=False), warnings, start, end, g, request, with_costs=False)


class ProfitReport(ReportView):
    """RP-1 to RP-3, RP-5: profit by channel, SKU or date, in the workspace currency."""
    def get(self, request):
        start, end, tz = self.range(request)
        g = self.group_by(request)
        groups, warnings = services.collect(request.workspace, start, end, tz, request.query_params.get("channel"), g)
        rows = services.finish(groups)
        if any(r["unknown_cost_units"] for r in rows):
            warnings.append("Some items have no product cost, so their profit is overstated. Add costs to the products.")
        return self.render(rows, warnings, start, end, g, request)


class ProductsReport(ReportView):
    """RP-4."""
    def get(self, request):
        start, end, tz = self.range(request)
        try:
            days = int(request.query_params.get("slow_days", 60))
        except ValueError:
            raise ValidationError({"slow_days": "A number of days."})
        return Response(services.product_report(request.workspace, start, end, tz, slow_days=max(1, min(days, 365))))


class FxRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = FxRate
        fields = ["id", "currency", "rate"]

    def validate_currency(self, value):
        value = value.upper()
        if len(value) != 3 or not value.isalpha():
            raise serializers.ValidationError("A three-letter currency code, like EUR.")
        return value

    def validate_rate(self, value):
        if value <= 0:
            raise serializers.ValidationError("The rate must be above zero.")
        return value

    def create(self, validated):
        ws = validated["workspace"]
        if validated["currency"] == ws.currency:
            raise serializers.ValidationError({"currency": "This is the workspace currency already."})
        obj, _ = FxRate.objects.update_or_create(workspace=ws, currency=validated["currency"], defaults={"rate": validated["rate"]})
        return obj


class FxRateViewSet(WorkspaceScopedMixin, viewsets.ModelViewSet):
    """RP-5: exchange rates to the workspace currency. Posting a currency again replaces its rate."""
    queryset = FxRate.objects.order_by("currency")
    serializer_class = FxRateSerializer
