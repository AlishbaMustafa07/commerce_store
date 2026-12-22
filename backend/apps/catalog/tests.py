import io

import pytest

from apps.catalog.models import Product, Variant
from apps.workspaces.models import Role

CSV = (
    "sku,title,brand,gtin,cost,tags,group,option:Colour,option:Size\n"
    "TS-R-M,T-shirt,Acme,4006381333931,4.50,summer|cotton,tee,Red,M\n"
    "TS-R-L,,Acme,,4.50,,tee,Red,L\n"
    "MUG-1,Mug,Acme,,2,,,,\n"
    ",No sku,Acme,,,,,,\n"
    "BAD-1,Bad gtin,Acme,123,,,,,\n"
    "BAD-2,Bad cost,Acme,,abc,,,,\n"
    "MUG-1,Duplicate,Acme,,,,,,\n"
)


def upload(client, text):
    f = io.BytesIO(text.encode())
    f.name = "p.csv"
    return client.post("/api/v1/products/import/", {"file": f}, format="multipart")


@pytest.mark.django_db
def test_csv_import_reports_every_row(auth_client):
    c, ws = auth_client()
    r = upload(c, CSV)
    assert r.status_code == 202
    job = c.get(f"/api/v1/jobs/{r.data['job_id']}/").data
    assert job["status"] == "done" and job["total"] == 7
    assert job["succeeded"] == 3 and job["failed"] == 4
    assert len(job["results"]) == 7
    bad = {x["row"]: x for x in job["results"] if x["status"] == "error"}
    assert set(bad) == {5, 6, 7, 8}
    # grouped rows became two variants of one product
    tee = Variant.objects.get(workspace=ws, sku="TS-R-M").product
    assert tee.variants.count() == 2 and tee.title == "T-shirt"
    assert sorted(t.name for t in tee.tags.all()) == ["cotton", "summer"]
    assert Variant.objects.get(sku="TS-R-L").options == {"Colour": "Red", "Size": "L"}


@pytest.mark.django_db
def test_reimport_updates_instead_of_duplicating(auth_client):
    c, ws = auth_client()
    upload(c, CSV)
    before = (Product.objects.count(), Variant.objects.count())
    r = upload(c, CSV)
    job = c.get(f"/api/v1/jobs/{r.data['job_id']}/").data
    assert (Product.objects.count(), Variant.objects.count()) == before
    assert {x["status"] for x in job["results"] if x["status"] != "error"} == {"updated"}


@pytest.mark.django_db
def test_import_needs_edit_role_and_sku_column(auth_client):
    viewer, _ = auth_client("v@example.com", role=Role.VIEWER)
    assert upload(viewer, CSV).status_code == 403
    c, _ = auth_client("o@example.com")
    r = upload(c, "title\nNo sku column\n")
    assert c.get(f"/api/v1/jobs/{r.data['job_id']}/").data["status"] == "failed"


@pytest.mark.django_db
def test_data_is_isolated_between_workspaces(auth_client):
    c1, _ = auth_client("a@example.com")
    c2, _ = auth_client("b@example.com")
    upload(c1, "sku,title\nS1,One\n")
    upload(c2, "sku,title\nS1,Two\n")  # same SKU in another workspace is fine
    assert [p["title"] for p in c1.get("/api/v1/products/").data["results"]] == ["One"]
    assert [p["title"] for p in c2.get("/api/v1/products/").data["results"]] == ["Two"]
    job_id = upload(c1, "sku,title\nS9,Nine\n").data["job_id"]
    assert c2.get(f"/api/v1/jobs/{job_id}/").status_code == 404


@pytest.mark.django_db
def test_filter_export_and_formula_safety(auth_client):
    c, _ = auth_client()
    upload(c, "sku,title,brand,tags\nA1,Alpha,Acme,sale\nB1,\"=HYPERLINK(1)\",Other,\n")
    r = c.get("/api/v1/products/?brand=Acme")
    assert [p["title"] for p in r.data["results"]] == ["Alpha"]
    assert len(c.get("/api/v1/products/?tag=sale").data["results"]) == 1
    assert len(c.get("/api/v1/products/?q=B1").data["results"]) == 1
    body = b"".join(c.get("/api/v1/products/export/").streaming_content).decode()
    assert "Alpha" in body and "'=HYPERLINK" in body
    only = b"".join(c.get("/api/v1/products/export/?brand=Acme").streaming_content).decode()
    assert "Alpha" in only and "HYPERLINK" not in only
    # exported file can be imported again, and the formula guard is undone
    r = upload(c, body)
    assert c.get(f"/api/v1/jobs/{r.data['job_id']}/").data["failed"] == 0
    assert Product.objects.get(variants__sku="B1").title == "=HYPERLINK(1)"


@pytest.mark.django_db
def test_bulk_edit(auth_client):
    c, ws = auth_client()
    upload(c, "sku,title\nA1,A\nB1,B\n")
    ids = [p["id"] for p in c.get("/api/v1/products/").data["results"]]
    assert c.post("/api/v1/products/bulk/", {"ids": ids, "action": "add_tags", "value": ["x"]}, format="json").data["affected"] == 2
    assert len(c.get("/api/v1/products/?tag=x").data["results"]) == 2
    c.post("/api/v1/products/bulk/", {"ids": ids, "action": "set_brand", "value": "Zed"}, format="json")
    assert len(c.get("/api/v1/products/?brand=Zed").data["results"]) == 2
    c.post("/api/v1/products/bulk/", {"ids": ids[:1], "action": "delete"}, format="json")
    assert Product.objects.count() == 1


@pytest.mark.django_db
def test_sku_unique_per_workspace_via_api(auth_client):
    c, ws = auth_client()
    p = c.post("/api/v1/products/", {"title": "P", "tags": ["a", "b"]}, format="json").data
    assert p["tags"] == ["a", "b"]
    assert c.post("/api/v1/variants/", {"product": p["id"], "sku": "S"}, format="json").status_code == 201
    assert c.post("/api/v1/variants/", {"product": p["id"], "sku": "S"}, format="json").status_code == 400
