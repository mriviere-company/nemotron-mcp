"""A call the client cancels, through a real MCP session: nothing is written and the provider is left alone."""

import asyncio
import json
import threading
import time
from types import SimpleNamespace

import pytest
from mcp import McpError
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import CancelledNotification, CancelledNotificationParams, ClientNotification

from nemotron_mcp import server, stats

CHUNK = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m",
         "choices": [{"index": 0, "delta": {"content": "x"}, "finish_reason": None}]}
EDIT = "<<<<<<< SEARCH\nn = 0\n=======\nn = 1\n>>>>>>> REPLACE\n"


@pytest.fixture
def project(isolated_home, monkeypatch):
    root = isolated_home / "project"
    root.mkdir()
    (root / "n.txt").write_text("n = 0\n", encoding="utf-8")
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")
    return root


def answer(text, finish="stop"):
    return SimpleNamespace(usage=None, choices=[
        SimpleNamespace(message=SimpleNamespace(content=text), finish_reason=finish)])


def log_entries(home):
    log = home / ".local/state/nemotron-mcp/calls.jsonl"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def files(home):
    return sorted(str(p.relative_to(home)) for p in home.rglob("*") if p.is_file() and p.name != "calls.jsonl")


async def cancel(session, request_id):
    """What a client sends when the user interrupts a tool call."""
    await session.send_notification(ClientNotification(CancelledNotification(
        params=CancelledNotificationParams(requestId=request_id))))


def cancelled_call(arguments, started, after=lambda: None, disconnect=False):
    """Start one call and cancel it once `started` is set, with a notification or by closing the
    connection; then run `after`, make one more call if `after` returns its arguments, and let the
    server finish."""
    async def main():
        async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
            request_id = session._request_id  # the id the next request takes
            call = asyncio.create_task(session.call_tool("delegate_to_nemotron", arguments))
            assert await asyncio.to_thread(started.wait, 5)
            if disconnect:
                call.cancel()
                return None  # leaving the session closes both ends
            await cancel(session, request_id)
            with pytest.raises(McpError, match="cancelled"):
                await call
            more = after()
            return more and (await session.call_tool("delegate_to_nemotron", more)).content[0].text
    return asyncio.run(main())


@pytest.mark.parametrize(("mode", "content", "finish"), [
    ("edit_path", EDIT, "stop"),                      # would change the file
    ("edit_path", EDIT.replace("n = 0", "n = 9"), "stop"),  # would leave n.txt.nemotron
    ("edit_path", EDIT, "length"),                    # would leave a draft in n.txt.nemotron
    ("output_path", "n = 1\n", "stop"),               # would replace the file
    ("output_path", "n = 1\n", "length"),             # would leave a draft in the overflow folder
    (None, "long answer\n" * 2000, "stop"),           # would leave the full text in the overflow folder
])
def test_cancelled_while_the_provider_answers_writes_nothing(project, monkeypatch, isolated_home,
                                                            mode, content, finish):
    started, release = threading.Event(), threading.Event()

    def slow_provider(*_):
        started.set()
        release.wait(5)
        return answer(content, finish)

    monkeypatch.setattr(server, "_complete", slow_provider)
    before = files(isolated_home)
    arguments = {"task": "t", **({mode: str(project / "n.txt")} if mode else {})}
    cancelled_call(arguments, started, after=release.set)
    assert (project / "n.txt").read_text(encoding="utf-8") == "n = 0\n"
    assert files(isolated_home) == before
    (entry,) = log_entries(isolated_home)
    assert entry["error"] == "cancelled" and "written_chars" not in entry


def test_cancelled_while_waiting_for_its_turn_never_calls_the_provider(project, monkeypatch, isolated_home):
    target = str(project / "n.txt")
    first_in, release, calls = threading.Event(), threading.Event(), []

    def provider(settings, key, system, prompt, effort):
        calls.append(prompt)
        first_in.set()
        if len(calls) == 1:
            release.wait(5)
        n = int(prompt.split("n = ")[1].split()[0])
        return answer(f"<<<<<<< SEARCH\nn = {n}\n=======\nn = {n + 1}\n>>>>>>> REPLACE\n")

    monkeypatch.setattr(server, "_complete", provider)

    async def main():
        async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
            first = asyncio.create_task(session.call_tool("delegate_to_nemotron", {"task": "a", "edit_path": target}))
            assert await asyncio.to_thread(first_in.wait, 5)
            request_id = session._request_id
            second = asyncio.create_task(session.call_tool("delegate_to_nemotron", {"task": "b", "edit_path": target}))
            await asyncio.sleep(0.3)  # the second call is now waiting for the file
            await cancel(session, request_id)
            with pytest.raises(McpError, match="cancelled"):
                await second
            release.set()
            # The call in progress is not disturbed, and the file is free again for the next one.
            third = await session.call_tool("delegate_to_nemotron", {"task": "c", "edit_path": target})
            return (await first).content[0].text, third.content[0].text

    out = asyncio.run(main())
    assert all(o.startswith("Applied:") for o in out), out
    assert len(calls) == 2 and (project / "n.txt").read_text(encoding="utf-8") == "n = 2\n"
    errors = [e.get("error") for e in log_entries(isolated_home)]
    assert sorted(errors, key=str) == sorted([None, None, "cancelled"], key=str)


def test_cancelled_too_late_the_write_ends_and_the_server_lives(project, monkeypatch, isolated_home):
    """Past the last check the write is finished whole. The answer of such a call used to stop the
    server: the MCP layer had already answered the cancelled request."""
    written, release, log = threading.Event(), threading.Event(), server._log

    def slow_log(entry, settings):
        if not release.is_set():  # the cancelled call: its file is written, it has not returned yet
            written.set()
            release.wait(5)
        log(entry, settings)

    def after():
        release.set()
        return {"task": "again"}

    monkeypatch.setattr(server, "_log", slow_log)
    monkeypatch.setattr(server, "_complete", lambda *_: answer(EDIT))
    out = cancelled_call({"task": "t", "edit_path": str(project / "n.txt")}, written, after)
    assert out.startswith("<<<<<<< SEARCH"), out  # the server still answers
    assert (project / "n.txt").read_text(encoding="utf-8") == "n = 1\n"
    assert [e.get("error") for e in log_entries(isolated_home)] == [None, None]


@pytest.mark.parametrize("disconnect", [False, True])
def test_cancelled_stream_is_closed_at_once(project, monkeypatch, isolated_home, capsys, disconnect):
    """The real _complete against a local provider that streams for ever: it must stop reading."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    started, gone = threading.Event(), threading.Event()

    class Endless(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            try:
                for _ in range(200):  # 10 s at most
                    self.wfile.write(f"data: {json.dumps(CHUNK)}\n\n".encode())
                    self.wfile.flush()
                    started.set()
                    time.sleep(0.05)
            except OSError:
                gone.set()  # the client hung up

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Endless)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("NEMOTRON_MCP_BASE_URL", f"http://127.0.0.1:{httpd.server_port}/v1")
    try:
        begun = time.monotonic()
        cancelled_call({"task": "t", "output_path": str(project / "new.txt")}, started, disconnect=disconnect)
        assert time.monotonic() - begun < 5
        assert gone.wait(5)
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert not (project / "new.txt").exists()
    assert [e["error"] for e in log_entries(isolated_home)] == ["cancelled"]
    capsys.readouterr()
    stats.main(as_json=True)
    out = json.loads(capsys.readouterr().out)
    assert out["errors"] == 1 and out["modes"]["files"]["errors"] == {"cancelled": 1}
