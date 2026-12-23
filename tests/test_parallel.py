"""Several calls at once, through a real MCP session: they overlap, except on the same target file."""

import asyncio
import json
import threading
import time
from types import SimpleNamespace

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from nemotron_mcp import config, server, writeback


@pytest.fixture
def project(isolated_home, monkeypatch):
    root = isolated_home / "project"
    root.mkdir()
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")
    return root


def call_all(*arguments):
    """Send the calls together and return their answers, in order."""
    async def main():
        async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
            results = await asyncio.gather(*(session.call_tool("delegate_to_nemotron", a) for a in arguments))
            return [r.content[0].text for r in results]
    return asyncio.run(main())


def answer(text):
    return SimpleNamespace(usage=None, choices=[
        SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")])


def test_calls_run_at_the_same_time(project, monkeypatch, isolated_home):
    together = threading.Barrier(3, timeout=5)  # breaks unless the three calls are in progress at once

    def provider(*_):
        together.wait()
        return answer("ok\n")

    monkeypatch.setattr(server, "_complete", provider)
    out = call_all({"task": "read"}, {"task": "a", "output_path": str(project / "a.txt")},
                   {"task": "b", "output_path": str(project / "b.txt")})
    assert out[0].startswith("ok") and all(o.startswith("Written:") for o in out[1:]), out
    log = (isolated_home / ".local/state/nemotron-mcp/calls.jsonl").read_text(encoding="utf-8")
    assert len([json.loads(line) for line in log.splitlines()]) == 3


def test_calls_on_one_file_take_turns(project, monkeypatch):
    target = project / "n.txt"
    target.write_text("n = 0\n", encoding="utf-8")
    busy = threading.Lock()

    def provider(settings, key, system, prompt, effort):
        assert busy.acquire(blocking=False), "two calls on the same file at once"
        try:
            time.sleep(0.05)
            n = int(prompt.split("n = ")[1].split()[0])  # each call must see what the one before wrote
            return answer(f"<<<<<<< SEARCH\nn = {n}\n=======\nn = {n + 1}\n>>>>>>> REPLACE\n")
        finally:
            busy.release()

    monkeypatch.setattr(server, "_complete", provider)
    same = str(project / "." / "sub" / ".." / "n.txt")  # another spelling of the same path
    out = call_all(*({"task": "add one", "edit_path": p} for p in (str(target), same, str(target))))
    assert all(o.startswith("Applied:") for o in out), out
    assert target.read_text(encoding="utf-8") == "n = 3\n"


def test_overflow_files_never_collide(monkeypatch):
    settings = config.load()
    paths = []
    threads = [threading.Thread(target=lambda i=i: paths.append((i, writeback.save_overflow(str(i), settings))))
               for i in range(30)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len({p for _, p in paths}) == 30 and all(p.read_text(encoding="utf-8") == str(i) for i, p in paths)


def test_replace_waits_for_a_file_held_open(tmp_path, monkeypatch):
    """Seen on Windows CI: the next call in the queue looks the path up (`resolve` opens the file for an
    instant) while the call before it replaces the file, and Windows refuses with WinError 5."""
    target = tmp_path / "work" / "n.txt"
    target.parent.mkdir()
    target.write_text("n = 0\n", encoding="utf-8")
    real, refusals = writeback.os.replace, []

    def held_twice(src, dst):
        if len(refusals) < 2:
            refusals.append(dst)
            raise PermissionError(13, "Access is denied", str(dst))
        real(src, dst)

    monkeypatch.setattr(writeback.os, "replace", held_twice)
    monkeypatch.setattr(writeback, "REPLACE_TRIES", 5)
    writeback._replace_atomically(target, "n = 1\n")
    assert len(refusals) == 2 and target.read_text(encoding="utf-8") == "n = 1\n"
    assert [p.name for p in target.parent.iterdir()] == ["n.txt"]


def test_replace_that_stays_refused_leaves_nothing_behind(tmp_path, monkeypatch):
    target = tmp_path / "work" / "n.txt"
    target.parent.mkdir()
    target.write_text("n = 0\n", encoding="utf-8")
    tries = []

    def always_held(src, dst):
        tries.append(dst)
        raise PermissionError(13, "Access is denied", str(dst))

    monkeypatch.setattr(writeback.os, "replace", always_held)
    monkeypatch.setattr(writeback, "REPLACE_TRIES", 3)
    with pytest.raises(PermissionError):
        writeback._replace_atomically(target, "n = 1\n")
    assert len(tries) == 3 and target.read_text(encoding="utf-8") == "n = 0\n"
    assert [p.name for p in target.parent.iterdir()] == ["n.txt"]
