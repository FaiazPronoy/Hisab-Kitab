"""Ask the ledger, measured: a labelled set of questions in English, Bangla
and Banglish (eval/ask/questions.json), each with the intent and slots it
should become. A question counts as right only if the intent and every slot
match exactly. The rules path always runs; the model path runs only when an
LLM provider is set (it calls the model once per question).

The set was written after the rules and is not used to tune them.

Usage: python -m eval.ask_eval  (writes eval/out/ask.json)"""
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

from app.pipeline import ask

ROOT = Path(__file__).resolve().parent


def score(parse) -> dict:
    data = json.loads((ROOT / "ask" / "questions.json").read_text(encoding="utf-8"))
    today = date.fromisoformat(data["today"])
    per_lang, per_intent, misses = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0]), []
    ok = 0
    for item in data["questions"]:
        got = parse(item["q"], data["suppliers"], today)
        right = got.intent == item["intent"] and got.slots == item["slots"]
        ok += right
        for d, k in ((per_lang, item["lang"]), (per_intent, item["intent"])):
            d[k][0] += right
            d[k][1] += 1
        if not right:
            misses.append({"q": item["q"], "want": [item["intent"], item["slots"]], "got": [got.intent, got.slots]})
    n = len(data["questions"])
    unsafe = per_intent["unknown"]
    return {"n": n, "accuracy": round(ok / n, 4), "right": ok,
            "by_language": {k: {"right": v[0], "n": v[1], "accuracy": round(v[0] / v[1], 4)} for k, v in sorted(per_lang.items())},
            "by_intent": {k: {"right": v[0], "n": v[1]} for k, v in sorted(per_intent.items())},
            "out_of_scope_refused": {"right": unsafe[0], "n": unsafe[1]}, "misses": misses}


def main():
    out = {"run_date": date.today().isoformat(), "rules": score(ask.parse_rules)}
    from app.core.config import get_settings
    if get_settings().llm_provider != "mock":
        from app.db.session import SessionLocal

        def model(q, suppliers, today):
            with SessionLocal() as db:
                return ask.parse_model(db, q, suppliers, today) or ask.Parsed("unknown")
        out["model"] = score(model)
        out["model"]["model"] = get_settings().llm_model
    else:
        out["model"] = "not run: no LLM provider is set (LLM_PROVIDER=mock)"
    (ROOT / "out").mkdir(exist_ok=True)
    (ROOT / "out" / "ask.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: (v if isinstance(v, str) else {kk: vv for kk, vv in v.items() if kk != "misses"}) if isinstance(v, (dict, str)) else v
                      for k, v in out.items()}, indent=1, ensure_ascii=False))
    for m in out["rules"]["misses"]:
        print("MISS", json.dumps(m, ensure_ascii=False))


if __name__ == "__main__":
    main()
