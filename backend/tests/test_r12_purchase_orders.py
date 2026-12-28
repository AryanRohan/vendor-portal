from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import security
from app.db import engine
from app.main import app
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


def _publish_and_bid(client, proc_hdr, vendor_ids, vendor_hdr, *, revise: bool = False):
    deadline = security.now() + timedelta(days=5)
    created = client.post(
        f"{API}/rfqs",
        json={
            "title": "Server Order",
            "deadline": deadline.isoformat(),
            "items": [
                {"description": "Rack server", "quantity": "4.00", "unit": "unit"},
                {"description": "UPS", "quantity": "2.00", "unit": "unit"},
            ],
            "vendor_ids": [str(v) for v in vendor_ids],
        },
        headers=proc_hdr,
    )
    assert created.status_code == 201
    rfq_id = created.json()["rfq"]["id"]
    items = client.post(f"{API}/rfqs/{rfq_id}/publish", headers=proc_hdr).json()["items"]

    q = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 14,
            "notes": "Initial bid",
            "items": [
                {"rfq_item_id": items[0]["id"], "unit_price": "5000.00"},
                {"rfq_item_id": items[1]["id"], "unit_price": "1000.00"},
            ],
        },
        headers=vendor_hdr,
    ).json()

    if revise:
        q = client.put(
            f"{API}/rfqs/{rfq_id}/quotation",
            json={
                "delivery_days": 9,
                "notes": "Revised best and final",
                "items": [
                    {"rfq_item_id": items[0]["id"], "unit_price": "4500.50"},
                    {"rfq_item_id": items[1]["id"], "unit_price": "900.25"},
                ],
            },
            headers=vendor_hdr,
        ).json()

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rfqs SET deadline = :dl WHERE id = :id"),
            {"dl": security.now() - timedelta(minutes=5), "id": rfq_id},
        )
    return rfq_id, q


def test_r12_award_creates_draft_po_with_latest_revision_snapshot(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("a@company.com", "admin")
    ph, ah = auth_headers("p@company.com"), auth_headers("a@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    rfq_id, winning_q = _publish_and_bid(client, ph, [va.vendor_id], vha, revise=True)

    awarded = client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": winning_q["id"]}, headers=ph)
    assert awarded.status_code == 200
    rfq_data = awarded.json()["rfq"]
    po_id = rfq_data["purchase_order_id"]
    assert po_id is not None
    assert rfq_data["purchase_order_code"] == "PO-0001"

    # Full PO detail matches v2 revision exactly: 4*4500.50 + 2*900.25 = 18002.00 + 1800.50 = 19802.50
    detail = client.get(f"{API}/purchase-orders/{po_id}", headers=ph)
    assert detail.status_code == 200
    po = detail.json()["po"]
    versions = detail.json()["versions"]
    assert po["po_code"] == "PO-0001"
    assert po["rfq_id"] == rfq_id
    assert po["quotation_id"] == winning_q["id"]
    assert po["status"] == "draft"
    assert po["current_version_no"] == 1
    assert Decimal(po["total_amount"]) == Decimal("19802.50")

    assert len(versions) == 1
    v1 = versions[0]
    assert v1["version_no"] == 1
    assert v1["delivery_days"] == 9
    assert v1["notes"] == "Revised best and final"
    assert Decimal(v1["total_amount"]) == Decimal("19802.50")
    assert len(v1["items"]) == 2
    assert Decimal(v1["items"][0]["unit_price"]) == Decimal("4500.50")
    assert Decimal(v1["items"][0]["line_total"]) == Decimal("18002.00")
    assert Decimal(v1["items"][1]["unit_price"]) == Decimal("900.25")
    assert Decimal(v1["items"][1]["line_total"]) == Decimal("1800.50")

    # Summary & list include the draft PO
    assert client.get(f"{API}/purchase-orders/summary", headers=ph).json() == {
        "total": 1,
        "by_status": {"draft": 1},
    }
    assert len(client.get(f"{API}/purchase-orders?status=draft&q=PO-0001", headers=ph).json()) == 1

    # Audit log records po.created
    logs = client.get(f"{API}/audit-logs?action=po.created", headers=ah).json()
    assert len(logs) == 1
    assert logs[0]["new_value"]["po_code"] == "PO-0001"
    assert Decimal(logs[0]["new_value"]["total_amount"]) == Decimal("19802.50")


def test_r12_sequential_and_parallel_award_create_one_po(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")

    # Sequential double award
    rfq1_id, q1 = _publish_and_bid(client, ph, [va.vendor_id], vha)
    first = client.post(f"{API}/rfqs/{rfq1_id}/award", json={"quotation_id": q1["id"]}, headers=ph)
    second = client.post(f"{API}/rfqs/{rfq1_id}/award", json={"quotation_id": q1["id"]}, headers=ph)
    assert first.status_code == 200
    assert second.status_code == 409
    with engine.begin() as conn:
        cnt1 = conn.execute(text("SELECT count(*) FROM purchase_orders WHERE rfq_id = :id"), {"id": rfq1_id}).scalar_one()
    assert cnt1 == 1

    # Parallel concurrent award (hard R12 acceptance check)
    rfq2_id, q2 = _publish_and_bid(client, ph, [va.vendor_id], vha)
    barrier = Barrier(3)

    def fire(_):
        with TestClient(app) as tc:
            barrier.wait()
            return tc.post(f"{API}/rfqs/{rfq2_id}/award", json={"quotation_id": q2["id"]}, headers=ph).status_code

    with ThreadPoolExecutor(max_workers=3) as pool:
        statuses = sorted(pool.map(fire, range(3)))

    assert statuses == [200, 409, 409]
    with engine.begin() as conn:
        cnt2 = conn.execute(text("SELECT count(*) FROM purchase_orders WHERE rfq_id = :id"), {"id": rfq2_id}).scalar_one()
    assert cnt2 == 1


def test_r12_db_unique_constraint_blocks_duplicate_po(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    rfq_id, q = _publish_and_bid(client, ph, [va.vendor_id], vha)
    assert client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": q["id"]}, headers=ph).status_code == 200

    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO purchase_orders (id, po_code, rfq_id, quotation_id, vendor_id, total_amount) "
                    "VALUES (:id, 'PO-9999', :rfq_id, :qid, :vid, 100.00)"
                ),
                {"id": uuid4(), "rfq_id": rfq_id, "qid": q["id"], "vid": va.vendor_id},
            )


def test_r12_vendor_cannot_see_draft_po_and_isolation_404(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    make_user("a@company.com", "admin")
    ph, fh, ah = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("a@company.com")
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    _, vhb = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1")

    rfq_id, q = _publish_and_bid(client, ph, [va.vendor_id], vha)
    awarded = client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": q["id"]}, headers=ph).json()
    po_id = awarded["rfq"]["purchase_order_id"]

    # Internal roles can read the draft PO
    for hdr in (ph, fh, ah):
        assert client.get(f"{API}/purchase-orders/{po_id}", headers=hdr).status_code == 200

    # Winning vendor AND other vendor cannot see draft PO and get identical 404
    for vhdr in (vha, vhb):
        assert client.get(f"{API}/purchase-orders", headers=vhdr).json() == []
        resp = client.get(f"{API}/purchase-orders/{po_id}", headers=vhdr)
        miss = client.get(f"{API}/purchase-orders/{uuid4()}", headers=vhdr)
        assert resp.status_code == 404 and miss.status_code == 404
        assert resp.json() == miss.json()
        assert client.get(f"{API}/purchase-orders/summary", headers=vhdr).status_code == 403

    # Winning vendor does not see internal draft PO code/id on the awarded RFQ either
    v_rfq = client.get(f"{API}/rfqs/{rfq_id}", headers=vha).json()["rfq"]
    assert v_rfq["purchase_order_id"] is None
    assert v_rfq["purchase_order_code"] is None
