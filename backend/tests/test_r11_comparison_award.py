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


def _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, proc_hdr, email, company, tax_id, rating=None):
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
    if rating is not None:
        r = client.patch(f"{API}/vendors/{user.vendor_id}/rating", json={"rating": rating}, headers=proc_hdr)
        assert r.status_code == 200
    return user, vh


def _publish_rfq(client, proc_hdr, vendor_ids):
    deadline = security.now() + timedelta(days=5)
    created = client.post(
        f"{API}/rfqs",
        json={
            "title": "Laptop Comparison",
            "deadline": deadline.isoformat(),
            "items": [
                {"description": "Laptop", "quantity": "10.00", "unit": "pcs"},
                {"description": "Dock", "quantity": "10.00", "unit": "pcs"},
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


def _expire_rfq(rfq_id: str):
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE rfqs SET deadline = :dl WHERE id = :id"),
            {"dl": security.now() - timedelta(minutes=5), "id": rfq_id},
        )


def test_r11_weighted_scoring_and_side_by_side_matrix(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    make_user("a@company.com", "admin")
    ph, fh, ah = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("a@company.com")

    # Alpha: cheapest (1000.00), slow (30d), rating 3.00 (default)
    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1")
    # Beta: +5% (1050.00), fastest (7d), rating 4.80
    vb, vhb = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1", rating="4.80")
    # Gamma: highest (1200.00), 14d, rating 4.00
    vc, vhc = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "c@v.com", "Gamma", "GAM-1", rating="4.00")

    rfq_id, items = _publish_rfq(client, ph, [va.vendor_id, vb.vendor_id, vc.vendor_id])

    # Submit quotes (quantity is 10 for each item)
    # Alpha: 10*90 + 10*10 = 1000.00
    assert client.put(f"{API}/rfqs/{rfq_id}/quotation", json={
        "delivery_days": 30,
        "items": [{"rfq_item_id": items[0]["id"], "unit_price": "90.00"}, {"rfq_item_id": items[1]["id"], "unit_price": "10.00"}],
    }, headers=vha).status_code == 200
    # Beta: 10*95 + 10*10 = 1050.00 (ties lowest dock price!)
    assert client.put(f"{API}/rfqs/{rfq_id}/quotation", json={
        "delivery_days": 7,
        "items": [{"rfq_item_id": items[0]["id"], "unit_price": "95.00"}, {"rfq_item_id": items[1]["id"], "unit_price": "10.00"}],
    }, headers=vhb).status_code == 200
    # Gamma: 10*100 + 10*20 = 1200.00
    assert client.put(f"{API}/rfqs/{rfq_id}/quotation", json={
        "delivery_days": 14,
        "items": [{"rfq_item_id": items[0]["id"], "unit_price": "100.00"}, {"rfq_item_id": items[1]["id"], "unit_price": "20.00"}],
    }, headers=vhc).status_code == 200

    # Before deadline: 409 bids_sealed for all internal, 403 for vendors
    for hdr in (ph, fh, ah):
        sealed = client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=hdr)
        assert sealed.status_code == 409
        assert sealed.json()["code"] == "bids_sealed"
    assert client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=vha).status_code == 403

    _expire_rfq(rfq_id)

    comp = client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=ph)
    assert comp.status_code == 200
    data = comp.json()
    assert data["weights"] == {"price": 60, "delivery": 25, "rating": 15}
    rows = data["quotations"]
    # Beta wins overall despite slightly higher price
    assert [r["vendor_name"] for r in rows] == ["Beta", "Alpha", "Gamma"]
    assert [r["rank"] for r in rows] == [1, 2, 3]
    assert [r["is_top_score"] for r in rows] == [True, False, False]

    beta, alpha, gamma = rows
    # Beta: price=(1000/1050)*100=95.24, delivery=100.00, rating=(4.8/5)*100=96.00 -> 57.144+25+14.4 = 96.54
    assert Decimal(beta["price_score"]) == Decimal("95.24")
    assert Decimal(beta["delivery_score"]) == Decimal("100.00")
    assert Decimal(beta["rating_score"]) == Decimal("96.00")
    assert Decimal(beta["total_score"]) == Decimal("96.54")
    # Alpha: price=100.00, delivery=(7/30)*100=23.33, rating=60.00 -> 60+5.8325+9 = 74.83
    assert Decimal(alpha["total_score"]) == Decimal("74.83")
    # Gamma: price=(1000/1200)*100=83.33, delivery=50.00, rating=80.00 -> 49.998+12.5+12 = 74.50
    assert Decimal(gamma["total_score"]) == Decimal("74.50")

    # Line-item matrix flags lowest unit price per line
    laptop_row = data["items"][0]
    by_vendor = {b["vendor_id"]: b for b in laptop_row["bids"]}
    assert by_vendor[str(va.vendor_id)]["is_lowest"] is True
    assert by_vendor[str(vb.vendor_id)]["is_lowest"] is False

    dock_row = data["items"][1]
    dock_by_vendor = {b["vendor_id"]: b for b in dock_row["bids"]}
    assert dock_by_vendor[str(va.vendor_id)]["is_lowest"] is True
    assert dock_by_vendor[str(vb.vendor_id)]["is_lowest"] is True
    assert dock_by_vendor[str(vc.vendor_id)]["is_lowest"] is False

    # Finance and Admin can read comparison; vendors still get 403
    assert client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=fh).status_code == 200
    assert client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=ah).status_code == 200
    assert client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=vha).status_code == 403


def test_r11_award_top_score_without_reason_and_override_requires_reason(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("f@company.com", "finance")
    make_user("a@company.com", "admin")
    ph, fh, ah = auth_headers("p@company.com"), auth_headers("f@company.com"), auth_headers("a@company.com")

    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1", rating="3.00")
    vb, vhb = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1", rating="5.00")

    rfq_id, items = _publish_rfq(client, ph, [va.vendor_id, vb.vendor_id])
    qa = client.put(f"{API}/rfqs/{rfq_id}/quotation", json={
        "delivery_days": 20,
        "items": [{"rfq_item_id": items[0]["id"], "unit_price": "100.00"}, {"rfq_item_id": items[1]["id"], "unit_price": "10.00"}],
    }, headers=vha).json()
    qb = client.put(f"{API}/rfqs/{rfq_id}/quotation", json={
        "delivery_days": 5,
        "items": [{"rfq_item_id": items[0]["id"], "unit_price": "102.00"}, {"rfq_item_id": items[1]["id"], "unit_price": "10.00"}],
    }, headers=vhb).json()

    # Cannot award before deadline
    assert client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": qb["id"]}, headers=ph).status_code == 409

    _expire_rfq(rfq_id)

    # Non-procurement roles cannot award
    for hdr in (fh, ah, vha):
        assert client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": qb["id"]}, headers=hdr).status_code == 403

    # Awarding non-top Alpha without reason -> 422 override_reason_required
    no_reason = client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": qa["id"]}, headers=ph)
    assert no_reason.status_code == 422
    assert no_reason.json()["code"] == "override_reason_required"
    blank_reason = client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": qa["id"], "reason": "   "}, headers=ph)
    assert blank_reason.status_code == 422

    # Awarding nonexistent quotation -> 404
    assert client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": str(uuid4())}, headers=ph).status_code == 404

    # Awarding non-top Alpha WITH written reason -> succeeds and snapshots scores
    awarded = client.post(
        f"{API}/rfqs/{rfq_id}/award",
        json={"quotation_id": qa["id"], "reason": "Budget cap requires lowest unit price"},
        headers=ph,
    )
    assert awarded.status_code == 200
    rfq_data = awarded.json()["rfq"]
    assert rfq_data["status"] == "awarded"
    assert rfq_data["awarded_quotation_id"] == qa["id"]
    assert rfq_data["award_reason"] == "Budget cap requires lowest unit price"
    assert rfq_data["score_snapshot"]["winner"]["vendor_name"] == "Alpha"

    # Vendor cannot see internal award reason or competitor score snapshot
    vendor_view = client.get(f"{API}/rfqs/{rfq_id}", headers=vha).json()["rfq"]
    assert vendor_view["status"] == "awarded"
    assert vendor_view["award_reason"] is None
    assert vendor_view["score_snapshot"] is None
    assert vendor_view["awarded_quotation_id"] is None

    # Cannot award twice or cancel an awarded RFQ
    assert client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": qb["id"]}, headers=ph).status_code == 409
    assert client.post(f"{API}/rfqs/{rfq_id}/cancel", json={"reason": "Too late"}, headers=ph).status_code == 409

    # Audit trail records rfq.awarded
    logs = client.get(f"{API}/audit-logs?action=rfq.awarded", headers=ah).json()
    assert len(logs) == 1
    assert logs[0]["new_value"]["reason"] == "Budget cap requires lowest unit price"
    assert logs[0]["new_value"]["is_top_score"] is False

    # Second RFQ: awarding top-scoring vendor works WITHOUT a reason
    rfq2_id, items2 = _publish_rfq(client, ph, [va.vendor_id, vb.vendor_id])
    qb2 = client.put(f"{API}/rfqs/{rfq2_id}/quotation", json={
        "delivery_days": 5,
        "items": [{"rfq_item_id": items2[0]["id"], "unit_price": "100.00"}, {"rfq_item_id": items2[1]["id"], "unit_price": "10.00"}],
    }, headers=vhb).json()
    _expire_rfq(rfq2_id)
    top_award = client.post(f"{API}/rfqs/{rfq2_id}/award", json={"quotation_id": qb2["id"]}, headers=ph)
    assert top_award.status_code == 200
    assert top_award.json()["rfq"]["status"] == "awarded"
    assert top_award.json()["rfq"]["award_reason"] is None


def test_r11_ties_custom_weights_and_snapshot_stability(
    client, tmp_path, monkeypatch, make_user, auth_headers
):
    make_user("p@company.com", "procurement")
    make_user("a@company.com", "admin")
    ph, ah = auth_headers("p@company.com"), auth_headers("a@company.com")

    va, vha = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "a@v.com", "Alpha", "ALP-1", rating="4.00")
    vb, vhb = _make_approved_vendor(client, tmp_path, monkeypatch, make_user, auth_headers, ph, "b@v.com", "Beta", "BET-1", rating="4.00")

    rfq_id, items = _publish_rfq(client, ph, [va.vendor_id, vb.vendor_id])
    # Identical bids & ratings -> tied at 80.00+? Actually price 100, delivery 100, rating 80 -> 97.00
    for vh in (vha, vhb):
        assert client.put(f"{API}/rfqs/{rfq_id}/quotation", json={
            "delivery_days": 10,
            "items": [{"rfq_item_id": items[0]["id"], "unit_price": "100.00"}, {"rfq_item_id": items[1]["id"], "unit_price": "10.00"}],
        }, headers=vh).status_code == 200

    _expire_rfq(rfq_id)
    comp = client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=ph).json()
    assert [r["rank"] for r in comp["quotations"]] == [1, 1]
    assert all(r["is_top_score"] for r in comp["quotations"])

    # Either tied bidder can be awarded without a reason
    tied_winner = comp["quotations"][1]["quotation_id"]
    res = client.post(f"{API}/rfqs/{rfq_id}/award", json={"quotation_id": tied_winner}, headers=ph)
    assert res.status_code == 200
    original_snapshot = res.json()["rfq"]["score_snapshot"]

    # Invalid weight sum returns 422
    assert client.patch(f"{API}/settings/rfq_weight_price", json={"value": 80}, headers=ah).status_code == 200
    bad_comp = client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=ph)
    assert bad_comp.status_code == 422
    assert bad_comp.json()["code"] == "invalid_scoring_weights"

    # Fix weights to sum to 100 (80/10/10) -> live comparison reflects new weights, snapshot stays intact
    assert client.patch(f"{API}/settings/rfq_weight_delivery", json={"value": 10}, headers=ah).status_code == 200
    assert client.patch(f"{API}/settings/rfq_weight_rating", json={"value": 10}, headers=ah).status_code == 200
    new_comp = client.get(f"{API}/rfqs/{rfq_id}/comparison", headers=ph).json()
    assert new_comp["weights"] == {"price": 80, "delivery": 10, "rating": 10}
    detail = client.get(f"{API}/rfqs/{rfq_id}", headers=ph).json()["rfq"]
    assert detail["score_snapshot"] == original_snapshot

    # Vendor cannot edit rating; out-of-range rating returns 422
    assert client.patch(f"{API}/vendors/{va.vendor_id}/rating", json={"rating": "5.00"}, headers=vha).status_code == 403
    assert client.patch(f"{API}/vendors/{va.vendor_id}/rating", json={"rating": "5.50"}, headers=ph).status_code == 422
    assert client.patch(f"{API}/vendors/{va.vendor_id}/rating", json={"rating": "0.50"}, headers=ph).status_code == 422
