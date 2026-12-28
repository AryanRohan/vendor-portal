from datetime import timedelta
from decimal import Decimal

from sqlalchemy import text

from app import security
from app.db import engine
from app.storage import storage

API = "/api/v1"
PDF = b"%PDF-1.4\n%%EOF"
BANK = {"bank_name": "HDFC", "account_holder": "N", "account_number": "12345678", "routing_code": "HDFC0001"}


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


def _award_po(client, proc_hdr, vendor_id, vendor_hdr, unit_price: str):
    created = client.post(
        f"{API}/rfqs",
        json={
            "title": "Equipment Order",
            "deadline": (security.now() + timedelta(days=5)).isoformat(),
            "items": [{"description": "Item A", "quantity": "10.00", "unit": "pcs"}],
            "vendor_ids": [str(vendor_id)],
        },
        headers=proc_hdr,
    )
    rfq_id = created.json()["rfq"]["id"]
    items = client.post(f"{API}/rfqs/{rfq_id}/publish", headers=proc_hdr).json()["items"]
    q = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 7,
            "items": [{"rfq_item_id": items[0]["id"], "unit_price": unit_price}],
        },
        headers=vendor_hdr,
    ).json()
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rfqs SET deadline = :dl WHERE id = :id"),
            {"dl": security.now() - timedelta(minutes=5), "id": rfq_id},
        )
    awarded = client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": q["id"]}, headers=proc_hdr)
    assert awarded.status_code == 200
    return awarded.json()["rfq"]["purchase_order_id"]


def test_r13_low_value_po_issued_directly_and_visible_to_vendor(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    _, vhb = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1")

    # 10 * 5000 = 50,000 <= 100,000 default threshold
    po_id = _award_po(client, ph, va.vendor_id, vha, "5000.00")

    detail = client.get(f"{API}/purchase-orders/{po_id}", headers=ph).json()
    assert detail["requires_approval"] is False
    assert Decimal(detail["approval_threshold"]) == Decimal("100000.00")

    # Vendor cannot see while draft
    assert client.get(f"{API}/purchase-orders/{po_id}", headers=vha).status_code == 404

    # Procurement issues directly
    issued = client.post(f"{API}/purchase-orders/{po_id}/issue", headers=ph)
    assert issued.status_code == 200
    assert issued.json()["po"]["status"] == "issued"
    assert issued.json()["po"]["issued_at"] is not None

    # Winning vendor can now see the issued PO (without internal approvals/threshold)
    v_po = client.get(f"{API}/purchase-orders/{po_id}", headers=vha)
    assert v_po.status_code == 200
    assert v_po.json()["approvals"] is None
    assert v_po.json()["approval_threshold"] is None
    assert [r["id"] for r in client.get(f"{API}/purchase-orders", headers=vha).json()] == [po_id]

    # Other vendor still gets 404
    assert client.get(f"{API}/purchase-orders/{po_id}", headers=vhb).status_code == 404


def test_r13_high_value_po_requires_finance_approval_and_reject_cycle(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    make_user("a@company.com", "admin")
    ph, fh, ah = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("a@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    # 10 * 25000 = 250,000 > 100,000 threshold
    po_id = _award_po(client, ph, va.vendor_id, vha, "25000.00")

    # Direct issue blocked
    blocked = client.post(f"{API}/purchase-orders/{po_id}/issue", headers=ph)
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "approval_required"

    # Submit for approval (only procurement)
    assert client.post(f"{API}/purchase-orders/{po_id}/submit-approval", headers=fh).status_code == 403
    submitted = client.post(f"{API}/purchase-orders/{po_id}/submit-approval", headers=ph)
    assert submitted.status_code == 200
    assert submitted.json()["po"]["status"] == "pending_approval"

    # Duplicate submit blocked
    assert client.post(f"{API}/purchase-orders/{po_id}/submit-approval", headers=ph).status_code == 409

    # Only finance can approve/reject
    for hdr in (ph, ah, vha):
        assert client.post(f"{API}/purchase-orders/{po_id}/approve", headers=hdr).status_code == 403
        assert client.post(f"{API}/purchase-orders/{po_id}/reject", json={"reason": "No"}, headers=hdr).status_code == 403

    # Reject requires written reason and returns to draft
    assert client.post(f"{API}/purchase-orders/{po_id}/reject", json={"reason": "  "}, headers=fh).status_code == 422
    rejected = client.post(f"{API}/purchase-orders/{po_id}/reject", json={"reason": "Verify budget code"}, headers=fh)
    assert rejected.status_code == 200
    assert rejected.json()["po"]["status"] == "draft"
    assert rejected.json()["approvals"][0]["decision"] == "rejected"
    assert rejected.json()["approvals"][0]["note"] == "Verify budget code"

    # Re-submit -> approve -> issue
    assert client.post(f"{API}/purchase-orders/{po_id}/submit-approval", headers=ph).status_code == 200
    approved = client.post(f"{API}/purchase-orders/{po_id}/approve", json={"note": "Budget confirmed"}, headers=fh)
    assert approved.status_code == 200
    assert approved.json()["po"]["status"] == "approved"
    assert approved.json()["approvals"][0]["decision"] == "approved"
    assert len(approved.json()["approvals"]) == 2

    issued = client.post(f"{API}/purchase-orders/{po_id}/issue", headers=ph)
    assert issued.status_code == 200
    assert issued.json()["po"]["status"] == "issued"

    # Audit log captures full lifecycle
    logs = client.get(f"{API}/audit-logs?entity=purchase_order", headers=ah).json()
    actions = {r["action"] for r in logs}
    assert {"po.created", "po.approval_requested", "po.rejected", "po.approved", "po.issued"} <= actions


def test_r13_creator_cannot_approve_own_order_even_with_finance_role(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    fin_user = make_user("f@company.com", "finance")
    make_user("f2@company.com", "finance")
    ph, fh, fh2 = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("f2@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    po_id = _award_po(client, ph, va.vendor_id, vha, "20000.00")
    assert client.post(f"{API}/purchase-orders/{po_id}/submit-approval", headers=ph).status_code == 200

    # Simulate the PO having been created by the same user who now holds finance role
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE purchase_orders SET created_by = :uid WHERE id = :id"),
            {"uid": fin_user.id, "id": po_id},
        )

    self_app = client.post(f"{API}/purchase-orders/{po_id}/approve", headers=fh)
    assert self_app.status_code == 409
    assert self_app.json()["code"] == "self_approval_not_allowed"

    self_rej = client.post(f"{API}/purchase-orders/{po_id}/reject", json={"reason": "Nope"}, headers=fh)
    assert self_rej.status_code == 409
    assert self_rej.json()["code"] == "self_approval_not_allowed"

    # A different finance user can approve cleanly
    ok = client.post(f"{API}/purchase-orders/{po_id}/approve", json={"note": "Second pair of eyes"}, headers=fh2)
    assert ok.status_code == 200
    assert ok.json()["po"]["status"] == "approved"


def test_r13_configurable_threshold_and_cancel_closes_pending_approval(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("a@company.com", "admin")
    ph, ah = auth_headers("p@company.com"), auth_headers("a@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    # 10 * 5000 = 50,000 (initially below default 100,000)
    po_id = _award_po(client, ph, va.vendor_id, vha, "5000.00")

    # Admin lowers threshold to 20,000 -> PO now requires approval immediately
    assert client.patch(f"{API}/settings/po_approval_threshold", json={"value": 20000}, headers=ah).status_code == 200
    blocked = client.post(f"{API}/purchase-orders/{po_id}/issue", headers=ph)
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "approval_required"

    # Submit for approval then cancel -> pending approval closed cleanly, cannot issue
    assert client.post(f"{API}/purchase-orders/{po_id}/submit-approval", headers=ph).status_code == 200
    cancelled = client.post(f"{API}/purchase-orders/{po_id}/cancel", json={"reason": "Project deferred"}, headers=ph)
    assert cancelled.status_code == 200
    assert cancelled.json()["po"]["status"] == "cancelled"
    assert cancelled.json()["approvals"][0]["decision"] == "rejected"
    assert client.post(f"{API}/purchase-orders/{po_id}/issue", headers=ph).status_code == 409

    # Negative threshold rejected
    assert client.patch(f"{API}/settings/po_approval_threshold", json={"value": -1}, headers=ah).status_code == 422
