"""Centralized vendor isolation layer (Rule R2).

Every query against a vendor-owned table MUST pass through scoped(), so no
endpoint can accidentally leak another vendor's records.
"""
from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import (
    User,
    Vendor,
    VendorBankDetail,
    VendorContact,
    VendorDocument,
    VendorStatusHistory,
)


def scoped(query, user: User, vendor_column):
    if user.role == "vendor":
        return query.where(vendor_column == user.vendor_id)
    return query


def next_vendor_code(db: Session) -> str:
    n = db.execute(text("SELECT nextval('vendor_code_seq')")).scalar_one()
    return f"VND-{n:04d}"


_SORT_MAP = {
    "name": Vendor.name.asc(),
    "-name": Vendor.name.desc(),
    "status": Vendor.status.asc(),
    "-status": Vendor.status.desc(),
    "updated_at": Vendor.updated_at.asc(),
    "-updated_at": Vendor.updated_at.desc(),
}


def list_vendors(
    db: Session,
    user: User,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
    q: str | None = None,
    sort: str = "-updated_at",
) -> list[Vendor]:
    stmt = scoped(select(Vendor), user, Vendor.id)
    if status:
        stmt = stmt.where(Vendor.status == status)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Vendor.name.ilike(pattern),
                Vendor.tax_id.ilike(pattern),
                Vendor.vendor_code.ilike(pattern),
                Vendor.category.ilike(pattern),
            )
        )
    order = _SORT_MAP.get(sort, Vendor.updated_at.desc())
    return list(db.scalars(stmt.order_by(order, Vendor.id).limit(limit).offset(offset)).all())


def vendor_summary(db: Session) -> dict:
    counts = dict(
        db.execute(select(Vendor.status, func.count()).group_by(Vendor.status)).all()
    )
    pending_banks = int(
        db.scalar(select(func.count()).select_from(VendorBankDetail).where(VendorBankDetail.status == "pending")) or 0
    )
    return {
        "total": sum(counts.values()),
        "by_status": counts,
        "pending_bank_changes": pending_banks,
    }


def get_vendor(db: Session, user: User, vendor_id: UUID, lock: bool = False) -> Vendor:
    stmt = scoped(select(Vendor).where(Vendor.id == vendor_id), user, Vendor.id)
    if lock:
        stmt = stmt.with_for_update()
    vendor = db.scalar(stmt)
    if vendor is None:
        raise AppError(404, "not_found", "Vendor not found")
    return vendor


def list_contacts(db: Session, user: User, vendor_id: UUID) -> list[VendorContact]:
    stmt = scoped(
        select(VendorContact).where(VendorContact.vendor_id == vendor_id),
        user,
        VendorContact.vendor_id,
    ).order_by(VendorContact.is_primary.desc(), VendorContact.name, VendorContact.id)
    return list(db.scalars(stmt).all())


def get_contact(db: Session, user: User, contact_id: UUID, lock: bool = False) -> VendorContact:
    stmt = scoped(
        select(VendorContact).where(VendorContact.id == contact_id),
        user,
        VendorContact.vendor_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    contact = db.scalar(stmt)
    if contact is None:
        raise AppError(404, "not_found", "Contact not found")
    return contact


def list_bank_details(db: Session, user: User, vendor_id: UUID, lock: bool = False) -> list[VendorBankDetail]:
    stmt = scoped(
        select(VendorBankDetail).where(VendorBankDetail.vendor_id == vendor_id),
        user,
        VendorBankDetail.vendor_id,
    ).order_by(VendorBankDetail.requested_at.desc(), VendorBankDetail.id)
    if lock:
        stmt = stmt.with_for_update()
    return list(db.scalars(stmt).all())


def get_active_bank(db: Session, user: User, vendor_id: UUID, lock: bool = False) -> VendorBankDetail | None:
    stmt = scoped(
        select(VendorBankDetail).where(
            VendorBankDetail.vendor_id == vendor_id,
            VendorBankDetail.status == "active",
        ),
        user,
        VendorBankDetail.vendor_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_bank_change(
    db: Session, user: User, vendor_id: UUID, change_id: UUID, lock: bool = False
) -> VendorBankDetail:
    stmt = scoped(
        select(VendorBankDetail).where(
            VendorBankDetail.id == change_id,
            VendorBankDetail.vendor_id == vendor_id,
        ),
        user,
        VendorBankDetail.vendor_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    change = db.scalar(stmt)
    if change is None:
        raise AppError(404, "not_found", "Bank change not found")
    return change


def list_pending_bank_changes(db: Session) -> list[dict]:
    pending_rows = list(
        db.scalars(
            select(VendorBankDetail)
            .where(VendorBankDetail.status == "pending")
            .order_by(VendorBankDetail.requested_at.asc())
        ).all()
    )
    if not pending_rows:
        return []
    vendor_ids = {r.vendor_id for r in pending_rows}
    vendors = {v.id: v for v in db.scalars(select(Vendor).where(Vendor.id.in_(vendor_ids))).all()}
    actives = {
        b.vendor_id: b
        for b in db.scalars(
            select(VendorBankDetail).where(
                VendorBankDetail.vendor_id.in_(vendor_ids),
                VendorBankDetail.status == "active",
            )
        ).all()
    }
    user_ids = {r.requested_by for r in pending_rows if r.requested_by}
    user_names = (
        dict(db.execute(select(User.id, User.name).where(User.id.in_(user_ids))).all())
        if user_ids
        else {}
    )
    out = []
    for r in pending_rows:
        v = vendors.get(r.vendor_id)
        cur = actives.get(r.vendor_id)
        out.append(
            {
                "id": r.id,
                "vendor_id": r.vendor_id,
                "vendor_code": v.vendor_code if v else "",
                "vendor_name": v.name if v else "",
                "bank_name": r.bank_name,
                "account_holder": r.account_holder,
                "account_number": r.account_number,
                "routing_code": r.routing_code,
                "swift_code": r.swift_code,
                "requested_by": r.requested_by,
                "requested_by_name": user_names.get(r.requested_by),
                "requested_at": r.requested_at,
                "current_bank_name": cur.bank_name if cur else None,
                "current_account_number": cur.account_number if cur else None,
                "current_routing_code": cur.routing_code if cur else None,
            }
        )
    return out


def list_documents(db: Session, user: User, vendor_id: UUID) -> list[VendorDocument]:
    stmt = scoped(
        select(VendorDocument).where(VendorDocument.vendor_id == vendor_id),
        user,
        VendorDocument.vendor_id,
    ).order_by(VendorDocument.uploaded_at.desc(), VendorDocument.id)
    return list(db.scalars(stmt).all())


def get_document(db: Session, user: User, vendor_id: UUID, doc_id: UUID, lock: bool = False) -> VendorDocument:
    stmt = scoped(
        select(VendorDocument).where(
            VendorDocument.id == doc_id,
            VendorDocument.vendor_id == vendor_id,
        ),
        user,
        VendorDocument.vendor_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    doc = db.scalar(stmt)
    if doc is None:
        raise AppError(404, "not_found", "Document not found")
    return doc


def list_status_history(db: Session, user: User, vendor_id: UUID) -> list[VendorStatusHistory]:
    stmt = scoped(
        select(VendorStatusHistory).where(VendorStatusHistory.vendor_id == vendor_id),
        user,
        VendorStatusHistory.vendor_id,
    ).order_by(VendorStatusHistory.changed_at.desc(), VendorStatusHistory.id.desc())
    return list(db.scalars(stmt).all())


def user_name_map(db: Session, user_ids: set[UUID]) -> dict[UUID, str]:
    clean = {uid for uid in user_ids if uid is not None}
    if not clean:
        return {}
    return dict(db.execute(select(User.id, User.name).where(User.id.in_(clean))).all())
