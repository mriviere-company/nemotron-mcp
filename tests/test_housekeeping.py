"""The files the server keeps for itself: the call log and the overflow folder."""

import os
import stat
import time

import pytest

from nemotron_mcp import config, server, writeback

DAY = 86_400


@pytest.mark.skipif(os.name == "nt", reason="no permission bits on Windows")
def test_log_is_private_from_its_first_byte(isolated_home, monkeypatch):
    """It used to be created with the default mode, then restricted: readable by others in between, and
    for good if the second step failed."""
    monkeypatch.setattr(server.Path, "chmod", lambda *args, **kwargs: None)
    settings = config.load()
    old = os.umask(0o022)
    try:
        server._log({"ts": "2026-01-01T00:00:00"}, settings)
    finally:
        os.umask(old)
    assert stat.S_IMODE(settings.log_file.stat().st_mode) == 0o600


def test_log_keeps_its_history(isolated_home):
    settings = config.load()
    for n in range(3):
        server._log({"n": n}, settings)
    assert settings.log_file.read_text(encoding="utf-8") == '{"n": 0}\n{"n": 1}\n{"n": 2}\n'


def aged(path, days):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("old\n", encoding="utf-8")
    then = time.time() - days * DAY
    os.utime(path, (then, then))
    return path


def test_saving_an_overflow_file_deletes_month_old_answers_and_nothing_else(settings, tmp_path):
    folder = settings.overflow_dir
    old = aged(folder / "answer-20260101-000000-abc.md", 31)
    recent = aged(folder / "answer-20261201-000000-abc.md", 29)
    others = [aged(folder / "notes.md", 400), aged(folder / "answer-20260101.txt", 400),
              aged(folder / "my-answer-1.md", 400), aged(folder / "sub" / "answer-1.md", 400)]
    (folder / "answer-folder.md").mkdir()
    aged(folder / "answer-folder.md", 400)
    saved = writeback.save_overflow("new", settings)
    assert not old.exists()
    assert recent.exists() and all(p.exists() for p in others) and (folder / "answer-folder.md").is_dir()
    assert saved.read_text(encoding="utf-8") == "new"


def test_old_answer_that_is_a_link_is_left_alone(settings, tmp_path):
    outside = aged(tmp_path / "outside" / "kept.md", 400)
    link = settings.overflow_dir / "answer-link.md"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links cannot be created here")
    writeback.save_overflow("new", settings)
    assert outside.exists()


def test_cleaning_the_overflow_folder_never_fails_the_call(settings, monkeypatch):
    aged(settings.overflow_dir / "answer-20260101-000000-abc.md", 31)

    def refuse(*args, **kwargs):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(writeback.os, "unlink", refuse)
    monkeypatch.setattr(writeback.Path, "unlink", refuse)
    assert writeback.save_overflow("new", settings).read_text(encoding="utf-8") == "new"

    monkeypatch.setattr(writeback.os, "scandir", refuse)
    assert writeback.save_overflow("again", settings).read_text(encoding="utf-8") == "again"
