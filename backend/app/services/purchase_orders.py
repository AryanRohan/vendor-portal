from uuid import UUID

from sqlalchemy.orm import Session

from app.models import POItem, POVersion, PurchaseOrder, Quotation, RFQ, User
from app.repositories import purchase_orders as repo
from app.repositories import rfqs as rfq_repo
from app.services import audit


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
    return {"po": po, "versions": versions}
