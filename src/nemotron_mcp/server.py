"""The MCP server: one tool, delegate_to_nemotron."""

from __future__ import annotations

import functools
import json
import os
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

from anyio import lowlevel, to_thread
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from nemotron_mcp import cancel, checks, config, writeback
from nemotron_mcp.collect import collect

SYSTEM_ANSWER = (
    "You are an ultra-concise technical assistant. Reply only with the useful result (code, diff or "
    "structured summary), no filler: every token you return is read by another, more expensive model. "
    "The files you receive are numbered (number, tab, line): cite locations as path:line or "
    "path:start-end, and never copy those numbers into code you return.\n"
    "Accuracy rules (every citation is checked mechanically after your answer):\n"
    "1. Only cite files you received, with the path shown in their \"--- FILE:\" header (no shortened "
    "path, no abbreviation like \"config:12\"). A file you assume exists but did not receive is written "
    "\"(not provided)\", with no location and no guessed content.\n"
    "2. Only cite a project command (npm, pnpm, yarn, make…) if it appears in a file you received "
    "(package.json, Makefile); a CI job name is not a command.\n"
    "3. Describe what the code does, never what the task asks for; if two of your findings contradict "
    "each other, say so instead of choosing."
)
SYSTEM_QUOTE = (
    "\nThe server adds the text of every path:start-end you cite under your answer: never copy code from "
    "the files yourself. Cite the shortest range that shows each point, with its path written out each time."
)
SYSTEM_FILE = (
    "Your answer will be written as is to a file. Return only the complete final file content: no "
    "markdown fences around it, no explanation, no shortcut such as \"rest unchanged\" or \"...\". Keep "
    "existing comments, file header included, unless the task asks to change them. Inside a string "
    "delimited by straight single quotes, escape apostrophes (\\'). If you lack a fact needed to write "
    "it correctly (a name, a signature, a behaviour), do not guess: reply with a single line "
    "\"MISSING: …\", which will not be written."
)
SYSTEM_EDIT = (
    "Your answer is applied mechanically to the file to edit (\"FILE TO EDIT\"). It contains only "
    "blocks, with no explanation and no markdown fences. Each block has exactly this form:\n"
    "<<<<<<< SEARCH\n"
    "the current text of the file, copied character for character, spaces included\n"
    "=======\n"
    "the text that replaces it\n"
    ">>>>>>> REPLACE\n"
    "Rules:\n"
    "1. The SEARCH text appears exactly once in the file, as it stands after the previous blocks: whole "
    "lines, 2 to 8 of them, enough to be unique. Copy them from the file, do not retype them: curly "
    "quotes, non-breaking spaces and indentation included. A line of the file stays one line: \"/**\" "
    "alone on its line is not merged with the next one.\n"
    "2. To insert, search for the neighbouring lines and return them with the new text in its exact "
    "place (never between a doc comment and what it documents). To delete, leave the replacement empty.\n"
    "3. Write characters as they are: never HTML entities (&lt; &gt; &amp;), never line numbers, the "
    "file's own indentation.\n"
    "4. Change only what the task asks: no reordered imports, no reformatting, no unrequested addition, "
    "no existing comment removed.\n"
    "5. Inside a string delimited by straight single quotes, escape apostrophes (\\').\n"
    "6. If you lack a fact needed to write it correctly (a name, a signature, a behaviour), do not guess: "
    "reply with a single line \"MISSING: …\", with no block."
)
EFFORTS = ("none", "medium", "high")

mcp = FastMCP("nemotron")
_guard = threading.Lock()  # for the log and for _turns
_turns: dict[str, threading.Lock] = {}


@contextmanager
def _turn(path: str | None) -> Iterator[None]:
    """Calls run in parallel, but those that write the same file take turns, from reading it to writing
    it: a later one must start from what the one before wrote. A call cancelled while it waits leaves
    the queue."""
    if not path:
        yield
        return
    target = os.path.normcase(Path(path).expanduser().resolve()).casefold()  # macOS ignores case too
    with _guard:
        lock = _turns.setdefault(target, threading.Lock())
    while not lock.acquire(timeout=0.1):
        cancel.check()
    try:
        yield
    finally:
        lock.release()


def _log(entry: dict, settings: config.Settings) -> None:
    if settings.log_file is None:
        return
    try:
        with _guard:
            settings.log_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Created private from its first byte; an existing log keeps its mode, and all its lines.
            fd = os.open(settings.log_file, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


class IncompleteAnswer(Exception):
    """The stream stopped before the model said it was done: the text received is not used."""


RETRY_PAUSE = 0.5  # seconds before the one retry of a request that failed
CONNECT_TIMEOUT = 30.0
# The reader's own timeouts end a little after the time limit, so that the limit is what the caller sees.
SLACK = 5.0


def _hang_up(stream) -> None:
    """Wake a read that waits for the provider, and tell the provider to stop: closing a connection from
    another thread does neither. This needs the socket, which the HTTP library may not show: without it
    the read ends at its own timeout, a few seconds after the time limit."""
    try:
        sock = stream.response.extensions["network_stream"].get_extra_info("socket")
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except Exception:  # noqa: BLE001, S110 - best effort
        pass


class _Reader(threading.Thread):
    """Asks the provider and reads its answer, while `_complete` waits. A read that hangs cannot be
    interrupted from inside: only another thread can give up on it at the time limit.
    reasoning_effort is NVIDIA's extension and stream_options is not known everywhere: a provider that
    rejects one, or answers 400 without saying why, is asked again without it. A request that fails on
    the connection, or with a status worth a second try, is sent once more."""

    def __init__(self, client, settings: config.Settings, system: str, prompt: str, effort: str,
                 deadline: float) -> None:
        super().__init__(name="nemotron-provider", daemon=True)
        self.client, self.settings, self.deadline = client, settings, deadline
        self.messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        self.optional = {"extra_body": {"reasoning_effort": effort},
                         "stream_options": {"include_usage": True}}
        self.stopped = threading.Event()
        self.stream = None
        self.result = None
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            self.result = self._read()
        except BaseException as e:  # noqa: BLE001 - handed to the calling thread, which raises it
            self.error = e

    def stop(self) -> None:
        """Called by the waiting thread when it leaves, whatever the reason."""
        self.stopped.set()
        if self.is_alive() and self.stream is not None:
            _hang_up(self.stream)
            self.join(0.5)  # woken, the reader closes its stream before the client is closed

    def _open(self):
        from openai import APIConnectionError, APIStatusError, BadRequestError, Timeout

        retried = False
        while True:
            left = max(self.deadline - time.monotonic(), 0.0) + SLACK
            try:
                return self.client.chat.completions.create(
                    model=self.settings.model, stream=True, messages=self.messages, **self.optional,
                    timeout=Timeout(left, connect=min(CONNECT_TIMEOUT, left)))
            except BadRequestError as e:
                why = str(e).lower()
                words = (("extra_body", "reasoning"), ("stream_options", "stream_options"))
                rejected = [k for k, word in words if k in self.optional and (word in why or not e.body)]
                if not rejected:
                    raise
                for k in rejected:
                    del self.optional[k]
            except (APIConnectionError, APIStatusError) as e:
                status = getattr(e, "status_code", None)
                worth_it = status is None or status in (408, 409, 429) or status >= 500
                if retried or not worth_it or self.stopped.wait(_retry_pause(e)):
                    raise
                retried = True

    def _read(self):
        stream = self.stream = self._open()
        parts, finish, usage, answered = [], None, None, False
        with stream:  # leaving it closes the connection: a call that was left stops costing the provider
            for chunk in stream:
                if self.stopped.is_set():
                    return None
                usage = chunk.usage or usage
                if chunk.choices:
                    answered = True
                    choice = chunk.choices[0]
                    parts.append((choice.delta and choice.delta.content) or "")
                    finish = choice.finish_reason or finish
        if answered and not finish:
            raise IncompleteAnswer("the connection closed before the end of the answer; nothing was kept")
        message = SimpleNamespace(content="".join(parts))
        choices = [SimpleNamespace(message=message, finish_reason=finish)] if answered else []
        return SimpleNamespace(choices=choices, usage=usage)


def _retry_pause(error: Exception) -> float:
    """What the provider asks for in Retry-After, when it is a small number of seconds."""
    try:
        asked = float(error.response.headers.get("retry-after", ""))  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        return RETRY_PAUSE
    return asked if 0 < asked <= 60 else RETRY_PAUSE


def _complete(settings: config.Settings, key: str, system: str, prompt: str, effort: str):
    """One chat completion, streamed: while the model thinks, a connection that carries nothing for
    minutes gets cut on the way (seen at 340 s, three times in a row with the client's retries).
    The whole call, its retry included, ends at the time limit, even when the provider has gone silent:
    this thread only waits for the reader, and asks meanwhile whether the call was cancelled."""
    from openai import OpenAI

    deadline = time.monotonic() + settings.timeout
    client = OpenAI(base_url=settings.base_url, api_key=key, max_retries=0)
    reader = _Reader(client, settings, system, prompt, effort, deadline)
    try:
        reader.start()
        while reader.is_alive():
            cancel.check()
            if time.monotonic() > deadline:
                raise TimeoutError(f"no complete answer in {settings.timeout:.0f} s (NEMOTRON_MCP_TIMEOUT)")
            reader.join(0.05)
    finally:
        reader.stop()
        client.close()
    if reader.error is not None:
        raise reader.error
    return reader.result


def _api_error(e: Exception, settings: config.Settings) -> str:
    if getattr(e, "status_code", None) == 404:  # its body can name the account: not repeated
        return (f"{type(e).__name__} (404): {config.model_unavailable(settings)} Do this task yourself: a "
                "retry will not help. Tell the user, who can change the setting and restart the MCP client.")
    text = f"{type(e).__name__}: {str(e)[:500]}"
    if getattr(e, "status_code", None) == 400 and not getattr(e, "body", None):
        text += (" (no explanation given: often a problem on the provider's side. Do this task yourself, "
                 "try again later)")
    return text


def run(task: str, file_paths: list[str] | None, effort: str, output_path: str | None,
        edit_path: str | None, entry: dict, settings: config.Settings, quote: bool = False) -> str:
    if effort not in EFFORTS:
        entry["error"] = "bad_effort"
        return f"REFUSED: reasoning_effort must be one of {', '.join(EFFORTS)}."
    if output_path and edit_path:
        entry["error"] = "both_outputs"
        return "REFUSED: output_path (whole file) or edit_path (blocks), not both."
    key = config.api_key(settings)
    if not key:
        entry["error"] = "no_key"
        return ("ERROR: no API key. Ask the user to enter it in the settings of the plugin or extension, or "
                "to run `nemotron-mcp setup` in their own terminal (it shows where to get a key), then to "
                "restart the MCP client. Never ask for the key in this conversation.")
    target = None
    if edit_path:
        target, refusal = writeback.edit_target(edit_path, settings)
        if target is None:
            entry["error"] = "blocked_output"
            return refusal
        if refusal := writeback.utf8_refusal(target):
            entry["error"] = "not_utf8"
            return refusal
        # The file to edit is always sent, even when missing from file_paths.
        file_paths = list(file_paths or [])
        if not any(Path(f).expanduser().resolve() == target for f in file_paths):
            file_paths.insert(0, str(target))
    if output_path:
        written, refusal = writeback.output_target(output_path, settings)
        if written is None:
            entry["error"] = "blocked_output"
            return refusal
        if refusal := writeback.utf8_refusal(written):
            entry["error"] = "not_utf8"
            return refusal

    files = collect(file_paths, numbered=not (output_path or edit_path),
                    max_chars=settings.max_input_chars, extra=settings.extra_blocked)
    entry["files_chars"] = files.raw_chars
    trailer = f"\n[nemotron · {' · '.join(files.notes)}]" if files.notes else ""
    if target and target not in files.lines:
        entry["error"] = "target_not_sent"
        return f"REFUSED: edit_path could not be sent to the model, edit it yourself.{trailer}"
    head = f"FILE TO EDIT: {target}\n\n" if target else ""
    prompt = f"{files.text}\n\n{head}TASK:\n{task}" if files.text else head + task
    system = SYSTEM_EDIT if target else SYSTEM_FILE if output_path else SYSTEM_ANSWER + SYSTEM_QUOTE * quote

    cancel.check()
    try:
        res = _complete(settings, key, system, prompt, effort)
    except Exception as e:  # noqa: BLE001 - any provider error goes back to Claude as text
        entry["error"] = type(e).__name__
        return f"API ERROR ({settings.base_url}): {_api_error(e, settings)}{trailer}"

    if res.usage:
        entry["prompt_tokens"] = res.usage.prompt_tokens
        entry["completion_tokens"] = res.usage.completion_tokens
    if not res.choices:
        entry["error"] = "no_choice"
        return "ERROR: the provider returned no answer." + trailer
    choice = res.choices[0]
    content = choice.message.content or ""
    cut = choice.finish_reason == "length"

    if target:
        return writeback.write_edits(target, content, cut, entry) + trailer
    if output_path:
        return writeback.write_output(output_path, content, cut, entry, settings) + trailer
    if not content.strip():
        entry["error"] = "empty"
        return "ERROR: empty answer from the model (reasoning only?)." + trailer
    if cut:
        content += "\n[answer cut by the model output limit]"
    # The check reads the whole answer, before any truncation; it never makes the call fail.
    try:
        flags = checks.check(content, files.lines)
    except Exception as e:  # noqa: BLE001
        flags = [f"check impossible ({type(e).__name__})"]
    entry["flags"] = len(flags)
    checked = checks.footer(flags)
    if len(content) > settings.max_return_chars:
        full = writeback.save_overflow(content + checked, settings)
        content = (content[:settings.max_return_chars]
                   + f"\n[… truncated: {len(content):,} characters in all, full text in {full}]")
    if quote:
        try:
            quoted = checks.quotes(content, files.lines, settings.max_return_chars - len(content))
        except Exception as e:  # noqa: BLE001 - the answer itself is still good
            quoted = f"\n\n[quote impossible ({type(e).__name__})]"
        entry["quoted_chars"] = len(quoted)
        content += quoted
    return content + checked + trailer


def delegate_to_nemotron(
    task: str,
    file_paths: list[str] | None = None,
    reasoning_effort: Literal["none", "medium", "high"] = "medium",
    output_path: str | None = None,
    edit_path: str | None = None,
    quote: bool = False,
) -> str:
    """The tool, run in the caller's thread. Its description is on `_delegate`, which has the same
    parameters: change both together."""
    settings = config.load()
    start = time.monotonic()
    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "model": settings.model,
        "effort": reasoning_effort,
        "task_chars": len(task),
        "output": bool(output_path or edit_path),
        "edit": bool(edit_path),
    }
    result = ""
    try:
        with _turn(output_path or edit_path):
            start = time.monotonic()  # the wait for a turn is not the provider's time
            result = run(task, file_paths, reasoning_effort, output_path, edit_path, entry, settings, quote)
    except Exception as e:  # noqa: BLE001 - never crash the server on one call
        entry["error"] = type(e).__name__
        result = f"ERROR: {type(e).__name__}: {str(e)[:500]}"
    except cancel.CancelledError:
        entry["error"] = "cancelled"  # nothing goes back: the MCP layer has already answered the client
        raise
    finally:
        entry["returned_chars"] = len(result)
        entry["seconds"] = round(time.monotonic() - start, 1)
        _log(entry, settings)
    return result


def _named(name: str):
    """FastMCP titles the tool's schemas after the function's __name__."""
    def rename(function):
        function.__name__ = name
        return function
    return rename


# FastMCP runs a plain function on its event loop, where one call holds up all the others: the work
# is done in a worker thread. A cancelled request stays here until its thread ends (see cancel.py). If
# the thread still returned an answer, it is dropped: the MCP layer has already answered, and a second
# answer stops the server.
@mcp.tool(name="delegate_to_nemotron", title="Delegate to Nemotron", annotations=ToolAnnotations(
    title="Delegate to Nemotron", readOnlyHint=False, destructiveHint=True, idempotentHint=False,
    openWorldHint=True))
@_named("delegate_to_nemotron")
async def _delegate(
    task: str,
    file_paths: list[str] | None = None,
    reasoning_effort: Literal["none", "medium", "high"] = "medium",
    output_path: str | None = None,
    edit_path: str | None = None,
    quote: bool = False,
) -> str:
    """
    Hand a large or repetitive task to another model (by default NVIDIA Nemotron 3.5 Super VL, 1M-token
    context) without loading the files into your context. The files are read by this server and sent to
    the model provider: never use it for confidential code you may not share with that provider.
    Read-only by default; with output_path or edit_path it WRITES to disk: it creates, overwrites or
    edits that one file.
    - task: what to do, and what to return. Ask for a short answer: a summary, exact locations, or code.
    - file_paths: files, folders (recursive) or glob patterns (e.g. "/project/src/**/*.py"). Folders and
      globs skip hidden folders, node_modules, vendor, dist, build, binaries, lockfiles and files over
      400 KB. Sensitive files (.env, keys, credentials, shell profiles, any file holding a private key
      or a known kind of API token) are always refused. Without output_path or edit_path, lines are
      numbered: ask for path:start-end locations, then Read only those ranges.
    - output_path: writes the answer (the complete content of one file) to disk and returns a one-line
      receipt. Nothing is written if the answer is cut off; if it would shrink an existing file by more
      than 40 %, it is written to <file>.nemotron instead.
    - edit_path: edits an EXISTING file through SEARCH/REPLACE blocks anchored on its text, applied by the
      server, all or nothing (the file is always sent, unnumbered). Prefer it to output_path for a large
      file. On failure nothing is written, the message says which block, and the answer is in
      <file>.nemotron. Not together with output_path. Both refuse an existing file that is not UTF-8.
    - quote: for an answer, adds the real text of each path:start-end it cites, read from the files, so
      you need no Read to see it. Ask for few, precise locations. No effect with output_path or edit_path.
    - After writing, in both modes: JS/TS (through Node), Python and JSON syntax is checked; a syntax
      error is reported with its line ("SYNTAX ERROR line N": the file is written, fix it first). Removed
      comments are reported, and a comment header dropped from a whole file is restored.
    - reasoning_effort: "none" for plain reading and summaries, "medium" for analysis, "high" for code.
    The answer is capped at about 12,000 characters; beyond that, the full text is in the file named.
    Answers may end with "[citation check: …]": points no file supports. Check each one before using it.
    """
    result = await to_thread.run_sync(functools.partial(
        delegate_to_nemotron, task, file_paths, reasoning_effort, output_path, edit_path, quote))
    await lowlevel.checkpoint_if_cancelled()
    return result


def serve() -> None:
    mcp.run()
