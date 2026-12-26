from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import text

from app import security
from app.db import engine
from app.storage import storage

API = "/api/v1"
PDF = b"%PDF-1.4\n%%EOF"
BANK = {"bank_name": "HDFC", "account_holder": "N", "account_number": "12345678", "routing_code": "HDFC0001"}


def _future_iso(days: int = 7) -> str:
    return (security.now() + timedelta(days=days)).isoformat()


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


def _create_and_publish_rfq(client, proc_hdr, vendor_ids, *, days: int = 7):
    created = client.post(
        f"{API}/rfqs",
        json={
            "title": "Sealed Bid Hardware",
            "description": "Quarterly hardware order",
            "deadline": _future_iso(days),
            "items": [
                {"description": "Laptop 14-inch", "quantity": "3.00", "unit": "pcs"},
                {"description": "Docking station", "quantity": "2.00", "unit": "pcs"},
            ],
            "vendor_ids": [str(v) for v in vendor_ids],
        },
        headers=proc_hdr,
    )
    assert created.status_code == 201
    rfq = created.json()
    rfq_id = rfq["rfq"]["id"]
    pub = client.post(f"{API}/rfqs/{rfq_id}/publish", headers=proc_hdr)
    assert pub.status_code == 200
    return rfq_id, pub.json()["items"]


def test_r9_vendor_submits_quotation_and_server_computes_totals(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    _, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    rfq_id, items = _create_and_publish_rfq(client, ph, [client.get(f"{API}/vendors/me", headers=vh1).json()["vendor"]["id"]])
    i1, i2 = items[0]["id"], items[1]["id"]

    # Client tries to inject a fake total_amount -> ignored, server computes with Decimal math
    submitted = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 12,
            "notes": "Includes 3y warranty",
            "total_amount": "1.00",
            "items": [
                {"rfq_item_id": i1, "unit_price": "999.95"},
                {"rfq_item_id": i2, "unit_price": "149.50"},
            ],
        },
        headers=vh1,
    )
    assert submitted.status_code == 200
    data = submitted.json()
    assert data["revision_no"] == 1
    assert data["delivery_days"] == 12
    # 3 * 999.95 = 2999.85, 2 * 149.50 = 299.00, total = 3298.85
    assert Decimal(data["total_amount"]) == Decimal("3298.85")
    by_item = {row["rfq_item_id"]: Decimal(row["line_total"]) for row in data["items"]}
    assert by_item[i1] == Decimal("2999.85")
    assert by_item[i2] == Decimal("299.00")

    # Resubmission increments revision_no
    resub = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 9,
            "items": [
                {"rfq_item_id": i1, "unit_price": "950.00"},
                {"rfq_item_id": i2, "unit_price": "140.00"},
            ],
        },
        headers=vh1,
    )
    assert resub.status_code == 200
    assert resub.json()["revision_no"] == 2
    assert Decimal(resub.json()["total_amount"]) == Decimal("3130.00")

    # Reject missing item
    missing = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={"delivery_days": 5, "items": [{"rfq_item_id": i1, "unit_price": "10.00"}]},
        headers=vh1,
    )
    assert missing.status_code == 422

    # Reject duplicate item
    dup = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 5,
            "items": [
                {"rfq_item_id": i1, "unit_price": "10.00"},
                {"rfq_item_id": i1, "unit_price": "10.00"},
            ],
        },
        headers=vh1,
    )
    assert dup.status_code == 422

    # Reject negative price
    neg = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 5,
            "items": [
                {"rfq_item_id": i1, "unit_price": "-1.00"},
                {"rfq_item_id": i2, "unit_price": "5.00"},
            ],
        },
        headers=vh1,
    )
    assert neg.status_code == 422

    # Reject extra/foreign item
    extra = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 5,
            "items": [
                {"rfq_item_id": i1, "unit_price": "10.00"},
                {"rfq_item_id": i2, "unit_price": "10.00"},
                {"rfq_item_id": str(uuid4()), "unit_price": "10.00"},
            ],
        },
        headers=vh1,
    )
    assert extra.status_code == 422


def test_r9_internal_sees_count_only_and_zero_prices_before_deadline(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    make_user("a@company.com", "admin")
    ph, fh, ah = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("a@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    rfq_id, items = _create_and_publish_rfq(client, ph, [v1.vendor_id])

    # Before any bid
    assert client.get(f"{API}/rfqs/{rfq_id}", headers=ph).json()["rfq"]["bids_received"] == 0
    assert client.get(f"{API}/rfqs/{rfq_id}", headers=ph).json()["rfq"]["bids_sealed"] is True

    # Vendor submits distinctive secret prices
    res = client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 17,
            "notes": "TOP_SECRET_BID_NOTE",
            "items": [
                {"rfq_item_id": items[0]["id"], "unit_price": "7412.37"},
                {"rfq_item_id": items[1]["id"], "unit_price": "889.19"},
            ],
        },
        headers=vh1,
    )
    assert res.status_code == 200
    secret_tokens = ("7412.37", "889.19", "24015.49", "22237.11", "1778.38", "TOP_SECRET_BID_NOTE")

    # Every internal role sees bids_received=1, bids_sealed=True, and ZERO secret values in raw responses
    for hdr in (ph, fh, ah):
        list_resp = client.get(f"{API}/rfqs", headers=hdr)
        detail_resp = client.get(f"{API}/rfqs/{rfq_id}", headers=hdr)
        assert list_resp.status_code == 200 and detail_resp.status_code == 200
        assert detail_resp.json()["rfq"]["bids_received"] == 1
        assert detail_resp.json()["rfq"]["bids_sealed"] is True
        for token in secret_tokens:
            assert token not in list_resp.text
            assert token not in detail_resp.text

        sealed_resp = client.get(f"{API}/rfqs/{rfq_id}/quotations", headers=hdr)
        assert sealed_resp.status_code == 409
        assert sealed_resp.json()["code"] == "bids_sealed"
        for token in secret_tokens:
            assert token not in sealed_resp.text

    # Audit log also leaks zero prices
    audit_resp = client.get(f"{API}/audit-logs?action=quotation.submitted", headers=ah)
    assert audit_resp.status_code == 200
    assert len(audit_resp.json()) == 1
    for token in secret_tokens:
        assert token not in audit_resp.text
    assert audit_resp.json()[0]["new_value"]["revision_no"] == 1


def test_r9_unsealed_after_deadline_internal_only(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    make_user("a@company.com", "admin")
    ph, fh, ah = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("a@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    v2, vh2 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1")
    rfq_id, items = _create_and_publish_rfq(client, ph, [v1.vendor_id, v2.vendor_id])

    for vh, p1, p2 in ((vh1, "100.00", "50.00"), (vh2, "90.00", "60.00")):
        assert client.put(
            f"{API}/rfqs/{rfq_id}/quotation",
            json={
                "delivery_days": 10,
                "items": [
                    {"rfq_item_id": items[0]["id"], "unit_price": p1},
                    {"rfq_item_id": items[1]["id"], "unit_price": p2},
                ],
            },
            headers=vh,
        ).status_code == 200

    # Move deadline into the past
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rfqs SET deadline = :dl WHERE id = :id"),
            {"dl": security.now() - timedelta(minutes=5), "id": rfq_id},
        )

    for hdr in (ph, fh, ah):
        detail = client.get(f"{API}/rfqs/{rfq_id}", headers=hdr).json()
        assert detail["rfq"]["bids_sealed"] is False
        assert detail["rfq"]["bids_received"] == 2
        quotes = client.get(f"{API}/rfqs/{rfq_id}/quotations", headers=hdr)
        assert quotes.status_code == 200
        rows = quotes.json()
        assert len(rows) == 2
        totals = {r["vendor_name"]: Decimal(r["total_amount"]) for r in rows}
        # Alpha: 3*100 + 2*50 = 400; Beta: 3*90 + 2*60 = 390
        assert totals == {"Alpha": Decimal("400.00"), "Beta": Decimal("390.00")}

    # Vendors STILL cannot call the all-quotations endpoint even after deadline
    assert client.get(f"{API}/rfqs/{rfq_id}/quotations", headers=vh1).status_code == 403
    # Vendors can still read their own quotation
    assert Decimal(client.get(f"{API}/rfqs/{rfq_id}/quotation", headers=vh1).json()["total_amount"]) == Decimal("400.00")


def test_r9_vendor_never_sees_competitor_count_or_prices(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    v2, vh2 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1")
    _, vh3 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "c@v.com", "Gamma", "GAM-1")
    rfq_id, items = _create_and_publish_rfq(client, ph, [v1.vendor_id, v2.vendor_id])

    # Alpha submits
    assert client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 8,
            "items": [
                {"rfq_item_id": items[0]["id"], "unit_price": "555.55"},
                {"rfq_item_id": items[1]["id"], "unit_price": "111.11"},
            ],
        },
        headers=vh1,
    ).status_code == 200

    # Beta sees NO bid count and 404 for own quotation (hasn't submitted yet)
    beta_list = client.get(f"{API}/rfqs", headers=vh2).json()
    assert beta_list[0]["bids_received"] is None
    assert beta_list[0]["my_quotation_submitted"] is False
    beta_detail = client.get(f"{API}/rfqs/{rfq_id}", headers=vh2).json()
    assert beta_detail["rfq"]["bids_received"] is None
    assert client.get(f"{API}/rfqs/{rfq_id}/quotation", headers=vh2).status_code == 404

    # Alpha sees my_quotation_submitted=True, still NO competitor bid count
    alpha_list = client.get(f"{API}/rfqs", headers=vh1).json()
    assert alpha_list[0]["bids_received"] is None
    assert alpha_list[0]["my_quotation_submitted"] is True

    # Uninvited Gamma gets identical 404 on quotation endpoints
    uninv_get = client.get(f"{API}/rfqs/{rfq_id}/quotation", headers=vh3)
    miss_get = client.get(f"{API}/rfqs/{uuid4()}/quotation", headers=vh3)
    assert uninv_get.status_code == 404 and miss_get.status_code == 404
    assert uninv_get.json() == miss_get.json()
    assert client.put(
        f"{API}/rfqs/{rfq_id}/quotation",
        json={
            "delivery_days": 5,
            "items": [
                {"rfq_item_id": items[0]["id"], "unit_price": "10.00"},
                {"rfq_item_id": items[1]["id"], "unit_price": "10.00"},
            ],
        },
        headers=vh3,
    ).status_code == 404

    # Vendors can never call /quotations
    assert client.get(f"{API}/rfqs/{rfq_id}/quotations", headers=vh1).status_code == 403


def test_r9_suspended_late_and_cancelled_cannot_submit(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    ph = auth_headers("p@company.com")
    v1, vh1 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    v2, vh2 = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1")
    rfq_id, items = _create_and_publish_rfq(client, ph, [v1.vendor_id, v2.vendor_id])

    quote_body = {
        "delivery_days": 7,
        "items": [
            {"rfq_item_id": items[0]["id"], "unit_price": "100.00"},
            {"rfq_item_id": items[1]["id"], "unit_price": "50.00"},
        ],
    }

    # Suspend Alpha -> blocked with 409 vendor_not_approved
    assert client.post(
        f"{API}/vendors/{v1.vendor_id}/decision",
        json={"action": "suspend", "reason": "Compliance hold"},
        headers=ph,
    ).status_code == 200
    susp = client.put(f"{API}/rfqs/{rfq_id}/quotation", json=quote_body, headers=vh1)
    assert susp.status_code == 409
    assert susp.json()["code"] == "vendor_not_approved"

    # Past deadline -> Beta blocked with 409 deadline_passed
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rfqs SET deadline = :dl WHERE id = :id"),
            {"dl": security.now() - timedelta(seconds=5), "id": rfq_id},
        )
    late = client.put(f"{API}/rfqs/{rfq_id}/quotation", json=quote_body, headers=vh2)
    assert late.status_code == 409
    assert late.json()["code"] == "deadline_passed"

    # Cancelled RFQ -> blocked with 409 invalid_transition
    rfq2_id, items2 = _create_and_publish_rfq(client, ph, [v2.vendor_id])
    assert client.post(f"{API}/rfqs/{rfq2_id}/cancel", json={"reason": "No longer needed"}, headers=ph).status_code == 200
    cancelled = client.put(
        f"{API}/rfqs/{rfq2_id}/quotation",
        json={
            "delivery_days": 7,
            "items": [
                {"rfq_item_id": items2[0]["id"], "unit_price": "10.00"},
                {"rfq_item_id": items2[1]["id"], "unit_price": "10.00"},
            ],
        },
        headers=vh2,
    )
    assert cancelled.status_code == 409
    assert cancelled.json()["code"] == "invalid_transition"
