"""Credit and debit notes are told apart from invoices, and the invoice they correct is read with its line."""
from app.pipeline.extract.notes import find_original, kind


def lines(*texts):
    return [{"id": f"P1:L{k + 1}", "text": t, "bbox": [0, 0, 1, 1]} for k, t in enumerate(texts)]


def test_titles_and_numbers_say_what_the_document_is():
    assert kind(lines("Meghna Steel Ltd", "MUSHAK-6.7 CREDIT NOTE"), "X-1", "invoice") == "credit_note"
    assert kind(lines("মেঘনা স্টিল", "মূসক-৬.৭"), None, "invoice") == "credit_note"
    assert kind(lines("Padma Traders", "Mushak 6.8"), None, "invoice") == "debit_note"
    assert kind(lines("Padma Traders", "INVOICE"), "CN-2026-114", "invoice") == "credit_note"
    assert kind(lines("Padma Traders", "INVOICE"), "DN/77", "invoice") == "debit_note"


def test_terms_that_mention_credit_notes_do_not_turn_an_invoice_into_one():
    body = lines(*(["Padma Traders", "TAX INVOICE"] + [f"item {k}" for k in range(10)] + ["A credit note will be issued for returns."]))
    assert kind(body, "INV-9", "invoice") == "invoice"


def test_the_original_invoice_is_read_with_its_line():
    got = find_original(lines("Credit Note No: CN-55", "Original Invoice No: INV-2026-0042", "Total -1,200.00"))
    assert got["value"] == "INV-2026-0042" and got["line_id"] == "P1:L2" and got["kind"] == "original_invoice"
    assert find_original(lines("মূল চালান নং: CH-২০২৬-১১")) ["value"] == "CH-২০২৬-১১"
    assert find_original(lines("Credit Note No: CN-55", "Total -1,200.00")) is None
