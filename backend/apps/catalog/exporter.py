import csv

BASE_COLUMNS = ["group", "sku", "title", "description", "brand", "gtin", "cost", "price", "weight", "bullets", "tags", "images"]


def safe(value):
    """Stop spreadsheets from running text that starts with =, +, - or @ as a formula."""
    value = "" if value is None else str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@") else value


class Echo:
    def write(self, value):
        return value


def rows(products):
    """products: queryset with variants and tags prefetched. Yields CSV text lines."""
    products = list(products)
    option_names = sorted({k for p in products for v in p.variants.all() for k in v.options})
    writer = csv.writer(Echo())
    yield writer.writerow(BASE_COLUMNS + [f"option:{n}" for n in option_names])
    for p in products:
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
