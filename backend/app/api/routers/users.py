"""People, managed by an admin in the app: add a reviewer, set the role and
approval limit, disable someone who left. Passwords are stored as scrypt hashes."""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor
from app.api.routers.auth import limit_for
from app.core.auth import hash_password
from app.db.models import User
from app.db.session import get_db

router = APIRouter(tags=["people"])
ROLES = ("clerk", "approver")


def admin(actor: Actor = Depends(get_actor)) -> Actor:
    if not actor.is_admin:
        raise HTTPException(403, "Only an admin can manage people.")
    return actor


def _out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "name": u.name, "role": u.role, "is_admin": bool(u.is_admin),
            "active": bool(u.active), "approval_limit": None if u.approval_limit is None else f"{u.approval_limit:.2f}",
            "effective_limit": limit_for(u.role, u.approval_limit)}


class UserIn(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_.]{2,50}$")
    name: str = Field(min_length=1, max_length=100)
    role: str = "clerk"
    password: str = Field(min_length=8, max_length=200)
    approval_limit: Decimal | None = Field(None, ge=0, lt=Decimal("1e14"))
    is_admin: bool = False


class UserPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    role: str | None = None
    password: str | None = Field(None, min_length=8, max_length=200)
    approval_limit: Decimal | None = Field(None, ge=0, lt=Decimal("1e14"))
    clear_limit: bool = False
    is_admin: bool | None = None
    active: bool | None = None


@router.get("/users")
def list_users(db: Session = Depends(get_db), _a: Actor = Depends(admin)):
    return [_out(u) for u in db.scalars(select(User).order_by(User.active.desc(), User.name))]


@router.post("/users", status_code=201)
def add_user(body: UserIn, db: Session = Depends(get_db), _a: Actor = Depends(admin)):
    if body.role not in ROLES:
        raise HTTPException(422, "role must be clerk or approver.")
    username = body.username.lower()
    if db.scalar(select(User).where(User.username == username)):
        raise HTTPException(409, f"Someone already signs in as {username}.")
    u = User(username=username, name=body.name.strip(), role=body.role, password_hash=hash_password(body.password),
             approval_limit=body.approval_limit, is_admin=body.is_admin, active=True)
    db.add(u)
    db.commit()
    return _out(u)


@router.patch("/users/{user_id}")
def change_user(user_id: int, body: UserPatch, db: Session = Depends(get_db), actor: Actor = Depends(admin)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Person not found.")
    if u.id == actor.user_id and (body.active is False or body.is_admin is False):
        raise HTTPException(409, "You cannot disable yourself or take away your own admin rights.")
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(422, "role must be clerk or approver.")
        u.role = body.role
    if body.name is not None:
        u.name = body.name.strip()
    if body.password:
        u.password_hash = hash_password(body.password)
    if body.clear_limit:
        u.approval_limit = None
    elif body.approval_limit is not None:
        u.approval_limit = body.approval_limit
    if body.is_admin is not None:
        u.is_admin = body.is_admin
    if body.active is not None:
        u.active = body.active
    db.commit()
    return _out(u)
