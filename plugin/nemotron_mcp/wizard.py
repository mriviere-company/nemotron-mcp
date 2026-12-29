"""`nemotron-mcp setup`: ask for the API key, check it, and save it where the server reads it."""

from __future__ import annotations

import getpass
import os
import shlex
import shutil
import subprocess
import sys
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from nemotron_mcp import config
from nemotron_mcp.config import Settings

PRIVACY = (
    "Files you delegate are sent to the model provider. By default that is NVIDIA's API trial: its terms "
    "rule out production use and let NVIDIA use what you send to improve its models.\n"
    "Do not delegate code you may not share with NVIDIA (README, \"Privacy and terms\")."
)
TRIES = 3
POSIX = os.name == "posix"


def save_key(path: Path, key: str) -> None:
    """Write the key file: folder 0700, file created 0600 then moved into place, so the key is never
    readable by others, even for a moment."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"NVIDIA_API_KEY={key}\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def check_key(settings: Settings, key: str) -> tuple[str, str]:
    """One tiny request to the endpoint: ("ok", ""), ("refused", why) when the key is rejected, or
    ("failed", why) for anything else. No file content is sent, and `why` never holds the key."""
    import openai

    client = openai.OpenAI(base_url=settings.base_url, api_key=key, timeout=30, max_retries=0)
    try:
        client.chat.completions.create(model=settings.model, max_tokens=1,
                                       messages=[{"role": "user", "content": "Reply OK."}])
    except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
        return "refused", _detail(e, key)
    except openai.NotFoundError:
        return "failed", config.model_unavailable(settings)
    except Exception as e:  # noqa: BLE001 - any other failure is reported, never raised
        return "failed", _detail(e, key)
    return "ok", ""


def _detail(error: Exception, key: str) -> str:
    return f"{type(error).__name__}: {error}".replace(key, "<key>")[:160]


def _run(cmd: list[str]) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (subprocess.TimeoutExpired, OSError):
        return None


def _gui() -> bool:
    """A graphical browser can open: elsewhere `webbrowser` may start lynx inside this terminal."""
    display = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    return sys.platform in ("darwin", "win32") or bool(display)


def _open(url: str) -> bool:
    try:
        return webbrowser.open(url)
    except Exception:  # noqa: BLE001 - no browser is not an error
        return False


@dataclass
class Terminal:
    """Everything setup does outside this module, replaced in tests."""

    say: Callable[[str], None] = print
    ask: Callable[[str], str] = input
    ask_secret: Callable[[str], str] = getpass.getpass
    open_url: Callable[[str], bool] = _open
    run: Callable[[list[str]], subprocess.CompletedProcess | None] = _run
    which: Callable[[str], str | None] = shutil.which
    check: Callable[[Settings, str], tuple[str, str]] = check_key
    has_browser: Callable[[], bool] = _gui


def _yes(answer: str, default: bool) -> bool:
    a = answer.strip().lower()
    return default if not a else a in ("y", "yes")


def _clean(text: str) -> str:
    return text.strip().strip("'\"").strip()


def _default_endpoint(settings: Settings) -> bool:
    return settings.base_url.rstrip("/") == config.DEFAULT_BASE_URL


def _env_var() -> str | None:
    return next((v for v in config.KEY_VARS if os.environ.get(v, "").strip()), None)


def _shape_ok(term: Terminal, settings: Settings, key: str) -> bool:
    if _default_endpoint(settings) and not key.startswith("nvapi-"):
        term.say("That is not an NVIDIA key: they start with nvapi-.")
        return False
    return True


def _masked(key: str) -> str:
    return f"…{key[-4:]}" if len(key) >= 12 else "…"


def _saved(term: Terminal, settings: Settings, key: str) -> bool:
    try:
        save_key(settings.key_file, key)
    except OSError as e:
        term.say(f"Could not save the key in {settings.key_file} ({e.strerror or type(e).__name__}). "
                 "Nothing changed.")
        return False
    term.say(f"Key saved in {settings.key_file} (readable only by you).")
    var = _env_var()
    if var:
        term.say(f"{var} is set in your environment: it wins over the key file. Remove it to use this key.")
    return True


def _tighten(term: Terminal, settings: Settings) -> None:
    """A kept key file that others can read is made private (POSIX: on Windows chmod only sets read-only)."""
    if not POSIX:
        return
    f = settings.key_file
    try:
        if f.is_file() and f.stat().st_mode & 0o077:
            f.chmod(0o600)
            term.say(f"{f} was readable by others: it is now readable only by you.")
    except OSError:
        term.say(f"{f} is readable by others: run `chmod 600 {f}`.")


def _ask_key(term: Terminal, settings: Settings) -> str | None:
    """The key, checked (or saved anyway on request), or None when nothing should change."""
    for _ in range(TRIES):
        key = _clean(term.ask_secret("Paste your key (hidden, Enter to stop): "))
        if not key:
            return None
        if not _shape_ok(term, settings, key):
            continue
        term.say("Checking the key…")
        status, detail = term.check(settings, key)
        if status == "ok":
            return key
        if status == "refused":
            term.say(f"Key refused by {settings.base_url} ({detail}).")
            continue
        term.say(f"Could not check the key ({detail}).")
        return key if _yes(term.ask("Save it anyway? [y/N] "), False) else None
    return None


def _ephemeral(path: str) -> bool:
    """A command run through `uvx` lives in uv's cache, which `uv cache prune` deletes."""
    return any(part.startswith("archive-v") for part in Path(path).parts)


def _register(term: Terminal) -> None:
    exe = term.which("nemotron-mcp")
    if exe and _ephemeral(exe):
        exe = None
    cmd = ["claude", "mcp", "add", "--scope", "user", "nemotron", "--", exe or "nemotron-mcp"]
    shown = " ".join(shlex.quote(c) for c in cmd)
    if not exe:
        term.say("nemotron-mcp is not installed as a command (run through uvx?). Install it with "
                 f"`uv tool install`, then register it:\n  {shown}")
        return
    if not term.which("claude"):
        term.say(f"To use it with Claude Code:\n  {shown}\nOther MCP clients: run {exe} over stdio.")
        return
    found = term.run(["claude", "mcp", "get", "nemotron"])
    if found is not None and found.returncode == 0:
        term.say("Claude Code: the nemotron server is already registered.")
        return
    if not _yes(term.ask(f"Register it with Claude Code now?\n  {shown}\n[Y/n] "), True):
        term.say(f"To register it later:\n  {shown}")
        return
    done = term.run(cmd)
    if done is not None and done.returncode == 0:
        term.say("Registered with Claude Code.")
        return
    why = ((done.stderr or done.stdout).strip().splitlines() or ["no answer"])[0] if done else "no answer"
    term.say(f"Registration failed ({why[:160]}). Run it yourself:\n  {shown}")


def interactive(term: Terminal, settings: Settings) -> int:
    term.say(PRIVACY)
    try:
        existing = config.api_key(settings)
        replace = True
        if existing:
            source = _env_var() or str(settings.key_file)
            term.say(f"A key is already set ({_masked(existing)}, from {source}).")
            replace = _yes(term.ask("Replace it? [y/N] "), False)
            if not replace and not _env_var():
                _tighten(term, settings)
        if replace:
            if _default_endpoint(settings):
                term.say(f"Get a key: {config.KEY_PAGE}\n"
                         "  Sign in, click \"Get API Key\", then copy the key (it starts with nvapi-).")
                if term.has_browser() and _yes(term.ask("Open this page in your browser? [Y/n] "), True) \
                        and not term.open_url(config.KEY_PAGE):
                    term.say("No browser opened: copy the link above.")
            else:
                term.say(f"Endpoint: {settings.base_url}. Paste the API key for it.")
            key = _ask_key(term, settings)
            if key is None:
                term.say("Nothing changed.")
                return 1
            if not _saved(term, settings, key):
                return 1
    except (KeyboardInterrupt, EOFError):
        term.say("\nNothing changed.")
        return 1
    try:
        _register(term)
    except (KeyboardInterrupt, EOFError):
        term.say("\nRegistration skipped.")
    term.say("Optional, for Claude Code:\n"
             f"  when to delegate: {config.REPO_URL}/blob/main/examples/CLAUDE.md\n"
             f"  the read hook:    {config.REPO_URL}/blob/main/examples/claude-settings-hook.json\n"
             "Restart Claude Code to use the server.")
    return 0


def piped(term: Terminal, settings: Settings, line: str) -> int:
    """The key read from stdin: checked and saved, with no question."""
    key = _clean(line)
    if not key:
        term.say("No key on stdin. Run `nemotron-mcp setup` in a terminal to be asked for it. "
                 "Nothing changed.")
        return 1
    if not _shape_ok(term, settings, key):
        term.say("Nothing changed.")
        return 1
    term.say("Checking the key…")
    status, detail = term.check(settings, key)
    if status != "ok":
        term.say(f"Key {'refused' if status == 'refused' else 'not checked'} ({detail}). Nothing changed.")
        return 1
    return 0 if _saved(term, settings, key) else 1


def main(term: Terminal | None = None) -> int:
    settings = config.load()
    term = term or Terminal()
    if sys.stdin.isatty():
        return interactive(term, settings)
    return piped(term, settings, sys.stdin.readline())
