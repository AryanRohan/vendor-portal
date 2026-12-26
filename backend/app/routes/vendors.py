from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import require
from app.models import User
from app.repositories import vendors as repo
from app.schemas import (
    BankDecisionIn,
    BankDetailIn,
    BankDetailOut,
    BankRejectIn,
    ContactIn,
    ContactOut,
    ContactPatchIn,
    DocType,
    DocumentOut,
    PendingBankChangeOut,
    VendorDecisionIn,
    VendorDetailOut,
    VendorIn,
    VendorOut,
    VendorRatingIn,
    VendorStatus,
    VendorStatusHistoryOut,
    VendorSummaryOut,
)
from app.services import vendors

router = APIRouter(prefix="/vendors", tags=["vendors"])
internal = require("admin", "procurement", "finance")
viewers = require("admin", "procurement", "finance", "vendor")
vendor_only = require("vendor")


@router.get("", response_model=list[VendorOut])
def list_(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: VendorStatus | None = None,
    q: str | None = None,
    sort: Literal["name", "-name", "status", "-status", "updated_at", "-updated_at"] = "-updated_at",
    user: User = Depends(viewers),
    db: Session = Depends(get_db),
):
    return repo.list_vendors(db, user, limit=limit, offset=offset, status=status, q=q, sort=sort)


@router.get("/summary", response_model=VendorSummaryOut)
def summary(_: User = Depends(internal), db: Session = Depends(get_db)):
    return repo.vendor_summary(db)


@router.get("/bank-changes/pending", response_model=list[PendingBankChangeOut])
def pending_bank_changes(_: User = Depends(internal), db: Session = Depends(get_db)):
    return repo.list_pending_bank_changes(db)


@router.get("/me", response_model=VendorDetailOut)
def get_me(user: User = Depends(vendor_only), db: Session = Depends(get_db)):
    return vendors.get_vendor_detail(db, user, user.vendor_id)


@router.patch("/me", response_model=VendorOut)
def update_me(body: VendorIn, user: User = Depends(vendor_only), db: Session = Depends(get_db)):
    return vendors.update_own_profile(db, user, body.model_dump(exclude_unset=True))


@router.post("/me/submit", response_model=VendorOut)
def submit_me(user: User = Depends(vendor_only), db: Session = Depends(get_db)):
    return vendors.submit_profile(db, user)


@router.post("/me/contacts", response_model=ContactOut, status_code=201)
def create_contact(body: ContactIn, user: User = Depends(vendor_only), db: Session = Depends(get_db)):
    return vendors.add_contact(db, user, body.model_dump())


@router.patch("/me/contacts/{contact_id}", response_model=ContactOut)
def patch_contact(
    contact_id: UUID,
    body: ContactPatchIn,
    user: User = Depends(vendor_only),
    db: Session = Depends(get_db),
):
    return vendors.update_contact(db, user, contact_id, body.model_dump(exclude_unset=True))


@router.delete("/me/contacts/{contact_id}", status_code=204)
def remove_contact(contact_id: UUID, user: User = Depends(vendor_only), db: Session = Depends(get_db)):
    vendors.delete_contact(db, user, contact_id)


@router.put("/me/bank", response_model=BankDetailOut)
def put_bank(body: BankDetailIn, user: User = Depends(vendor_only), db: Session = Depends(get_db)):
    return vendors.save_draft_bank(db, user, body.model_dump())


@router.post("/me/bank-changes", response_model=BankDetailOut, status_code=201)
def request_own_bank_change(
    body: BankDetailIn, user: User = Depends(vendor_only), db: Session = Depends(get_db)
):
    return vendors.request_bank_change(db, user, user.vendor_id, body.model_dump())


@router.post("/me/documents", response_model=DocumentOut, status_code=201)
async def upload_doc(
    doc_type: DocType = Form(...),
    document_number: str | None = Form(None),
    issued_at: date | None = Form(None),
    expires_at: date | None = Form(None),
    file: UploadFile = File(...),
    user: User = Depends(vendor_only),
    db: Session = Depends(get_db),
):
    data = await file.read(settings.max_upload_bytes + 1)
    return vendors.upload_document(
        db,
        user,
        doc_type=doc_type,
        document_number=document_number,
        issued_at=issued_at,
        expires_at=expires_at,
        filename=file.filename,
        content_type=file.content_type,
        data=data,
    )


@router.delete("/me/documents/{doc_id}", status_code=204)
def remove_doc(doc_id: UUID, user: User = Depends(vendor_only), db: Session = Depends(get_db)):
    vendors.delete_document(db, user, doc_id)


@router.get("/{vendor_id}", response_model=VendorDetailOut)
def get(vendor_id: UUID, user: User = Depends(viewers), db: Session = Depends(get_db)):
    return vendors.get_vendor_detail(db, user, vendor_id)


@router.get("/{vendor_id}/history", response_model=list[VendorStatusHistoryOut])
def history(vendor_id: UUID, user: User = Depends(viewers), db: Session = Depends(get_db)):
    repo.get_vendor(db, user, vendor_id)
    return repo.list_status_history(db, user, vendor_id)


@router.post("/{vendor_id}/decision", response_model=VendorOut)
def decide(
    vendor_id: UUID,
    body: VendorDecisionIn,
    user: User = Depends(require("procurement")),
    db: Session = Depends(get_db),
):
    return vendors.decide(db, user, vendor_id, body.action, body.reason)


@router.patch("/{vendor_id}/rating", response_model=VendorOut)
def update_rating(
    vendor_id: UUID,
    body: VendorRatingIn,
    user: User = Depends(require("procurement", "admin")),
    db: Session = Depends(get_db),
):
    return vendors.update_rating(db, user, vendor_id, body.rating)


@router.post("/{vendor_id}/bank-changes", response_model=BankDetailOut, status_code=201)
def request_vendor_bank_change(
    vendor_id: UUID,
    body: BankDetailIn,
    user: User = Depends(internal),
    db: Session = Depends(get_db),
):
    return vendors.request_bank_change(db, user, vendor_id, body.model_dump())


@router.post("/{vendor_id}/bank-changes/{change_id}/approve", response_model=BankDetailOut)
def approve_bank_change(
    vendor_id: UUID,
    change_id: UUID,
    body: BankDecisionIn = BankDecisionIn(),
    user: User = Depends(internal),
    db: Session = Depends(get_db),
):
    return vendors.approve_bank_change(db, user, vendor_id, change_id, body.note)


@router.post("/{vendor_id}/bank-changes/{change_id}/reject", response_model=BankDetailOut)
def reject_bank_change(
    vendor_id: UUID,
    change_id: UUID,
    body: BankRejectIn,
    user: User = Depends(internal),
    db: Session = Depends(get_db),
):
    return vendors.reject_bank_change(db, user, vendor_id, change_id, body.reason)


@router.delete("/{vendor_id}/bank-changes/{change_id}", status_code=204)
def cancel_bank_change(
    vendor_id: UUID,
    change_id: UUID,
    user: User = Depends(viewers),
    db: Session = Depends(get_db),
):
    vendors.cancel_bank_change(db, user, vendor_id, change_id)


@router.get("/{vendor_id}/documents/{doc_id}/download")
def download_doc(
    vendor_id: UUID,
    doc_id: UUID,
    user: User = Depends(viewers),
    db: Session = Depends(get_db),
):
    doc, data = vendors.download_document(db, user, vendor_id, doc_id)
    return Response(
        content=data,
        media_type=doc.content_type,
        headers={"Content-Disposition": f'attachment; filename="{doc.filename}"'},
    )
