from django.db import models

from apps.workspaces.models import Workspace


class Product(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="products")
    title = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    bullets = models.JSONField(default=list, blank=True)
    brand = models.CharField(max_length=200, blank=True)
    images = models.JSONField(default=list, blank=True)
    attributes = models.JSONField(default=dict, blank=True)
    tags = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Variant(models.Model):
    """The master variant (one SKU) is the centre: listings, stock and order lines point here."""
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="variants")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    sku = models.CharField(max_length=100)
    gtin = models.CharField(max_length=20, blank=True)
    options = models.JSONField(default=dict, blank=True)  # {"Colour": "Red", "Size": "M"}
    cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    weight = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    dimensions = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "sku"], name="uniq_sku_per_workspace")]
