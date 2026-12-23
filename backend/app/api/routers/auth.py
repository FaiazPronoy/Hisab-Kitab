from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor, not_in_demo
from app.core.auth import check_password, hash_password, make_token
from app.core.config import get_settings
from app.core.ratelimit import forgive_account, limiter, take_account_try
from app.db.models import User
from app.db.session import get_db

router = APIRouter(tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(max_length=50)
    password: str = Field(max_length=200)


@router.post("/auth/login")
@limiter.limit(lambda: get_settings().login_rate_limit)
def login(request: Request, body: LoginIn, db: Session = Depends(get_db)):
    """Guessing passwords is slowed by scrypt, a per-visitor limit and a per-account limit on tries."""
    username = body.username.strip().lower()
    if not take_account_try(username):
        raise HTTPException(429, "Too many wrong passwords for this account. Try again in 15 minutes.")
    u = db.scalar(select(User).where(User.username == username))
    if not check_password(body.password, u.password_hash if u else None) or not u:
        raise HTTPException(401, "Wrong username or password.")
    forgive_account(username)
    if not u.active:
        raise HTTPException(401, "This account is disabled. Ask an admin.")
    return {"token": make_token(u.id, u.password_hash),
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
    return {"token": make_token(u.id, u.password_hash),
            "user": {"username": u.username, "name": u.name, "role": u.role, "is_admin": bool(u.is_admin)},
            "approval_limit": limit_for(u.role, u.approval_limit)}


def limit_for(role: str, own) -> float | None:
    """The largest total someone may approve: their own limit if an admin set one,
    otherwise APPROVAL_LIMIT for a clerk and no limit for an approver."""
    if own is not None:
        return float(own)
    return get_settings().approval_limit if role != "approver" else None


class PasswordIn(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(min_length=8, max_length=200)


@router.post("/auth/password", dependencies=[Depends(not_in_demo)])
@limiter.limit(lambda: get_settings().login_rate_limit)
def change_password(request: Request, body: PasswordIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """Changes the signed-in person's own password. Their other sessions end; this one gets a new token."""
    u = db.get(User, actor.user_id) if actor.user_id is not None else None
    if u is None:
        raise HTTPException(404, "This session has no account.")
    if not take_account_try(u.username):
        raise HTTPException(429, "Too many wrong passwords for this account. Try again in 15 minutes.")
    if not check_password(body.current, u.password_hash):
        raise HTTPException(403, "The current password is wrong.")
    forgive_account(u.username)
    u.password_hash = hash_password(body.new)
    db.commit()
    return {"token": make_token(u.id, u.password_hash)}


@router.get("/auth/me")
def me(actor: Actor = Depends(get_actor)):
    return {"name": actor.name, "role": actor.role, "is_admin": actor.is_admin,
            "approval_limit": limit_for(actor.role, actor.approval_limit)}
