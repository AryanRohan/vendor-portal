from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require
from app.models import User
from app.repositories import rfqs as repo
from app.schemas import (
    QuotationOut,
    QuotationSubmitIn,
    RFQAwardIn,
    RFQCancelIn,
    RFQComparisonOut,
    RFQCreateIn,
    RFQDetailOut,
    RFQOut,
    RFQPatchIn,
    RFQStatus,
    RFQSummaryOut,
)
from app.services import rfqs

router = APIRouter(prefix="/rfqs", tags=["rfqs"])
procurement_only = require("procurement")
vendor_only = require("vendor")
internal = require("admin", "procurement", "finance")
viewers = require("admin", "procurement", "finance", "vendor")


@router.get("", response_model=list[RFQOut])
def list_(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: RFQStatus | None = None,
    q: str | None = None,
    sort: Literal["deadline", "-deadline", "title", "-title", "updated_at", "-updated_at"] = "-updated_at",
    user: User = Depends(viewers),
    db: Session = Depends(get_db),
):
    return rfqs.list_rfqs_out(db, user, limit=limit, offset=offset, status=status, q=q, sort=sort)


@router.get("/summary", response_model=RFQSummaryOut)
def summary(_: User = Depends(internal), db: Session = Depends(get_db)):
    return repo.rfq_summary(db)


@router.post("", response_model=RFQDetailOut, status_code=201)
def create(
    body: RFQCreateIn,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return rfqs.create_rfq(db, user, body.model_dump())


@router.get("/{rfq_id}", response_model=RFQDetailOut)
def get(rfq_id: UUID, user: User = Depends(viewers), db: Session = Depends(get_db)):
    return rfqs.get_rfq_detail(db, user, rfq_id)


@router.patch("/{rfq_id}", response_model=RFQDetailOut)
def patch(
    rfq_id: UUID,
    body: RFQPatchIn,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return rfqs.update_rfq(db, user, rfq_id, body.model_dump(exclude_unset=True))


@router.post("/{rfq_id}/publish", response_model=RFQDetailOut)
def publish(
    rfq_id: UUID,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return rfqs.publish_rfq(db, user, rfq_id)


@router.post("/{rfq_id}/cancel", response_model=RFQDetailOut)
def cancel(
    rfq_id: UUID,
    body: RFQCancelIn,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return rfqs.cancel_rfq(db, user, rfq_id, body.reason)


@router.put("/{rfq_id}/quotation", response_model=QuotationOut)
def submit_quotation(
    rfq_id: UUID,
    body: QuotationSubmitIn,
    user: User = Depends(vendor_only),
    db: Session = Depends(get_db),
):
    return rfqs.submit_quotation(db, user, rfq_id, body.model_dump())


@router.get("/{rfq_id}/quotation", response_model=QuotationOut)
def get_my_quotation(
    rfq_id: UUID,
    user: User = Depends(vendor_only),
    db: Session = Depends(get_db),
):
    return rfqs.get_own_quotation(db, user, rfq_id)


@router.get("/{rfq_id}/quotation/revisions", response_model=list[QuotationOut])
def list_my_quotation_revisions(
    rfq_id: UUID,
    user: User = Depends(vendor_only),
    db: Session = Depends(get_db),
):
    return rfqs.list_own_quotation_revisions(db, user, rfq_id)


@router.get("/{rfq_id}/quotations", response_model=list[QuotationOut])
def list_quotations(
    rfq_id: UUID,
    user: User = Depends(internal),
    db: Session = Depends(get_db),
):
    return rfqs.list_unsealed_quotations(db, user, rfq_id)


@router.get("/{rfq_id}/quotations/{quotation_id}/revisions", response_model=list[QuotationOut])
def list_quotation_revisions(
    rfq_id: UUID,
    quotation_id: UUID,
    user: User = Depends(internal),
    db: Session = Depends(get_db),
):
    return rfqs.list_unsealed_quotation_revisions(db, user, rfq_id, quotation_id)


@router.get("/{rfq_id}/comparison", response_model=RFQComparisonOut)
def comparison(
    rfq_id: UUID,
    user: User = Depends(internal),
    db: Session = Depends(get_db),
):
    return rfqs.get_rfq_comparison(db, user, rfq_id)


@router.post("/{rfq_id}/award", response_model=RFQDetailOut)
def award(
    rfq_id: UUID,
    body: RFQAwardIn,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return rfqs.award_rfq(db, user, rfq_id, body.quotation_id, body.reason)
