from django.db.models import Q

from .models import Tag


def set_tags(product, names):
    tags = []
    for name in dict.fromkeys(n.strip() for n in names if n and n.strip()):
        tags.append(Tag.objects.get_or_create(workspace=product.workspace, name=name[:100])[0])
    product.tags.set(tags)


def add_tags(product, names):
    for name in names:
        name = name.strip()[:100]
        if name:
            product.tags.add(Tag.objects.get_or_create(workspace=product.workspace, name=name)[0])


def filter_products(qs, params):
    """Shared by the grid and the CSV export, so an export matches what the user sees."""
    if params.get("brand"):
        qs = qs.filter(brand__iexact=params["brand"])
    if params.get("tag"):
        qs = qs.filter(tags__name=params["tag"])
    if params.get("q"):
        q = params["q"]
        qs = qs.filter(Q(title__icontains=q) | Q(variants__sku__icontains=q) | Q(variants__gtin__icontains=q))
    return qs.distinct()
