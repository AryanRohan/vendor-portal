from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require
from app.models import User
from app.repositories import auth as repo
from app.schemas import UserIn, UserOut, UserPatchIn
from app.services import users

router = APIRouter(prefix="/users", tags=["users"])
admin_only = require("admin")


@router.get("", response_model=list[UserOut])
def list_(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    return repo.list_users(db, limit, offset)


@router.post("", response_model=UserOut, status_code=201)
def create(body: UserIn, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    return users.create_user(db, admin, **body.model_dump())


@router.patch("/{user_id}", response_model=UserOut)
def update(
    user_id: UUID,
    body: UserPatchIn,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    return users.update_user(db, admin, user_id, body.model_dump(exclude_unset=True))


@router.post("/{user_id}/unlock", response_model=UserOut)
def unlock(user_id: UUID, admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    return users.unlock_user(db, admin, user_id)
