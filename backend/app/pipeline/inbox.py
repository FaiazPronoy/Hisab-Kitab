"""Inbox import: invoices that arrive without anyone pressing Upload.

A watched folder: every file in INBOX_DIR is read like an upload. A file in a
subfolder records the subfolder's name as the sender, so a mail rule or a
scanner can file invoices as inbox/accounts@padma.example/invoice.pdf. A
handled file moves to done/, a rejected one to failed/ with a note of why.

A mailbox: when IMAP_HOST, IMAP_USER and IMAP_PASSWORD are all set, unread
mail is fetched, each attachment of a supported type is read like an upload
with the From address as the sender, and the mail is marked read."""
import email
import hashlib
import imaplib
import logging
import shutil
import tempfile
import time
from datetime import date
from email.utils import parseaddr
from pathlib import Path

from fastapi import HTTPException

from app.core.config import get_settings
from app.pipeline.ingest import EXT_KIND, IngestError, check_file, safe_filename
from app.storage.service import storage

log = logging.getLogger(__name__)
SETTLE_SECONDS = 5  # a file still being copied in is left for the next scan
SKIP_DIRS = {"done", "failed"}


def accept(db, name: str, data_path: Path, source: str, sender: str | None) -> dict:
    """Stores one file and queues it, exactly like an upload. Returns the same
    row an upload returns, or a rejected row with the reason."""
    from app.api.routers.documents import _handle_document_storage
    name = safe_filename(name)
    st = storage()
    with tempfile.NamedTemporaryFile(delete=False, dir=st.root) as tmp, open(data_path, "rb") as src:
        h = hashlib.sha256()
        while chunk := src.read(1024 * 1024):
            h.update(chunk)
            tmp.write(chunk)
    tmp_path = Path(tmp.name)
    if tmp_path.stat().st_size > get_settings().max_upload_mb * 1024 * 1024:
        tmp_path.unlink(missing_ok=True)
        return {"filename": name, "status": "rejected", "error_code": "TOO_LARGE", "error_message": "Larger than the upload limit."}
    try:
        info = check_file(name, tmp_path)
    except IngestError as e:
        tmp_path.unlink(missing_ok=True)
        return {"filename": name, "status": "rejected", "error_code": e.code, "error_message": e.message}
    return _handle_document_storage(db, name, h.hexdigest(), info, tmp_path.stat().st_size, tmp_path, st,
                                    None, source=source, sender=sender)


def _files(root: Path):
    for p in sorted(root.iterdir()):
        if p.name.startswith("."):
            continue
        if p.is_dir() and p.name not in SKIP_DIRS:
            for q in sorted(p.iterdir()):
                if q.is_file() and not q.name.startswith("."):
                    yield q, p.name
        elif p.is_file():
            yield p, None


def _move(p: Path, root: Path, where: str, note: str | None = None):
    dest = root / where / date.today().isoformat()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / p.name
    if target.exists():
        target = dest / f"{p.stem}-{int(time.time())}{p.suffix}"
    shutil.move(str(p), target)
    if note:
        target.with_name(target.name + ".why.txt").write_text(note, encoding="utf-8")


def scan_folder(db, root: str | None = None, now: float | None = None) -> dict:
    counts = {"imported": 0, "rejected": 0, "duplicates": 0}
    raw = (root or get_settings().inbox_dir or "").strip()
    # an unset folder must mean "no inbox": Path("") is the working directory,
    # and scanning that would move the app's own files into failed/
    if not raw:
        return counts
    root_path = Path(raw)
    if not root_path.is_dir():
        return counts
    now = now or time.time()
    for p, sender in list(_files(root_path)):
        if now - p.stat().st_mtime < SETTLE_SECONDS:
            continue
        try:
            row = accept(db, p.name, p, "inbox", sender)
        except HTTPException:  # the task queue is down: leave the file, the next scan tries again
            log.warning("inbox file left for the next scan: the task queue is unavailable")
            continue
        except Exception as e:  # one bad file must not stop the scan
            log.exception("inbox file failed")
            row = {"status": "rejected", "error_message": str(e)[:200]}
        if row["status"] == "rejected":
            counts["rejected"] += 1
            _move(p, root_path, "failed", row.get("error_message"))
        else:
            counts["duplicates" if row.get("duplicate_of") else "imported"] += 1
            _move(p, root_path, "done")
    return counts


def attachments(raw: bytes) -> tuple[str | None, list[tuple[str, bytes]]]:
    """(sender address, [(filename, bytes)]) for the attachments we can read."""
    msg = email.message_from_bytes(raw)
    sender = parseaddr(msg.get("From", ""))[1] or None
    out = []
    for part in msg.walk():
        name = part.get_filename()
        if not name or part.get_content_maintype() == "multipart":
            continue
        if Path(name).suffix.lower() not in EXT_KIND:
            continue
        data = part.get_payload(decode=True)
        if data:
            out.append((name, data))
    return sender, out


def mailbox_ready() -> bool:
    s = get_settings()
    return bool(s.imap_host and s.imap_user and s.imap_password)


def fetch_mail(db, connect=None) -> dict:
    """Reads unread mail once. connect returns an IMAP4-like object (tests pass a fake)."""
    counts = {"mails": 0, "imported": 0, "rejected": 0, "duplicates": 0}
    if not mailbox_ready() and connect is None:
        return counts
    s = get_settings()
    m = connect() if connect else imaplib.IMAP4_SSL(s.imap_host)
    try:
        if not connect:
            m.login(s.imap_user, s.imap_password)
        m.select(s.imap_folder)
        _, found = m.search(None, "UNSEEN")
        for num in (found[0] or b"").split():
            _, parts = m.fetch(num, "(RFC822)")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
            sender, files = attachments(raw)
            counts["mails"] += 1
            for name, data in files:
                with tempfile.NamedTemporaryFile(delete=False) as tmp:
                    tmp.write(data)
                try:
                    row = accept(db, name, Path(tmp.name), "email", sender)
                except HTTPException:
                    raise  # the task queue is down: the mail stays unread and is fetched again
                except Exception:  # one bad attachment must not stop the mailbox
                    db.rollback()
                    log.exception("mail attachment failed")
                    row = {"status": "rejected"}
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
                key = "rejected" if row["status"] == "rejected" else "duplicates" if row.get("duplicate_of") else "imported"
                counts[key] += 1
            m.store(num, "+FLAGS", "\\Seen")
    finally:
        try:
            m.logout()
        except Exception:
            pass
    return counts
