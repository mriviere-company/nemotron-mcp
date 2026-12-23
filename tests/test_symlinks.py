"""A write never goes through a symbolic link planted next to the target."""

import os
import stat
import threading
from pathlib import Path

import pytest

from nemotron_mcp import writeback

VICTIM = "export PATH\n"
BLOCK = "<<<<<<< SEARCH\na = 1\n=======\na = 2\n>>>>>>> REPLACE\n"


@pytest.fixture
def victim(tmp_path: Path) -> Path:
    """A file outside the project that a planted link points to."""
    outside = tmp_path / "outside"
    outside.mkdir()
    f = outside / "bashrc"
    f.write_text(VICTIM, encoding="utf-8")
    return f


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def plant(link: Path, victim: Path) -> None:
    try:
        link.symlink_to(victim)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links cannot be created here")


def is_plain_file_holding(path: Path, text: str) -> bool:
    return stat.S_ISREG(path.lstat().st_mode) and path.read_bytes() == text.encode()


def test_link_at_the_old_temporary_name_is_not_followed(work, victim):
    target = work / "a.py"
    target.write_text("a = 1\n", encoding="utf-8")
    link = work / ".a.py.nemotron-tmp"
    plant(link, victim)
    writeback._replace_atomically(target, "a = 2\n")
    assert victim.read_text(encoding="utf-8") == VICTIM and not victim.is_symlink()
    assert is_plain_file_holding(target, "a = 2\n")
    assert link.is_symlink()  # not ours: left alone


def test_cut_edit_draft_replaces_a_link(work, victim):
    target = work / "a.py"
    target.write_text("a = 1\n", encoding="utf-8")
    side = work / "a.py.nemotron"
    plant(side, victim)
    out = writeback.write_edits(target, "<<<<<<< SEARCH\na = 1\n", True, {})
    assert out.startswith("NOT APPLIED") and victim.read_text(encoding="utf-8") == VICTIM
    assert is_plain_file_holding(side, "<<<<<<< SEARCH\na = 1\n")


def test_failed_edit_answer_replaces_a_link(work, victim):
    target = work / "a.py"
    target.write_text("b = 1\n", encoding="utf-8")
    side = work / "a.py.nemotron"
    plant(side, victim)
    out = writeback.write_edits(target, BLOCK, False, {})
    assert out.startswith("NOT APPLIED") and victim.read_text(encoding="utf-8") == VICTIM
    assert is_plain_file_holding(side, BLOCK)


def test_shrunk_proposal_replaces_a_link(work, victim, settings):
    target = work / "a.txt"
    target.write_bytes(b"a\n" * 10)  # as bytes: on Windows write_text would give it \r\n, kept in the proposal
    side = work / "a.txt.nemotron"
    plant(side, victim)
    out = writeback.write_output(str(target), "a\n", False, {}, settings)
    assert out.startswith("NOT REPLACED") and victim.read_text(encoding="utf-8") == VICTIM
    assert is_plain_file_holding(side, "a\n") and target.read_bytes() == b"a\n" * 10


def test_a_link_does_not_lend_its_mode_to_the_side_file(work, victim):
    if os.name == "nt":
        pytest.skip("no permission bits on Windows")
    victim.chmod(0o777)
    target = work / "a.py"
    target.write_text("b = 1\n", encoding="utf-8")
    plant(work / "a.py.nemotron", victim)
    writeback.write_edits(target, BLOCK, False, {})
    assert stat.S_IMODE((work / "a.py.nemotron").stat().st_mode) & 0o111 == 0


@pytest.mark.skipif(os.name == "nt", reason="no permission bits on Windows")
def test_existing_target_keeps_its_mode(work):
    target = work / "run.sh"
    target.write_text("echo 1\n", encoding="utf-8")
    target.chmod(0o750)
    writeback._replace_atomically(target, "echo 2\n")
    assert stat.S_IMODE(target.stat().st_mode) == 0o750


@pytest.mark.skipif(os.name == "nt", reason="no permission bits on Windows")
def test_new_file_gets_the_mode_of_an_ordinary_create(work):
    plain = work / "plain.txt"
    plain.write_text("x\n", encoding="utf-8")
    writeback._replace_atomically(work / "new.txt", "x\n")
    assert stat.S_IMODE((work / "new.txt").stat().st_mode) == stat.S_IMODE(plain.stat().st_mode)


def test_text_is_written_byte_for_byte(work):
    writeback._replace_atomically(work / "a.txt", "é\nb\r\nc\rd")
    assert (work / "a.txt").read_bytes() == "é\nb\r\nc\rd".encode()


def test_two_writes_in_one_folder_use_different_temporary_names(work, monkeypatch):
    seen, real = [], writeback.os.replace

    def spy(src, dst):
        seen.append(Path(src).name)
        real(src, dst)

    monkeypatch.setattr(writeback.os, "replace", spy)
    threads = [threading.Thread(target=writeback._replace_atomically, args=(work / "a.txt", f"{i}\n"))
               for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(set(seen)) == 8 and [p.name for p in work.iterdir()] == ["a.txt"]


def test_failure_while_writing_removes_the_temporary_file(work, monkeypatch):
    def full_disk(fd, *args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(writeback.os, "fdopen", full_disk)
    with pytest.raises(OSError, match="No space"):
        writeback._replace_atomically(work / "a.txt", "x\n")
    assert list(work.iterdir()) == []
