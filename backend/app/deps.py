from dataclasses import dataclass
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import security
from app.db import get_db
from app.errors import AppError
from app.models import AuthSession, User

bearer = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    user: User
    session: AuthSession


def current_auth(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> AuthContext:
    invalid = AppError(401, "not_authenticated", "Please sign in")
    if creds is None:
        raise invalid
    try:
        claims = security.read_access_token(creds.credentials)
        user_id = UUID(claims["sub"])
        session_id = UUID(claims["sid"])
    except (jwt.PyJWTError, ValueError):
        raise invalid
    session = db.get(AuthSession, session_id)
    if session is None or session.revoked_at is not None:
        raise invalid
    user = db.get(User, user_id)
    if user is None or not user.is_active or session.user_id != user.id:
        raise invalid
    return AuthContext(user=user, session=session)


def current_user(ctx: AuthContext = Depends(current_auth)) -> User:
    return ctx.user


def require(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise AppError(403, "forbidden", "Your role cannot do this")
        return user

    return check
