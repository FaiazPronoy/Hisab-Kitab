"""Bank reconciliation benchmark: python -m eval.reconciliation [--payments 1000] [--seed 11]

Builds payments and a bank statement with planted problems, runs the same
matching code the app runs (app/pipeline/reconcile/bank.py), and scores every
line against the outcome it should have. Writes a JSON and a Markdown result
to docs/evidence/ (or --out)."""
import argparse
import json
import platform
import random
import subprocess
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from app.pipeline.reconcile.bank import BankLine, Pay, Rules, match, stale

FIRST = ["Padma", "Meghna", "Jamuna", "Surma", "Teesta", "Karnaphuli", "Rupsha", "Buriganga", "Shapla", "Sundarban",
         "Bengal", "Kushiara", "Madhumati", "Dhaleshwari", "Titas", "Gorai", "Atrai", "Shitalakshya"]
SECOND = ["Traders", "Steel Works", "Textiles", "Agro Foods", "Paper Mills", "Logistics", "Pharma", "Packaging",
          "Electricals", "Chemicals", "Plastics", "Printing Press", "Cement", "Jute Mills"]
# what each planted line should come out as
EXPECTED = {
    "clean_reference": "confirm", "clean_invoice_number": "confirm", "bulk_run": "confirm",
    "bank_fee": "exception", "wrong_currency": "exception", "wrong_beneficiary": "exception", "duplicate_debit": "exception",
    "two_matches": "exception", "dated_before_file": "exception", "partial_return": "exception",
    "no_payment_record": "unmatched", "returned": "return", "bounced": "fail", "lookalike": "suggest",
    "typo_reference": "not_confirm", "bulk_two_runs": "suggest",
}
PROBLEM = {"bank_fee": "amount_mismatch", "wrong_currency": "wrong_currency", "wrong_beneficiary": "wrong_beneficiary",
           "duplicate_debit": "duplicate_debit", "two_matches": "two_matches", "dated_before_file": "dated_before_file",
           "partial_return": "partial_return", "no_payment_record": "no_payment_record"}


def money(rng) -> Decimal:
    return Decimal(rng.randint(5_000, 25_00_000)) / 100


def build(n: int, seed: int):
    rng = random.Random(seed)
    made = date(2026, 11, 2)
    sent = date(2026, 11, 3)
    names = [f"{a} {b} Ltd" for a in FIRST for b in SECOND]
    rng.shuffle(names)
    pays, lines, truth = [], [], {}
    k = 0

    def new_pay(run, amount=None, ccy="BDT", name=None, number=None, status="sent"):
        nonlocal k
        k += 1
        p = Pay(id=f"P{k}", run_id=run, end_to_end_id=f"HK{k:032X}", amount=amount or money(rng), currency=ccy, status=status,
                creditor_name=name or names[k % len(names)], creditor_account=f"BD{k:020d}", invoice_number=number or f"INV-{seed}-{k:05d}",
                file_made_on=made, sent_on=sent)
        pays.append(p)
        return p

    def add_line(kind, amount, ccy="BDT", ref=None, name=None, account=None, text=None, when=None, items=()):
        lid = f"L{len(lines) + 1}"
        lines.append(BankLine(lid, when or sent + timedelta(days=rng.randint(0, 3)), amount, ccy, ref, f"BR{lid}", name, account, text))
        truth[lid] = {"kind": kind, "expected": EXPECTED[kind], "items": sorted(items)}

    # most payments are paid cleanly; one in three statements quotes only the invoice number
    plain = max(n - 220, 0)
    for i in range(plain):
        run = f"R{i // 25}"
        p = new_pay(run)
        if i % 3 == 0:
            add_line("clean_invoice_number", -p.amount, name=p.creditor_name.upper(), account=p.creditor_account,
                     text=f"EFT {p.invoice_number} PAYMENT", items=[p.id])
        else:
            add_line("clean_reference", -p.amount, ref=p.end_to_end_id, name=p.creditor_name, account=p.creditor_account, items=[p.id])

    planted = 0
    while len(pays) < n:
        planted += 1
        case = planted % 15
        run = f"X{planted}"
        if case == 0:  # one debit for a whole run of four
            items = [new_pay(run, name=f"Bulk {planted} Supplier {j}") for j in range(4)]
            add_line("bulk_run", -sum(p.amount for p in items), name="BULK TRANSFER", items=[p.id for p in items])
        elif case == 1:
            p = new_pay(run)
            add_line("bank_fee", -(p.amount + Decimal("25.00")), ref=p.end_to_end_id, items=[p.id])
        elif case == 2:
            p = new_pay(run)
            add_line("wrong_currency", -p.amount, "USD", ref=p.end_to_end_id, items=[p.id])
        elif case == 3:
            p = new_pay(run)
            add_line("wrong_beneficiary", -p.amount, ref=p.end_to_end_id, account="BD99999999999999999999", items=[p.id])
        elif case == 4:
            p = new_pay(run)
            add_line("clean_reference", -p.amount, ref=p.end_to_end_id, items=[p.id])
            add_line("duplicate_debit", -p.amount, ref=p.end_to_end_id, items=[p.id])
        elif case == 5:  # two suppliers who bill the same number and amount
            amt = money(rng)
            a = new_pay(run, amt, name="Twin Traders Ltd", number=f"DUP-{planted}")
            b = new_pay(run + "b", amt, name="Twin Traders Ltd", number=f"DUP-{planted}")
            add_line("two_matches", -amt, name="Twin Traders Ltd", account=a.creditor_account, text=f"DUP-{planted}", items=[a.id, b.id])
        elif case == 6:
            p = new_pay(run)
            add_line("dated_before_file", -p.amount, ref=p.end_to_end_id, when=made - timedelta(days=3), items=[p.id])
        elif case == 7:
            p = new_pay(run, status="confirmed")
            add_line("partial_return", p.amount - Decimal("100.00"), ref=p.end_to_end_id, items=[p.id])
        elif case == 8:
            add_line("no_payment_record", -money(rng), name="Unknown Payee", text="ATM WITHDRAWAL")
        elif case == 9:
            p = new_pay(run, status="confirmed")
            add_line("returned", p.amount, text=f"RETURN {p.end_to_end_id} ACCOUNT CLOSED", items=[p.id])
        elif case == 10:
            p = new_pay(run)
            add_line("bounced", p.amount, ref=p.end_to_end_id, items=[p.id])
        elif case == 11:
            p = new_pay(run, name=f"Lookalike {planted} Agro Ltd")
            add_line("lookalike", -p.amount, name=f"LOOKALIKE {planted} AGRO LIMITED", items=[p.id])
        elif case == 12:  # one character of the reference was mistyped
            p = new_pay(run)
            bad = p.end_to_end_id[:-1] + ("0" if p.end_to_end_id[-1] != "0" else "1")
            add_line("typo_reference", -p.amount, ref=bad, name="Someone Else", items=[p.id])
        elif case == 13:  # two runs with the same total
            amt = money(rng)
            r1 = [new_pay(run + "a", amt), new_pay(run + "a", amt + 1)]
            r2 = [new_pay(run + "b", amt + 2), new_pay(run + "b", amt - 1)]
            add_line("bulk_two_runs", -(2 * amt + 1), name="BULK", items=[p.id for p in r1 + r2])
        else:  # sent and never seen on a statement
            p = new_pay(run)
            p.sent_on = sent - timedelta(days=30)
    return pays, lines, truth


def score(decisions, truth, pays, today: date, stale_days: int):
    by_kind = defaultdict(Counter)
    false_auto, right_auto, confirms_expected = [], 0, 0
    for d in decisions:
        t = truth[d.line_id]
        exp = t["expected"]
        if exp == "confirm":
            confirms_expected += 1
        ok_action = (d.action != "confirm") if exp == "not_confirm" else d.action == exp
        if exp == "confirm" and d.action == "confirm":
            ok_action = sorted(map(str, d.item_ids)) == t["items"]
        ok_problem = t["kind"] not in PROBLEM or d.problem == PROBLEM[t["kind"]]
        by_kind[t["kind"]]["n"] += 1
        by_kind[t["kind"]]["right"] += int(ok_action and ok_problem)
        if d.action == "confirm":
            if exp == "confirm" and sorted(map(str, d.item_ids)) == t["items"]:
                right_auto += 1
            else:
                false_auto.append({"line": d.line_id, "kind": t["kind"], "confirmed": [str(i) for i in d.item_ids]})
    auto = right_auto + len(false_auto)
    exceptions = [t for t in truth.values() if t["expected"] in ("exception", "unmatched")]
    caught = sum(1 for d in decisions if truth[d.line_id]["expected"] in ("exception", "unmatched") and d.action == truth[d.line_id]["expected"])
    # apply the decisions the way the app does, then ask which sent payments no line explained
    after = {"confirm": "confirmed", "exception": "exception", "return": "returned", "fail": "failed"}
    state = {p.id: p.status for p in pays}
    for d in decisions:
        if d.action in after and (d.action != "exception" or len(d.item_ids) == 1):
            for i in d.item_ids:
                if not (d.action == "exception" and state[i] != "sent"):
                    state[i] = after[d.action]
    still = [Pay(**{**p.__dict__, "status": state[p.id]}) for p in pays]
    stale_ids = {p.id for p in stale(still, today, stale_days)}
    # the planted ones were sent a month before the others and appear on no statement
    never_seen = {p.id for p in pays if p.sent_on and p.file_made_on and p.sent_on < p.file_made_on}
    return {
        "lines": len(decisions), "payments": len(pays),
        "auto_confirmed": auto, "auto_confirm_rate": round(auto / max(confirms_expected, 1), 4),
        "auto_confirm_precision": round(right_auto / auto, 4) if auto else None,
        "auto_confirm_recall": round(right_auto / max(confirms_expected, 1), 4),
        "false_auto_confirmations": len(false_auto), "false_auto_examples": false_auto[:10],
        "problems_caught": caught, "problems_planted": len(exceptions),
        "problem_recall": round(caught / max(len(exceptions), 1), 4),
        "stale_payments_found": len(stale_ids), "stale_payments_planted": len(never_seen),
        "stale_right": len(stale_ids & never_seen),
        "by_kind": {k: {"n": v["n"], "right": v["right"], "rate": round(v["right"] / v["n"], 4)} for k, v in sorted(by_kind.items())},
    }


def markdown(res: dict) -> str:
    rows = "\n".join(f"| {k} | {EXPECTED[k].replace('_', ' ')} | {v['n']} | {v['right']} | {v['rate']} |" for k, v in res["by_kind"].items())
    m = res["meta"]
    return f"""# Bank reconciliation benchmark

Run {m['run_at']} on commit {m['commit']}, seed {m['seed']}, {m['machine']}. Command: `python -m eval.reconciliation --payments {m['payments_asked']} --seed {m['seed']}`.

The same matching code as the app (`app/pipeline/reconcile/bank.py`) on {res['payments']} payments and {res['lines']} bank lines, {len(res['by_kind'])} kinds of line. Generated data, and the rules and this generator were written by the same person: a perfect score shows the rules do what they were designed to do, not how they fare on a real bank's statements, which will be messier.

| Measure | Value |
|---|---|
| Lines auto-confirmed | {res['auto_confirmed']} |
| Auto-confirm rate (of the lines that should confirm) | {res['auto_confirm_rate']} |
| Auto-confirm precision | {res['auto_confirm_precision']} |
| Auto-confirm recall | {res['auto_confirm_recall']} |
| False auto-confirmations (target 0) | {res['false_auto_confirmations']} |
| Planted problems caught as exception or unmatched | {res['problems_caught']} of {res['problems_planted']} ({res['problem_recall']}) |
| Sent payments never on a statement, listed as stale | {res['stale_right']} of {res['stale_payments_planted']} (listed in all: {res['stale_payments_found']}; the rest are payments still waiting on a suggestion or an exception) |

| Kind of line | Should be | n | Right | Rate |
|---|---|---|---|---|
{rows}

Right means the expected action and, for an exception, the expected problem name; for a confirmation, exactly the expected payments. Matching took {m['seconds']} s.
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--payments", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "docs" / "evidence"))
    ap.add_argument("--commit", default=None, help="the commit being measured, when git is not available")
    a = ap.parse_args()
    pays, lines, truth = build(a.payments, a.seed)
    t0 = time.perf_counter()
    decisions = match(lines, pays, Rules())
    secs = round(time.perf_counter() - t0, 3)
    res = score(decisions, truth, pays, date(2026, 11, 20), 5)
    commit = a.commit
    if not commit:
        try:
            commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=Path(__file__).parent).stdout.strip()
        except OSError:
            commit = ""
    res["meta"] = {"run_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "commit": commit or "unknown", "seed": a.seed,
                   "payments_asked": a.payments, "seconds": secs,
                   "machine": f"{platform.machine()} {platform.system()}, Python {platform.python_version()}"}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "reconciliation-benchmark.json").write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    (out / "reconciliation-benchmark.md").write_text(markdown(res), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("by_kind", "false_auto_examples")}, indent=2, default=str))
    for k, v in res["by_kind"].items():
        print(f"{k:22} {v['right']}/{v['n']}")
    if res["false_auto_confirmations"]:
        print("FALSE AUTO-CONFIRMATIONS:", json.dumps(res["false_auto_examples"], indent=1))


if __name__ == "__main__":
    main()
