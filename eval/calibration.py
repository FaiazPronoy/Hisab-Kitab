"""Is the review threshold on field confidence (confidence.key_field_min) justified?

Runs on the dev split only (never the test split): the dev invoices as
digital PDFs and as clean, medium and heavy scans, through the HTTP API in
the separate eval database. For every key field the app returned a value for,
it records the confidence and whether the value is right. Out come a
reliability diagram, the expected calibration error and the threshold with
the lowest stated cost:

  a wrong value that passes without review costs MISS_COST,
  a right value sent to review costs 1 (a person checks it for nothing).

Usage: python -m eval.calibration [--n 180] [--seed 7] [--miss-cost 10]
Writes eval/out/calibration.json and docs/images/calibration.svg."""
import argparse
import json
import random
import time
from pathlib import Path

from eval.runner import GEN, OUT, _setup_db, upload
from eval.scorer import KEY, same, truth_value

ROOT = Path(__file__).resolve().parent
BINS = 10
TIERS = ("clean", "medium", "heavy")


def rows_for(n: int, seed: int) -> list[tuple[str, dict, Path]]:
    from eval import degrade, generator
    rng = random.Random(seed + 101)
    labels = generator.build(n, GEN / "pdf", seed)  # the same split as make eval
    dev = [x for x in labels if x["split"] == "dev" and not x.get("multi")]
    out = [("digital", lab, GEN / "pdf" / lab["file"]) for lab in dev]
    for k, lab in enumerate(dev):
        for tier in TIERS:
            fmt = ["pdf", "jpg", "png"][(k + TIERS.index(tier)) % 3]
            out.append((tier, lab, degrade.write(GEN / "pdf" / lab["file"], GEN / "calibration", tier, fmt, rng)))
    return out


def observations(n: int, seed: int) -> list[dict]:
    _setup_db()
    import logging

    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import app
    logging.getLogger().setLevel(logging.WARNING)
    h = {"X-API-Key": get_settings().api_key}
    client = TestClient(app)
    obs = []
    for source, lab, path in rows_for(n, seed):
        resp, _ = upload(client, path, h)
        body = resp["body"][0] if resp["code"] == 202 else {}
        if not body.get("document_id"):
            continue
        doc = client.get(f"/api/v1/documents/{body['document_id']}", headers=h).json()
        invs = doc.get("invoices") or []
        if not invs:
            continue
        inv = client.get(f"/api/v1/invoices/{invs[0]['id']}", headers=h).json()
        for f in KEY:
            meta = (inv.get("fields") or {}).get(f) or {}
            tv, pv, c = truth_value(lab, f), meta.get("value"), meta.get("confidence")
            if tv is None or pv is None or c is None:
                continue  # calibration is about values the app did return
            obs.append({"source": source, "field": f, "confidence": float(c), "correct": same(f, pv, tv)})
    return obs


def reliability(obs: list[dict]) -> dict:
    bins = []
    ece = 0.0
    for b in range(BINS):
        lo, hi = b / BINS, (b + 1) / BINS
        inside = [o for o in obs if lo <= o["confidence"] < hi or (b == BINS - 1 and o["confidence"] == 1.0)]
        if not inside:
            bins.append({"from": lo, "to": hi, "n": 0})
            continue
        conf = sum(o["confidence"] for o in inside) / len(inside)
        acc = sum(o["correct"] for o in inside) / len(inside)
        ece += len(inside) / len(obs) * abs(acc - conf)
        bins.append({"from": lo, "to": hi, "n": len(inside), "mean_confidence": round(conf, 4), "accuracy": round(acc, 4)})
    brier = sum((o["confidence"] - o["correct"]) ** 2 for o in obs) / len(obs)
    return {"bins": bins, "ece": round(ece, 4), "brier": round(brier, 4), "n": len(obs)}


def cost_at(obs: list[dict], t: float, miss_cost: float) -> dict:
    missed = sum(1 for o in obs if not o["correct"] and o["confidence"] >= t)
    extra = sum(1 for o in obs if o["correct"] and o["confidence"] < t)
    caught = sum(1 for o in obs if not o["correct"] and o["confidence"] < t)
    return {"threshold": round(t, 2), "wrong_passed": missed, "right_sent_to_review": extra, "wrong_caught": caught,
            "cost": missed * miss_cost + extra}


def sweep(obs: list[dict], miss_cost: float) -> dict:
    grid = [cost_at(obs, k / 100, miss_cost) for k in range(0, 101)]
    low = min(g["cost"] for g in grid)
    # among the cheapest thresholds, the lowest one sends the fewest right values to review
    best = next(g for g in grid if g["cost"] == low)
    cheapest = [g["threshold"] for g in grid if g["cost"] == low]
    return {"miss_cost": miss_cost, "best": best, "cheapest_range": [min(cheapest), max(cheapest)], "grid": grid}


def plot(rel: dict, current: float, path: Path):
    """The reliability diagram and the count per bin, as an SVG written by hand (no plotting library in the image)."""
    W, H, pad, gap = 760, 330, 52, 40
    pw = (W - 2 * pad - gap) / 2
    ph = H - 2 * pad
    ink, muted, line, accent, warn = "#1d1b16", "#6b6558", "#d8d2c4", "#1f4e8c", "#a4471b"

    def x(v, left):
        return left + v * pw

    def y(v, top=pad):
        return top + ph - v * ph
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="sans-serif" font-size="11">',
           f'<rect width="{W}" height="{H}" fill="#fbfaf6"/>']
    for left, title in ((pad, f"Reliability: ECE {rel['ece']:.3f}, n = {rel['n']}"), (pad + pw + gap, "Field values in each bin")):
        out.append(f'<text x="{left}" y="{pad - 16}" fill="{ink}" font-size="12" font-weight="600">{title}</text>')
        out.append(f'<line x1="{left}" y1="{y(0)}" x2="{left + pw}" y2="{y(0)}" stroke="{muted}"/>')
        out.append(f'<line x1="{left}" y1="{y(0)}" x2="{left}" y2="{y(1)}" stroke="{muted}"/>')
        for t in (0, 0.2, 0.4, 0.6, 0.8, 1.0):
            out.append(f'<text x="{x(t, left)}" y="{y(0) + 14}" fill="{muted}" text-anchor="middle">{t:.1f}</text>')
        out.append(f'<text x="{left + pw / 2}" y="{H - 10}" fill="{muted}" text-anchor="middle">confidence the app gave</text>')
        out.append(f'<line x1="{x(current, left)}" y1="{y(0)}" x2="{x(current, left)}" y2="{y(1)}" stroke="{warn}" stroke-dasharray="3 3"/>')
        out.append(f'<text x="{x(current, left) - 4}" y="{y(0.06 if left == pad else 0.9)}" fill="{warn}" text-anchor="end">review below {current}</text>')
    left = pad
    for t in (0, 0.2, 0.4, 0.6, 0.8, 1.0):
        out.append(f'<text x="{left - 6}" y="{y(t) + 4}" fill="{muted}" text-anchor="end">{t:.1f}</text>')
        out.append(f'<line x1="{left}" y1="{y(t)}" x2="{left + pw}" y2="{y(t)}" stroke="{line}" stroke-width="0.5"/>')
    out.append(f'<line x1="{x(0, left)}" y1="{y(0)}" x2="{x(1, left)}" y2="{y(1)}" stroke="{muted}" stroke-dasharray="4 4"/>')
    out.append(f'<text x="{x(0.62, left)}" y="{y(0.55)}" fill="{muted}" text-anchor="start">perfect calibration</text>')
    pts = [b for b in rel["bins"] if b["n"]]
    biggest = max(b["n"] for b in rel["bins"]) or 1
    for k, b in enumerate(sorted(pts, key=lambda b: -b["n"])):
        r = 3 + 9 * (b["n"] / biggest) ** 0.5
        out.append(f'<circle cx="{x(b["mean_confidence"], left):.1f}" cy="{y(b["accuracy"]):.1f}" r="{r:.1f}" fill="{accent}" fill-opacity="0.85"/>')
        # labels stacked under the points, largest bin first, so they never sit on each other
        out.append(f'<text x="{x(0.03, left):.1f}" y="{y(0.86) + 15 * k:.1f}" fill="{ink}">'
                   f'confidence {b["mean_confidence"]:.2f}: {b["accuracy"]:.1%} right, n = {b["n"]}</text>')
    out.append(f'<text x="{left + 4}" y="{y(0.95)}" fill="{muted}">share of values that were right</text>')
    left = pad + pw + gap
    for k, b in enumerate(rel["bins"]):
        if not b["n"]:
            continue
        hgt = (b["n"] / biggest) * ph
        out.append(f'<rect x="{x(b["from"], left) + 1:.1f}" y="{y(0) - hgt:.1f}" width="{pw / len(rel["bins"]) - 2:.1f}" height="{hgt:.1f}" fill="{accent}"/>')
        out.append(f'<text x="{x(b["from"] + 0.05, left):.1f}" y="{y(0) - hgt - 4:.1f}" fill="{ink}" text-anchor="middle">{b["n"]}</text>')
    out.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(chr(10).join(out) + chr(10), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=180)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--miss-cost", type=float, default=10)
    ap.add_argument("--plot-only", action="store_true", help="redraw the chart from eval/out/calibration.json")
    a = ap.parse_args()
    img = Path("/repo/docs/images/calibration.svg") if Path("/repo/docs").exists() else ROOT.parent / "docs" / "images" / "calibration.svg"
    if a.plot_only:
        saved = json.loads((OUT / "calibration.json").read_text(encoding="utf-8"))
        plot(saved["reliability"], saved["current_threshold"], img)
        return
    import yaml
    current = yaml.safe_load((ROOT.parent / "backend" / "config" / "validation.yaml").read_text(encoding="utf-8")
                             if (ROOT.parent / "backend").exists() else Path("/app/config/validation.yaml").read_text(encoding="utf-8")
                             )["confidence"]["key_field_min"]
    t0 = time.time()
    obs = observations(a.n, a.seed)
    rel = reliability(obs)
    by_source = {s: reliability([o for o in obs if o["source"] == s]) for s in ("digital", *TIERS) if any(o["source"] == s for o in obs)}
    sweeps = {str(m): sweep(obs, m) for m in sorted({5.0, float(a.miss_cost), 20.0})}
    out = {"split": "dev", "n_generated": a.n, "seed": a.seed, "current_threshold": current, "miss_cost": a.miss_cost,
           "reliability": rel, "by_source": {k: {"ece": v["ece"], "n": v["n"],
                                                  "accuracy": round(sum(o["correct"] for o in obs if o["source"] == k) / v["n"], 4)}
                                              for k, v in by_source.items()},
           "at_current": cost_at(obs, current, a.miss_cost), "sweeps": {k: {**v, "grid": None} for k, v in sweeps.items()},
           "grid": sweeps[str(float(a.miss_cost))]["grid"], "seconds": round(time.time() - t0), "run_date": time.strftime("%Y-%m-%d")}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "calibration.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    plot(rel, current, img)
    print(json.dumps({k: out[k] for k in ("reliability", "by_source", "at_current", "sweeps")}, indent=1, default=str)[:4000])


if __name__ == "__main__":
    main()
