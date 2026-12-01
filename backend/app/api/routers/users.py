"""People, managed by an admin in the app: add a reviewer, set the role and
approval limit, disable someone who left. Passwords are stored as scrypt hashes."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor, not_in_demo
from app.api.routers.auth import limit_for
from app.core.auth import hash_password
from app.db.models import ApprovalRule, Delegation, User
from app.db.session import get_db
from app.pipeline.extract.normalize import norm_supplier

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


@router.post("/users", status_code=201, dependencies=[Depends(not_in_demo)])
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


@router.patch("/users/{user_id}", dependencies=[Depends(not_in_demo)])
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


# ---------- approval rules and delegations (admins) ----------

class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    priority: int = Field(100, ge=0, le=10000)
    amount_from: Decimal = Field(Decimal("0"), ge=0, lt=Decimal("1e14"))
    amount_below: Decimal | None = Field(None, gt=0, lt=Decimal("1e14"))
    currency: str | None = Field(None, pattern=r"^[A-Za-z]{3}$")
    supplier_norm: str | None = Field(None, max_length=255)
    step1_role: str | None = "approver"
    step1_user_id: int | None = None
    step2_role: str | None = None
    step2_user_id: int | None = None
    active: bool = True


def _rule_out(r: ApprovalRule) -> dict:
    return {"id": r.id, "name": r.name, "priority": r.priority, "active": r.active, "amount_from": f"{r.amount_from:.2f}",
            "amount_below": f"{r.amount_below:.2f}" if r.amount_below is not None else None, "currency": r.currency,
            "supplier_norm": r.supplier_norm, "step1_role": r.step1_role, "step1_user_id": r.step1_user_id,
            "step2_role": r.step2_role, "step2_user_id": r.step2_user_id}


def _check_rule(db, body: RuleIn):
    for role, uid in ((body.step1_role, body.step1_user_id), (body.step2_role, body.step2_user_id)):
        if role and role not in ("approver", "reviewer"):
            raise HTTPException(422, "A step needs the role approver or reviewer, or a named person.")
        person = db.get(User, uid) if uid is not None else None
        if uid is not None and (person is None or not person.active):
            raise HTTPException(422, f"No active person with id {uid}.")
    if not (body.step1_role or body.step1_user_id):
        raise HTTPException(422, "Say who gives the first approval.")
    if body.step1_user_id and body.step1_user_id == body.step2_user_id:
        raise HTTPException(422, "The two steps need two different people.")
    if body.amount_below is not None and body.amount_below <= body.amount_from:
        raise HTTPException(422, "The upper end of the band must be above the lower end.")


@router.get("/approval-rules")
def list_rules(db: Session = Depends(get_db)):
    return [_rule_out(r) for r in db.scalars(select(ApprovalRule).order_by(ApprovalRule.priority, ApprovalRule.id))]


@router.post("/approval-rules", status_code=201, dependencies=[Depends(not_in_demo)])
def add_rule(body: RuleIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    admin(actor)
    _check_rule(db, body)
    data = body.model_dump()
    # the same forms an invoice carries, or the rule would never match
    data["currency"] = (body.currency or "").upper() or None
    data["supplier_norm"] = norm_supplier(body.supplier_norm) if body.supplier_norm else None
    r = ApprovalRule(**data, created_by=actor.name)
    db.add(r)
    db.commit()
    return _rule_out(r)


@router.delete("/approval-rules/{rule_id}", status_code=204, dependencies=[Depends(not_in_demo)])
def drop_rule(rule_id: int, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    admin(actor)
    r = db.get(ApprovalRule, rule_id)
    if r:
        r.active = False  # kept, so earlier approvals still say which rule they followed
        db.commit()


class DelegationIn(BaseModel):
    from_user_id: int
    to_user_id: int
    starts_on: date
    ends_on: date


@router.get("/delegations")
def list_delegations(db: Session = Depends(get_db)):
    return [{"id": d.id, "from_user_id": d.from_user_id, "to_user_id": d.to_user_id, "starts_on": str(d.starts_on), "ends_on": str(d.ends_on)}
            for d in db.scalars(select(Delegation).order_by(Delegation.starts_on.desc()))]


@router.post("/delegations", status_code=201, dependencies=[Depends(not_in_demo)])
def add_delegation(body: DelegationIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """An admin, or the person going away, hands approvals to someone for a few days."""
    if not actor.is_admin and actor.user_id != body.from_user_id:
        raise HTTPException(403, "Only an admin or the person going away can hand over approvals.")
    if body.from_user_id == body.to_user_id or body.ends_on < body.starts_on:
        raise HTTPException(422, "Choose another person and an end on or after the start.")
    people = [db.get(User, body.from_user_id), db.get(User, body.to_user_id)]
    if not all(p is not None and p.active for p in people):
        raise HTTPException(422, "Both people must exist and be active.")
    d = Delegation(**body.model_dump(), created_by=actor.name)
    db.add(d)
    db.commit()
    return {"id": d.id}


@router.delete("/delegations/{delegation_id}", status_code=204, dependencies=[Depends(not_in_demo)])
def end_delegation(delegation_id: int, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """Back early: an admin or the person who handed over takes the approvals back."""
    d = db.get(Delegation, delegation_id)
    if d is None:
        raise HTTPException(404, "Delegation not found.")
    if not actor.is_admin and actor.user_id != d.from_user_id:
        raise HTTPException(403, "Only an admin or the person who handed over can end this.")
    db.delete(d)
    db.commit()
