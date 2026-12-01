"""Approval rules an admin sets, on top of the fixed ones.

The fixed rules always apply first: the approval limit, new bank details,
and four eyes (whoever changed what gets paid cannot approve it). Then the
first matching rule, by priority, says who must approve, in order:

  amount band (from, below), optional currency, optional supplier
  step 1: an approver, or a named person
  step 2: optional, the same choice; never the person who did step 1

With no rules at all the app behaves as before: one approval is enough.
A named person who is away can hand their approvals to someone for a few
days (a delegation); the approval is then recorded as given on their behalf.
An invoice waiting longer than a few days gets a reminder note naming who
has to act."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.db.models import ApprovalRule, Correction, Delegation, Invoice, InvoiceApproval, InvoiceNote, User


@dataclass
class Step:
    role: str | None  # "approver": an approver; "reviewer": anyone signed in
    user_id: int | None  # or one named person

    def describe(self, db) -> str:
        if self.user_id:
            u = db.get(User, self.user_id)
            return u.name if u else f"user {self.user_id}"
        return "an approver" if self.role == "approver" else "a reviewer"


def matching_rule(db, inv: Invoice) -> ApprovalRule | None:
    amount = abs(inv.total) if inv.total is not None else Decimal("0")
    for r in db.scalars(select(ApprovalRule).where(ApprovalRule.active.is_(True)).order_by(ApprovalRule.priority, ApprovalRule.id)):
        if r.currency and r.currency != inv.currency:
            continue
        if r.supplier_norm and r.supplier_norm != inv.supplier_norm:
            continue
        if amount < (r.amount_from or 0):
            continue
        if r.amount_below is not None and amount >= r.amount_below:
            continue
        return r
    return None


def steps(rule: ApprovalRule | None) -> list[Step]:
    if rule is None:
        return [Step("reviewer", None)]
    out = [Step(rule.step1_role, rule.step1_user_id)]
    if rule.step2_role or rule.step2_user_id:
        out.append(Step(rule.step2_role, rule.step2_user_id))
    return out


def delegators(db, user_id: int | None, today: date) -> list[int]:
    """The people this user stands in for today."""
    if user_id is None:
        return []
    rows = db.scalars(select(Delegation).where(Delegation.to_user_id == user_id, Delegation.starts_on <= today,
                                               Delegation.ends_on >= today))
    active = set(db.scalars(select(User.id).where(User.active.is_(True))))
    return [d.from_user_id for d in rows if d.from_user_id in active]


def can_take(db, step: Step, actor_role: str, actor_id: int | None, today: date) -> tuple[bool, int | None]:
    """(allowed, on behalf of whom). A delegate stands in for a named person, or for an approver who is away."""
    if step.user_id:
        if actor_id == step.user_id:
            return True, None
        if step.user_id in delegators(db, actor_id, today):
            return True, step.user_id
        return False, None
    if step.role == "approver":
        if actor_role == "approver":
            return True, None
        away = [uid for uid in delegators(db, actor_id, today) if (u := db.get(User, uid)) and u.role == "approver"]
        return (True, away[0]) if away else (False, None)
    return True, None  # any signed-in reviewer


def given(db, inv: Invoice) -> list[InvoiceApproval]:
    return list(db.scalars(select(InvoiceApproval).where(InvoiceApproval.invoice_id == inv.id).order_by(InvoiceApproval.step)))


def void(db, inv: Invoice, by_name: str, by_id: int | None) -> int:
    """Removes every step given so far, after a change to the invoice. The audit log keeps who gave them."""
    rows = given(db, inv)
    for a in rows:
        db.add(Correction(invoice_id=inv.id, field="approval", old_value=f"step {a.step}", new_value="withdrawn",
                          reason=f"given by {a.user_name}; the invoice was changed afterwards", corrected_by=by_name, corrected_by_id=by_id))
        db.delete(a)
    db.flush()
    return len(rows)


def record(db, inv: Invoice, actor_name: str, actor_id: int | None, actor_role: str, today: date | None = None) -> dict:
    """Records the actor's approval for the next step, or explains why not.
    Returns {"done": bool, "step": n, "of": total, "waiting_for": str|None, "error": str|None}."""
    today = today or date.today()
    rule = matching_rule(db, inv)
    need = steps(rule)
    done = given(db, inv)
    n = len(done)
    if n >= len(need):  # the rule was shortened after the steps were given; whoever finishes must still be allowed to
        ok, _ = can_take(db, need[-1], actor_role, actor_id, today)
        if not ok:
            return {"done": False, "step": len(need), "of": len(need), "waiting_for": need[-1].describe(db),
                    "error": f"The last approval needs {need[-1].describe(db)}."}
        return {"done": True, "step": n, "of": len(need), "waiting_for": None, "error": None}
    step = need[n]
    ok, behalf = can_take(db, step, actor_role, actor_id, today)
    if not ok:
        return {"done": False, "step": n + 1, "of": len(need), "waiting_for": step.describe(db),
                "error": f"Step {n + 1} of {len(need)} needs {step.describe(db)}" + (f" (rule: {rule.name})." if rule else ".")}
    earlier = {a.user_id for a in done if a.user_id is not None} | {a.on_behalf_of for a in done if a.on_behalf_of is not None}
    if actor_id is not None and (actor_id in earlier or (behalf is not None and behalf in earlier)):
        return {"done": False, "step": n + 1, "of": len(need), "waiting_for": step.describe(db),
                "error": "You already approved an earlier step; a second person has to approve this one."}
    db.add(InvoiceApproval(invoice_id=inv.id, step=n + 1, user_id=actor_id, user_name=actor_name, on_behalf_of=behalf,
                           rule_id=rule.id if rule else None))
    db.flush()
    finished = n + 1 >= len(need)
    nxt = None if finished else need[n + 1].describe(db)
    return {"done": finished, "step": n + 1, "of": len(need), "waiting_for": nxt, "error": None}


def remind(db, days: int, now: datetime | None = None) -> int:
    """Adds one reminder note to each invoice that has waited more than `days`
    for review or for its next approval, unless it had one in that time."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    n = 0
    for inv in db.scalars(select(Invoice).where(Invoice.status == "needs_review", Invoice.created_at < cutoff)):
        recent = db.scalar(select(InvoiceNote.id).where(InvoiceNote.invoice_id == inv.id, InvoiceNote.author == "Reminder",
                                                        InvoiceNote.created_at >= cutoff).limit(1))
        if recent:
            continue
        need = steps(matching_rule(db, inv))
        done = len(given(db, inv))
        who = need[min(done, len(need) - 1)]
        mentions = [u.username for u in db.scalars(select(User).where(User.active.is_(True)))
                    if (who.user_id and u.id == who.user_id) or (not who.user_id and who.role == "approver" and u.role == "approver")]
        body = f"This invoice has waited more than {days} days. It needs {who.describe(db)}." + "".join(f" @{m}" for m in mentions)
        db.add(InvoiceNote(invoice_id=inv.id, author="Reminder", body=body, mentions=mentions, created_at=now))
        n += 1
    db.flush()
    return n
