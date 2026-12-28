from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require
from app.models import User
from app.repositories import purchase_orders as repo
from app.schemas import PODetailOut, POOut, POStatus, POSummaryOut
from app.services import purchase_orders

router = APIRouter(prefix="/purchase-orders", tags=["purchase-orders"])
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
