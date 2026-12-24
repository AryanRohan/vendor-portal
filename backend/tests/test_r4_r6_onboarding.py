from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import engine
from app.models import VendorBankDetail
from app.storage import storage

API = "/api/v1"
PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
JPG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF"


@pytest.fixture(autouse=True)
def temp_uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "root", tmp_path.resolve())


def _fill_draft(client, hdr):
    assert client.patch(
        f"{API}/vendors/me",
        json={
            "legal_name": "Northwind Components Pvt Ltd",
            "business_type": "Private limited",
            "category": "Electronics",
            "country": "India",
            "city": "Bengaluru",
            "tax_country": "India",
            "tax_registered_name": "Northwind Components Pvt Ltd",
            "onboarding_step": "documents",
        },
        headers=hdr,
    ).status_code == 200
    assert client.post(
        f"{API}/vendors/me/contacts",
        json={"name": "Priya Verma", "email": "priya@northwind.com", "phone": "555-0142", "is_primary": True},
        headers=hdr,
    ).status_code == 201
    assert client.put(
        f"{API}/vendors/me/bank",
        json={
            "bank_name": "HDFC Bank",
            "account_holder": "Northwind Components Pvt Ltd",
            "account_number": "123456789012",
            "routing_code": "HDFC0001234",
        },
        headers=hdr,
    ).status_code == 200
    assert client.post(
        f"{API}/vendors/me/documents",
        data={"doc_type": "tax_certificate", "document_number": "GST-99", "is_mandatory": "true"},
        files={"file": ("tax.pdf", PDF_BYTES, "application/pdf")},
        headers=hdr,
    ).status_code == 201


def _approve_vendor(client, make_user, auth_headers):
    v = make_user("v@northwind.com", "vendor", company="Northwind", tax_id="NW-01")
    make_user("p@company.com", "procurement")
    vh = auth_headers("v@northwind.com")
    ph = auth_headers("p@company.com")
    _fill_draft(client, vh)
    assert client.post(f"{API}/vendors/me/submit", headers=vh).status_code == 200
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "start_review"}, headers=ph).status_code == 200
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "approve"}, headers=ph).status_code == 200
    return v, vh, ph


def test_r4_draft_save_resume_contacts_and_submit(client, make_user, auth_headers):
    make_user("v@northwind.com", "vendor", company="Northwind", tax_id="NW-01")
    vh = auth_headers("v@northwind.com")

    # Partial draft saves and resumes
    assert client.patch(f"{API}/vendors/me", json={"legal_name": "NW Legal", "onboarding_step": "contacts"}, headers=vh).status_code == 200
    me = client.get(f"{API}/vendors/me", headers=vh).json()
    assert me["vendor"]["legal_name"] == "NW Legal"
    assert me["vendor"]["onboarding_step"] == "contacts"
    assert "contacts" in me["missing"]
    assert "bank" in me["missing"]
    assert "documents.tax_certificate" in me["missing"]

    # Incomplete submit returns 422
    assert client.post(f"{API}/vendors/me/submit", headers=vh).status_code == 422

    # First contact automatically primary; second marked primary flips the first
    c1 = client.post(f"{API}/vendors/me/contacts", json={"name": "One", "email": "one@northwind.com"}, headers=vh).json()
    assert c1["is_primary"] is True
    c2 = client.post(f"{API}/vendors/me/contacts", json={"name": "Two", "email": "two@northwind.com", "is_primary": True}, headers=vh).json()
    assert c2["is_primary"] is True
    contacts = client.get(f"{API}/vendors/me", headers=vh).json()["contacts"]
    assert sum(1 for c in contacts if c["is_primary"]) == 1

    # Delete primary promotes the remaining contact
    assert client.delete(f"{API}/vendors/me/contacts/{c2['id']}", headers=vh).status_code == 204
    contacts = client.get(f"{API}/vendors/me", headers=vh).json()["contacts"]
    assert len(contacts) == 1 and contacts[0]["is_primary"] is True

    # Finish draft and submit
    _fill_draft(client, vh)
    ok = client.post(f"{API}/vendors/me/submit", headers=vh)
    assert ok.status_code == 200 and ok.json()["status"] == "submitted"


def test_r4_upload_validation_and_download(client, make_user, auth_headers):
    v = make_user("v@northwind.com", "vendor", company="Northwind", tax_id="NW-01")
    vh = auth_headers("v@northwind.com")

    assert client.post(
        f"{API}/vendors/me/documents",
        data={"doc_type": "other"},
        files={"file": ("bad.exe", b"MZ\x90\x00", "application/octet-stream")},
        headers=vh,
    ).status_code == 422

    assert client.post(
        f"{API}/vendors/me/documents",
        data={"doc_type": "tax_certificate"},
        files={"file": ("spoof.pdf", b"not-a-pdf", "application/pdf")},
        headers=vh,
    ).status_code == 422

    assert client.post(
        f"{API}/vendors/me/documents",
        data={"doc_type": "other"},
        files={"file": ("big.pdf", PDF_BYTES + b"x" * (10 * 1024 * 1024), "application/pdf")},
        headers=vh,
    ).status_code == 422

    for name, body, mime in (("a.pdf", PDF_BYTES, "application/pdf"), ("b.png", PNG_BYTES, "image/png"), ("c.jpg", JPG_BYTES, "image/jpeg")):
        up = client.post(f"{API}/vendors/me/documents", data={"doc_type": "other"}, files={"file": (name, body, mime)}, headers=vh)
        assert up.status_code == 201
        dl = client.get(f"{API}/vendors/{v.vendor_id}/documents/{up.json()['id']}/download", headers=vh)
        assert dl.status_code == 200 and dl.content == body


def test_r5_status_machine_send_back_suspend_reinstate(client, make_user, auth_headers):
    v = make_user("v@northwind.com", "vendor", company="Northwind", tax_id="NW-01")
    make_user("p@company.com", "procurement")
    vh, ph = auth_headers("v@northwind.com"), auth_headers("p@company.com")

    # Cannot jump draft -> approved
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "approve"}, headers=ph).status_code == 409

    _fill_draft(client, vh)
    assert client.post(f"{API}/vendors/me/submit", headers=vh).status_code == 200
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "approve"}, headers=ph).status_code == 409
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "start_review"}, headers=vh).status_code == 403

    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "start_review"}, headers=ph).status_code == 200
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "send_back"}, headers=ph).status_code == 422

    sb = client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "send_back", "reason": "Add updated tax doc"}, headers=ph)
    assert sb.status_code == 200 and sb.json()["status"] == "draft"
    assert sb.json()["rejection_reason"] == "Add updated tax doc"

    assert client.post(f"{API}/vendors/me/submit", headers=vh).status_code == 200
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "start_review"}, headers=ph).status_code == 200
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "approve"}, headers=ph).status_code == 200

    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "suspend"}, headers=ph).status_code == 422
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "suspend", "reason": "Audit hold"}, headers=ph).status_code == 200
    assert client.post(f"{API}/vendors/{v.vendor_id}/decision", json={"action": "reinstate", "reason": "Hold cleared"}, headers=ph).status_code == 200

    hist = client.get(f"{API}/vendors/{v.vendor_id}/history", headers=ph).json()
    assert [h["to_status"] for h in reversed(hist)] == [
        "submitted", "under_review", "draft", "submitted", "under_review", "approved", "suspended", "approved"
    ]


def test_r6_dual_approval_and_parallel_pending_constraint(client, make_user, auth_headers):
    v, vh, ph = _approve_vendor(client, make_user, auth_headers)
    make_user("f@company.com", "finance")
    fh = auth_headers("f@company.com")

    # Direct PUT blocked after approval
    assert client.put(
        f"{API}/vendors/me/bank",
        json={"bank_name": "X", "account_holder": "X", "account_number": "123456", "routing_code": "XX"},
        headers=vh,
    ).status_code == 409

    # Parallel pending requests -> exactly 1 succeeds, 1 gets 409
    def send_change(i):
        return client.post(
            f"{API}/vendors/{v.vendor_id}/bank-changes",
            json={"bank_name": f"ICICI {i}", "account_holder": "Northwind", "account_number": f"99990000{i}", "routing_code": "ICIC0001"},
            headers=ph,
        )

    with ThreadPoolExecutor(2) as pool:
        codes = sorted(r.status_code for r in pool.map(send_change, range(2)))
    assert codes == [201, 409]

    pending = client.get(f"{API}/vendors/bank-changes/pending", headers=fh).json()
    assert len(pending) == 1
    change_id = pending[0]["id"]
    assert pending[0]["current_bank_name"] == "HDFC Bank"

    # Requester cannot self-approve or reject own request
    assert client.post(f"{API}/vendors/{v.vendor_id}/bank-changes/{change_id}/approve", json={}, headers=ph).status_code == 409
    assert client.post(f"{API}/vendors/{v.vendor_id}/bank-changes/{change_id}/reject", json={"reason": "no"}, headers=ph).status_code == 409
    # Vendor cannot approve
    assert client.post(f"{API}/vendors/{v.vendor_id}/bank-changes/{change_id}/approve", json={}, headers=vh).status_code == 403

    # Finance (2nd internal user) approves -> old superseded, new active
    ok = client.post(f"{API}/vendors/{v.vendor_id}/bank-changes/{change_id}/approve", json={"note": "Callback verified"}, headers=fh)
    assert ok.status_code == 200 and ok.json()["status"] == "active"
    banks = client.get(f"{API}/vendors/{v.vendor_id}", headers=vh).json()["bank_details"]
    assert sum(1 for b in banks if b["status"] == "active") == 1
    assert sum(1 for b in banks if b["status"] == "superseded") == 1

    # DB enforces at most one active bank record
    with pytest.raises(IntegrityError):
        with Session(engine) as db:
            db.add(
                VendorBankDetail(
                    vendor_id=v.vendor_id,
                    bank_name="Dup",
                    account_holder="Dup",
                    account_number="0000",
                    routing_code="DUP",
                    status="active",
                )
            )
            db.commit()
