"""With INBOX_DIR unset the scheduled scan must do nothing. Path("") is the
working directory, and scanning it moved the app's own source files into
failed/ every minute."""
from app.core.config import get_settings
from app.pipeline import inbox


def test_unset_inbox_folder_scans_nothing(tmp_path, monkeypatch):
    code = tmp_path / "app"
    code.mkdir()
    (code / "main.py").write_text("print('app')", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(get_settings(), "inbox_dir", "")

    counts = inbox.scan_folder(db=None, now=10**10)

    assert counts == {"imported": 0, "rejected": 0, "duplicates": 0}
    assert (code / "main.py").exists()
    assert not (tmp_path / "failed").exists()


def test_blank_inbox_folder_scans_nothing(tmp_path, monkeypatch):
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "runner.py").write_text("x = 1", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(get_settings(), "inbox_dir", "   ")

    inbox.scan_folder(db=None, now=10**10)

    assert (tmp_path / "eval" / "runner.py").exists()
