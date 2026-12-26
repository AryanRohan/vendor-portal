from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import security
from app.errors import AppError
from app.models import RFQ, RFQInvitation, RFQItem, User, Vendor
from app.repositories import rfqs as repo
from app.services import audit


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_approved_vendors(db: Session, vendor_ids: list[UUID]) -> list[UUID]:
    """Deduplicate vendor IDs and confirm every invited vendor exists and is approved (R8)."""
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


def _rfq_to_dict(rfq: RFQ, user: User, item_count: int, invited_count: int) -> dict:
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
        "created_at": rfq.created_at,
        "updated_at": rfq.updated_at,
        "item_count": item_count,
        # Never expose how many competitors are invited to a vendor (R8/R2).
        "invited_count": None if user.role == "vendor" else invited_count,
    }


def list_rfqs_out(db: Session, user: User, **filters) -> list[dict]:
    rows = repo.list_rfqs(db, user, **filters)
    item_counts, inv_counts = repo.counts_for_rfqs(db, [r.id for r in rows])
    return [_rfq_to_dict(r, user, item_counts.get(r.id, 0), inv_counts.get(r.id, 0)) for r in rows]


def get_rfq_detail(db: Session, user: User, rfq_id: UUID) -> dict:
    rfq = repo.get_rfq(db, user, rfq_id)
    items = repo.list_items(db, rfq.id)
    invitations = None if user.role == "vendor" else repo.list_invitations(db, rfq.id)
    inv_count = 0 if invitations is None else len(invitations)
    return {
        "rfq": _rfq_to_dict(rfq, user, len(items), inv_count),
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

    # Re-check every invited vendor is still approved (e.g. not suspended after draft creation).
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
