from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require
from app.errors import AppError
from app.models import DOC_TYPES, Setting, User
from app.repositories import settings as repo
from app.schemas import SettingOut, SettingPatchIn
from app.services import audit

router = APIRouter(prefix="/settings", tags=["settings"])
admin_only = require("admin")

_INT_LIMITS = {
    "login_max_failures": (1, 20),
    "login_window_minutes": (1, 1440),
    "login_lockout_minutes": (1, 1440),
    "rfq_weight_price": (0, 100),
    "rfq_weight_delivery": (0, 100),
    "rfq_weight_rating": (0, 100),
    "po_approval_threshold": (0, 1_000_000_000),
}


@router.get("", response_model=list[SettingOut])
def list_(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    return repo.list_settings(db)


@router.patch("/{key}", response_model=SettingOut)
def update(key: str, body: SettingPatchIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    row = db.get(Setting, key)
    if row is None:
        raise AppError(404, "not_found", "Setting not found")
    val = body.value
    if key in _INT_LIMITS:
        lo, hi = _INT_LIMITS[key]
        if not isinstance(val, int) or isinstance(val, bool) or not (lo <= val <= hi):
            raise AppError(422, "validation_error", f"Value must be an integer between {lo} and {hi}")
    elif key == "mandatory_doc_types":
        if not isinstance(val, list) or not all(isinstance(v, str) and v in DOC_TYPES for v in val):
            raise AppError(422, "validation_error", "Must be a list of valid document types")
    old = row.value
    row.value = val
    row.updated_by = admin.id
    audit.record(
        db,
        admin.id,
        "setting.updated",
        "setting",
        uuid5(NAMESPACE_URL, f"setting:{key}"),
        {"key": key, "value": old},
        {"key": key, "value": val},
    )
    db.commit()
    return row
