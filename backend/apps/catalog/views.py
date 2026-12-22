from django.conf import settings
from django.db import transaction
from django.http import StreamingHttpResponse
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.audit import services as audit
from apps.workspaces.mixins import WorkspaceScopedMixin

from . import exporter
from .models import ImportJob, Product, Tag, Variant
from .serializers import (BulkSerializer, ImportJobDetailSerializer, ImportJobSerializer, ProductSerializer,
                          VariantSerializer)
from .services import add_tags, filter_products


class ProductViewSet(WorkspaceScopedMixin, viewsets.ModelViewSet):
    queryset = Product.objects.prefetch_related("variants", "tags")
    serializer_class = ProductSerializer
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ["title", "brand", "created_at"]
    ordering = ["-id"]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def get_queryset(self):
        return filter_products(super().get_queryset(), self.request.query_params)

    @action(detail=False, methods=["get"])
    def export(self, request):
        """PR-6: CSV of the same filtered list the grid shows."""
        qs = self.filter_queryset(self.get_queryset())
        resp = StreamingHttpResponse(exporter.rows(qs), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="products.csv"'
        return resp

    @action(detail=False, methods=["post"], url_path="import")
    def import_csv(self, request):
        """PR-1: upload a CSV. Returns a job ID; read jobs/{id} for progress and per-row results."""
        f = request.FILES.get("file")
        if not f:
            raise ValidationError({"file": "Upload a CSV file."})
        if f.size > settings.MAX_IMPORT_BYTES:
            raise ValidationError({"file": "File is too large."})
        try:
            text = f.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationError({"file": "File must be UTF-8 text."})
        job = ImportJob.objects.create(workspace=request.workspace, created_by=request.user, file_content=text)
        from .tasks import import_csv_task
        transaction.on_commit(lambda: import_csv_task.delay(job.pk))
        job.refresh_from_db()
        return Response({"job_id": job.pk, "status": job.status}, status=202)

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """PR-5: bulk edit selected products."""
        ser = BulkSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        products = list(Product.objects.filter(workspace=request.workspace, pk__in=d["ids"]))
        value = d.get("value")
        act = d["action"]
        if act in ("add_tags", "remove_tags") and not (isinstance(value, list) and all(isinstance(x, str) for x in value)):
            raise ValidationError({"value": "Give a list of tag names."})
        if act == "set_brand" and not isinstance(value, str):
            raise ValidationError({"value": "Give the brand as text."})
        with transaction.atomic():
            for p in products:
                if act == "add_tags":
                    add_tags(p, value)
                elif act == "remove_tags":
                    p.tags.remove(*Tag.objects.filter(workspace=request.workspace, name__in=value))
                elif act == "set_brand":
                    p.brand = value[:200]
                    p.save(update_fields=["brand"])
            if act == "delete":
                audit.log(request.user, request.workspace, "product.bulk_deleted", after={"ids": [p.pk for p in products]})
                Product.objects.filter(pk__in=[p.pk for p in products]).delete()
        return Response({"affected": len(products)})


class VariantViewSet(WorkspaceScopedMixin, viewsets.ModelViewSet):
    queryset = Variant.objects.all()
    serializer_class = VariantSerializer


class JobViewSet(WorkspaceScopedMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """jobs/{id}: the frontend polls this to show progress."""
    queryset = ImportJob.objects.order_by("-id")

    def get_serializer_class(self):
        return ImportJobDetailSerializer if self.action == "retrieve" else ImportJobSerializer
