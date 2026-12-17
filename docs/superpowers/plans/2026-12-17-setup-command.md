# `nemotron-mcp setup` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `nemotron-mcp setup` command that shows where to get an NVIDIA key, asks for it hidden, checks it, saves it 0600 where the server reads it, and offers to register the server with Claude Code.

**Architecture:** One new module, `src/nemotron_mcp/wizard.py`. All terminal, browser, subprocess and network access goes through a `Terminal` dataclass of callables, so tests script it without a TTY or network. `cli.py` gains a `setup` subcommand; the server's no-key error and `check` point to it.

**Tech Stack:** Python 3.10+ stdlib (`getpass`, `webbrowser`, `subprocess`, `shutil`), `openai` (already a dependency) for the key check, pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-setup-command-design.md`

## Global Constraints

- The key never appears in output, logs, `~/.claude.json` or a command line; only its last 4 characters may be shown.
- Key file content is exactly `NVIDIA_API_KEY=<key>\n`; folder 0700, file created 0600 then moved into place.
- Key page: `https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b`, defined once as `config.KEY_PAGE`.
- With the default endpoint (`config.DEFAULT_BASE_URL`) a key must start with `nvapi-`; any key otherwise. Three tries.
- The key check sends no file content: one request, `max_tokens=1`.
- English for code and messages (CONTRIBUTING). No test reaches the network.

## Review Focus

- A key pasted with spaces, a trailing newline or quotes: stripped before use and saving.
- Ctrl-C or end of input at any prompt: "Nothing changed.", exit 1, no traceback, no file.
- An existing key file readable by others (0644): replaced by a 0600 file.
- `claude mcp add` failing: its error shown in one line, the key stays saved, exit 0, the command printed to run by hand.
- `claude mcp get` hanging: timeout, treated as not registered, registration still offered.

---

### Task 1: Save and check a key

**Files:**
- Create: `src/nemotron_mcp/wizard.py`
- Modify: `src/nemotron_mcp/config.py` (add `KEY_PAGE`)
- Test: `tests/test_wizard.py`

**Interfaces:**
- Produces: `config.KEY_PAGE: str`; `wizard.save_key(path: Path, key: str) -> None`; `wizard.check_key(settings: Settings, key: str) -> tuple[str, str]` returning `("ok", "")`, `("refused", detail)` for 401/403, `("failed", detail)` for anything else (detail ≤ 160 chars, never the key).

- [ ] **Step 1: Write the failing tests**
  - `test_save_key_writes_a_private_file`: `save_key(tmp/"cfg"/"env", "nvapi-abc")` → content `"NVIDIA_API_KEY=nvapi-abc\n"`, file mode `0o600`, folder mode `0o700`.
  - `test_save_key_replaces_a_readable_file`: existing file chmod `0o644` → after `save_key`, mode `0o600`, new content, no leftover temp file in the folder.
  - `test_check_key_classifies_provider_answers`: replace `openai.OpenAI` (monkeypatch on the `openai` module) with a fake whose `chat.completions.create` returns an object → `("ok", "")`; raises `openai.AuthenticationError(..., response=httpx.Response(401, request=...), body=None)` → status `"refused"`; raises `openai.APIConnectionError(request=...)` → `"failed"`. Assert the call used `max_tokens=1` and `settings.model`, and the key is not in the detail.
- [ ] **Step 2: Run** `uv run pytest tests/test_wizard.py -q` — FAIL (module missing).
- [ ] **Step 3: Implement** `KEY_PAGE`, `save_key` (mkdir 0o700, `os.open(tmp, O_WRONLY|O_CREAT|O_EXCL, 0o600)`, `os.replace`), `check_key` (lazy `from openai import ...`, `OpenAI(base_url, api_key, timeout=30)`, one user message, `max_tokens=1`; `AuthenticationError`/`PermissionDeniedError` → refused).
- [ ] **Step 4: Run** `uv run pytest -q && uv run ruff check src tests` — PASS.
- [ ] **Step 5: Commit** `Add key saving and checking for setup`.

### Task 2: The setup flow and the `setup` command

**Files:**
- Modify: `src/nemotron_mcp/wizard.py`, `src/nemotron_mcp/cli.py`
- Test: `tests/test_wizard.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `wizard.Terminal` (dataclass of callables: `say(str)`, `ask(str) -> str`, `ask_secret(str) -> str`, `open_url(str) -> bool`, `run(list[str]) -> subprocess.CompletedProcess | None` (None on timeout or missing program), `which(str) -> str | None`, `check(Settings, str) -> tuple[str, str]`); `wizard.interactive(term, settings) -> int`; `wizard.piped(term, settings, line: str) -> int`; `wizard.main() -> int`; `nemotron-mcp setup`.

Flow of `interactive` (spec §Design 1–8): privacy lines; existing key → show `…` + last 4, ask `Replace it? [y/N]`; env key set → warn it wins over the file; print `KEY_PAGE` and the steps; `Open it in your browser? [Y/n]`; up to 3 hidden prompts (empty → stop; prefix rule; `check` refused → try again; failed → `Save it anyway? [y/N]`); `save_key(settings.key_file, key)`; registration (below); optional next steps (read hook, CLAUDE.md example) and "restart Claude Code". `piped`: strip the line, prefix rule, `check` must be ok, save (replacing an existing key: piping is the request), no other question.

Registration: `which("claude")` and `which("nemotron-mcp")`. Both found: `run(["claude","mcp","get","nemotron"])` returncode 0 → "already registered"; otherwise ask `Register it with Claude Code now? [Y/n]` → `run(["claude","mcp","add","--scope","user","nemotron","--",<nemotron-mcp path>])`. Otherwise print that command (with `nemotron-mcp` if not found) for the user to run.

- [ ] **Step 1: Write the failing tests** with a `FakeTerminal` built from scripted answers that fails the test if a prompt is not scripted, records output, opened URLs and commands, and a stub `check`:
  - `test_new_key_is_checked_saved_and_registered`: no key; answers `""` (open), secret `"  nvapi-" + 40 chars + "\n"`, `get` → returncode 1, `""` (register) → exit 0; file holds the stripped key; `KEY_PAGE` printed and opened; the `add` command above recorded; the key absent from all output.
  - `test_existing_key_is_kept_unless_confirmed`: key file ending `abcd`, answer `""` → exit 0, file unchanged, output contains `abcd` and not the key.
  - `test_wrong_prefix_and_refused_key_are_asked_again`: secrets `"sk-1"`, bad nvapi key (stub refused), good nvapi key → good one saved.
  - `test_three_failed_tries_change_nothing` and `test_empty_key_changes_nothing`: exit 1, no file.
  - `test_other_endpoint_accepts_any_key`: `NEMOTRON_MCP_BASE_URL` set → `"sk-1"` saved.
  - `test_unreachable_endpoint_saves_only_if_confirmed`: stub failed; `""` → no file, exit 1; `"y"` → saved.
  - `test_env_key_is_said_to_win`: `NVIDIA_API_KEY` set → output mentions it.
  - `test_interrupt_changes_nothing`: `ask_secret` raises `KeyboardInterrupt`, then `EOFError` → "Nothing changed." printed, exit 1, no file.
  - `test_already_registered_is_not_added_again`, `test_get_timeout_still_offers_registration` (`run` returns None for `get`), `test_failed_add_keeps_the_key` (add returncode 1, stderr `"boom"` → `boom` shown, exit 0, command printed), `test_without_claude_the_command_is_printed`.
  - `test_piped_key_is_saved_without_questions`: `piped(term, settings, key + "\n")` → saved, no prompt used; refused or failed → exit 1, no file.
  - `test_cli_has_setup`: `cli.main(["setup"])` with `wizard.main` monkeypatched to return 0 → `SystemExit(0)`.
- [ ] **Step 2: Run** `uv run pytest tests/test_wizard.py -q` — FAIL.
- [ ] **Step 3: Implement** the dataclass, `interactive`, `piped`, `main` (`sys.stdin.isatty()` chooses), the default `run` (`subprocess.run(..., capture_output=True, text=True, timeout=30)`, None on `TimeoutExpired`/`OSError`), and the `setup` subparser in `cli.py` (lazy import, like the others).
- [ ] **Step 4: Run** `uv run pytest -q && uv run ruff check src tests` — PASS.
- [ ] **Step 5: Commit** `Add nemotron-mcp setup`.

### Task 3: Point to setup, and document it

**Files:**
- Modify: `src/nemotron_mcp/server.py` (no-key error), `src/nemotron_mcp/cli.py` (`_check`), `README.md`, `README.fr.md`, `CHANGELOG.md`, `CLAUDE.md`
- Test: `tests/test_server.py::test_missing_key`, new `tests/test_wizard.py::test_check_points_to_setup`

- [ ] **Step 1: Write the failing tests**: the no-key answer contains `nemotron-mcp setup`; `cli._check()` with no key prints `nemotron-mcp setup` and returns 1.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** the two messages. README (both languages): Quick start becomes install, `nemotron-mcp setup` (what it asks, where the key goes), then the CLAUDE.md example and hook; the manual key file stays as an alternative in one short paragraph; `setup` added to the commands. CHANGELOG "Unreleased › Added". `CLAUDE.md`: `wizard.py` in Architecture, and its `Terminal` in Tests.
- [ ] **Step 4: Run** `uv run pytest -q && uv run ruff check src tests`; then a real end-to-end run with the author's key piped from its file into `setup` with `NEMOTRON_MCP_KEY_FILE` pointing to a scratch file (deleted after) — "Key saved".
- [ ] **Step 5: Commit** `Point to setup when the key is missing, document it`.
