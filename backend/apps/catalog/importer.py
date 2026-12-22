"""CSV import (PR-1). Every row gets its own result, so a bad row never stops the others.

Columns: sku (required), title, description, brand, gtin, cost, weight, bullets (separated by |),
tags (separated by |), images (separated by |), group, and any number of ``option:<Name>`` columns.
Rows that share the same ``group`` value become variants of one product. Rows are matched to existing
variants by SKU, so importing the same file twice updates instead of duplicating.
"""
import csv
import io
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from .models import ImportJob, Product, Variant
from .services import set_tags

TEXT_FIELDS = ["title", "description", "brand"]


def _clean(value):
    value = (value or "").strip()
    # Undo the apostrophe that export adds in front of =, +, - or @ (spreadsheet formula safety).
    if len(value) > 1 and value[0] == "'" and value[1] in "=+-@":
        value = value[1:]
    return value


def _decimal(raw, field, errors, max_digits):
    if raw == "":
        return None
    try:
        d = Decimal(raw)
    except InvalidOperation:
        errors.append(f"{field}: '{raw}' is not a number")
        return None
    if not d.is_finite() or d < 0 or d >= Decimal(10) ** max_digits:
        errors.append(f"{field}: out of range")
        return None
    return d


def _split(raw):
    return [p.strip() for p in raw.split("|") if p.strip()]


def parse_row(row):
    """Returns (clean_data, errors)."""
    errors = []
    r = {}
    for k, v in row.items():
        if not k or not isinstance(v, str):
            continue
        k = k.strip()
        # Column names are case-insensitive, but the option name (Colour, Size) keeps its case.
        r[("option:" + k[7:].strip()) if k.lower().startswith("option:") else k.lower()] = _clean(v)
    sku = r.get("sku", "")
    if not sku:
        errors.append("sku is required")
    elif len(sku) > 100:
        errors.append("sku is longer than 100 characters")
    gtin = r.get("gtin", "")
    if gtin and (not gtin.isdigit() or len(gtin) not in (8, 12, 13, 14)):
        errors.append("gtin must be 8, 12, 13 or 14 digits")
    data = {
        "sku": sku,
        "gtin": gtin,
        "cost": _decimal(r.get("cost", ""), "cost", errors, 10),
        "price": _decimal(r.get("price", ""), "price", errors, 10),
        "weight": _decimal(r.get("weight", ""), "weight", errors, 7),
        "options": {k[7:].strip(): v for k, v in r.items() if k.startswith("option:") and v},
        "group": r.get("group", ""),
        "tags": _split(r.get("tags", "")),
    }
    for f in TEXT_FIELDS:
        data[f] = r.get(f, "")
    if len(data["title"]) > 500:
        errors.append("title is longer than 500 characters")
    if len(data["brand"]) > 200:
        errors.append("brand is longer than 200 characters")
    data["bullets"] = _split(r.get("bullets", ""))
    data["images"] = _split(r.get("images", ""))
    return data, errors


def _apply_product(product, d):
    for f in TEXT_FIELDS:
        if d[f]:
            setattr(product, f, d[f])
    for f in ("bullets", "images"):
        if d[f]:
            setattr(product, f, d[f])
    product.save()
    if d["tags"]:
        set_tags(product, d["tags"])


def import_row(job, d, groups):
    """Creates or updates one variant. Returns 'created' or 'updated'."""
    ws = job.workspace
    variant = Variant.objects.filter(workspace=ws, sku=d["sku"]).select_related("product").first()
    if variant:
        _apply_product(variant.product, d)
        outcome = "updated"
    else:
        product = groups.get(d["group"]) if d["group"] else None
        if product is None:
            if not d["title"]:
                raise ValueError("title is required for a new product")
            product = Product(workspace=ws, title=d["title"])
        _apply_product(product, d)
        if d["group"]:
            groups[d["group"]] = product
        variant = Variant(workspace=ws, product=product, sku=d["sku"])
        outcome = "created"
    variant.gtin = d["gtin"] or variant.gtin
    if d["options"]:
        variant.options = d["options"]
    if d["cost"] is not None:
        variant.cost = d["cost"]
    if d["price"] is not None:
        variant.price = d["price"]
    if d["weight"] is not None:
        variant.weight = d["weight"]
    variant.save()
    return outcome


def run_import(job_id):
    job = ImportJob.objects.select_related("workspace").get(pk=job_id)
    if job.status != ImportJob.Status.PENDING:
        return job  # a repeated task never imports twice
    job.status = ImportJob.Status.RUNNING
    job.save(update_fields=["status"])
    try:
        rows = list(csv.DictReader(io.StringIO(job.file_content)))
        if not rows or "sku" not in {(c or "").strip().lower() for c in rows[0].keys()}:
            raise ValueError("The file needs a header row with a 'sku' column.")
        job.total = len(rows)
        groups, seen, results = {}, set(), []
        for i, row in enumerate(rows, start=2):  # row 1 is the header
            d, errors = parse_row(row)
            if not errors and d["sku"] in seen:
                errors.append("sku appears twice in this file")
            if errors:
                job.failed += 1
                results.append({"row": i, "sku": d["sku"], "status": "error", "errors": errors})
            else:
                seen.add(d["sku"])
                try:
                    with transaction.atomic():
                        outcome = import_row(job, d, groups)
                    job.succeeded += 1
                    results.append({"row": i, "sku": d["sku"], "status": outcome, "errors": []})
                except Exception as exc:  # noqa: BLE001 - reported per row
                    job.failed += 1
                    results.append({"row": i, "sku": d["sku"], "status": "error", "errors": [str(exc)]})
            job.processed += 1
            if job.processed % 200 == 0:
                job.save(update_fields=["processed", "succeeded", "failed"])
        job.results = results
        job.status = ImportJob.Status.DONE
    except Exception as exc:  # noqa: BLE001
        job.status = ImportJob.Status.FAILED
        job.error = str(exc)
    job.file_content = ""
    job.finished_at = timezone.now()
    job.save()
    return job
