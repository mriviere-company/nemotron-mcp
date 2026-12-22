"""The network call itself, against a small local HTTP server that plays the provider."""

import dataclasses
import json
import threading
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
    """replies: one per request, either a list of chunks to stream or (status, body)."""
    replies, requests = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            reply = replies.pop(0)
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
    assert "provider's side" in server._api_error(e.value)


def test_explained_400_is_not_retried(provider):
    settings, replies, requests = provider
    replies.append((400, json.dumps({"error": {"message": "context too long"}})))
    with pytest.raises(openai.BadRequestError) as e:
        ask(settings)
    assert len(requests) == 1 and "provider's side" not in server._api_error(e.value)


def test_total_time_is_limited(provider, monkeypatch):
    settings, replies, _ = provider
    replies.append([delta("a"), delta("b", "stop")])
    clock = iter([0.0] + [settings.timeout + 1] * 10)
    monkeypatch.setattr(server.time, "monotonic", lambda: next(clock))
    with pytest.raises(TimeoutError, match="NEMOTRON_MCP_TIMEOUT"):
        ask(settings)
