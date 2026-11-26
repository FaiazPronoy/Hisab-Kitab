"""Every extracted invoice keeps how it was read: provider, model, prompt and schema versions, tokens, cost and time."""
import pytest

from app.pipeline.extract import run
from tests.integration.test_product import invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")


def test_an_extracted_invoice_carries_its_run_record(client, H, tmp_path):
    p, _ = pdf(tmp_path, 2300, supplier_name="Run Record Ltd", currency="GBP")
    inv = invoice(client, H, up(client, H, p)["document_id"])
    rec = inv["run_record"]
    assert rec["provider"] == "mock" and rec["models"] == ["mock"]
    assert "extract-v3" in rec["prompt_versions"] and "extract" in rec["purposes"]
    assert rec["prompt_hash"] == run.PROMPT_HASH and len(rec["prompt_hash"]) == 12
    assert rec["schema_version"] == run.SCHEMA_VERSION and len(rec["schema_version"]) == 12
    assert rec["calls"] >= 1 and rec["tokens_in"] > 0 and rec["tokens_out"] > 0
    assert rec["cost_usd"] == 0 and rec["total_ms"] >= rec["model_ms"] >= 0
    # the list stays light: the record is on the invoice page, not in every row
    rows = client.get("/api/v1/invoices?limit=5", headers=H).json()
    first = rows["items"][0] if isinstance(rows, dict) else rows[0]
    assert "run_record" not in first


def test_the_hashes_change_when_the_prompt_or_schema_changes():
    assert run._short_hash("a") != run._short_hash("b")
    rec = run.run_record([{"provider": "gemini", "model": "m1", "version": "extract-v3", "cached": False, "purpose": "extract",
                           "tokens_in": 100, "tokens_out": 20, "cost": 0.0001, "latency_ms": 900, "ok": True},
                          {"provider": "gemini", "model": "m1", "version": "missing-v1", "cached": True, "purpose": "missing_total",
                           "tokens_in": 0, "tokens_out": 0, "cost": 0.0, "latency_ms": 0, "ok": True}], 1.25)
    assert rec["calls"] == 2 and rec["cached_calls"] == 1 and rec["tokens_in"] == 100 and rec["cost_usd"] == 0.0001
    assert rec["prompt_versions"] == ["extract-v3", "missing-v1"] and rec["total_ms"] == 1250 and rec["model_ms"] == 900
