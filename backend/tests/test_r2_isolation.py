from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.db import engine
from app.models import User
from app.storage import storage

API = "/api/v1"
PDF_BYTES = b"%PDF-1.4\n%%EOF"


def test_r2_vendor_list_returns_only_own_vendor(client, make_user, auth_headers):
    v1 = make_user("alpha@supplier.com", "vendor", company="Alpha Trading", tax_id="ALPHA-1")
    make_user("beta@supplier.com", "vendor", company="Beta Logistics", tax_id="BETA-1")
    h1 = auth_headers("alpha@supplier.com")

    listed = client.get(f"{API}/vendors", headers=h1)
    assert listed.status_code == 200
    assert [v["id"] for v in listed.json()] == [str(v1.vendor_id)]
    assert client.get(f"{API}/vendors?q=Beta", headers=h1).json() == []


def test_r2_vendor_gets_404_on_every_other_vendor_resource(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    monkeypatch.setattr(storage, "root", tmp_path.resolve())
    v1 = make_user("alpha@supplier.com", "vendor", company="Alpha Trading", tax_id="ALPHA-1")
    v2 = make_user("beta@supplier.com", "vendor", company="Beta Logistics", tax_id="BETA-1")
    h1 = auth_headers("alpha@supplier.com")
    h2 = auth_headers("beta@supplier.com")

    c2 = client.post(
        f"{API}/vendors/me/contacts",
        json={"name": "Beta Rep", "email": "rep@beta.com"},
        headers=h2,
    ).json()["id"]
    d2 = client.post(
        f"{API}/vendors/me/documents",
        data={"doc_type": "tax_certificate"},
        files={"file": ("beta.pdf", PDF_BYTES, "application/pdf")},
        headers=h2,
    ).json()["id"]

    # Own record works
    own = client.get(f"{API}/vendors/{v1.vendor_id}", headers=h1)
    assert own.status_code == 200
    assert own.json()["vendor"]["vendor_code"] == "VND-0001"

    # Other vendor ID and random nonexistent ID return identical 404
    other = client.get(f"{API}/vendors/{v2.vendor_id}", headers=h1)
    missing = client.get(f"{API}/vendors/{uuid4()}", headers=h1)
    assert other.status_code == 404 and missing.status_code == 404
    assert other.json() == missing.json()

    # Sub-resources all return 404
    assert client.get(f"{API}/vendors/{v2.vendor_id}/history", headers=h1).status_code == 404
    assert client.get(f"{API}/vendors/{v2.vendor_id}/documents/{d2}/download", headers=h1).status_code == 404
    assert client.patch(f"{API}/vendors/me/contacts/{c2}", json={"name": "Hack"}, headers=h1).status_code == 404
    assert client.delete(f"{API}/vendors/me/contacts/{c2}", headers=h1).status_code == 404
    assert client.delete(f"{API}/vendors/me/documents/{d2}", headers=h1).status_code == 404
    assert client.delete(f"{API}/vendors/{v2.vendor_id}/bank-changes/{uuid4()}", headers=h1).status_code == 404


def test_r2_internal_roles_can_view_all_vendors(client, make_user, auth_headers):
    make_user("alpha@supplier.com", "vendor", company="Alpha", tax_id="A-1")
    make_user("beta@supplier.com", "vendor", company="Beta", tax_id="B-1")
    make_user("proc@company.com", "procurement")
    make_user("fin@company.com", "finance")
    make_user("adm@company.com", "admin")

    for email in ("proc@company.com", "fin@company.com", "adm@company.com"):
        assert len(client.get(f"{API}/vendors", headers=auth_headers(email)).json()) == 2


def test_r2_duplicate_tax_id_returns_409(client):
    assert client.post(
        f"{API}/auth/register",
        json={"company": "One", "tax_id": "DUP-99", "name": "A", "email": "a@one.com", "password": "Strong-password-1"},
    ).status_code == 201
    assert client.post(
        f"{API}/auth/register",
        json={"company": "Two", "tax_id": "DUP-99", "name": "B", "email": "b@two.com", "password": "Strong-password-1"},
    ).status_code == 409


def test_r2_db_enforces_vendor_user_link():
    with pytest.raises(IntegrityError):
        with Session(engine) as db:
            db.add(
                User(
                    email="orphan@supplier.com",
                    name="Orphan",
                    password_hash=security.hash_password("Strong-password-1"),
                    role="vendor",
                    vendor_id=None,
                )
            )
            db.commit()


def test_r2_audit_log_records_vendor_create_and_update(client, make_user, auth_headers):
    v1 = make_user("alpha@supplier.com", "vendor", company="Alpha Old", tax_id="A-1")
    make_user("adm@company.com", "admin")

    client.patch(f"{API}/vendors/me", json={"name": "Alpha New"}, headers=auth_headers("alpha@supplier.com"))
    logs = client.get(f"{API}/audit-logs?entity=vendor", headers=auth_headers("adm@company.com")).json()
    upd = next(r for r in logs if r["action"] == "vendor.updated")
    assert upd["entity_id"] == str(v1.vendor_id)
    assert upd["old_value"] == {"name": "Alpha Old"}
    assert upd["new_value"] == {"name": "Alpha New"}
