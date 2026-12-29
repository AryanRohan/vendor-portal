from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy.orm import Session

from app import security
from app.errors import AppError
from app.models import Approval, POItem, POVersion, PurchaseOrder, Quotation, RFQ, User
from app.repositories import purchase_orders as repo
from app.repositories import rfqs as rfq_repo
from app.repositories import settings as settings_repo
from app.services import audit

_DEFAULT_THRESHOLD = Decimal("100000")
_TWO_DP = Decimal("0.01")


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def _get_threshold(db: Session) -> Decimal:
    raw = settings_repo.get_value(db, "po_approval_threshold", int(_DEFAULT_THRESHOLD))
    return Decimal(str(raw))


def create_draft_po_for_award(db: Session, user: User, rfq: RFQ, quotation_id: UUID) -> PurchaseOrder:
    """Create the single draft PO (v1 + copied items) inside the caller's award transaction.

    Caller holds the FOR UPDATE lock on ``rfq`` and commits the transaction.
    UNIQUE(rfq_id) and UNIQUE(quotation_id) on purchase_orders guarantee at most one PO
    even if Python checks were ever bypassed.
    """
    quotation = db.get(Quotation, quotation_id)
    rev = rfq_repo.get_revision_with_items(db, quotation)

    po = PurchaseOrder(
        po_code=repo.next_po_code(db),
        rfq_id=rfq.id,
        quotation_id=quotation.id,
        vendor_id=quotation.vendor_id,
        status="draft",
        current_version_no=1,
        total_amount=rev["total_amount"],
        created_by=user.id,
    )
    db.add(po)
    db.flush()

    version = POVersion(
        po_id=po.id,
        version_no=1,
        delivery_days=rev["delivery_days"],
        notes=rev["notes"],
        total_amount=rev["total_amount"],
        created_by=user.id,
    )
    db.add(version)
    db.flush()

    for idx, item in enumerate(rev["items"], start=1):
        db.add(
            POItem(
                version_id=version.id,
                rfq_item_id=item["rfq_item_id"],
                line_order=idx,
                description=item["description"],
                quantity=item["quantity"],
                unit=item["unit"],
                unit_price=item["unit_price"],
                line_total=item["line_total"],
            )
        )

    audit.record(
        db,
        user.id,
        "po.created",
        "purchase_order",
        po.id,
        None,
        {
            "po_code": po.po_code,
            "rfq_code": rfq.rfq_code,
            "vendor_code": rev["vendor_code"],
            "quotation_revision_no": rev["revision_no"],
            "total_amount": str(po.total_amount),
            "status": "draft",
        },
    )
    return po


def list_pos_out(db: Session, user: User, **filters) -> list[dict]:
    return repo.list_pos(db, user, **filters)


def get_po_detail(db: Session, user: User, po_id: UUID) -> dict:
    po = repo.get_po_row(db, user, po_id)
    versions = repo.list_versions_with_items(db, po_id)
    is_vendor = user.role == "vendor"
    if is_vendor:
        return {
            "po": po,
            "versions": versions,
            "approvals": None,
            "requires_approval": None,
            "approval_threshold": None,
        }
    threshold = _get_threshold(db)
    approvals = repo.list_approvals(db, po_id)
    return {
        "po": po,
        "versions": versions,
        "approvals": approvals,
        "requires_approval": po["total_amount"] > threshold,
        "approval_threshold": threshold,
    }


def submit_for_approval(db: Session, user: User, po_id: UUID) -> dict:
    po = repo.get_po_model(db, user, po_id, lock=True)
    if po.status != "draft":
        raise AppError(409, "invalid_transition", f"Cannot submit a purchase order in '{po.status}' status")
    threshold = _get_threshold(db)
    approval = Approval(
        po_id=po.id,
        version_no=po.current_version_no,
        requested_by=user.id,
        decision="pending",
        threshold_amount=threshold,
        requested_at=security.now(),
    )
    db.add(approval)
    po.status = "pending_approval"
    audit.record(
        db,
        user.id,
        "po.approval_requested",
        "purchase_order",
        po.id,
        {"status": "draft"},
        {
            "status": "pending_approval",
            "po_code": po.po_code,
            "version_no": po.current_version_no,
            "total_amount": str(po.total_amount),
            "threshold_amount": str(threshold),
        },
    )
    db.commit()
    return get_po_detail(db, user, po.id)


def _check_not_self(po: PurchaseOrder, approval: Approval, user: User) -> None:
    if po.created_by == user.id or approval.requested_by == user.id:
        raise AppError(
            409,
            "self_approval_not_allowed",
            "The user who created or submitted this order cannot approve or reject it",
        )


def approve_po(db: Session, user: User, po_id: UUID, note: str | None) -> dict:
    po = repo.get_po_model(db, user, po_id, lock=True)
    if po.status != "pending_approval":
        raise AppError(409, "invalid_transition", f"Cannot approve a purchase order in '{po.status}' status")
    approval = repo.get_pending_approval(db, po.id, lock=True)
    if approval is None:
        raise AppError(409, "invalid_transition", "No pending approval found for this purchase order")
    _check_not_self(po, approval, user)

    clean_note = (note or "").strip() or None
    approval.decision = "approved"
    approval.decided_by = user.id
    approval.decided_at = security.now()
    approval.note = clean_note
    po.status = "approved"
    audit.record(
        db,
        user.id,
        "po.approved",
        "purchase_order",
        po.id,
        {"status": "pending_approval"},
        {
            "status": "approved",
            "po_code": po.po_code,
            "version_no": po.current_version_no,
            "note": clean_note,
        },
    )
    db.commit()
    return get_po_detail(db, user, po.id)


def reject_po(db: Session, user: User, po_id: UUID, reason: str) -> dict:
    po = repo.get_po_model(db, user, po_id, lock=True)
    if po.status != "pending_approval":
        raise AppError(409, "invalid_transition", f"Cannot reject a purchase order in '{po.status}' status")
    approval = repo.get_pending_approval(db, po.id, lock=True)
    if approval is None:
        raise AppError(409, "invalid_transition", "No pending approval found for this purchase order")
    _check_not_self(po, approval, user)

    clean_reason = reason.strip()
    approval.decision = "rejected"
    approval.decided_by = user.id
    approval.decided_at = security.now()
    approval.note = clean_reason
    po.status = "draft"
    audit.record(
        db,
        user.id,
        "po.rejected",
        "purchase_order",
        po.id,
        {"status": "pending_approval"},
        {
            "status": "draft",
            "po_code": po.po_code,
            "version_no": po.current_version_no,
            "reason": clean_reason,
        },
    )
    db.commit()
    return get_po_detail(db, user, po.id)


def issue_po(db: Session, user: User, po_id: UUID) -> dict:
    po = repo.get_po_model(db, user, po_id, lock=True)
    threshold = _get_threshold(db)
    if po.status == "draft":
        if po.total_amount > threshold:
            raise AppError(
                409,
                "approval_required",
                "Orders above the approval threshold must be approved by finance before issuing",
                {
                    "total_amount": str(po.total_amount),
                    "threshold_amount": str(threshold),
                },
            )
    elif po.status != "approved":
        raise AppError(409, "invalid_transition", f"Cannot issue a purchase order in '{po.status}' status")

    old_status = po.status
    po.status = "issued"
    po.issued_at = security.now()
    po.issued_by = user.id
    audit.record(
        db,
        user.id,
        "po.issued",
        "purchase_order",
        po.id,
        {"status": old_status},
        {
            "status": "issued",
            "po_code": po.po_code,
            "version_no": po.current_version_no,
            "total_amount": str(po.total_amount),
        },
    )
    db.commit()
    return get_po_detail(db, user, po.id)


def cancel_po(db: Session, user: User, po_id: UUID, reason: str) -> dict:
    po = repo.get_po_model(db, user, po_id, lock=True)
    if po.status not in ("draft", "pending_approval", "approved"):
        raise AppError(409, "invalid_transition", f"Cannot cancel a purchase order in '{po.status}' status")

    old_status = po.status
    clean_reason = reason.strip()
    moment = security.now()
    if old_status == "pending_approval":
        approval = repo.get_pending_approval(db, po.id, lock=True)
        if approval is not None:
            approval.decision = "rejected"
            approval.decided_by = user.id
            approval.decided_at = moment
            approval.note = f"Order cancelled: {clean_reason}"[:500]

    po.status = "cancelled"
    po.cancelled_at = moment
    po.cancel_reason = clean_reason
    audit.record(
        db,
        user.id,
        "po.cancelled",
        "purchase_order",
        po.id,
        {"status": old_status},
        {"status": "cancelled", "po_code": po.po_code, "reason": clean_reason},
    )
    db.commit()
    return get_po_detail(db, user, po.id)


def revise_po(db: Session, user: User, po_id: UUID, data: dict) -> dict:
    """Revise an issued or acknowledged PO by creating a new version (R14).

    Previous versions remain immutable and vendor acknowledgement resets.
    If the revised total exceeds the finance approval threshold, the PO moves back
    to 'draft' so it must pass finance approval (R13) before re-issuing.
    """
    po = repo.get_po_model(db, user, po_id, lock=True)
    if po.status not in ("issued", "acknowledged"):
        raise AppError(
            409,
            "invalid_transition",
            f"Only an issued or acknowledged purchase order can be revised (currently '{po.status}')",
        )

    old_status = po.status
    old_version = po.current_version_no
    old_total = po.total_amount
    new_version_no = old_version + 1
    clean_reason = data["change_reason"].strip()
    moment = security.now()

    total = Decimal("0.00")
    new_items: list[POItem] = []
    for idx, entry in enumerate(data["items"], start=1):
        qty = Decimal(entry["quantity"])
        unit_price = _q2(Decimal(entry["unit_price"]))
        line_total = _q2(qty * unit_price)
        total += line_total
        new_items.append(
            POItem(
                rfq_item_id=entry.get("rfq_item_id"),
                line_order=idx,
                description=entry["description"].strip(),
                quantity=qty,
                unit=entry["unit"].strip(),
                unit_price=unit_price,
                line_total=line_total,
            )
        )

    version = POVersion(
        po_id=po.id,
        version_no=new_version_no,
        delivery_days=data["delivery_days"],
        notes=(data.get("notes") or "").strip() or None,
        change_reason=clean_reason,
        total_amount=total,
        created_by=user.id,
        created_at=moment,
    )
    db.add(version)
    db.flush()
    for row in new_items:
        row.version_id = version.id
        db.add(row)

    threshold = _get_threshold(db)
    needs_approval = total > threshold
    po.current_version_no = new_version_no
    po.total_amount = total
    po.acknowledged_at = None
    po.acknowledged_version_no = None
    if needs_approval:
        po.status = "draft"
    else:
        po.status = "issued"
        po.issued_at = moment
        po.issued_by = user.id

    audit.record(
        db,
        user.id,
        "po.revised",
        "purchase_order",
        po.id,
        {
            "status": old_status,
            "version_no": old_version,
            "total_amount": str(old_total),
        },
        {
            "status": po.status,
            "po_code": po.po_code,
            "version_no": new_version_no,
            "total_amount": str(total),
            "change_reason": clean_reason,
            "requires_reapproval": needs_approval,
        },
    )
    db.commit()
    return get_po_detail(db, user, po.id)


def acknowledge_po(db: Session, user: User, po_id: UUID) -> dict:
    po = repo.get_po_model(db, user, po_id, lock=True)
    if po.status != "issued":
        raise AppError(
            409,
            "invalid_transition",
            f"Cannot acknowledge a purchase order in '{po.status}' status",
        )
    version = repo.get_version_model(db, po.id, po.current_version_no, lock=True)
    moment = security.now()
    if version is not None:
        version.acknowledged_by = user.id
        version.acknowledged_at = moment
    po.status = "acknowledged"
    po.acknowledged_at = moment
    po.acknowledged_version_no = po.current_version_no

    audit.record(
        db,
        user.id,
        "po.acknowledged",
        "purchase_order",
        po.id,
        {"status": "issued"},
        {
            "status": "acknowledged",
            "po_code": po.po_code,
            "version_no": po.current_version_no,
        },
    )
    db.commit()
    return get_po_detail(db, user, po.id)
