import os
import stat
from pathlib import Path
from types import SimpleNamespace

import httpx
import openai
import pytest

from nemotron_mcp import config, wizard

KEY = "nvapi-" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8s9T0"


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def private(path: Path) -> bool:
    """Readable only by the user. On Windows chmod cannot express it (the profile's ACL does), so only
    POSIX modes are checked."""
    return os.name != "posix" or mode(path) == (0o700 if path.is_dir() else 0o600)


# --- Saving and checking a key ---------------------------------------------------------------------

def test_save_key_writes_a_private_file(tmp_path):
    f = tmp_path / "cfg" / "env"
    wizard.save_key(f, "nvapi-abc")
    assert f.read_text(encoding="utf-8") == "NVIDIA_API_KEY=nvapi-abc\n"
    assert private(f) and private(f.parent)


def test_save_key_replaces_a_readable_file(tmp_path):
    f = tmp_path / "cfg" / "env"
    f.parent.mkdir()
    f.write_text("NVIDIA_API_KEY=old\n", encoding="utf-8")
    f.chmod(0o644)
    wizard.save_key(f, "nvapi-new")
    assert f.read_text(encoding="utf-8") == "NVIDIA_API_KEY=nvapi-new\n" and private(f)
    assert [p.name for p in f.parent.iterdir()] == ["env"]


class FakeOpenAI:
    error: Exception | None = None
    calls: list[dict] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        FakeOpenAI.calls.append({**self.kwargs, **kwargs})
        if FakeOpenAI.error:
            raise FakeOpenAI.error
        return SimpleNamespace(choices=[])


@pytest.fixture
def fake_openai(monkeypatch):
    FakeOpenAI.error, FakeOpenAI.calls = None, []
    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
    return FakeOpenAI


def test_check_key_classifies_provider_answers(fake_openai):
    settings = config.load()
    request = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
    assert wizard.check_key(settings, KEY) == ("ok", "")
    call = fake_openai.calls[0]
    assert call["max_tokens"] == 1 and call["model"] == settings.model and call["api_key"] == KEY
    assert call["max_retries"] == 0

    fake_openai.error = openai.AuthenticationError(
        f"Invalid key {KEY}", response=httpx.Response(401, request=request), body=None)
    status, detail = wizard.check_key(settings, KEY)
    assert status == "refused" and KEY not in detail and len(detail) <= 160

    fake_openai.error = openai.APIConnectionError(request=request)
    status, detail = wizard.check_key(settings, KEY)
    assert status == "failed" and KEY not in detail

    fake_openai.error = openai.NotFoundError(
        "Error code: 404", response=httpx.Response(404, request=request), body=None)
    status, detail = wizard.check_key(settings, KEY)
    assert status == "failed" and settings.model in detail and "NEMOTRON_MCP_MODEL" in detail


# --- The setup flow --------------------------------------------------------------------------------

EXE = "/home/u/.local/bin/nemotron-mcp"
ADD = ["claude", "mcp", "add", "--scope", "user", "nemotron", "--", EXE]
OTHER = "nvapi-" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4J3i2H1g0"


class FakeTerminal:
    """Scripted answers; a question nobody scripted fails the test."""

    def __init__(self, answers=(), secrets=(), checks=(("ok", ""),), claude=True, installed=True,
                 get=1, add=(0, ""), browser=True, exe=EXE):
        self.answers, self.secrets, self.checks = list(answers), list(secrets), list(checks)
        self.browser, self.exe = browser, exe
        self.prompts: list[str] = []
        self.claude, self.installed, self.get, self.add = claude, installed, get, add
        self.out: list[str] = []
        self.opened: list[str] = []
        self.commands: list[list[str]] = []
        self.checked: list[str] = []

    @property
    def text(self) -> str:
        return "\n".join(self.out)

    def ask(self, prompt):
        self.prompts.append(prompt)
        if not self.answers:
            pytest.fail(f"unexpected question: {prompt}")
        value = self.answers.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value

    def ask_secret(self, prompt):
        if not self.secrets:
            pytest.fail(f"unexpected key prompt: {prompt}")
        value = self.secrets.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value

    def run(self, cmd):
        self.commands.append(cmd)
        if cmd[:3] == ["claude", "mcp", "get"]:
            return None if self.get is None else SimpleNamespace(returncode=self.get, stdout="", stderr="")
        return SimpleNamespace(returncode=self.add[0], stdout="", stderr=self.add[1])

    def check(self, settings, key):
        self.checked.append(key)
        return self.checks.pop(0) if len(self.checks) > 1 else self.checks[0]

    def terminal(self) -> wizard.Terminal:
        return wizard.Terminal(
            say=self.out.append, ask=self.ask, ask_secret=self.ask_secret,
            open_url=lambda url: self.opened.append(url) or True, run=self.run,
            which=lambda name: {"claude": "/usr/bin/claude" if self.claude else None,
                                "nemotron-mcp": self.exe if self.installed else None}.get(name),
            check=self.check, has_browser=lambda: self.browser,
        )


def saved_key(settings) -> str | None:
    f = settings.key_file
    return f.read_text(encoding="utf-8").removeprefix("NVIDIA_API_KEY=").strip() if f.exists() else None


def setup(term: FakeTerminal) -> tuple[int, config.Settings]:
    settings = config.load()
    return wizard.interactive(term.terminal(), settings), settings


def test_new_key_is_checked_saved_and_registered():
    term = FakeTerminal(answers=["", ""], secrets=[f"  {KEY}\n"])
    code, settings = setup(term)
    assert code == 0 and saved_key(settings) == KEY and private(settings.key_file)
    assert config.KEY_PAGE in term.text and term.opened == [config.KEY_PAGE]
    assert term.checked == [KEY] and term.commands[-1] == ADD
    assert KEY not in term.text and KEY[-12:] not in term.text


def test_existing_key_is_kept_unless_confirmed():
    settings = config.load()
    wizard.save_key(settings.key_file, KEY[:-4] + "abcd")
    term = FakeTerminal(answers=[""], claude=False)
    code, _ = setup(term)
    assert code == 0 and saved_key(settings) == KEY[:-4] + "abcd"
    assert "abcd" in term.text and KEY[:-4] not in term.text


def test_wrong_prefix_and_refused_key_are_asked_again():
    term = FakeTerminal(answers=[""], secrets=["sk-1", OTHER, KEY], checks=[("refused", "401"), ("ok", "")],
                        get=0)
    code, settings = setup(term)
    assert code == 0 and saved_key(settings) == KEY and term.checked == [OTHER, KEY]
    assert "nvapi-" in term.text and "refused" in term.text.lower()


def test_three_failed_tries_change_nothing():
    term = FakeTerminal(answers=[""], secrets=["sk-1", "sk-2", "sk-3"])
    code, settings = setup(term)
    assert code == 1 and saved_key(settings) is None and "Nothing changed." in term.text


def test_empty_key_changes_nothing():
    term = FakeTerminal(answers=[""], secrets=[""])
    code, settings = setup(term)
    assert code == 1 and saved_key(settings) is None and "Nothing changed." in term.text


def test_other_endpoint_accepts_any_key(monkeypatch):
    monkeypatch.setenv("NEMOTRON_MCP_BASE_URL", "https://llm.example/v1")
    term = FakeTerminal(secrets=["sk-1"], claude=False)
    code, settings = setup(term)
    assert code == 0 and saved_key(settings) == "sk-1" and term.opened == []


def test_unreachable_endpoint_saves_only_if_confirmed():
    term = FakeTerminal(answers=["", ""], secrets=[KEY], checks=[("failed", "APIConnectionError")])
    code, settings = setup(term)
    assert code == 1 and saved_key(settings) is None and "APIConnectionError" in term.text
    term = FakeTerminal(answers=["", "y"], secrets=[KEY], checks=[("failed", "APIConnectionError")],
                        claude=False)
    code, settings = setup(term)
    assert code == 0 and saved_key(settings) == KEY


def test_env_key_is_said_to_win(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", OTHER)
    term = FakeTerminal(answers=["y", ""], secrets=[KEY], claude=False)
    code, settings = setup(term)
    assert code == 0 and saved_key(settings) == KEY
    assert "NVIDIA_API_KEY" in term.text and "environment" in term.text and OTHER not in term.text


@pytest.mark.parametrize("interrupt", [KeyboardInterrupt(), EOFError()])
def test_interrupt_changes_nothing(interrupt):
    term = FakeTerminal(answers=[""], secrets=[interrupt])
    code, settings = setup(term)
    assert code == 1 and saved_key(settings) is None and "Nothing changed." in term.text


def test_already_registered_is_not_added_again():
    term = FakeTerminal(answers=[""], secrets=[KEY], get=0)
    code, _ = setup(term)
    assert code == 0 and ADD not in term.commands and "already registered" in term.text


def test_get_timeout_still_offers_registration():
    term = FakeTerminal(answers=["", ""], secrets=[KEY], get=None)
    code, _ = setup(term)
    assert code == 0 and term.commands[-1] == ADD


def test_failed_add_keeps_the_key():
    term = FakeTerminal(answers=["", ""], secrets=[KEY], add=(1, "boom\nmore"))
    code, settings = setup(term)
    assert code == 0 and saved_key(settings) == KEY
    assert "boom" in term.text and " ".join(ADD) in term.text


@pytest.mark.parametrize("claude, installed, command", [
    (False, True, " ".join(ADD)),
    (True, False, "claude mcp add --scope user nemotron -- nemotron-mcp"),
])
def test_without_claude_the_command_is_printed(claude, installed, command):
    term = FakeTerminal(answers=[""], secrets=[KEY], claude=claude, installed=installed)
    code, _ = setup(term)
    assert code == 0 and command in term.text and term.commands == []


@pytest.mark.parametrize("line", [KEY + "\n", f"  '{KEY}'\n", f'"{KEY}"'])
def test_piped_key_is_saved_without_questions(line):
    term = FakeTerminal(claude=False)
    settings = config.load()
    assert wizard.piped(term.terminal(), settings, line) == 0
    assert saved_key(settings) == KEY and KEY not in term.text


@pytest.mark.parametrize("line, checks", [
    (KEY, [("refused", "401")]), (KEY, [("failed", "timeout")]), ("sk-1", [("ok", "")]), ("", [("ok", "")]),
])
def test_piped_key_that_fails_changes_nothing(line, checks):
    term = FakeTerminal(checks=checks)
    settings = config.load()
    assert wizard.piped(term.terminal(), settings, line) == 1
    assert saved_key(settings) is None and "Nothing changed." in term.text


def test_cli_has_setup(monkeypatch):
    from nemotron_mcp import cli

    monkeypatch.setattr(wizard, "main", lambda: 0)
    with pytest.raises(SystemExit) as e:
        cli.main(["setup"])
    assert e.value.code == 0


def test_check_points_to_setup(capsys):
    from nemotron_mcp import cli

    assert cli._check() == 1
    assert "nemotron-mcp setup" in capsys.readouterr().out


# --- Found by the final review ---------------------------------------------------------------------

def test_register_question_shows_the_command():
    term = FakeTerminal(answers=["", ""], secrets=[KEY])
    setup(term)
    assert " ".join(ADD) in term.prompts[-1]


def test_uvx_cache_path_is_not_registered():
    cached = "/home/u/.cache/uv/archive-v0/AbC123/bin/nemotron-mcp"
    term = FakeTerminal(answers=[""], secrets=[KEY], exe=cached)
    code, _ = setup(term)
    assert code == 0 and term.commands == [] and cached not in term.text
    assert "claude mcp add --scope user nemotron -- nemotron-mcp" in term.text


def test_without_a_graphical_browser_only_the_link_is_shown():
    term = FakeTerminal(secrets=[KEY], claude=False, browser=False)
    code, _ = setup(term)
    assert code == 0 and config.KEY_PAGE in term.text and term.opened == []


def test_empty_piped_key_says_to_run_it_in_a_terminal():
    term = FakeTerminal()
    assert wizard.piped(term.terminal(), config.load(), "") == 1
    assert "in a terminal" in term.text


# --- Minor findings of the final review ------------------------------------------------------------

def test_save_failure_is_reported_without_traceback(monkeypatch):
    def refuse(path, key):
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(wizard, "save_key", refuse)
    term = FakeTerminal(answers=[""], secrets=[KEY])
    code, settings = setup(term)
    assert code == 1 and "Could not save the key" in term.text and "Nothing changed." in term.text
    term = FakeTerminal()
    assert wizard.piped(term.terminal(), settings, KEY) == 1 and "Could not save the key" in term.text


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_kept_key_file_readable_by_others_is_tightened():
    settings = config.load()
    wizard.save_key(settings.key_file, KEY)
    settings.key_file.chmod(0o644)
    term = FakeTerminal(answers=[""], claude=False)
    code, _ = setup(term)
    assert code == 0 and mode(settings.key_file) == 0o600 and "readable only by you" in term.text


def test_short_existing_key_is_not_shown(monkeypatch):
    monkeypatch.setenv("NEMOTRON_MCP_API_KEY", "zk3")
    term = FakeTerminal(answers=[""], claude=False)
    setup(term)
    assert "zk3" not in term.text


def test_the_check_is_announced():
    term = FakeTerminal(answers=[""], secrets=[KEY], get=0)
    setup(term)
    assert "Checking the key" in term.text


def test_optional_parts_are_links():
    term = FakeTerminal(answers=[""], secrets=[KEY], get=0)
    setup(term)
    assert f"{config.REPO_URL}/blob/main/examples/CLAUDE.md" in term.text
    assert f"{config.REPO_URL}/blob/main/examples/claude-settings-hook.json" in term.text


def test_interrupt_at_replace_question_changes_nothing():
    settings = config.load()
    wizard.save_key(settings.key_file, KEY)
    term = FakeTerminal(answers=[KeyboardInterrupt()])
    code, _ = setup(term)
    assert code == 1 and "Nothing changed." in term.text and saved_key(settings) == KEY


def test_interrupt_at_register_question_keeps_the_key():
    term = FakeTerminal(answers=["", EOFError()], secrets=[KEY])
    code, settings = setup(term)
    assert code == 0 and saved_key(settings) == KEY and "Registration skipped." in term.text


@pytest.mark.parametrize("tty", [True, False])
def test_main_asks_only_on_a_terminal(monkeypatch, tty):
    import io

    stdin = io.StringIO(KEY + "\n")
    stdin.isatty = lambda: tty
    monkeypatch.setattr("sys.stdin", stdin)
    term = FakeTerminal(answers=["", ""] if tty else [], secrets=[KEY] if tty else [])
    assert wizard.main(term.terminal()) == 0
    assert bool(term.prompts) == tty and saved_key(config.load()) == KEY


def test_kept_key_file_left_alone_off_posix(monkeypatch):
    monkeypatch.setattr(wizard, "POSIX", False, raising=False)
    settings = config.load()
    wizard.save_key(settings.key_file, KEY)
    settings.key_file.chmod(0o644)
    before = mode(settings.key_file)
    term = FakeTerminal(answers=[""], claude=False)
    setup(term)
    assert mode(settings.key_file) == before and "readable only by you" not in term.text
