"""RFQ and quotation queries with centralized R8/R9 isolation.

Vendors can ONLY see published RFQs (never 'draft') to which they are invited.
Any other RFQ returns the exact same 404 as a missing ID.
"""
from uuid import UUID

from sqlalchemy import exists, func, or_, select, text
from sqlalchemy.orm import Session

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


def next_rfq_code(db: Session) -> str:
    n = db.execute(text("SELECT nextval('rfq_code_seq')")).scalar_one()
    return f"RFQ-{n:04d}"


def scoped_rfqs(stmt, user: User):
    if user.role == "vendor":
        invited = exists(
            select(RFQInvitation.id).where(
                RFQInvitation.rfq_id == RFQ.id,
                RFQInvitation.vendor_id == user.vendor_id,
            )
        )
        return stmt.where(RFQ.status != "draft", invited)
    return stmt


_SORT_MAP = {
    "deadline": RFQ.deadline.asc(),
    "-deadline": RFQ.deadline.desc(),
    "title": RFQ.title.asc(),
    "-title": RFQ.title.desc(),
    "updated_at": RFQ.updated_at.asc(),
    "-updated_at": RFQ.updated_at.desc(),
}


def list_rfqs(
    db: Session,
    user: User,
    *,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
    q: str | None = None,
    sort: str = "-updated_at",
) -> list[RFQ]:
    stmt = scoped_rfqs(select(RFQ), user)
    if status:
        stmt = stmt.where(RFQ.status == status)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(RFQ.title.ilike(pattern), RFQ.rfq_code.ilike(pattern)))
    order = _SORT_MAP.get(sort, RFQ.updated_at.desc())
    return list(db.scalars(stmt.order_by(order, RFQ.id).limit(limit).offset(offset)).all())


def get_rfq(db: Session, user: User, rfq_id: UUID, lock: bool = False) -> RFQ:
    stmt = scoped_rfqs(select(RFQ).where(RFQ.id == rfq_id), user)
    if lock:
        stmt = stmt.with_for_update()
    rfq = db.scalar(stmt)
    if rfq is None:
        raise AppError(404, "not_found", "RFQ not found")
    return rfq


def rfq_summary(db: Session) -> dict:
    counts = dict(db.execute(select(RFQ.status, func.count()).group_by(RFQ.status)).all())
    return {"total": sum(counts.values()), "by_status": counts}


def list_items(db: Session, rfq_id: UUID) -> list[RFQItem]:
    stmt = select(RFQItem).where(RFQItem.rfq_id == rfq_id).order_by(RFQItem.line_order, RFQItem.id)
    return list(db.scalars(stmt).all())


def list_invitations(db: Session, rfq_id: UUID) -> list[dict]:
    stmt = (
        select(RFQInvitation, Vendor)
        .join(Vendor, Vendor.id == RFQInvitation.vendor_id)
        .where(RFQInvitation.rfq_id == rfq_id)
        .order_by(Vendor.name, Vendor.id)
    )
    return [
        {
            "vendor_id": vendor.id,
            "vendor_code": vendor.vendor_code,
            "vendor_name": vendor.name,
            "vendor_status": vendor.status,
            "invited_at": inv.invited_at,
        }
        for inv, vendor in db.execute(stmt).all()
    ]


def counts_for_rfqs(
    db: Session, rfq_ids: list[UUID]
) -> tuple[dict[UUID, int], dict[UUID, int], dict[UUID, int]]:
    if not rfq_ids:
        return {}, {}, {}
    item_counts = dict(
        db.execute(
            select(RFQItem.rfq_id, func.count())
            .where(RFQItem.rfq_id.in_(rfq_ids))
            .group_by(RFQItem.rfq_id)
        ).all()
    )
    inv_counts = dict(
        db.execute(
            select(RFQInvitation.rfq_id, func.count())
            .where(RFQInvitation.rfq_id.in_(rfq_ids))
            .group_by(RFQInvitation.rfq_id)
        ).all()
    )
    bid_counts = dict(
        db.execute(
            select(Quotation.rfq_id, func.count())
            .where(Quotation.rfq_id.in_(rfq_ids))
            .group_by(Quotation.rfq_id)
        ).all()
    )
    return item_counts, inv_counts, bid_counts


def vendor_submitted_rfq_ids(db: Session, vendor_id: UUID, rfq_ids: list[UUID]) -> set[UUID]:
    if not rfq_ids:
        return set()
    return set(
        db.scalars(
            select(Quotation.rfq_id).where(
                Quotation.vendor_id == vendor_id,
                Quotation.rfq_id.in_(rfq_ids),
            )
        ).all()
    )


def get_quotation(db: Session, rfq_id: UUID, vendor_id: UUID, lock: bool = False) -> Quotation | None:
    stmt = select(Quotation).where(Quotation.rfq_id == rfq_id, Quotation.vendor_id == vendor_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_revision_with_items(db: Session, quotation: Quotation, revision_no: int | None = None) -> dict:
    rev_no = revision_no if revision_no is not None else quotation.current_revision_no
    rev = db.scalar(
        select(QuotationRevision).where(
            QuotationRevision.quotation_id == quotation.id,
            QuotationRevision.revision_no == rev_no,
        )
    )
    vendor = db.get(Vendor, quotation.vendor_id)
    rows = db.execute(
        select(QuotationItem, RFQItem)
        .join(RFQItem, RFQItem.id == QuotationItem.rfq_item_id)
        .where(QuotationItem.revision_id == rev.id)
        .order_by(RFQItem.line_order, RFQItem.id)
    ).all()
    return {
        "id": quotation.id,
        "rfq_id": quotation.rfq_id,
        "vendor_id": quotation.vendor_id,
        "vendor_code": vendor.vendor_code,
        "vendor_name": vendor.name,
        "revision_no": rev.revision_no,
        "delivery_days": rev.delivery_days,
        "notes": rev.notes,
        "total_amount": rev.total_amount,
        "submitted_at": rev.submitted_at,
        "items": [
            {
                "rfq_item_id": rfq_item.id,
                "description": rfq_item.description,
                "quantity": rfq_item.quantity,
                "unit": rfq_item.unit,
                "unit_price": q_item.unit_price,
                "line_total": q_item.line_total,
            }
            for q_item, rfq_item in rows
        ],
    }


def get_quotation_by_id(db: Session, rfq_id: UUID, quotation_id: UUID) -> Quotation | None:
    return db.scalar(
        select(Quotation).where(Quotation.id == quotation_id, Quotation.rfq_id == rfq_id)
    )


def list_revisions_with_items(db: Session, quotation: Quotation) -> list[dict]:
    revs = list(
        db.scalars(
            select(QuotationRevision)
            .where(QuotationRevision.quotation_id == quotation.id)
            .order_by(QuotationRevision.revision_no.desc())
        ).all()
    )
    if not revs:
        return []
    vendor = db.get(Vendor, quotation.vendor_id)
    rev_ids = [r.id for r in revs]
    item_rows = db.execute(
        select(QuotationItem, RFQItem)
        .join(RFQItem, RFQItem.id == QuotationItem.rfq_item_id)
        .where(QuotationItem.revision_id.in_(rev_ids))
        .order_by(RFQItem.line_order, RFQItem.id)
    ).all()
    items_by_rev: dict[UUID, list[dict]] = {r.id: [] for r in revs}
    for q_item, rfq_item in item_rows:
        items_by_rev[q_item.revision_id].append(
            {
                "rfq_item_id": rfq_item.id,
                "description": rfq_item.description,
                "quantity": rfq_item.quantity,
                "unit": rfq_item.unit,
                "unit_price": q_item.unit_price,
                "line_total": q_item.line_total,
            }
        )
    return [
        {
            "id": quotation.id,
            "rfq_id": quotation.rfq_id,
            "vendor_id": quotation.vendor_id,
            "vendor_code": vendor.vendor_code,
            "vendor_name": vendor.name,
            "revision_no": rev.revision_no,
            "delivery_days": rev.delivery_days,
            "notes": rev.notes,
            "total_amount": rev.total_amount,
            "submitted_at": rev.submitted_at,
            "items": items_by_rev[rev.id],
        }
        for rev in revs
    ]


def list_quotations_for_rfq(db: Session, rfq_id: UUID) -> list[Quotation]:
    stmt = (
        select(Quotation)
        .join(Vendor, Vendor.id == Quotation.vendor_id)
        .where(Quotation.rfq_id == rfq_id)
        .order_by(Vendor.name, Vendor.id)
    )
    return list(db.scalars(stmt).all())
