from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor
from app.core.auth import check_password, make_token
from app.core.config import get_settings
from app.core.ratelimit import limiter
from app.db.models import User
from app.db.session import get_db

router = APIRouter(tags=["auth"])


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/auth/login")
@limiter.limit(lambda: get_settings().login_rate_limit)
def login(request: Request, body: LoginIn, db: Session = Depends(get_db)):
    """Guessing passwords is slowed by scrypt and by a per-visitor limit on tries."""
    u = db.scalar(select(User).where(User.username == body.username.strip().lower()))
    if not check_password(body.password, u.password_hash if u else None) or not u:
        raise HTTPException(401, "Wrong username or password.")
    if not u.active:
        raise HTTPException(401, "This account is disabled. Ask an admin.")
    return {"token": make_token(u.id),
            "user": {"username": u.username, "name": u.name, "role": u.role, "is_admin": bool(u.is_admin)},
            "approval_limit": limit_for(u.role, u.approval_limit)}


class DemoIn(BaseModel):
    role: str


@router.post("/auth/demo")
@limiter.limit(lambda: get_settings().login_rate_limit)
def demo_login(request: Request, body: DemoIn, db: Session = Depends(get_db)):
    """Signs in as the demo clerk or approver without a password. Only when demo
    users are on (local runs) or on the public demo; never shows a password."""
    s = get_settings()
    if not (s.demo_mode or s.demo_users):
        raise HTTPException(404, "Not found.")
    username = {"clerk": "nadia", "approver": "farhan"}.get(body.role)
    u = db.scalar(select(User).where(User.username == username)) if username else None
    if u is None or not u.active:
        raise HTTPException(404, "That demo reviewer is not set up.")
    return {"token": make_token(u.id),
            "user": {"username": u.username, "name": u.name, "role": u.role, "is_admin": bool(u.is_admin)},
            "approval_limit": limit_for(u.role, u.approval_limit)}


def limit_for(role: str, own) -> float | None:
    """The largest total someone may approve: their own limit if an admin set one,
    otherwise APPROVAL_LIMIT for a clerk and no limit for an approver."""
    if own is not None:
        return float(own)
    return get_settings().approval_limit if role != "approver" else None


@router.get("/auth/me")
def me(actor: Actor = Depends(get_actor)):
    return {"name": actor.name, "role": actor.role, "is_admin": actor.is_admin,
            "approval_limit": limit_for(actor.role, actor.approval_limit)}
