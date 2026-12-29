from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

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


def _publish_rfq(client, proc_hdr, vendor_ids, *, deadline: datetime):
    created = client.post(
        f"{API}/rfqs",
        json={
            "title": "Laptop Refresh",
            "deadline": deadline.isoformat(),
            "items": [
                {"description": "Laptop 14-inch", "quantity": "10.00", "unit": "pcs"},
                {"description": "Bag", "quantity": "10.00", "unit": "pcs"},
            ],
            "vendor_ids": [str(v) for v in vendor_ids],
        },
        headers=proc_hdr,
    )
    assert created.status_code == 201
    rfq_id = created.json()["rfq"]["id"]
    pub = client.post(f"{API}/rfqs/{rfq_id}/publish", headers=proc_hdr)
    assert pub.status_code == 200
    return rfq_id, pub.json()["items"]


def _quote(items, p1, p2, delivery_days, notes=None, extra=None):
    payload = {
        "delivery_days": delivery_days,
        "notes": notes,
        "items": [
            {"rfq_item_id": items[0]["id"], "unit_price": p1},
            {"rfq_item_id": items[1]["id"], "unit_price": p2},
        ],
    }
    if extra:
        payload.update(extra)
    return payload


def test_r10_every_revision_is_preserved_and_immutable(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    deadline = security.now() + timedelta(days=5)
    rfq_id, items = _publish_rfq(client, ph, [v1.vendor_id], deadline=deadline)

    assert client.put(f"{API}/rfqs/{rfq_id}/quotation", json=_quote(items, "1000.00", "50.00", 14, "v1 quote"), headers=vh1).status_code == 200
    assert client.put(f"{API}/rfqs/{rfq_id}/quotation", json=_quote(items, "950.00", "45.00", 10, "v2 discount"), headers=vh1).status_code == 200
    assert client.put(f"{API}/rfqs/{rfq_id}/quotation", json=_quote(items, "920.00", "40.00", 7, "v3 final"), headers=vh1).status_code == 200

    # Current quotation is v3
    current = client.get(f"{API}/rfqs/{rfq_id}/quotation", headers=vh1).json()
    assert current["revision_no"] == 3
    assert Decimal(current["total_amount"]) == Decimal("9600.00")

    # Full revision history returned newest-first, all 3 preserved intact
    revs = client.get(f"{API}/rfqs/{rfq_id}/quotation/revisions", headers=vh1)
    assert revs.status_code == 200
    history = revs.json()
    assert [r["revision_no"] for r in history] == [3, 2, 1]
    assert [Decimal(r["total_amount"]) for r in history] == [Decimal("9600.00"), Decimal("9950.00"), Decimal("10500.00")]
    assert [r["delivery_days"] for r in history] == [7, 10, 14]
    assert [r["notes"] for r in history] == ["v3 final", "v2 discount", "v1 quote"]
    # Each revision preserves its own line-item prices
    assert {Decimal(it["unit_price"]) for it in history[2]["items"]} == {Decimal("1000.00"), Decimal("50.00")}
    assert {Decimal(it["unit_price"]) for it in history[1]["items"]} == {Decimal("950.00"), Decimal("45.00")}
    assert {Decimal(it["unit_price"]) for it in history[0]["items"]} == {Decimal("920.00"), Decimal("40.00")}

    # Audit log records all 3 revisions without leaking prices
    make_user("a@company.com", "admin")
    ah = auth_headers("a@company.com")
    audit = client.get(f"{API}/audit-logs?action=quotation.submitted", headers=ah)
    assert audit.status_code == 200
    assert {row["new_value"]["revision_no"] for row in audit.json()} == {1, 2, 3}
    for secret in ("1000.00", "950.00", "920.00", "10500.00", "9950.00", "9600.00"):
        assert secret not in audit.text


def test_r10_server_clock_decides_lateness(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    deadline = (security.now() + timedelta(hours=2)).replace(microsecond=0)
    rfq_id, items = _publish_rfq(client, ph, [v1.vendor_id], deadline=deadline)

    # 1 second before deadline -> allowed
    monkeypatch.setattr(security, "now", lambda: deadline - timedelta(seconds=1))
    before = client.put(f"{API}/rfqs/{rfq_id}/quotation", json=_quote(items, "500.00", "25.00", 5), headers=vh1)
    assert before.status_code == 200
    assert before.json()["revision_no"] == 1

    # Exactly at deadline -> rejected by server clock even if client sends a fake past submitted_at
    monkeypatch.setattr(security, "now", lambda: deadline)
    past_claim = (deadline - timedelta(hours=1)).astimezone(timezone.utc).isoformat()
    at_deadline = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json=_quote(items, "400.00", "20.00", 5, extra={"submitted_at": past_claim}),
        headers=vh1,
    )
    assert at_deadline.status_code == 409
    assert at_deadline.json()["code"] == "deadline_passed"

    # Original revision remains intact and only 1 revision exists
    history = client.get(f"{API}/rfqs/{rfq_id}/quotation/revisions", headers=vh1).json()
    assert len(history) == 1
    assert Decimal(history[0]["total_amount"]) == Decimal("5250.00")


def test_r10_internal_revision_history_sealed_until_deadline(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    make_user("a@company.com", "admin")
    ph, fh, ah = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("a@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    deadline = security.now() + timedelta(days=3)
    rfq_id, items = _publish_rfq(client, ph, [v1.vendor_id], deadline=deadline)

    r1 = client.put(f"{API}/rfqs/{rfq_id}/quotation", json=_quote(items, "888.88", "44.44", 12, "early price"), headers=vh1).json()
    client.put(f"{API}/rfqs/{rfq_id}/quotation", json=_quote(items, "777.77", "33.33", 8, "revised price"), headers=vh1)
    quotation_id = r1["id"]

    # Before deadline: every internal role gets 409 bids_sealed with zero leaked values
    for hdr in (ph, fh, ah):
        sealed = client.get(f"{API}/rfqs/{rfq_id}/quotations/{quotation_id}/revisions", headers=hdr)
        assert sealed.status_code == 409
        assert sealed.json()["code"] == "bids_sealed"
        for secret in ("888.88", "777.77", "early price", "revised price"):
            assert secret not in sealed.text

    # Move deadline into the past -> internal roles can now see full revision history
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rfqs SET deadline = :dl WHERE id = :id"),
            {"dl": security.now() - timedelta(minutes=1), "id": rfq_id},
        )

    for hdr in (ph, fh, ah):
        unsealed = client.get(f"{API}/rfqs/{rfq_id}/quotations/{quotation_id}/revisions", headers=hdr)
        assert unsealed.status_code == 200
        rows = unsealed.json()
        assert [r["revision_no"] for r in rows] == [2, 1]
        assert rows[0]["notes"] == "revised price"
        assert rows[1]["notes"] == "early price"

    # Vendors still get 403 on the internal revision endpoint
    assert client.get(f"{API}/rfqs/{rfq_id}/quotations/{quotation_id}/revisions", headers=vh1).status_code == 403


def test_r10_vendor_revision_history_is_isolated_and_mismatched_ids_404(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    v2, vh2 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1")
    _, vh3 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "c@v.com", "Gamma", "GAM-1")
    deadline = security.now() + timedelta(days=5)

    rfq1_id, items1 = _publish_rfq(client, ph, [v1.vendor_id, v2.vendor_id], deadline=deadline)
    rfq2_id, items2 = _publish_rfq(client, ph, [v1.vendor_id], deadline=deadline)

    q1 = client.put(f"{API}/rfqs/{rfq1_id}/quotation", json=_quote(items1, "300.00", "20.00", 5, "alpha"), headers=vh1).json()
    q2 = client.put(f"{API}/rfqs/{rfq2_id}/quotation", json=_quote(items2, "600.00", "30.00", 9, "rfq2"), headers=vh1).json()

    # Invited Beta who hasn't submitted yet gets 404 on own revision history (never sees Alpha's)
    assert client.get(f"{API}/rfqs/{rfq1_id}/quotation/revisions", headers=vh2).status_code == 404
    # Uninvited Gamma gets identical 404 for existing RFQ and missing UUID
    uninv = client.get(f"{API}/rfqs/{rfq1_id}/quotation/revisions", headers=vh3)
    miss = client.get(f"{API}/rfqs/{uuid4()}/quotation/revisions", headers=vh3)
    assert uninv.status_code == 404 and miss.status_code == 404
    assert uninv.json() == miss.json()

    # Vendor cannot call internal revision endpoint
    assert client.get(f"{API}/rfqs/{rfq1_id}/quotations/{q1['id']}/revisions", headers=vh2).status_code == 403

    # After deadline, quotation_id belonging to rfq2 requested under rfq1 returns 404
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rfqs SET deadline = :dl WHERE id = :id"),
            {"dl": security.now() - timedelta(minutes=1), "id": rfq1_id},
        )
    assert client.get(f"{API}/rfqs/{rfq1_id}/quotations/{q2['id']}/revisions", headers=ph).status_code == 404
    assert client.get(f"{API}/rfqs/{rfq1_id}/quotations/{uuid4()}/revisions", headers=ph).status_code == 404
