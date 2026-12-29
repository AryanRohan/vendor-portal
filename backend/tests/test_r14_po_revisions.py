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


def _award_and_issue_po(client, proc_hdr, vendor_id, vendor_hdr, unit_price: str):
    created = client.post(
        f"{API}/rfqs",
        json={
            "title": "Revision Test Order",
            "deadline": (security.now() + timedelta(days=5)).isoformat(),
            "items": [{"description": "Chair", "quantity": "10.00", "unit": "pcs"}],
            "vendor_ids": [str(vendor_id)],
        },
        headers=proc_hdr,
    )
    rfq_id = created.json()["rfq"]["id"]
    items = client.post(f"{API}/rfqs/{rfq_id}/publish", headers=proc_hdr).json()["items"]
    q = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={"delivery_days": 7, "items": [{"rfq_item_id": items[0]["id"], "unit_price": unit_price}]},
        headers=vendor_hdr,
    ).json()
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rfqs SET deadline = :dl WHERE id = :id"),
            {"dl": security.now() - timedelta(minutes=5), "id": rfq_id},
        )
    po_id = client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": q["id"]}, headers=proc_hdr).json()["rfq"]["purchase_order_id"]
    assert client.post(f"{API}/purchase-orders/{po_id}/issue", headers=proc_hdr).status_code == 200
    return po_id, items[0]["id"]


def test_r14_revise_low_value_po_resets_acknowledgement_and_preserves_v1(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("a@company.com", "admin")
    ph, ah = auth_headers("p@company.com"), auth_headers("a@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    _, vhb = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1")

    # 10 * 5000 = 50,000 <= 100,000 -> issued directly
    po_id, rfq_item_id = _award_and_issue_po(client, ph, va.vendor_id, vha, "5000.00")

    # Other vendor cannot acknowledge (404); procurement cannot acknowledge (403)
    assert client.post(f"{API}/purchase-orders/{po_id}/acknowledge", headers=vhb).status_code == 404
    assert client.post(f"{API}/purchase-orders/{po_id}/acknowledge", headers=ph).status_code == 403

    # Winning vendor acknowledges v1
    ack1 = client.post(f"{API}/purchase-orders/{po_id}/acknowledge", headers=vha)
    assert ack1.status_code == 200
    assert ack1.json()["po"]["status"] == "acknowledged"
    assert ack1.json()["po"]["acknowledged_version_no"] == 1
    assert ack1.json()["versions"][0]["acknowledged_at"] is not None

    # Acknowledging twice returns 409
    assert client.post(f"{API}/purchase-orders/{po_id}/acknowledge", headers=vha).status_code == 409

    # Vendor cannot revise; blank change_reason rejected
    rev_body = {
        "delivery_days": 10,
        "notes": "Updated quantity",
        "change_reason": "Added 4 chairs for new hires",
        "items": [{"rfq_item_id": rfq_item_id, "description": "Chair", "quantity": "14.00", "unit": "pcs", "unit_price": "5000.00"}],
    }
    assert client.post(f"{API}/purchase-orders/{po_id}/revise", json=rev_body, headers=vha).status_code == 403
    bad = dict(rev_body, change_reason="   ")
    assert client.post(f"{API}/purchase-orders/{po_id}/revise", json=bad, headers=ph).status_code == 422

    # Procurement revises v1 -> v2 (14 * 5000 = 70,000 <= 100,000 -> stays issued, ack reset!)
    rev = client.post(f"{API}/purchase-orders/{po_id}/revise", json=rev_body, headers=ph)
    assert rev.status_code == 200
    po = rev.json()["po"]
    versions = rev.json()["versions"]
    assert po["status"] == "issued"
    assert po["current_version_no"] == 2
    assert Decimal(po["total_amount"]) == Decimal("70000.00")
    assert po["acknowledged_at"] is None
    assert po["acknowledged_version_no"] is None

    # Both v2 (unacknowledged) and v1 (still acknowledged & untouched!) are kept
    assert [v["version_no"] for v in versions] == [2, 1]
    assert versions[0]["change_reason"] == "Added 4 chairs for new hires"
    assert versions[0]["acknowledged_at"] is None
    assert Decimal(versions[0]["total_amount"]) == Decimal("70000.00")
    assert versions[1]["acknowledged_at"] is not None
    assert Decimal(versions[1]["total_amount"]) == Decimal("50000.00")

    # Vendor must acknowledge v2 again
    ack2 = client.post(f"{API}/purchase-orders/{po_id}/acknowledge", headers=vha)
    assert ack2.status_code == 200
    assert ack2.json()["po"]["status"] == "acknowledged"
    assert ack2.json()["po"]["acknowledged_version_no"] == 2

    # Audit log captures both revisions & acknowledgements
    logs = client.get(f"{API}/audit-logs?entity=purchase_order", headers=ah).json()
    actions = {r["action"] for r in logs}
    assert {"po.revised", "po.acknowledged"} <= actions


def test_r14_revise_above_threshold_requires_finance_reapproval(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    ph, fh = auth_headers("p@company.com"), auth_headers("f@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    po_id, rfq_item_id = _award_and_issue_po(client, ph, va.vendor_id, vha, "5000.00")
    assert client.post(f"{API}/purchase-orders/{po_id}/acknowledge", headers=vha).status_code == 200

    # Revise from 50,000 up to 150,000 (> 100,000 threshold) -> moves back to draft for finance approval!
    rev = client.post(
        f"{API}/purchase-orders/{po_id}/revise",
        json={
            "delivery_days": 12,
            "change_reason": "Expanded scope to 30 chairs",
            "items": [{"rfq_item_id": rfq_item_id, "description": "Chair", "quantity": "30.00", "unit": "pcs", "unit_price": "5000.00"}],
        },
        headers=ph,
    )
    assert rev.status_code == 200
    assert rev.json()["po"]["status"] == "draft"
    assert rev.json()["po"]["current_version_no"] == 2
    assert Decimal(rev.json()["po"]["total_amount"]) == Decimal("150000.00")
    assert rev.json()["requires_approval"] is True

    # Cannot issue directly or acknowledge yet -> must go through R13 finance approval first
    assert client.post(f"{API}/purchase-orders/{po_id}/issue", headers=ph).status_code == 409
    assert client.post(f"{API}/purchase-orders/{po_id}/acknowledge", headers=vha).status_code == 404

    assert client.post(f"{API}/purchase-orders/{po_id}/submit-approval", headers=ph).status_code == 200
    assert client.post(f"{API}/purchase-orders/{po_id}/approve", json={"note": "Approved v2"}, headers=fh).status_code == 200
    assert client.post(f"{API}/purchase-orders/{po_id}/issue", headers=ph).status_code == 200

    # Vendor sees v2 and acknowledges again
    ack = client.post(f"{API}/purchase-orders/{po_id}/acknowledge", headers=vha)
    assert ack.status_code == 200
    assert ack.json()["po"]["acknowledged_version_no"] == 2
