"""The network call itself, against a small local HTTP server that plays the provider."""

import dataclasses
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import openai
import pytest

from nemotron_mcp import config, server


def delta(content=None, finish=None, **extra):
    return {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m",
            "choices": [{"index": 0, "delta": {"content": content, **extra}, "finish_reason": finish}]}


USAGE = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [],
         "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}}


@pytest.fixture
def provider():
    """replies: one per request, either a list of chunks to stream, (status, body), or a function that
    is given the handler and answers as it likes."""
    replies, requests = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            reply = replies.pop(0)
            if callable(reply):
                reply(self)
                return
            status, body = reply if isinstance(reply, tuple) else (
                200, "".join(f"data: {json.dumps(c)}\n\n" for c in reply) + "data: [DONE]\n\n")
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream" if status == 200 else "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True  # a handler may still wait for a client that never hung up
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    settings = dataclasses.replace(config.load(), base_url=f"http://127.0.0.1:{httpd.server_port}/v1")
    yield settings, replies, requests
    httpd.shutdown()
    httpd.server_close()


def ask(settings):
    return server._complete(settings, "test-key", "system", "prompt", "high")


def test_streamed_answer_is_joined_without_the_reasoning(provider):
    settings, replies, requests = provider
    replies.append([delta(reasoning_content="hmm"), delta("Hel"), delta("lo"), delta(finish="stop"), USAGE])
    res = ask(settings)
    assert res.choices[0].message.content == "Hello" and res.choices[0].finish_reason == "stop"
    assert (res.usage.prompt_tokens, res.usage.completion_tokens) == (7, 3)
    assert requests[0]["stream"] is True and requests[0]["reasoning_effort"] == "high"


def test_answer_cut_by_the_output_limit_is_reported(provider):
    settings, replies, _ = provider
    replies.append([delta("half"), delta(finish="length")])
    assert ask(settings).choices[0].finish_reason == "length"


def test_stream_closed_early_is_an_error_not_a_short_answer(provider):
    settings, replies, _ = provider
    replies.append([delta("half a fi")])
    with pytest.raises(server.IncompleteAnswer):
        ask(settings)


def test_no_choice(provider):
    settings, replies, _ = provider
    replies.append([USAGE])
    assert ask(settings).choices == []


@pytest.mark.parametrize("word, dropped, kept", [
    ("reasoning_effort", "reasoning_effort", "stream_options"),
    ("stream_options", "stream_options", "reasoning_effort"),
])
def test_only_the_rejected_parameter_is_dropped(provider, word, dropped, kept):
    settings, replies, requests = provider
    replies += [(400, json.dumps({"error": {"message": f"unknown field {word}"}})),
                [delta("ok", "stop")]]
    assert ask(settings).choices[0].message.content == "ok"
    assert dropped not in requests[1] and kept in requests[1]


def test_unexplained_400_is_tried_once_without_optional_parameters(provider):
    settings, replies, requests = provider
    replies += [(400, ""), (400, "")]
    with pytest.raises(openai.BadRequestError) as e:
        ask(settings)
    assert len(requests) == 2 and "reasoning_effort" not in requests[1]
    assert "provider's side" in server._api_error(e.value, settings)


def test_explained_400_is_not_retried(provider):
    settings, replies, requests = provider
    replies.append((400, json.dumps({"error": {"message": "context too long"}})))
    with pytest.raises(openai.BadRequestError) as e:
        ask(settings)
    assert len(requests) == 1 and "provider's side" not in server._api_error(e.value, settings)


def test_404_names_the_model_and_the_setting_to_change(provider):
    """NVIDIA withdrew the default model on December 23, 2026: five days of bare "Error code: 404"."""
    settings, replies, requests = provider
    replies.append((404, json.dumps({"status": 404, "detail": "Function 'x': Not found for account 'secret'"})))
    with pytest.raises(openai.NotFoundError) as e:
        ask(settings)
    text = server._api_error(e.value, settings)
    assert len(requests) == 1
    assert settings.model in text and "NEMOTRON_MCP_MODEL" in text and "NEMOTRON_MCP_BASE_URL" in text
    assert "secret" not in text and len(text) < 400


def test_total_time_is_limited(provider, monkeypatch):
    settings, replies, _ = provider
    replies.append([delta("a"), delta("b", "stop")])
    clock = iter([0.0] + [settings.timeout + 1] * 10)
    monkeypatch.setattr(server.time, "monotonic", lambda: next(clock))
    with pytest.raises(TimeoutError, match="NEMOTRON_MCP_TIMEOUT"):
        ask(settings)


def wait_for_hang_up(handler, gone):
    """Stay silent until the client closes the connection, 10 s at most."""
    handler.connection.settimeout(10)
    try:
        if handler.rfile.read(1) == b"":
            gone.set()
    except OSError:
        gone.set()


def test_provider_silent_after_a_chunk_is_left_at_the_time_limit(provider):
    """The limit used to be checked only when a chunk arrived: a provider that went silent held the call,
    and the file's turn, for the whole read timeout on top of the time already spent."""
    settings, replies, _ = provider
    settings = dataclasses.replace(settings, timeout=2.0)
    gone = threading.Event()

    def chunk_then_silence(handler):
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.end_headers()
        for pause in (1.5, 0):
            handler.wfile.write(f"data: {json.dumps(delta('a'))}\n\n".encode())
            handler.wfile.flush()
            time.sleep(pause)
        wait_for_hang_up(handler, gone)

    replies.append(chunk_then_silence)
    begun = time.monotonic()
    with pytest.raises(TimeoutError, match="no complete answer in 2 s .NEMOTRON_MCP_TIMEOUT."):
        ask(settings)
    assert 1.9 < time.monotonic() - begun < 3.0
    assert gone.wait(2), "the connection was left open"


def test_provider_that_never_answers_is_left_at_the_time_limit(provider):
    """The client's own retry used to wait the whole timeout a second time."""
    settings, replies, requests = provider
    settings = dataclasses.replace(settings, timeout=1.0)
    gone = threading.Event()
    replies.append(lambda handler: wait_for_hang_up(handler, gone))
    begun = time.monotonic()
    with pytest.raises(TimeoutError, match="NEMOTRON_MCP_TIMEOUT"):
        ask(settings)
    assert 0.9 < time.monotonic() - begun < 1.8 and len(requests) == 1


def test_server_error_is_tried_once_more(provider):
    settings, replies, requests = provider
    replies += [(500, json.dumps({"error": {"message": "overloaded"}})), [delta("ok", "stop")]]
    assert ask(settings).choices[0].message.content == "ok"
    replies += [(503, "{}"), (503, "{}"), [delta("never asked", "stop")]]
    with pytest.raises(openai.InternalServerError):
        ask(settings)
    assert len(requests) == 4


def test_retry_does_not_outlast_the_time_limit(provider):
    settings, replies, requests = provider
    settings = dataclasses.replace(settings, timeout=1.0)
    gone = threading.Event()
    replies += [(500, "{}"), lambda handler: wait_for_hang_up(handler, gone)]
    begun = time.monotonic()
    with pytest.raises(TimeoutError, match="NEMOTRON_MCP_TIMEOUT"):
        ask(settings)
    assert time.monotonic() - begun < 1.8 and len(requests) == 2


@pytest.mark.parametrize("reply, error", [
    ([delta("ok", "stop")], None),
    ((400, json.dumps({"error": {"message": "context too long"}})), openai.BadRequestError),
    ([delta("half a fi")], server.IncompleteAnswer),
])
def test_client_is_closed_when_the_call_ends(provider, monkeypatch, reply, error):
    settings, replies, _ = provider
    closed, close = [], openai.OpenAI.close

    def spy(self):
        closed.append(self)
        close(self)

    monkeypatch.setattr(openai.OpenAI, "close", spy)
    replies.append(reply)
    if error:
        with pytest.raises(error):
            ask(settings)
    else:
        ask(settings)
    assert len(closed) == 1


def test_client_is_closed_when_the_call_is_cancelled(provider, monkeypatch):
    settings, replies, _ = provider
    closed, close, gone = [], openai.OpenAI.close, threading.Event()

    def spy(self):
        closed.append(self)
        close(self)

    def cancelled():
        raise server.cancel.CancelledError

    monkeypatch.setattr(openai.OpenAI, "close", spy)
    replies.append(lambda handler: wait_for_hang_up(handler, gone))
    threading.Timer(0.3, lambda: monkeypatch.setattr(server.cancel, "check", cancelled)).start()
    begun = time.monotonic()
    with pytest.raises(server.cancel.CancelledError):
        ask(settings)
    assert time.monotonic() - begun < 2 and len(closed) == 1
