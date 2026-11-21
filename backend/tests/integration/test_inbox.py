"""Inbox import: a watched folder and a mailbox, each recording the sender."""
import os
import random
import time
from email.message import EmailMessage
from pathlib import Path

import pytest
from faker import Faker

from eval import generator

pytestmark = pytest.mark.usefixtures("db_ready")


def _pdf(path: Path, seed: int):
    inv = generator.make(Faker("en_GB"), random.Random(seed), seed, "classic")
    generator.render(inv, path)
    return inv


def test_watched_folder_imports_files_and_records_the_sender(client, H, tmp_path):
    from app.db.models import Document
    from app.db.session import SessionLocal
    from app.pipeline import inbox
    root = tmp_path / "inbox"
    (root / "accounts@padma.example").mkdir(parents=True)
    _pdf(root / "accounts@padma.example" / "bill-901.pdf", 901)
    _pdf(root / "loose-902.pdf", 902)
    (root / "notes.txt").write_text("not an invoice")
    fresh = root / "still-copying.pdf"
    _pdf(fresh, 903)
    old = time.time() - 60
    for p in (root / "accounts@padma.example" / "bill-901.pdf", root / "loose-902.pdf", root / "notes.txt"):
        os.utime(p, (old, old))
    with SessionLocal() as db:
        counts = inbox.scan_folder(db, str(root))
    assert counts == {"imported": 2, "rejected": 1, "duplicates": 0}
    # a file written in the last few seconds waits for the next scan
    assert fresh.exists()
    done = list((root / "done").rglob("*.pdf"))
    assert {p.name for p in done} == {"bill-901.pdf", "loose-902.pdf"}
    assert list((root / "failed").rglob("notes.txt.why.txt"))
    with SessionLocal() as db:
        d = db.query(Document).filter(Document.filename == "bill-901.pdf").one()
        assert d.source == "inbox" and d.sender == "accounts@padma.example"
        assert d.status in ("done", "needs_review")
    listed = client.get("/api/v1/documents?limit=200", headers=H).json()["items"]
    assert any(x["filename"] == "bill-901.pdf" and x["sender"] == "accounts@padma.example" for x in listed)


class FakeImap:
    def __init__(self, raw):
        self.raw, self.seen = raw, []

    def select(self, folder):
        return "OK", [b"1"]

    def search(self, *_):
        return "OK", [b"1"]

    def fetch(self, num, _):
        return "OK", [(b"1 (RFC822)", self.raw)]

    def store(self, num, *_):
        self.seen.append(num)

    def logout(self):
        pass


def test_mail_attachments_are_imported_with_the_from_address(tmp_path):
    from app.db.models import Document
    from app.db.session import SessionLocal
    from app.pipeline import inbox
    pdf = tmp_path / "mail-911.pdf"
    _pdf(pdf, 911)
    msg = EmailMessage()
    msg["From"] = "Meghna Accounts <billing@meghna.example>"
    msg["Subject"] = "Invoice"
    msg.set_content("Please find the invoice attached.")
    msg.add_attachment(pdf.read_bytes(), maintype="application", subtype="pdf", filename="mail-911.pdf")
    msg.add_attachment(b"MZ", maintype="application", subtype="octet-stream", filename="setup.exe")
    sender, files = inbox.attachments(msg.as_bytes())
    assert sender == "billing@meghna.example" and [n for n, _ in files] == ["mail-911.pdf"]
    fake = FakeImap(msg.as_bytes())
    with SessionLocal() as db:
        counts = inbox.fetch_mail(db, connect=lambda: fake)
    assert counts["mails"] == 1 and counts["imported"] == 1 and fake.seen == [b"1"]
    with SessionLocal() as db:
        d = db.query(Document).filter(Document.filename == "mail-911.pdf").one()
        assert d.source == "email" and d.sender == "billing@meghna.example"


def test_scan_now_needs_an_inbox_to_be_set_up(client, H):
    assert client.post("/api/v1/inbox/scan", headers=H).status_code == 409
    assert client.get("/api/v1/system", headers=H).json()["inbox"] == {"folder": False, "mailbox": False}
