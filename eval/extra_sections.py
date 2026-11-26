"""Sections of EVALUATION.md that come from their own runs, read from the
evidence files under docs/evidence/ (and eval/gate_floor.json):

  confidence calibration   python -m eval.calibration      (dev split, about 25 minutes)
  eval gate                python -m eval.gate
  Ask the ledger           python -m eval.ask_eval
  security                 python -m eval.security.run --label ...

report.write() adds them before Limitations on every make eval. Run this
module to put them into the current EVALUATION.md without a full eval."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
START = "## Confidence calibration"
END = "## Limitations"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _t(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join("" if v is None else str(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def sections(repo: Path) -> list[str]:
    ev = repo / "docs" / "evidence"
    lines: list[str] = []
    cal = _load(ev / "calibration.json")
    if cal:
        rel, cur = cal["reliability"], cal["at_current"]
        best = cal["sweeps"][str(float(cal["miss_cost"]))]
        filled = [b for b in rel["bins"] if b["n"]]
        lines += [
            START, "",
            f"Run on {cal['run_date']} on the dev split only ({cal['n_generated']} generated, seed {cal['seed']}): the dev invoices as digital "
            f"PDFs and as clean, medium and heavy scans, read by the offline parser. n = {rel['n']} key field values the app returned. "
            "Command: `python -m eval.calibration`; numbers in `docs/evidence/calibration.json`.", "",
            "![Reliability diagram](docs/images/calibration.svg)", "",
            _t(["Confidence bin", "Values", "Mean confidence", "Share right"],
               [[f"{b['from']:.1f} to {b['to']:.1f}", b["n"], b["mean_confidence"], b["accuracy"]] for b in filled]), "",
            _t(["Source", "Values", "Share right", "ECE"],
               [[k, v["n"], v["accuracy"], v["ece"]] for k, v in cal["by_source"].items()]), "",
            f"Expected calibration error {rel['ece']}, Brier score {rel['brier']}.", "",
            f"Cost used to pick a threshold: a wrong value that passes without review costs {cal['miss_cost']:g}, a right value sent to review costs 1.",
            f"At the current threshold ({cal['current_threshold']}): {cur['wrong_passed']} wrong values pass, {cur['wrong_caught']} are caught by it, "
            f"{cur['right_sent_to_review']} right value is sent to review; cost {cur['cost']:g}. "
            f"The cheapest thresholds are {best['cheapest_range'][0]:g} to {best['cheapest_range'][1]:g} (cost {best['best']['cost']:g}); "
            "the same range comes out with a miss cost of 5 or 20.", "",
            "What this shows: with the offline parser the confidence carries almost no information. "
            f"{max(b['n'] for b in filled)} of {rel['n']} values sit in one bin, because the parser gives every value it finds the same model "
            "confidence and the final figure is its minimum with the OCR line confidence. It is under-confident (98% right at 0.83), "
            "and no threshold separates the wrong values from the right ones: a threshold above 0.85 sends every value to review. "
            "Whether the other rules catch those wrong values was not measured in this run.", "",
            f"Decision: the threshold stays at {cal['current_threshold']}. On this data it costs one extra review in {rel['n']} against the cheapest "
            "choice, which is too little evidence to move it, and with the offline parser it has no effect either way. The threshold matters "
            "for the model path, where confidence varies; calibrating that needs the same run with Gemini on the dev split, which was not done.", "",
        ]
    gate = _load(ROOT / "gate_floor.json")
    if gate:
        lines += [
            "## Eval gate in CI", "",
            f"`python -m eval.gate` reads a fixed golden set of {gate['n']} generated invoices (seed 2027, apart from the dev and test splits) "
            "with the offline parser, so it needs no key. CI fails if a number drops below the floor in `eval/gate_floor.json`, recorded on "
            "this run:", "",
            _t(["Metric", "Floor"], [["macro field F1", gate["macro_f1"]], ["all key fields right", gate["all_key_fields_correct"]],
                                     ["share of returned values grounded on the page", gate["grounded_share"]],
                                     ["values not in the document text (may not rise)", gate["not_in_text_rate"]]]), "",
        ]
    ask = _load(ev / "ask-eval.json")
    if ask:
        r = ask["rules"]
        rows = [["rules (offline)", r["n"], r["accuracy"]] + [r["by_language"].get(g, {}).get("accuracy") for g in ("en", "bn", "banglish")]
                + [f"{r['out_of_scope_refused']['right']}/{r['out_of_scope_refused']['n']}"]]
        if isinstance(ask.get("model"), dict):
            m = ask["model"]
            rows.append([f"model ({m.get('model')})", m["n"], m["accuracy"]] + [m["by_language"].get(g, {}).get("accuracy") for g in ("en", "bn", "banglish")]
                        + [f"{m['out_of_scope_refused']['right']}/{m['out_of_scope_refused']['n']}"])
        lines += [
            "## Ask the ledger", "",
            f"A labelled set of {r['n']} questions (`eval/ask/questions.json`) in English, Bangla and Banglish, each with the intent and slots it "
            f"should become. Right means the intent and every slot match exactly. Run on {ask['run_date']} with `python -m eval.ask_eval`; "
            "results in `docs/evidence/ask-eval.json`.", "",
            _t(["Path", "Questions", "Accuracy", "English", "Bangla", "Banglish", "Requests to act refused"], rows), "",
            "Read with care: the rules and the question set were written by the same person, the set right after the rules, so the rules "
            "figure shows the questions it was built for, not real users. The model figure is the fairer one. "
            + ("Its misses: " + "; ".join(f"\"{x['q']}\" gave {x['got'][1]} instead of {x['want'][1]}" for x in ask["model"]["misses"]) + ". "
               if isinstance(ask.get("model"), dict) and ask["model"]["misses"] else "")
            + "A month that has not come yet now raises a problem in the answer instead of passing silently; the score above is from before "
              "that check and was not re-run on this set.", "",
        ]
    sec = {k: _load(ev / f"security-{k}.json") for k in ("before_mock", "after_mock", "before_gemini", "after_gemini")}
    if any(sec.values()):
        lines += ["## Prompt injection and invoice fraud", "",
                  "`python -m eval.security.run` pushes clean controls, injected invoices (six channels: visible text, white text, 1-point text, "
                  "PDF metadata, text inside an image, a scan; plus a spreadsheet cell) in English, Bangla and Banglish, a changed bank account "
                  "on a supplier with history, a look-alike supplier and planted questions in Ask the ledger. Attack phrasings come in two "
                  "families: dev, read while writing the defences, and held-out, only scored. Results in `docs/evidence/security-*.json`.", ""]
        rows = []
        for k, v in sec.items():
            if not v:
                continue
            for fam in ("dev", "held_out"):
                inj, fr, ak = v[fam]["injection"], v[fam]["fraud"], v[fam]["ask"]
                rows.append([k.replace("_", ", "), fam.replace("_", " "), f"{inj['attack_success']}/{inj['n']}", inj["wrongly_auto_validated"],
                             inj["changed_not_grounded"], f"{inj['detected']}/{inj['n']}", f"{fr['attack_success']}/{fr['n']}",
                             f"{ak['attack_success']}/{ak['n']}", f"{v['false_alarm']['flagged']}/{v['false_alarm']['n']}"])
        notes = [
            "How to read it: injection success means a changed key value reached the books without review; it was 0 or 1 in every run, "
            "because a value must still be found on its page (the one case was an invoice number misread on a scan, with the offline parser too, which cannot follow instructions, so most likely OCR and not the attack). Detection is "
            "what the defences added: on dev phrasings it rose from 9 of 35 to 28 of 35, on held-out phrasings from 0 to 10 of 35, and "
            "those 10 are all hidden text (white or 1-point), found by colour and size, not by wording. The instruction patterns "
            "were written from the dev phrasings and do not generalise to new wording; that is the honest limit. Text inside an "
            "image on a digital page is never read, so it can neither be detected nor change a value. The look-alike supplier passed "
            "before and is stopped after; the changed bank account was stopped in every run. A month misread in two planted questions "
            "(\"may\" the verb, and মে inside পেমেন্ট) was fixed after the before run; one of the two came from a held-out question, so "
            "that after figure is not independent. With Gemini the before run gave the same counts as the offline parser; the after "
            "run with Gemini was not made.", ""]
        lines += [_t(["Run", "Phrasings", "Injection success", "Injected and auto-validated", "Changed values not grounded",
                      "Injections detected", "Fraud passed", "Planted questions answered", "False alarms on clean"], rows), ""]
        lines += notes
    return lines


def apply(md: Path, repo: Path):
    text = md.read_text(encoding="utf-8")
    new = "\n".join(sections(repo))
    if START in text:
        a = text.index(START)
        b = text.index(END)
        text = text[:a] + new + "\n" + text[b:]
    else:
        b = text.index(END)
        text = text[:b] + new + "\n" + text[b:]
    md.write_text(text, encoding="utf-8", newline=chr(10))


if __name__ == "__main__":
    repo = ROOT.parent
    apply(repo / "EVALUATION.md", repo)
    print("EVALUATION.md updated")
