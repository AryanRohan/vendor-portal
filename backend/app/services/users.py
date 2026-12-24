from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.errors import AppError
from app.models import LoginFailure, User, Vendor
from app.repositories import auth as repo
from app.repositories import vendors as vendor_repo
from app.services import audit


def create_user(
    db: Session,
    actor: User | None,
    *,
    email: str,
    name: str,
    password: str,
    role: str,
    company: str | None = None,
    tax_id: str | None = None,
) -> User:
    if len(password.encode()) > 72:
        raise AppError(422, "validation_error", "Password is too long", {"password": "max 72 bytes"})
    if role == "vendor":
        if not (company and company.strip()) or not (tax_id and tax_id.strip()):
            raise AppError(
                422,
                "validation_error",
                "Vendor accounts require a company name and tax ID",
                {"company": "Required", "tax_id": "Required"},
            )
    try:
        vendor = None
        if role == "vendor":
            vendor = Vendor(
                vendor_code=vendor_repo.next_vendor_code(db),
                name=company.strip(),
                tax_id=tax_id.strip(),
                status="draft",
            )
            db.add(vendor)
            db.flush()

        user = User(
            email=email.lower().strip(),
            name=name.strip(),
            role=role,
            password_hash=security.hash_password(password),
            vendor_id=vendor.id if vendor else None,
            is_active=True,
        )
        db.add(user)
        db.flush()
        actor_id = actor.id if actor else None
        if vendor:
            audit.record(
                db,
                actor_id,
                "vendor.created",
                "vendor",
                vendor.id,
                None,
                {"vendor_code": vendor.vendor_code, "name": vendor.name, "tax_id": vendor.tax_id, "status": vendor.status},
            )
        audit.record(
            db,
            actor_id,
            "user.created",
            "user",
            user.id,
            None,
            {"email": user.email, "name": user.name, "role": role, "vendor_id": str(vendor.id) if vendor else None},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "already_exists", "That email or tax ID is already registered")
    return user


def update_user(db: Session, actor: User, user_id: UUID, fields: dict) -> User:
    user = repo.get_user_by_id(db, user_id, lock=True)
    if user is None:
        raise AppError(404, "not_found", "User not found")
    old: dict = {}
    new: dict = {}
    if "name" in fields and fields["name"] is not None:
        clean = fields["name"].strip()
        if clean != user.name:
            old["name"] = user.name
            new["name"] = clean
            user.name = clean
    if "is_active" in fields and fields["is_active"] is not None:
        if user.id == actor.id and not fields["is_active"]:
            raise AppError(409, "cannot_deactivate_self", "You cannot deactivate your own account")
        if fields["is_active"] != user.is_active:
            old["is_active"] = user.is_active
            new["is_active"] = fields["is_active"]
            user.is_active = fields["is_active"]
            if not user.is_active:
                moment = security.now()
                for session in repo.list_active_user_sessions(db, user.id):
                    session.revoked_at = moment
                    session.revoke_reason = "deactivated"
    if new:
        audit.record(db, actor.id, "user.updated", "user", user.id, old, new)
    db.commit()
    return user


def unlock_user(db: Session, actor: User, user_id: UUID) -> User:
    user = repo.get_user_by_id(db, user_id, lock=True)
    if user is None:
        raise AppError(404, "not_found", "User not found")
    old_locked = user.locked_until.isoformat() if user.locked_until else None
    user.locked_until = None
    db.execute(delete(LoginFailure).where(LoginFailure.user_id == user.id))
    audit.record(db, actor.id, "user.unlocked", "user", user.id, {"locked_until": old_locked}, {"locked_until": None})
    db.commit()
    return user
