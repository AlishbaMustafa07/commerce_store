import csv

BASE_COLUMNS = ["group", "sku", "title", "description", "brand", "gtin", "cost", "price", "weight", "bullets", "tags", "images"]


def safe(value):
    """Stop spreadsheets from running text that starts with =, +, - or @ as a formula."""
    value = "" if value is None else str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@") else value


class Echo:
    def write(self, value):
        return value


CHUNK = 500  # products loaded at a time, so a 50,000-SKU export never holds everything in memory


def _chunks(ids):
    for i in range(0, len(ids), CHUNK):
        yield ids[i:i + CHUNK]


def rows(products):
    """products: queryset. Yields CSV text lines, loading CHUNK products at a time."""
    from .models import Variant
    model = products.model
    ids = list(products.values_list("pk", flat=True))
    option_names = set()
    for chunk in _chunks(ids):
        for options in Variant.objects.filter(product_id__in=chunk).values_list("options", flat=True):
            option_names.update(options or {})
    option_names = sorted(option_names)
    writer = csv.writer(Echo())
    yield writer.writerow(BASE_COLUMNS + [f"option:{n}" for n in option_names])
    for p in _loaded(model, ids):
        tags = "|".join(sorted(t.name for t in p.tags.all()))
        variants = list(p.variants.all()) or [None]
        for v in variants:
            yield writer.writerow([
                p.pk, safe(v.sku if v else ""), safe(p.title), safe(p.description), safe(p.brand),
                v.gtin if v else "", v.cost if v and v.cost is not None else "",
                v.price if v and v.price is not None else "",
                v.weight if v and v.weight is not None else "",
                safe("|".join(p.bullets)), safe(tags), safe("|".join(p.images)),
                *[safe(v.options.get(n, "")) if v else "" for n in option_names],
            ])


def _loaded(model, ids):
    for chunk in _chunks(ids):
        found = {p.pk: p for p in model.objects.filter(pk__in=chunk).prefetch_related("variants", "tags")}
        for pk in chunk:
            if pk in found:
                yield found[pk]
