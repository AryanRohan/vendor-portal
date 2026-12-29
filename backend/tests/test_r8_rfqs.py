from datetime import timedelta
from uuid import uuid4

from app import security
from app.storage import storage

API = "/api/v1"
PDF = b"%PDF-1.4\n%%EOF"
BANK = {"bank_name": "HDFC", "account_holder": "N", "account_number": "12345678", "routing_code": "HDFC0001"}


def _future_iso(days: int = 7) -> str:
    return (security.now() + timedelta(days=days)).isoformat()


def _past_iso(days: int = 1) -> str:
    return (security.now() - timedelta(days=days)).isoformat()


def _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, proc_hdr, email, company, tax_id):
    monkeypatch.setattr(storage, "root", tmp_path.resolve())
    user = make_user(email, "vendor", company=company, tax_id=tax_id)
    vh = auth_headers(email)
    client.patch(f"{API}/vendors/me", json={"legal_name": f"{company} Pvt Ltd", "country": "India", "tax_country": "India"}, headers=vh)
    client.post(f"{API}/vendors/me/contacts", json={"name": "Rep", "email": email}, headers=vh)
    client.put(f"{API}/vendors/me/bank", json=BANK, headers=vh)
    client.post(f"{API}/vendors/me/documents", data={"doc_type": "tax_certificate"}, files={"file": ("t.pdf", PDF, "application/pdf")}, headers=vh)
    assert client.post(f"{API}/vendors/me/submit", headers=vh).status_code == 200
    assert client.post(f"{API}/vendors/{user.vendor_id}/decision", json={"action": "start_review"}, headers=proc_hdr).status_code == 200
    assert client.post(f"{API}/vendors/{user.vendor_id}/decision", json={"action": "approve"}, headers=proc_hdr).status_code == 200
    return user, vh


def test_r8_create_edit_and_publish_rfq(client, tmp_path, monkeypatch, make_user, auth_headers):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    # Create draft RFQ
    created = client.post(
        f"{API}/rfqs",
        json={
            "title": "Q1 Office Laptops",
            "description": "14-inch business laptops",
            "deadline": _future_iso(10),
            "items": [
                {"description": "Laptop 14-inch", "quantity": "100.00", "unit": "pcs"},
                {"description": "Monitor 27-inch", "quantity": "50.00", "unit": "pcs"},
            ],
            "vendor_ids": [str(v1.vendor_id), str(v1.vendor_id)],  # duplicate deduped cleanly
        },
        headers=ph,
    )
    assert created.status_code == 201
    rfq_id = created.json()["rfq"]["id"]
    assert created.json()["rfq"]["rfq_code"] == "RFQ-0001"
    assert created.json()["rfq"]["status"] == "draft"
    assert len(created.json()["items"]) == 2
    assert len(created.json()["invitations"]) == 1

    # Draft RFQ is invisible to invited vendor
    assert client.get(f"{API}/rfqs", headers=vh1).json() == []
    assert client.get(f"{API}/rfqs/{rfq_id}", headers=vh1).status_code == 404

    # Edit draft title & items
    edited = client.patch(
        f"{API}/rfqs/{rfq_id}",
        json={"title": "Q1 Office Hardware"},
        headers=ph,
    )
    assert edited.status_code == 200
    assert edited.json()["rfq"]["title"] == "Q1 Office Hardware"

    # Publish RFQ
    pub = client.post(f"{API}/rfqs/{rfq_id}/publish", headers=ph)
    assert pub.status_code == 200
    assert pub.json()["rfq"]["status"] == "open"
    assert pub.json()["rfq"]["published_at"] is not None

    # Invited approved vendor can now see it (without invitations list or count)
    listed = client.get(f"{API}/rfqs", headers=vh1).json()
    assert [r["id"] for r in listed] == [rfq_id]
    assert listed[0]["invited_count"] is None
    detail = client.get(f"{API}/rfqs/{rfq_id}", headers=vh1).json()
    assert detail["invitations"] is None
    assert len(detail["items"]) == 2


def test_r8_only_approved_vendors_can_be_invited(client, make_user, auth_headers):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    draft_v = make_user("draft@v.com", "vendor", company="DraftCo", tax_id="DRF-1")

    res = client.post(
        f"{API}/rfqs",
        json={
            "title": "Bad invite",
            "deadline": _future_iso(5),
            "items": [{"description": "Item", "quantity": 1, "unit": "pcs"}],
            "vendor_ids": [str(draft_v.vendor_id)],
        },
        headers=ph,
    )
    assert res.status_code == 409
    assert res.json()["code"] == "vendor_not_approved"

    # Nonexistent vendor UUID returns 404
    missing = client.post(
        f"{API}/rfqs",
        json={
            "title": "Missing vendor",
            "deadline": _future_iso(5),
            "vendor_ids": [str(uuid4())],
        },
        headers=ph,
    )
    assert missing.status_code == 404


def test_r8_publish_validates_completeness_deadline_and_rechecks_suspension(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    v1, _ = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    # Empty draft cannot publish (missing items, vendors, future deadline)
    empty = client.post(f"{API}/rfqs", json={"title": "Empty", "deadline": _past_iso(1)}, headers=ph).json()
    bad_pub = client.post(f"{API}/rfqs/{empty['rfq']['id']}/publish", headers=ph)
    assert bad_pub.status_code == 422
    assert set(bad_pub.json()["details"].keys()) == {"items", "vendor_ids", "deadline"}

    # Invite approved vendor, then suspend them before publishing -> publish blocked (409)
    rfq = client.post(
        f"{API}/rfqs",
        json={
            "title": "Suspend test",
            "deadline": _future_iso(5),
            "items": [{"description": "Chair", "quantity": 10, "unit": "pcs"}],
            "vendor_ids": [str(v1.vendor_id)],
        },
        headers=ph,
    ).json()
    assert client.post(
        f"{API}/vendors/{v1.vendor_id}/decision",
        json={"action": "suspend", "reason": "Audit hold"},
        headers=ph,
    ).status_code == 200
    blocked = client.post(f"{API}/rfqs/{rfq['rfq']['id']}/publish", headers=ph)
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "vendor_not_approved"


def test_r8_uninvited_vendor_gets_identical_404_and_no_competitor_leak(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    v2, vh2 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1")
    _, vh3 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "c@v.com", "Gamma", "GAM-1")

    rfq = client.post(
        f"{API}/rfqs",
        json={
            "title": "Invited only",
            "deadline": _future_iso(7),
            "items": [{"description": "Desk", "quantity": 20, "unit": "pcs"}],
            "vendor_ids": [str(v1.vendor_id), str(v2.vendor_id)],
        },
        headers=ph,
    ).json()
    rfq_id = rfq["rfq"]["id"]
    assert client.post(f"{API}/rfqs/{rfq_id}/publish", headers=ph).status_code == 200

    # Gamma (approved but NOT invited) gets nothing in list and identical 404 on direct GET
    assert client.get(f"{API}/rfqs", headers=vh3).json() == []
    uninvited = client.get(f"{API}/rfqs/{rfq_id}", headers=vh3)
    missing = client.get(f"{API}/rfqs/{uuid4()}", headers=vh3)
    assert uninvited.status_code == 404 and missing.status_code == 404
    assert uninvited.json() == missing.json()

    # Alpha & Beta see the RFQ, but NEVER see each other
    assert client.get(f"{API}/rfqs/{rfq_id}", headers=vh1).json()["invitations"] is None
    assert client.get(f"{API}/rfqs/{rfq_id}", headers=vh2).json()["rfq"]["invited_count"] is None


def test_r8_permissions_locked_after_publish_and_cancel_audit(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    make_user("a@company.com", "admin")
    ph, fh, ah = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("a@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    payload = {
        "title": "Security check",
        "deadline": _future_iso(5),
        "items": [{"description": "Server", "quantity": 2, "unit": "unit"}],
        "vendor_ids": [str(v1.vendor_id)],
    }
    for hdr in (vh1, fh, ah):
        assert client.post(f"{API}/rfqs", json=payload, headers=hdr).status_code == 403

    rfq_id = client.post(f"{API}/rfqs", json=payload, headers=ph).json()["rfq"]["id"]
    assert client.post(f"{API}/rfqs/{rfq_id}/publish", headers=ph).status_code == 200

    # Finance and Admin can view RFQs read-only
    assert client.get(f"{API}/rfqs/{rfq_id}", headers=fh).status_code == 200
    assert client.get(f"{API}/rfqs/{rfq_id}", headers=ah).status_code == 200

    # Editing or re-publishing after open returns 409
    assert client.patch(f"{API}/rfqs/{rfq_id}", json={"title": "Changed"}, headers=ph).status_code == 409
    assert client.post(f"{API}/rfqs/{rfq_id}/publish", headers=ph).status_code == 409

    # Cancel requires reason, records audit trail
    assert client.post(f"{API}/rfqs/{rfq_id}/cancel", json={"reason": "   "}, headers=ph).status_code == 422
    cancelled = client.post(f"{API}/rfqs/{rfq_id}/cancel", json={"reason": "Budget deferred"}, headers=ph)
    assert cancelled.status_code == 200
    assert cancelled.json()["rfq"]["status"] == "cancelled"

    logs = client.get(f"{API}/audit-logs?entity=rfq", headers=ah).json()
    actions = {r["action"] for r in logs}
    assert {"rfq.created", "rfq.published", "rfq.cancelled"} <= actions
