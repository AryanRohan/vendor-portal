from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import security
from app.errors import AppError
from app.models import AuthSession, LoginFailure, User
from app.repositories import auth as repo
from app.repositories import settings as settings_repo
from app.services import audit, users

_DUMMY_HASH = security.hash_password("not-a-real-password-ever")


def _bad_login():
    return AppError(401, "invalid_credentials", "Email or password is incorrect")


def _issue_pair(db: Session, session: AuthSession) -> tuple[str, str]:
    raw_refresh = security.new_refresh_token()
    from app.config import settings
    from app.models import RefreshToken

    db.add(
        RefreshToken(
            token_hash=security.token_hash(raw_refresh),
            session_id=session.id,
            expires_at=security.now() + timedelta(days=settings.refresh_days),
        )
    )
    db.commit()
    return security.access_token(session.user_id, session.id), raw_refresh


def _open_session(db: Session, user: User, user_agent: str | None, action: str) -> tuple[str, str]:
    session = AuthSession(user_id=user.id, user_agent=(user_agent or "")[:300] or None)
    db.add(session)
    db.flush()
    audit.record(
        db,
        user.id,
        action,
        "auth_session",
        session.id,
        None,
        {"user_agent": session.user_agent},
    )
    return _issue_pair(db, session)


def _require_unlocked(user: User, moment):
    if user.locked_until and user.locked_until > moment:
        raise AppError(423, "account_locked", "Too many failed attempts. Try again later")


def _count_failure(db: Session, user: User, moment):
    """Record a wrong password, lock the account if needed, and commit."""
    max_failures = int(settings_repo.get_value(db, "login_max_failures", 5))
    window_min = int(settings_repo.get_value(db, "login_window_minutes", 15))
    lock_min = int(settings_repo.get_value(db, "login_lockout_minutes", 15))
    db.add(LoginFailure(user_id=user.id, at=moment))
    db.flush()
    recent = db.scalar(
        select(func.count())
        .select_from(LoginFailure)
        .where(
            LoginFailure.user_id == user.id,
            LoginFailure.at > moment - timedelta(minutes=window_min),
        )
    )
    if recent >= max_failures:
        user.locked_until = moment + timedelta(minutes=lock_min)
        db.execute(delete(LoginFailure).where(LoginFailure.user_id == user.id))
        audit.record(db, user.id, "user.locked", "user", user.id,
                     {"locked_until": None}, {"locked_until": user.locked_until.isoformat()})
    db.commit()


def login(db: Session, email: str, password: str, user_agent: str | None = None) -> tuple[str, str]:
    # Row lock serializes parallel password guesses so every failure is counted (R3).
    user = repo.get_user_by_email(db, email, lock=True)
    if user is None:
        security.check_password(password, _DUMMY_HASH)
        raise _bad_login()
    moment = security.now()
    _require_unlocked(user, moment)
    if not security.check_password(password, user.password_hash):
        _count_failure(db, user, moment)
        raise _bad_login()
    if not user.is_active:
        raise AppError(403, "account_disabled", "This account has been deactivated")
    db.execute(delete(LoginFailure).where(LoginFailure.user_id == user.id))
    user.locked_until = None
    return _open_session(db, user, user_agent, "auth.login")


def register(
    db: Session,
    *,
    company: str,
    tax_id: str,
    name: str,
    email: str,
    password: str,
    user_agent: str | None = None,
) -> tuple[str, str]:
    user = users.create_user(
        db,
        None,
        email=email,
        name=name,
        password=password,
        role="vendor",
        company=company,
        tax_id=tax_id,
    )
    return _open_session(db, user, user_agent, "auth.register")


def refresh(db: Session, raw_token: str | None) -> tuple[str, str]:
    invalid = AppError(401, "invalid_session", "Please sign in again")
    if not raw_token:
        raise invalid
    token_row = repo.get_refresh_token(db, security.token_hash(raw_token), lock=True)
    if token_row is None:
        raise invalid
    session = db.get(AuthSession, token_row.session_id)
    if session is None or session.revoked_at is not None:
        raise invalid
    moment = security.now()
    if token_row.expires_at <= moment:
        raise invalid
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        session.revoked_at = moment
        session.revoke_reason = "deactivated"
        db.commit()
        raise invalid
    if token_row.used_at is not None:
        session.revoked_at = moment
        session.revoke_reason = "token_reuse"
        audit.record(
            db,
            session.user_id,
            "auth.refresh_reuse_detected",
            "auth_session",
            session.id,
            {"revoked_at": None},
            {"revoked_at": moment.isoformat(), "reason": "token_reuse"},
        )
        db.commit()
        raise AppError(401, "token_reused", "Refresh token reuse detected. Session revoked")
    token_row.used_at = moment
    session.last_refreshed_at = moment
    return _issue_pair(db, session)


def logout(db: Session, raw_token: str | None) -> None:
    if not raw_token:
        return
    token_row = repo.get_refresh_token(db, security.token_hash(raw_token))
    if not token_row:
        return
    session = db.get(AuthSession, token_row.session_id)
    if session and session.revoked_at is None:
        moment = security.now()
        session.revoked_at = moment
        session.revoke_reason = "logout"
        audit.record(
            db,
            session.user_id,
            "auth.logout",
            "auth_session",
            session.id,
            {"revoked_at": None},
            {"revoked_at": moment.isoformat(), "reason": "logout"},
        )
        db.commit()


def logout_all(db: Session, user: User) -> int:
    sessions = repo.list_active_user_sessions(db, user.id)
    moment = security.now()
    for session in sessions:
        session.revoked_at = moment
        session.revoke_reason = "logout_all"
        audit.record(
            db,
            user.id,
            "auth.session_revoked",
            "auth_session",
            session.id,
            {"revoked_at": None},
            {"revoked_at": moment.isoformat(), "reason": "logout_all"},
        )
    db.commit()
    return len(sessions)


def list_sessions(db: Session, user: User, current_session_id: UUID) -> list[dict]:
    rows = repo.list_user_sessions(db, user.id)
    return [
        {
            "id": s.id,
            "user_agent": s.user_agent,
            "created_at": s.created_at,
            "last_refreshed_at": s.last_refreshed_at,
            "revoked_at": s.revoked_at,
            "revoke_reason": s.revoke_reason,
            "token_count": count,
            "is_current": s.id == current_session_id,
        }
        for s, count in rows
    ]


def revoke_session(db: Session, user: User, session_id: UUID) -> None:
    session = repo.get_user_session(db, user.id, session_id, lock=True)
    if session is None:
        raise AppError(404, "not_found", "Session not found")
    if session.revoked_at is None:
        moment = security.now()
        session.revoked_at = moment
        session.revoke_reason = "user_revoked"
        audit.record(
            db,
            user.id,
            "auth.session_revoked",
            "auth_session",
            session.id,
            {"revoked_at": None},
            {"revoked_at": moment.isoformat(), "reason": "user_revoked"},
        )
        db.commit()


def change_password(
    db: Session,
    user: User,
    current_session_id: UUID,
    current_password: str,
    new_password: str,
) -> int:
    locked_user = repo.get_user_by_id(db, user.id, lock=True)
    db.refresh(locked_user)
    moment = security.now()
    _require_unlocked(locked_user, moment)
    if not security.check_password(current_password, locked_user.password_hash):
        _count_failure(db, locked_user, moment)
        raise AppError(422, "invalid_credentials", "Current password is incorrect")
    if len(new_password.encode()) > 72:
        raise AppError(422, "validation_error", "Password is too long", {"new_password": "max 72 bytes"})
    if current_password == new_password:
        raise AppError(422, "validation_error", "New password must differ from current password")

    locked_user.password_hash = security.hash_password(new_password)
    others = repo.list_active_user_sessions(db, locked_user.id, exclude_id=current_session_id)
    moment = security.now()
    for s in others:
        s.revoked_at = moment
        s.revoke_reason = "password_changed"
    audit.record(
        db,
        locked_user.id,
        "auth.password_changed",
        "user",
        locked_user.id,
        None,
        {"revoked_other_sessions": len(others)},
    )
    db.commit()
    return len(others)
