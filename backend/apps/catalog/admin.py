from django.contrib import admin

from .models import ImportJob, Product, Tag, Variant


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["title", "brand", "workspace"]
    search_fields = ["title", "brand"]


@admin.register(Variant)
class VariantAdmin(admin.ModelAdmin):
    list_display = ["sku", "gtin", "product", "workspace"]
    search_fields = ["sku", "gtin"]


@admin.register(ImportJob)
class ImportJobAdmin(admin.ModelAdmin):
    list_display = ["id", "workspace", "status", "total", "succeeded", "failed"]
    exclude = ["file_content"]


admin.site.register(Tag)
