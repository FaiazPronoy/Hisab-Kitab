"""A small eval gate for CI: a fixed golden set of generated invoices read by
the offline parser (no key needed). The build fails if field F1 or the
grounding rule drops below the floor recorded in eval/gate_floor.json.

The golden set has its own seed, apart from the dev and test splits of
make eval, and is never used to tune anything. The full eval stays manual.

Grounding rule: every value the app returns from text must be verified, that
is its quote and the number in it were found on the page. The gate counts
returned values that are not verified and values not in the document text.

Usage: python -m eval.gate [--write-floor]"""
import argparse
import json
import sys
from pathlib import Path

from eval.runner import GEN, _setup_db, upload
from eval.scorer import score_extraction

ROOT = Path(__file__).resolve().parent
FLOOR = ROOT / "gate_floor.json"
SEED, N_GENERATED, N_GOLDEN = 2027, 30, 20


def golden() -> list[dict]:
    from eval import generator
    labels = generator.build(N_GENERATED, GEN / "gate", SEED)
    singles = [x for x in labels if not x.get("multi") and not x.get("planted")]
    return sorted(singles, key=lambda x: x["id"])[:N_GOLDEN]


def measure() -> dict:
    _setup_db()
    import logging

    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import app
    logging.getLogger().setLevel(logging.WARNING)
    s = get_settings()
    if s.llm_provider != "mock":
        sys.exit("the gate runs the offline parser only: set LLM_PROVIDER=mock")
    h = {"X-API-Key": s.api_key}
    client = TestClient(app)
    rows, returned, unverified = [], 0, 0
    for lab in golden():
        resp, _ = upload(client, GEN / "gate" / lab["file"], h)
        body = resp["body"][0] if resp["code"] == 202 else {}
        doc = client.get(f"/api/v1/documents/{body['document_id']}", headers=h).json() if body.get("document_id") else {}
        invs = doc.get("invoices") or []
        inv = client.get(f"/api/v1/invoices/{invs[0]['id']}", headers=h).json() if invs else None
        rows.append((lab, inv))
        for meta in ((inv or {}).get("fields") or {}).values():
            if meta.get("value") is not None and meta.get("source") in (None, "llm", "memory"):
                returned += 1
                unverified += not meta.get("verified")
    ext = score_extraction(rows)
    return {"n": len(rows), "macro_f1": ext["macro_f1"], "all_key_fields_correct": ext["all_key_fields_correct"],
            "values_returned": returned, "values_not_verified": unverified,
            "grounded_share": round(1 - unverified / returned, 4) if returned else 0.0,
            "not_in_text_rate": ext["hallucination_rate_not_in_text"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-floor", action="store_true", help="record today's numbers as the floor")
    a = ap.parse_args()
    got = measure()
    print(json.dumps(got, indent=2))
    if a.write_floor:
        FLOOR.write_text(json.dumps({k: got[k] for k in ("n", "macro_f1", "all_key_fields_correct", "grounded_share", "not_in_text_rate")},
                                    indent=2) + "\n", encoding="utf-8")
        print(f"floor written to {FLOOR.name}")
        return
    floor = json.loads(FLOOR.read_text(encoding="utf-8"))
    bad = []
    for k in ("macro_f1", "all_key_fields_correct", "grounded_share"):
        if got[k] < floor[k]:
            bad.append(f"{k} {got[k]} is below the floor {floor[k]}")
    if got["not_in_text_rate"] > floor["not_in_text_rate"]:
        bad.append(f"not_in_text_rate {got['not_in_text_rate']} is above the floor {floor['not_in_text_rate']}")
    if got["n"] != floor["n"]:
        bad.append(f"the golden set has {got['n']} invoices, the floor was set on {floor['n']}")
    if bad:
        print("EVAL GATE FAILED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("eval gate passed")


if __name__ == "__main__":
    main()
