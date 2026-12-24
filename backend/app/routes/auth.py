from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Header, Response
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import AuthContext, current_auth
from app.models import Vendor
from app.schemas import ChangePasswordIn, LoginIn, MeOut, RegisterIn, SessionOut, TokenOut
from app.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE_PATH = "/api/v1/auth"


def _respond(response: Response, tokens: tuple[str, str]) -> TokenOut:
    access, refresh = tokens
    response.set_cookie(
        "refresh_token",
        refresh,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        path=COOKIE_PATH,
        max_age=settings.refresh_days * 86400,
    )
    return TokenOut(access_token=access, expires_in=settings.access_minutes * 60)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(
    body: RegisterIn,
    response: Response,
    user_agent: str | None = Header(None),
    db: Session = Depends(get_db),
):
    return _respond(response, auth.register(db, **body.model_dump(), user_agent=user_agent))


@router.post("/login", response_model=TokenOut)
def login(
    body: LoginIn,
    response: Response,
    user_agent: str | None = Header(None),
    db: Session = Depends(get_db),
):
    return _respond(response, auth.login(db, body.email, body.password, user_agent=user_agent))


@router.post("/refresh", response_model=TokenOut)
def refresh(
    response: Response,
    refresh_token: str | None = Cookie(None),
    db: Session = Depends(get_db),
):
    try:
        tokens = auth.refresh(db, refresh_token)
    except Exception:
        response.delete_cookie("refresh_token", path=COOKIE_PATH)
        raise
    return _respond(response, tokens)


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    refresh_token: str | None = Cookie(None),
    db: Session = Depends(get_db),
):
    auth.logout(db, refresh_token)
    response.delete_cookie("refresh_token", path=COOKIE_PATH)


@router.post("/logout-all", status_code=204)
def logout_all(
    response: Response,
    ctx: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
):
    auth.logout_all(db, ctx.user)
    response.delete_cookie("refresh_token", path=COOKIE_PATH)


@router.get("/me", response_model=MeOut)
def me(ctx: AuthContext = Depends(current_auth), db: Session = Depends(get_db)):
    vendor = db.get(Vendor, ctx.user.vendor_id) if ctx.user.vendor_id else None
    return MeOut(
        id=ctx.user.id,
        email=ctx.user.email,
        name=ctx.user.name,
        role=ctx.user.role,
        vendor_id=ctx.user.vendor_id,
        vendor_code=vendor.vendor_code if vendor else None,
        vendor_name=vendor.name if vendor else None,
        vendor_status=vendor.status if vendor else None,
        is_active=ctx.user.is_active,
        session_id=ctx.session.id,
        session_created_at=ctx.session.created_at,
        session_last_refreshed_at=ctx.session.last_refreshed_at,
        access_minutes=settings.access_minutes,
        refresh_days=settings.refresh_days,
        created_at=ctx.user.created_at,
    )


@router.get("/sessions", response_model=list[SessionOut])
def sessions(ctx: AuthContext = Depends(current_auth), db: Session = Depends(get_db)):
    return auth.list_sessions(db, ctx.user, ctx.session.id)


@router.delete("/sessions/{session_id}", status_code=204)
def revoke_session(
    session_id: UUID,
    ctx: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
):
    auth.revoke_session(db, ctx.user, session_id)


@router.post("/change-password")
def change_password(
    body: ChangePasswordIn,
    ctx: AuthContext = Depends(current_auth),
    db: Session = Depends(get_db),
):
    revoked = auth.change_password(
        db, ctx.user, ctx.session.id, body.current_password, body.new_password
    )
    return {"revoked_other_sessions": revoked}
