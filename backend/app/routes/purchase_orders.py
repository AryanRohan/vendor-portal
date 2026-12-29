from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require
from app.models import User
from app.repositories import purchase_orders as repo
from app.schemas import (
    POCancelIn,
    PODecisionNoteIn,
    PODetailOut,
    POOut,
    PORejectIn,
    POReviseIn,
    POStatus,
    POSummaryOut,
)
from app.services import purchase_orders

router = APIRouter(prefix="/purchase-orders", tags=["purchase-orders"])
procurement_only = require("procurement")
finance_only = require("finance")
vendor_only = require("vendor")
internal = require("admin", "procurement", "finance")
viewers = require("admin", "procurement", "finance", "vendor")


@router.get("", response_model=list[POOut])
def list_(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: POStatus | None = None,
    q: str | None = None,
    sort: Literal["updated_at", "-updated_at", "total_amount", "-total_amount", "po_code", "-po_code"] = "-updated_at",
    user: User = Depends(viewers),
    db: Session = Depends(get_db),
):
    return purchase_orders.list_pos_out(db, user, limit=limit, offset=offset, status=status, q=q, sort=sort)


@router.get("/summary", response_model=POSummaryOut)
def summary(_: User = Depends(internal), db: Session = Depends(get_db)):
    return repo.po_summary(db)


@router.get("/{po_id}", response_model=PODetailOut)
def get(po_id: UUID, user: User = Depends(viewers), db: Session = Depends(get_db)):
    return purchase_orders.get_po_detail(db, user, po_id)


@router.post("/{po_id}/submit-approval", response_model=PODetailOut)
def submit_approval(
    po_id: UUID,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return purchase_orders.submit_for_approval(db, user, po_id)


@router.post("/{po_id}/approve", response_model=PODetailOut)
def approve(
    po_id: UUID,
    body: PODecisionNoteIn = PODecisionNoteIn(),
    user: User = Depends(finance_only),
    db: Session = Depends(get_db),
):
    return purchase_orders.approve_po(db, user, po_id, body.note)


@router.post("/{po_id}/reject", response_model=PODetailOut)
def reject(
    po_id: UUID,
    body: PORejectIn,
    user: User = Depends(finance_only),
    db: Session = Depends(get_db),
):
    return purchase_orders.reject_po(db, user, po_id, body.reason)


@router.post("/{po_id}/issue", response_model=PODetailOut)
def issue(
    po_id: UUID,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return purchase_orders.issue_po(db, user, po_id)


@router.post("/{po_id}/cancel", response_model=PODetailOut)
def cancel(
    po_id: UUID,
    body: POCancelIn,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return purchase_orders.cancel_po(db, user, po_id, body.reason)


@router.post("/{po_id}/revise", response_model=PODetailOut)
def revise(
    po_id: UUID,
    body: POReviseIn,
    user: User = Depends(procurement_only),
    db: Session = Depends(get_db),
):
    return purchase_orders.revise_po(db, user, po_id, body.model_dump())


@router.post("/{po_id}/acknowledge", response_model=PODetailOut)
def acknowledge(
    po_id: UUID,
    user: User = Depends(vendor_only),
    db: Session = Depends(get_db),
):
    return purchase_orders.acknowledge_po(db, user, po_id)
