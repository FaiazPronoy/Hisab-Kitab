"""Prometheus metrics in the text exposition format, without a client library.

Counters and histograms kept in this process are updated by the API
middleware and the pipeline. Gauges that describe the whole system (queue
depth, payment states, review rate and so on) are read from the database and
Redis when /metrics is scraped, so every API process reports the same values.
Labels never carry document content, names or amounts."""
import threading
from collections import defaultdict

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60)
_lock = threading.Lock()
_counters: dict = defaultdict(float)
_hist: dict = {}


def _key(name: str, labels: dict) -> tuple:
    return name, tuple(sorted(labels.items()))


def inc(name: str, value: float = 1.0, **labels):
    with _lock:
        _counters[_key(name, labels)] += value


def observe(name: str, seconds: float, **labels):
    k = _key(name, labels)
    with _lock:
        h = _hist.setdefault(k, {"buckets": [0] * len(BUCKETS), "sum": 0.0, "count": 0})
        for i, b in enumerate(BUCKETS):
            if seconds <= b:
                h["buckets"][i] += 1
        h["sum"] += seconds
        h["count"] += 1


def _labels(pairs, extra: str = "") -> str:
    parts = [f'{k}="{str(v)}"' for k, v in pairs] + ([extra] if extra else [])
    return "{" + ",".join(parts) + "}" if parts else ""


HELP = {
    "hk_http_requests_total": ("counter", "API requests by route template, method and status class"),
    "hk_http_request_duration_seconds": ("histogram", "API request latency by route template"),
    "hk_pages_total": ("counter", "pages read, by source and outcome"),
    "hk_page_duration_seconds": ("histogram", "time to read one page, by source"),
    "hk_job_duration_seconds": ("histogram", "background task duration, by task"),
    "hk_job_retries_total": ("counter", "background task retries, by task"),
}


def render(gauges: list[tuple[str, str, dict, float]]) -> str:
    """gauges: (name, help, labels, value) read at scrape time."""
    out: list[str] = []
    with _lock:
        counters = dict(_counters)
        hist = {k: {"buckets": list(v["buckets"]), "sum": v["sum"], "count": v["count"]} for k, v in _hist.items()}
    seen = set()
    for (name, labels), v in sorted(counters.items()):
        if name not in seen:
            kind, text = HELP.get(name, ("counter", name))
            out += [f"# HELP {name} {text}", f"# TYPE {name} {kind}"]
            seen.add(name)
        out.append(f"{name}{_labels(labels)} {v:g}")
    for (name, labels), h in sorted(hist.items()):
        if name not in seen:
            kind, text = HELP.get(name, ("histogram", name))
            out += [f"# HELP {name} {text}", f"# TYPE {name} histogram"]
            seen.add(name)
        for b, n in zip(BUCKETS, h["buckets"]):
            le = 'le="%g"' % b
            out.append(f"{name}_bucket{_labels(labels, le)} {n}")
        inf = 'le="+Inf"'
        out.append(f"{name}_bucket{_labels(labels, inf)} {h['count']}")
        out.append(f"{name}_sum{_labels(labels)} {h['sum']:.6f}")
        out.append(f"{name}_count{_labels(labels)} {h['count']}")
    for name, text, labels, v in gauges:
        if name not in seen:
            out += [f"# HELP {name} {text}", f"# TYPE {name} gauge"]
            seen.add(name)
        out.append(f"{name}{_labels(sorted(labels.items()))} {v:g}")
    return "\n".join(out) + "\n"


def reset():
    """For tests."""
    with _lock:
        _counters.clear()
        _hist.clear()
