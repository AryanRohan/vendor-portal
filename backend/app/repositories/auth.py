from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, AuthSession, RefreshToken, User


def get_user_by_email(db: Session, email: str, lock: bool = False) -> User | None:
    stmt = select(User).where(User.email == email.lower().strip())
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_user_by_id(db: Session, user_id: UUID, lock: bool = False) -> User | None:
    stmt = select(User).where(User.id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def list_users(db: Session, limit: int, offset: int) -> list[User]:
    stmt = select(User).order_by(User.created_at.desc(), User.id).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


def get_refresh_token(db: Session, token_hash: str, lock: bool = False) -> RefreshToken | None:
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def list_user_sessions(db: Session, user_id: UUID) -> list[tuple[AuthSession, int]]:
    token_counts = (
        select(RefreshToken.session_id, func.count(RefreshToken.token_hash).label("cnt"))
        .group_by(RefreshToken.session_id)
        .subquery()
    )
    stmt = (
        select(AuthSession, func.coalesce(token_counts.c.cnt, 0))
        .outerjoin(token_counts, token_counts.c.session_id == AuthSession.id)
        .where(AuthSession.user_id == user_id)
        .order_by(AuthSession.revoked_at.is_not(None), AuthSession.created_at.desc())
        .limit(50)
    )
    return [(row[0], int(row[1])) for row in db.execute(stmt).all()]


def get_user_session(db: Session, user_id: UUID, session_id: UUID, lock: bool = False) -> AuthSession | None:
    stmt = select(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def list_active_user_sessions(db: Session, user_id: UUID, exclude_id: UUID | None = None) -> list[AuthSession]:
    stmt = select(AuthSession).where(
        AuthSession.user_id == user_id,
        AuthSession.revoked_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(AuthSession.id != exclude_id)
    return list(db.scalars(stmt.with_for_update()).all())


def list_audit_logs(db: Session, limit: int, offset: int, action: str | None = None, entity: str | None = None):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    return list(db.scalars(stmt.order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)).all())
