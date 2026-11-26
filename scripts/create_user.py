"""Adds or updates a reviewer.

    docker compose run --rm api python -m scripts.create_user nadia "Nadia Rahman" clerk <password>
    docker compose run --rm api python -m scripts.create_user farhan "Farhan Hossain" approver <password> --admin
"""
import sys

from sqlalchemy import select

from app.core.auth import hash_password
from app.db.models import User
from app.db.session import SessionLocal


def ensure_user(username: str, name: str, role: str, password: str, is_admin: bool = False) -> None:
    if role not in ("clerk", "approver"):
        raise SystemExit("role must be clerk or approver")
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.username == username.lower()))
        if u is None:
            u = User(username=username.lower())
            db.add(u)
        u.name, u.role, u.password_hash = name, role, hash_password(password)
        u.is_admin = is_admin or bool(u.is_admin)
        u.active = True
        db.commit()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--admin"]
    if len(args) != 4:
        raise SystemExit(__doc__)
    ensure_user(*args, is_admin="--admin" in sys.argv[1:])
    print(f"saved {args[0]}" + (" as an admin" if "--admin" in sys.argv[1:] else ""))
