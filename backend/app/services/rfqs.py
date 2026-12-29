from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import security
from app.errors import AppError
from app.models import (
    RFQ,
    Quotation,
    QuotationItem,
    QuotationRevision,
    RFQInvitation,
    RFQItem,
    User,
    Vendor,
)
from app.repositories import purchase_orders as po_repo
from app.repositories import rfqs as repo
from app.repositories import settings as settings_repo
from app.services import audit
from app.services import purchase_orders as po_service

_TWO_DP = Decimal("0.01")
_HUNDRED = Decimal("100")
_FIVE = Decimal("5.00")


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_sealed(rfq: RFQ, moment: datetime | None = None) -> bool:
    check = moment or security.now()
    return check < _normalize_utc(rfq.deadline)


def _validate_approved_vendors(db: Session, vendor_ids: list[UUID]) -> list[UUID]:
    unique_ids = list(dict.fromkeys(vendor_ids))
    if not unique_ids:
        return []
    found = {v.id: v for v in db.scalars(select(Vendor).where(Vendor.id.in_(unique_ids))).all()}
    missing = [str(vid) for vid in unique_ids if vid not in found]
    if missing:
        raise AppError(404, "vendor_not_found", "One or more invited vendors do not exist", {"vendor_ids": ", ".join(missing)})
    not_approved = [f"{found[vid].vendor_code} ({found[vid].status})" for vid in unique_ids if found[vid].status != "approved"]
    if not_approved:
        raise AppError(
            409,
            "vendor_not_approved",
            "Only approved vendors can be invited to an RFQ",
            {"vendors": ", ".join(not_approved)},
        )
    return unique_ids


def _rfq_to_dict(
    rfq: RFQ,
    user: User,
    item_count: int,
    invited_count: int,
    bids_received: int,
    my_submitted: bool | None,
    po_ref: tuple[UUID, str] | None = None,
) -> dict:
    is_vendor = user.role == "vendor"
    return {
        "id": rfq.id,
        "rfq_code": rfq.rfq_code,
        "title": rfq.title,
        "description": rfq.description,
        "deadline": rfq.deadline,
        "status": rfq.status,
        "cancel_reason": rfq.cancel_reason,
        "created_by": rfq.created_by,
        "published_at": rfq.published_at,
        "cancelled_at": rfq.cancelled_at,
        "awarded_quotation_id": None if is_vendor else rfq.awarded_quotation_id,
        "awarded_by": None if is_vendor else rfq.awarded_by,
        "awarded_at": rfq.awarded_at,
        "award_reason": None if is_vendor else rfq.award_reason,
        "score_snapshot": None if is_vendor else rfq.score_snapshot,
        "created_at": rfq.created_at,
        "updated_at": rfq.updated_at,
        "item_count": item_count,
        # Vendors never learn competitor invitation or bid counts (R8/R9).
        "invited_count": None if is_vendor else invited_count,
        "bids_received": None if is_vendor else bids_received,
        "bids_sealed": _is_sealed(rfq),
        "my_quotation_submitted": my_submitted if is_vendor else None,
        # Draft PO references remain hidden from vendors until issued (R12).
        "purchase_order_id": None if (is_vendor or po_ref is None) else po_ref[0],
        "purchase_order_code": None if (is_vendor or po_ref is None) else po_ref[1],
    }


def list_rfqs_out(db: Session, user: User, **filters) -> list[dict]:
    rows = repo.list_rfqs(db, user, **filters)
    ids = [r.id for r in rows]
    item_counts, inv_counts, bid_counts = repo.counts_for_rfqs(db, ids)
    po_refs = {} if user.role == "vendor" else po_repo.po_refs_by_rfq_ids(db, ids)
    submitted_ids = repo.vendor_submitted_rfq_ids(db, user.vendor_id, ids) if user.role == "vendor" else set()
    return [
        _rfq_to_dict(
            r,
            user,
            item_counts.get(r.id, 0),
            inv_counts.get(r.id, 0),
            bid_counts.get(r.id, 0),
            r.id in submitted_ids if user.role == "vendor" else None,
            po_refs.get(r.id),
        )
        for r in rows
    ]


def get_rfq_detail(db: Session, user: User, rfq_id: UUID) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id)
    items = repo.list_items(db, rfq.id)
    is_vendor = user.role == "vendor"
    invitations = None if is_vendor else repo.list_invitations(db, rfq.id)
    _, _, bid_counts = repo.counts_for_rfqs(db, [rfq.id])
    po_refs = {} if is_vendor else po_repo.po_refs_by_rfq_ids(db, [rfq.id])
    my_submitted = (repo.get_quotation(db, rfq.id, user.vendor_id) is not None) if is_vendor else None
    inv_count = 0 if invitations is None else len(invitations)
    return {
        "rfq": _rfq_to_dict(
            rfq,
            user,
            len(items),
            inv_count,
            bid_counts.get(rfq.id, 0),
            my_submitted,
            po_refs.get(rfq.id),
        ),
        "items": items,
        "invitations": invitations,
    }


def _replace_items(db: Session, rfq_id: UUID, items: list[dict]) -> None:
    db.execute(delete(RFQItem).where(RFQItem.rfq_id == rfq_id))
    for idx, item in enumerate(items, start=1):
        db.add(
            RFQItem(
                rfq_id=rfq_id,
                line_order=idx,
                description=item["description"].strip(),
                quantity=item["quantity"],
                unit=item["unit"].strip(),
            )
        )


def _replace_invitations(db: Session, rfq_id: UUID, vendor_ids: list[UUID], actor_id: UUID) -> None:
    db.execute(delete(RFQInvitation).where(RFQInvitation.rfq_id == rfq_id))
    for vid in vendor_ids:
        db.add(RFQInvitation(rfq_id=rfq_id, vendor_id=vid, invited_by=actor_id))


def create_rfq(db: Session, user: User, data: dict) -> dict:
    vendor_ids = _validate_approved_vendors(db, data.get("vendor_ids") or [])
    deadline = _normalize_utc(data["deadline"])
    rfq = RFQ(
        rfq_code=repo.next_rfq_code(db),
        title=data["title"].strip(),
        description=(data.get("description") or "").strip() or None,
        deadline=deadline,
        status="draft",
        created_by=user.id,
    )
    db.add(rfq)
    db.flush()
    if data.get("items"):
        _replace_items(db, rfq.id, data["items"])
    if vendor_ids:
        _replace_invitations(db, rfq.id, vendor_ids, user.id)
    audit.record(
        db,
        user.id,
        "rfq.created",
        "rfq",
        rfq.id,
        None,
        {
            "rfq_code": rfq.rfq_code,
            "title": rfq.title,
            "deadline": deadline.isoformat(),
            "status": "draft",
            "item_count": len(data.get("items") or []),
            "invited_count": len(vendor_ids),
        },
    )
    db.commit()
    return get_rfq_detail(db, user, rfq.id)


def update_rfq(db: Session, user: User, rfq_id: UUID, data: dict) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id, lock=True)
    if rfq.status != "draft":
        raise AppError(409, "invalid_transition", "Only a draft RFQ can be edited")
    old: dict = {}
    new: dict = {}
    if "title" in data and data["title"] is not None:
        clean = data["title"].strip()
        if clean != rfq.title:
            old["title"], new["title"] = rfq.title, clean
            rfq.title = clean
    if "description" in data:
        clean = (data["description"] or "").strip() or None
        if clean != rfq.description:
            old["description"], new["description"] = rfq.description, clean
            rfq.description = clean
    if "deadline" in data and data["deadline"] is not None:
        deadline = _normalize_utc(data["deadline"])
        if deadline != rfq.deadline:
            old["deadline"], new["deadline"] = rfq.deadline.isoformat(), deadline.isoformat()
            rfq.deadline = deadline
    if "items" in data and data["items"] is not None:
        _replace_items(db, rfq.id, data["items"])
        new["item_count"] = len(data["items"])
    if "vendor_ids" in data and data["vendor_ids"] is not None:
        vendor_ids = _validate_approved_vendors(db, data["vendor_ids"])
        _replace_invitations(db, rfq.id, vendor_ids, user.id)
        new["invited_count"] = len(vendor_ids)
    if new:
        audit.record(db, user.id, "rfq.updated", "rfq", rfq.id, old, new)
    db.commit()
    return get_rfq_detail(db, user, rfq.id)


def publish_rfq(db: Session, user: User, rfq_id: UUID) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id, lock=True)
    if rfq.status != "draft":
        raise AppError(409, "invalid_transition", f"Cannot publish an RFQ in '{rfq.status}' status")

    items = repo.list_items(db, rfq.id)
    invitations = repo.list_invitations(db, rfq.id)
    missing: dict[str, str] = {}
    if not items:
        missing["items"] = "Add at least one line item"
    if not invitations:
        missing["vendor_ids"] = "Invite at least one approved vendor"
    moment = security.now()
    if _normalize_utc(rfq.deadline) <= moment:
        missing["deadline"] = "Deadline must be in the future"
    if missing:
        raise AppError(422, "incomplete_rfq", "Complete all required RFQ fields before publishing", missing)

    _validate_approved_vendors(db, [inv["vendor_id"] for inv in invitations])

    rfq.status = "open"
    rfq.published_at = moment
    audit.record(
        db,
        user.id,
        "rfq.published",
        "rfq",
        rfq.id,
        {"status": "draft"},
        {"status": "open", "invited_count": len(invitations)},
    )
    db.commit()
    return get_rfq_detail(db, user, rfq.id)


def cancel_rfq(db: Session, user: User, rfq_id: UUID, reason: str) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id, lock=True)
    if rfq.status not in ("draft", "open"):
        raise AppError(409, "invalid_transition", f"Cannot cancel an RFQ in '{rfq.status}' status")
    old_status = rfq.status
    rfq.status = "cancelled"
    rfq.cancel_reason = reason.strip()
    rfq.cancelled_at = security.now()
    audit.record(
        db,
        user.id,
        "rfq.cancelled",
        "rfq",
        rfq.id,
        {"status": old_status},
        {"status": "cancelled", "reason": rfq.cancel_reason},
    )
    db.commit()
    return get_rfq_detail(db, user, rfq.id)


def submit_quotation(db: Session, user: User, rfq_id: UUID, data: dict) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id, lock=True)
    if rfq.status != "open":
        raise AppError(409, "invalid_transition", "Quotations can only be submitted for open RFQs")

    vendor = db.get(Vendor, user.vendor_id)
    if vendor is None or vendor.status != "approved":
        raise AppError(409, "vendor_not_approved", "Only approved vendors can submit quotations")

    moment = security.now()
    if moment >= _normalize_utc(rfq.deadline):
        raise AppError(409, "deadline_passed", "The deadline for this RFQ has passed")

    rfq_items = {it.id: it for it in repo.list_items(db, rfq.id)}
    submitted_items = data["items"]
    submitted_ids = [it["rfq_item_id"] for it in submitted_items]
    if len(submitted_ids) != len(set(submitted_ids)):
        raise AppError(422, "validation_error", "Duplicate line item in quotation")
    if set(submitted_ids) != set(rfq_items.keys()):
        raise AppError(
            422,
            "validation_error",
            "Provide a unit price for every RFQ line item",
            {"items": "Exact match with RFQ line items is required"},
        )

    quotation = repo.get_quotation(db, rfq.id, vendor.id, lock=True)
    if quotation is None:
        quotation = Quotation(rfq_id=rfq.id, vendor_id=vendor.id, current_revision_no=1)
        db.add(quotation)
        db.flush()
        rev_no = 1
    else:
        rev_no = quotation.current_revision_no + 1
        quotation.current_revision_no = rev_no

    total = Decimal("0.00")
    line_rows: list[QuotationItem] = []
    for entry in submitted_items:
        rfq_item = rfq_items[entry["rfq_item_id"]]
        unit_price = Decimal(entry["unit_price"]).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        line_total = (unit_price * rfq_item.quantity).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        total += line_total
        line_rows.append(
            QuotationItem(
                rfq_item_id=rfq_item.id,
                unit_price=unit_price,
                line_total=line_total,
            )
        )

    rev = QuotationRevision(
        quotation_id=quotation.id,
        revision_no=rev_no,
        delivery_days=data["delivery_days"],
        notes=(data.get("notes") or "").strip() or None,
        total_amount=total,
        submitted_at=moment,
    )
    db.add(rev)
    db.flush()
    for row in line_rows:
        row.revision_id = rev.id
        db.add(row)

    # IMPORTANT (R9): NEVER store prices, totals, or delivery days in audit_logs
    # so even an Admin reading the audit log cannot peek at sealed bids early.
    audit.record(
        db,
        user.id,
        "quotation.submitted",
        "quotation",
        quotation.id,
        None,
        {
            "rfq_code": rfq.rfq_code,
            "vendor_code": vendor.vendor_code,
            "revision_no": rev_no,
            "item_count": len(line_rows),
        },
    )
    db.commit()
    return repo.get_revision_with_items(db, quotation, rev_no)


def get_own_quotation(db: Session, user: User, rfq_id: UUID) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id)
    quotation = repo.get_quotation(db, rfq.id, user.vendor_id)
    if quotation is None:
        raise AppError(404, "not_found", "Quotation not found")
    return repo.get_revision_with_items(db, quotation)


def list_own_quotation_revisions(db: Session, user: User, rfq_id: UUID) -> list[dict]:
    rfq = repo.get_rfq(db, user, rfq_id)
    quotation = repo.get_quotation(db, rfq.id, user.vendor_id)
    if quotation is None:
        raise AppError(404, "not_found", "Quotation not found")
    return repo.list_revisions_with_items(db, quotation)


def list_unsealed_quotations(db: Session, user: User, rfq_id: UUID) -> list[dict]:
    rfq = repo.get_rfq(db, user, rfq_id)
    if _is_sealed(rfq):
        raise AppError(
            409,
            "bids_sealed",
            "Bids are sealed until the RFQ deadline passes",
            {"deadline": _normalize_utc(rfq.deadline).isoformat()},
        )
    quotations = repo.list_quotations_for_rfq(db, rfq.id)
    return [repo.get_revision_with_items(db, q) for q in quotations]


def list_unsealed_quotation_revisions(db: Session, user: User, rfq_id: UUID, quotation_id: UUID) -> list[dict]:
    rfq = repo.get_rfq(db, user, rfq_id)
    if _is_sealed(rfq):
        raise AppError(
            409,
            "bids_sealed",
            "Bids are sealed until the RFQ deadline passes",
            {"deadline": _normalize_utc(rfq.deadline).isoformat()},
        )
    quotation = repo.get_quotation_by_id(db, rfq.id, quotation_id)
    if quotation is None:
        raise AppError(404, "not_found", "Quotation not found")
    return repo.list_revisions_with_items(db, quotation)


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _get_scoring_weights(db: Session) -> dict[str, int]:
    w_price = settings_repo.get_value(db, "rfq_weight_price", 60)
    w_delivery = settings_repo.get_value(db, "rfq_weight_delivery", 25)
    w_rating = settings_repo.get_value(db, "rfq_weight_rating", 15)
    vals = {"price": w_price, "delivery": w_delivery, "rating": w_rating}
    if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 or v > 100 for v in vals.values()):
        raise AppError(422, "invalid_scoring_weights", "Scoring weights must be integers between 0 and 100")
    total = sum(vals.values())
    if total != 100:
        raise AppError(
            422,
            "invalid_scoring_weights",
            f"Scoring weights must sum to 100 (currently {total})",
            {k: str(v) for k, v in vals.items()},
        )
    return vals


def _build_comparison(db: Session, rfq: RFQ) -> dict:
    weights = _get_scoring_weights(db)
    quotations = repo.list_quotations_for_rfq(db, rfq.id)
    rfq_items = repo.list_items(db, rfq.id)
    loaded = [repo.get_revision_with_items(db, q) for q in quotations]

    entries: list[dict] = []
    if loaded:
        vendor_ids = [q["vendor_id"] for q in loaded]
        vendors_by_id = {
            v.id: v for v in db.scalars(select(Vendor).where(Vendor.id.in_(vendor_ids))).all()
        }
        min_price = min(q["total_amount"] for q in loaded)
        min_days = min(q["delivery_days"] for q in loaded)

        for q in loaded:
            vendor_rating = vendors_by_id[q["vendor_id"]].rating
            if min_price == 0:
                price_score = _HUNDRED if q["total_amount"] == 0 else Decimal("0.00")
            else:
                price_score = _q2((min_price / q["total_amount"]) * _HUNDRED)
            delivery_score = _q2((Decimal(min_days) / Decimal(q["delivery_days"])) * _HUNDRED)
            rating_score = _q2((vendor_rating / _FIVE) * _HUNDRED)
            total_score = _q2(
                (
                    price_score * Decimal(weights["price"])
                    + delivery_score * Decimal(weights["delivery"])
                    + rating_score * Decimal(weights["rating"])
                )
                / _HUNDRED
            )
            entries.append(
                {
                    "quotation_id": q["id"],
                    "vendor_id": q["vendor_id"],
                    "vendor_code": q["vendor_code"],
                    "vendor_name": q["vendor_name"],
                    "revision_no": q["revision_no"],
                    "total_amount": q["total_amount"],
                    "delivery_days": q["delivery_days"],
                    "vendor_rating": vendor_rating,
                    "submitted_at": q["submitted_at"],
                    "price_score": price_score,
                    "delivery_score": delivery_score,
                    "rating_score": rating_score,
                    "total_score": total_score,
                    "rank": 1,
                    "is_top_score": False,
                    "is_awarded": rfq.awarded_quotation_id == q["id"],
                }
            )

        entries.sort(
            key=lambda e: (-e["total_score"], e["total_amount"], e["delivery_days"], e["vendor_name"])
        )
        top_score = entries[0]["total_score"]
        current_rank = 1
        for idx, entry in enumerate(entries):
            if idx > 0 and entry["total_score"] < entries[idx - 1]["total_score"]:
                current_rank = idx + 1
            entry["rank"] = current_rank
            entry["is_top_score"] = entry["total_score"] == top_score

    # Side-by-side line-item comparison aligned to sorted entry order
    item_lookup = {
        q["id"]: {it["rfq_item_id"]: it for it in q["items"]} for q in loaded
    }
    matrix: list[dict] = []
    for rfq_item in rfq_items:
        bids = []
        for entry in entries:
            it = item_lookup[entry["quotation_id"]].get(rfq_item.id)
            if it is not None:
                bids.append(
                    {
                        "quotation_id": entry["quotation_id"],
                        "vendor_id": entry["vendor_id"],
                        "unit_price": it["unit_price"],
                        "line_total": it["line_total"],
                        "is_lowest": False,
                    }
                )
        if bids:
            min_unit = min(b["unit_price"] for b in bids)
            for b in bids:
                b["is_lowest"] = b["unit_price"] == min_unit
        matrix.append(
            {
                "rfq_item_id": rfq_item.id,
                "line_order": rfq_item.line_order,
                "description": rfq_item.description,
                "quantity": rfq_item.quantity,
                "unit": rfq_item.unit,
                "bids": bids,
            }
        )

    return {
        "rfq_id": rfq.id,
        "rfq_status": rfq.status,
        "weights": weights,
        "quotations": entries,
        "items": matrix,
        "awarded_quotation_id": rfq.awarded_quotation_id,
        "award_reason": rfq.award_reason,
        "awarded_at": rfq.awarded_at,
    }


def get_rfq_comparison(db: Session, user: User, rfq_id: UUID) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id)
    if _is_sealed(rfq):
        raise AppError(
            409,
            "bids_sealed",
            "Comparison is available only after the RFQ deadline passes",
            {"deadline": _normalize_utc(rfq.deadline).isoformat()},
        )
    return _build_comparison(db, rfq)


def award_rfq(db: Session, user: User, rfq_id: UUID, quotation_id: UUID, reason: str | None) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id, lock=True)
    if rfq.status != "open":
        raise AppError(409, "invalid_transition", f"Cannot award an RFQ in '{rfq.status}' status")
    if _is_sealed(rfq):
        raise AppError(
            409,
            "bids_sealed",
            "An RFQ can only be awarded after the deadline passes",
            {"deadline": _normalize_utc(rfq.deadline).isoformat()},
        )

    comparison = _build_comparison(db, rfq)
    chosen = next((e for e in comparison["quotations"] if e["quotation_id"] == quotation_id), None)
    if chosen is None:
        raise AppError(404, "not_found", "Quotation not found for this RFQ")

    clean_reason = (reason or "").strip() or None
    if not chosen["is_top_score"] and not clean_reason:
        raise AppError(
            422,
            "override_reason_required",
            "Provide a written reason when awarding a bid other than the top score",
            {"reason": "Required because the selected quotation is not ranked #1"},
        )

    moment = security.now()
    snapshot = {
        "weights": comparison["weights"],
        "winner": {
            "quotation_id": str(chosen["quotation_id"]),
            "vendor_id": str(chosen["vendor_id"]),
            "vendor_code": chosen["vendor_code"],
            "vendor_name": chosen["vendor_name"],
            "total_amount": str(chosen["total_amount"]),
            "delivery_days": chosen["delivery_days"],
            "vendor_rating": str(chosen["vendor_rating"]),
            "total_score": str(chosen["total_score"]),
            "rank": chosen["rank"],
            "is_top_score": chosen["is_top_score"],
        },
        "scores": [
            {
                "quotation_id": str(e["quotation_id"]),
                "vendor_code": e["vendor_code"],
                "vendor_name": e["vendor_name"],
                "total_amount": str(e["total_amount"]),
                "delivery_days": e["delivery_days"],
                "vendor_rating": str(e["vendor_rating"]),
                "price_score": str(e["price_score"]),
                "delivery_score": str(e["delivery_score"]),
                "rating_score": str(e["rating_score"]),
                "total_score": str(e["total_score"]),
                "rank": e["rank"],
            }
            for e in comparison["quotations"]
        ],
    }

    rfq.status = "awarded"
    rfq.awarded_quotation_id = chosen["quotation_id"]
    rfq.awarded_by = user.id
    rfq.awarded_at = moment
    rfq.award_reason = clean_reason
    rfq.score_snapshot = snapshot

    po = po_service.create_draft_po_for_award(db, user, rfq, chosen["quotation_id"])

    audit.record(
        db,
        user.id,
        "rfq.awarded",
        "rfq",
        rfq.id,
        {"status": "open"},
        {
            "status": "awarded",
            "awarded_quotation_id": str(chosen["quotation_id"]),
            "purchase_order_id": str(po.id),
            "purchase_order_code": po.po_code,
            "vendor_code": chosen["vendor_code"],
            "total_score": str(chosen["total_score"]),
            "is_top_score": chosen["is_top_score"],
            "reason": clean_reason,
        },
    )
    db.commit()
    return get_rfq_detail(db, user, rfq.id)
