"""Purchase order queries with centralized R2/R12 vendor isolation.

Vendors can ONLY see their own purchase orders once issued (never draft or
internal-approval orders). Any other PO returns the exact same 404 as missing.
"""
from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, aliased

from app.errors import AppError
from app.models import Approval, POItem, POVersion, PurchaseOrder, RFQ, User, Vendor

_VENDOR_VISIBLE_STATUSES = ("issued", "acknowledged", "cancelled")


def next_po_code(db: Session) -> str:
    n = db.execute(text("SELECT nextval('po_code_seq')")).scalar_one()
    return f"PO-{n:04d}"


def scoped_pos(stmt, user: User):
    if user.role == "vendor":
        return stmt.where(
            PurchaseOrder.vendor_id == user.vendor_id,
            PurchaseOrder.status.in_(_VENDOR_VISIBLE_STATUSES),
        )
    return stmt


_SORT_MAP = {
    "updated_at": PurchaseOrder.updated_at.asc(),
    "-updated_at": PurchaseOrder.updated_at.desc(),
    "total_amount": PurchaseOrder.total_amount.asc(),
    "-total_amount": PurchaseOrder.total_amount.desc(),
    "po_code": PurchaseOrder.po_code.asc(),
    "-po_code": PurchaseOrder.po_code.desc(),
}


def list_pos(
    db: Session,
    user: User,
    *,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
    q: str | None = None,
    sort: str = "-updated_at",
) -> list[dict]:
    stmt = (
        select(PurchaseOrder, RFQ.rfq_code, RFQ.title, Vendor.vendor_code, Vendor.name)
        .join(RFQ, RFQ.id == PurchaseOrder.rfq_id)
        .join(Vendor, Vendor.id == PurchaseOrder.vendor_id)
    )
    stmt = scoped_pos(stmt, user)
    if status:
        stmt = stmt.where(PurchaseOrder.status == status)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                PurchaseOrder.po_code.ilike(pattern),
                RFQ.rfq_code.ilike(pattern),
                RFQ.title.ilike(pattern),
                Vendor.name.ilike(pattern),
            )
        )
    order = _SORT_MAP.get(sort, PurchaseOrder.updated_at.desc())
    rows = db.execute(stmt.order_by(order, PurchaseOrder.id).limit(limit).offset(offset)).all()
    return [_row_to_dict(po, rfq_code, rfq_title, vendor_code, vendor_name) for po, rfq_code, rfq_title, vendor_code, vendor_name in rows]


def _row_to_dict(po: PurchaseOrder, rfq_code: str, rfq_title: str, vendor_code: str, vendor_name: str) -> dict:
    return {
        "id": po.id,
        "po_code": po.po_code,
        "rfq_id": po.rfq_id,
        "rfq_code": rfq_code,
        "rfq_title": rfq_title,
        "quotation_id": po.quotation_id,
        "vendor_id": po.vendor_id,
        "vendor_code": vendor_code,
        "vendor_name": vendor_name,
        "status": po.status,
        "current_version_no": po.current_version_no,
        "total_amount": po.total_amount,
        "created_by": po.created_by,
        "issued_at": po.issued_at,
        "issued_by": po.issued_by,
        "cancelled_at": po.cancelled_at,
        "cancel_reason": po.cancel_reason,
        "acknowledged_at": po.acknowledged_at,
        "acknowledged_version_no": po.acknowledged_version_no,
        "created_at": po.created_at,
        "updated_at": po.updated_at,
    }


def get_po_model(db: Session, user: User, po_id: UUID, lock: bool = False) -> PurchaseOrder:
    stmt = scoped_pos(select(PurchaseOrder).where(PurchaseOrder.id == po_id), user)
    if lock:
        stmt = stmt.with_for_update()
    po = db.scalar(stmt)
    if po is None:
        raise AppError(404, "not_found", "Purchase order not found")
    return po


def get_pending_approval(db: Session, po_id: UUID, lock: bool = False) -> Approval | None:
    stmt = select(Approval).where(Approval.po_id == po_id, Approval.decision == "pending")
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def list_approvals(db: Session, po_id: UUID) -> list[dict]:
    req_user = aliased(User)
    dec_user = aliased(User)
    rows = db.execute(
        select(Approval, req_user.name, dec_user.name)
        .outerjoin(req_user, req_user.id == Approval.requested_by)
        .outerjoin(dec_user, dec_user.id == Approval.decided_by)
        .where(Approval.po_id == po_id)
        .order_by(Approval.requested_at.desc(), Approval.id.desc())
    ).all()
    return [
        {
            "id": a.id,
            "po_id": a.po_id,
            "version_no": a.version_no,
            "requested_by": a.requested_by,
            "requested_by_name": req_name,
            "decided_by": a.decided_by,
            "decided_by_name": dec_name,
            "decision": a.decision,
            "note": a.note,
            "threshold_amount": a.threshold_amount,
            "requested_at": a.requested_at,
            "decided_at": a.decided_at,
        }
        for a, req_name, dec_name in rows
    ]


def get_po_row(db: Session, user: User, po_id: UUID, lock: bool = False) -> dict:
    stmt = (
        select(PurchaseOrder, RFQ.rfq_code, RFQ.title, Vendor.vendor_code, Vendor.name)
        .join(RFQ, RFQ.id == PurchaseOrder.rfq_id)
        .join(Vendor, Vendor.id == PurchaseOrder.vendor_id)
        .where(PurchaseOrder.id == po_id)
    )
    stmt = scoped_pos(stmt, user)
    if lock:
        stmt = stmt.with_for_update(of=PurchaseOrder)
    row = db.execute(stmt).first()
    if row is None:
        raise AppError(404, "not_found", "Purchase order not found")
    return _row_to_dict(*row)


def po_summary(db: Session) -> dict:
    counts = dict(db.execute(select(PurchaseOrder.status, func.count()).group_by(PurchaseOrder.status)).all())
    return {"total": sum(counts.values()), "by_status": counts}


def list_versions_with_items(db: Session, po_id: UUID) -> list[dict]:
    versions = list(
        db.scalars(
            select(POVersion)
            .where(POVersion.po_id == po_id)
            .order_by(POVersion.version_no.desc())
        ).all()
    )
    if not versions:
        return []
    ver_ids = [v.id for v in versions]
    items = list(
        db.scalars(
            select(POItem)
            .where(POItem.version_id.in_(ver_ids))
            .order_by(POItem.line_order, POItem.id)
        ).all()
    )
    by_ver: dict[UUID, list[POItem]] = {v.id: [] for v in versions}
    for it in items:
        by_ver[it.version_id].append(it)
    return [
        {
            "id": v.id,
            "version_no": v.version_no,
            "delivery_days": v.delivery_days,
            "notes": v.notes,
            "change_reason": v.change_reason,
            "total_amount": v.total_amount,
            "created_by": v.created_by,
            "acknowledged_by": v.acknowledged_by,
            "acknowledged_at": v.acknowledged_at,
            "created_at": v.created_at,
            "items": by_ver[v.id],
        }
        for v in versions
    ]


def get_version_model(db: Session, po_id: UUID, version_no: int, lock: bool = False) -> POVersion | None:
    stmt = select(POVersion).where(POVersion.po_id == po_id, POVersion.version_no == version_no)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def po_refs_by_rfq_ids(db: Session, rfq_ids: list[UUID]) -> dict[UUID, tuple[UUID, str]]:
    if not rfq_ids:
        return {}
    rows = db.execute(
        select(PurchaseOrder.rfq_id, PurchaseOrder.id, PurchaseOrder.po_code)
        .where(PurchaseOrder.rfq_id.in_(rfq_ids))
    ).all()
    return {rfq_id: (po_id, po_code) for rfq_id, po_id, po_code in rows}
