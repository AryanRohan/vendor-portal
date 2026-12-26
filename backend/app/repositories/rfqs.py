"""RFQ queries with centralized R8 invitation isolation.

Vendors can ONLY see published RFQs (never 'draft') to which they are invited.
Any other RFQ returns the exact same 404 as a missing ID.
"""
from uuid import UUID

from sqlalchemy import exists, func, or_, select, text
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import RFQ, RFQInvitation, RFQItem, User, Vendor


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


def counts_for_rfqs(db: Session, rfq_ids: list[UUID]) -> tuple[dict[UUID, int], dict[UUID, int]]:
    if not rfq_ids:
        return {}, {}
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
    return item_counts, inv_counts
