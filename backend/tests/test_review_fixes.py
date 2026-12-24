"""Regression tests for gaps found in review of R1-R6."""
from datetime import date, timedelta

import pytest

from app.storage import storage

API = "/api/v1"
PDF = b"%PDF-1.4\n%%EOF"
BANK = {"bank_name": "HDFC", "account_holder": "N", "account_number": "12345678", "routing_code": "HDFC0001"}


@pytest.fixture(autouse=True)
def temp_uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "root", tmp_path.resolve())


@pytest.fixture
def vendor(make_user, auth_headers):
    user = make_user("v@x.com", "vendor", tax_id="abc-1")
    return user, auth_headers("v@x.com")


def upload(client, headers, doc_type="tax_certificate", **data):
    return client.post(f"{API}/vendors/me/documents", data={"doc_type": doc_type, **data},
                       files={"file": ("a.pdf", PDF, "application/pdf")}, headers=headers)


def fill(client, headers, expires):
    client.patch(f"{API}/vendors/me", headers=headers,
                 json={"legal_name": "N Ltd", "country": "India", "tax_country": "India"})
    client.post(f"{API}/vendors/me/contacts", headers=headers, json={"name": "P", "email": "p@x.com"})
    client.put(f"{API}/vendors/me/bank", headers=headers, json=BANK)
    assert upload(client, headers, expires_at=expires.isoformat()).status_code == 201


def test_r4_expired_mandatory_document_cannot_be_submitted(client, vendor):
    _, headers = vendor
    fill(client, headers, date.today() - timedelta(days=2))
    res = client.post(f"{API}/vendors/me/submit", headers=headers)
    assert res.status_code == 422
    assert "documents.tax_certificate" in res.json()["details"]


def test_r5_cannot_approve_once_a_mandatory_document_expired(client, vendor, make_user, auth_headers):
    user, headers = vendor
    make_user("p@x.com", "procurement")
    staff = auth_headers("p@x.com")
    fill(client, headers, date.today() + timedelta(days=30))
    assert client.post(f"{API}/vendors/me/submit", headers=headers).status_code == 200
    url = f"{API}/vendors/{user.vendor_id}/decision"
    client.post(url, json={"action": "start_review"}, headers=staff)
    from sqlalchemy import text
    from app.db import engine
    with engine.begin() as c:
        c.execute(text("UPDATE vendor_documents SET expires_at = CURRENT_DATE - 2"))
    assert client.post(url, json={"action": "approve"}, headers=staff).status_code == 422


def test_r4_vendor_cannot_decide_what_is_mandatory(client, vendor):
    _, headers = vendor
    assert upload(client, headers, "other", is_mandatory="true").json()["is_mandatory"] is False
    assert upload(client, headers).json()["is_mandatory"] is True


def test_r4_expiry_before_issue_date_is_refused(client, vendor):
    _, headers = vendor
    res = upload(client, headers, issued_at="2026-05-01", expires_at="2026-04-01")
    assert res.status_code == 422


def test_r4_there_is_always_one_primary_contact(client, vendor):
    _, headers = vendor
    first = client.post(f"{API}/vendors/me/contacts", headers=headers,
                        json={"name": "A", "email": "a@x.com"}).json()
    res = client.patch(f"{API}/vendors/me/contacts/{first['id']}", json={"is_primary": False},
                       headers=headers)
    assert res.status_code == 409


def test_r4_blank_values_are_refused(client, vendor):
    _, headers = vendor
    assert client.put(f"{API}/vendors/me/bank", headers=headers,
                      json={**BANK, "account_number": "      "}).status_code == 422
    assert client.post(f"{API}/vendors/me/contacts", headers=headers,
                       json={"name": "   ", "email": "a@x.com"}).status_code == 422


def test_r4_tax_id_is_unique_regardless_of_capitals(vendor, client):
    res = client.post(f"{API}/auth/register", json={
        "company": "Copy", "tax_id": "ABC-1", "name": "C", "email": "c@x.com",
        "password": "Long-password-1"})
    assert res.status_code == 409


def test_r3_password_guessing_through_change_password_locks(client, vendor, login):
    _, headers = vendor
    for _ in range(5):
        client.post(f"{API}/auth/change-password", headers=headers,
                    json={"current_password": "wrong", "new_password": "Another-password-1"})
    res = client.post(f"{API}/auth/change-password", headers=headers,
                      json={"current_password": "Correct-horse-1", "new_password": "Another-password-1"})
    assert res.status_code == 423
    assert login("v@x.com").status_code == 423
