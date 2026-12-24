from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require
from app.models import User
from app.repositories import auth as repo
from app.schemas import AuditOut

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("", response_model=list[AuditOut])
def list_(
    action: str | None = None,
    entity: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: User = Depends(require("admin")),
    db: Session = Depends(get_db),
):
    return repo.list_audit_logs(db, limit, offset, action=action, entity=entity)
