"""Failure testing: what happens when the model or a step fails, asserting the
final state. No document is lost, nothing is counted twice, and an invoice the
model could not read is read offline and sent to a person.

Other failure cases are covered where their code is tested:
the same upload sent twice (test_api.py, idempotent upload), the same payment
move sent twice at once (test_payment_truth.py), a worker that dies mid-page
(test_reprocess.py, the sweeper re-dispatches the page), a Redis that is down
(test_providers_hardening.py)."""
import random

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.models import PaymentEvent, PaymentItem
from app.db.session import SessionLocal
from app.pipeline import payment_state
from app.pipeline.extract import providers
from eval import generator
from tests.integration.test_product import _approved, invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")


class Fake(providers.Provider):
    """Stands in for Gemini: raises the given error, or returns the given text."""
    name = "gemini"

    def __init__(self, error=None, text=None):
        self.error, self.text, self.calls = error, text, 0

    def generate(self, model, system, user, schema, image):
        self.calls += 1
        if self.error:
            raise self.error
        return self.text, 100, 10


@pytest.fixture
def model_down(monkeypatch):
    """Returns a function that puts a fake model in place for the rest of the test."""
    monkeypatch.setattr(providers.time, "sleep", lambda s: None)
    monkeypatch.setattr(providers, "_take_token", lambda: None)
    providers.breaker.ok()

    def use(fake):
        monkeypatch.setattr(providers, "get_provider", lambda: fake)
        return fake
    yield use
    providers.breaker.ok()


def _read(client, H, tmp_path, seed):
    p, lab = pdf(tmp_path, seed, supplier_name=f"Failure Test {seed} Ltd", currency="GBP")
    doc = up(client, H, p)
    d = client.get(f"/api/v1/documents/{doc['document_id']}", headers=H).json()
    return d, (invoice(client, H, doc["document_id"]) if d.get("invoices") else None), lab


@pytest.mark.parametrize("err", [providers.LlmError("gemini 429", transient=True), providers.LlmError("gemini 503", transient=True),
                                 providers.LlmError("ReadTimeout", transient=True), providers.LlmError("gemini 400", transient=False)])
def test_a_model_error_reads_offline_and_sends_to_review(client, H, tmp_path, model_down, err):
    fake = model_down(Fake(error=err))
    d, inv, lab = _read(client, H, tmp_path, 2500 + sum(map(ord, str(err))) % 90)
    assert d["status"] != "failed" and inv is not None  # nothing lost
    assert inv["status"] == "needs_review"
    assert "MODEL_FALLBACK" in {f["rule_code"] for f in inv["findings_list"]}
    assert inv["fields"]["total"]["value"] is not None and inv["fields"]["total"]["verified"]  # read and grounded offline
    assert inv["run_record"]["fallback"].startswith("offline rule parser")
    assert fake.calls >= (4 if err.transient else 1)  # a passing error was retried, a lasting one was not


def test_a_malformed_answer_is_retried_once_then_read_offline(client, H, tmp_path, model_down):
    fake = model_down(Fake(text="{not json"))
    d, inv, _ = _read(client, H, tmp_path, 2600)
    assert d["status"] != "failed" and inv["status"] == "needs_review"
    assert "EXTRACTION_FAILED" in {f["rule_code"] for f in inv["findings_list"]}
    assert inv["fields"]["invoice_number"]["value"] is not None
    assert fake.calls >= 2


def test_an_exhausted_budget_reads_offline_without_calling_the_model(client, H, tmp_path, model_down, monkeypatch):
    fake = model_down(Fake(text="{}"))
    monkeypatch.setattr(get_settings(), "llm_budget_usd", 0.0)
    d, inv, _ = _read(client, H, tmp_path, 2700)
    assert fake.calls == 0
    assert d["status"] != "failed" and inv["status"] == "needs_review"
    assert "MODEL_FALLBACK" in {f["rule_code"] for f in inv["findings_list"]}


def test_the_breaker_opens_after_failures_in_a_row_and_shows_in_the_app(client, H, tmp_path, model_down, monkeypatch):
    fake = model_down(Fake(error=providers.LlmError("gemini 400", transient=False)))
    for _ in range(providers.Breaker.FAILS):
        with pytest.raises(providers.LlmError):
            providers.call_structured(None, purpose="extract", version="t", schema=providers.BaseModel, user=f"x{random.random()}")
    assert providers.breaker.state()["state"] == "open"
    before = fake.calls
    with pytest.raises(providers.CircuitOpen):
        providers.call_structured(None, purpose="extract", version="t", schema=providers.BaseModel, user="y")
    assert fake.calls == before  # no call while it rests
    monkeypatch.setattr(get_settings(), "llm_provider", "gemini")
    monkeypatch.setattr(get_settings(), "gemini_api_key", "test-not-a-key")
    model = client.get("/api/v1/system", headers=H).json()["model"]
    assert model["state"] == "open" and model["failures_in_a_row"] >= providers.Breaker.FAILS
    # while it rests, a new invoice is still read, offline, and goes to a person
    d, inv, _ = _read(client, H, tmp_path, 2800)
    assert inv["status"] == "needs_review" and fake.calls == before
    providers.breaker.ok()
    assert providers.breaker.state()["state"] == "closed"


def test_a_crash_after_a_payment_move_leaves_no_half_change(client, H, tmp_path):
    a = _approved(client, H, tmp_path, 2900, supplier_name="Crash Test Ltd", currency="GBP", iban=generator.iban(random.Random(2900)))
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2026-12-01", "invoice_ids": [a["id"]]}).json()
    client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"})
    item_id = client.get(f"/api/v1/payment-runs/{run['id']}", headers=H).json()["items"][0]["id"]
    with SessionLocal() as db:
        events = db.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.payment_item_id == item_id))
    with SessionLocal() as db:
        payment_state.move(db, item_id, "sent", "Test", None, "test")
        db.flush()
        db.rollback()  # the process dies before the commit
    with SessionLocal() as db:
        assert db.get(PaymentItem, item_id).status == "file_created"
        assert db.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.payment_item_id == item_id)) == events
    # and the move can still be made once, properly
    assert client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=H).status_code == 200
    with SessionLocal() as db:
        assert db.get(PaymentItem, item_id).status == "sent"
