# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

An MCP server with a single tool, `delegate_to_nemotron`: Claude passes file paths and a task, the server reads the files, sends them to an OpenAI-compatible endpoint (NVIDIA Nemotron 3.5 Super VL by default), and returns only the answer or writes it to disk.

## Commands

```sh
uv sync                                   # Python 3.10+
uv run pytest
uv run pytest tests/test_policy.py::test_writes_stay_inside_roots
uv run ruff check src tests               # lint; CI runs both on Linux and macOS, Python 3.10–3.14
uv run nemotron-mcp check                 # effective settings, and whether an API key is found
uv run python scripts/build_mcpb.py       # Claude Desktop extension → dist/*.mcpb (needs Node for npx)
python3 scripts/smoke_mcpb.py dist/*.mcpb # start the built extension, list its tools
```

JS/TS syntax tests need `node` (22+) and the citation tests need `git`; without them they are skipped, not failed.

To try a working copy in Claude Code: `claude mcp add --scope user nemotron-dev -- uv run --directory "$PWD" nemotron-mcp`.

## Architecture

`server.py` holds the tool, the three system prompts and the orchestration (`run`). The mode follows from the arguments:

| Mode | Prompt | Files sent | Result handled by |
|---|---|---|---|
| answer (default) | `SYSTEM_ANSWER` | numbered lines | `checks.check` (citations), truncation to an overflow file, then `checks.quotes` if `quote` |
| `output_path` | `SYSTEM_FILE` | raw | `writeback.write_output` |
| `edit_path` | `SYSTEM_EDIT` | raw, target always included | `writeback.write_edits` → `edits.apply_edits` |

A call runs `config.load` → `collect.collect` → `_complete` (the only network call) → the handler above → `_log`. `edit_path` and `output_path` are validated before the provider call, so a refusal costs nothing.

- **`wizard.py` is `nemotron-mcp setup`**: it asks for the key, checks it (`check_key`, the only network call outside `_complete`) and writes the key file 0600 (`save_key`).
- **Home rules cover WSL homes and `AppData`/`Library`**: `wsl_home()` and `hidden_home_folder()` work on path parts only (no filesystem access), so they are tested on every OS with `PureWindowsPath`.
- **`policy.py` is the security boundary.** `blocked()` decides what may be sent (used by `collect` and the read hook); `writable()` decides where writes go, and includes `blocked()`. Both expect resolved paths. `find_secret()` refuses a file for its content; `collect` applies it to every file.
- **`config.py`, `policy.py` and `hook.py` must stay free of third-party imports**: the `read-hook` command runs on every Claude Code `Read`. For the same reason `cli.py` imports its subcommands lazily.
- **The read hook fails open**: any error or doubt lets the `Read` through, including for files `blocked()` refuses, since Claude then has to read them itself.
- **`_complete` streams**: an idle connection is cut after a few minutes of reasoning. A stream that ends without a `finish_reason` is an error, never a short answer.
- **`_complete` waits, `_Reader` reads**: a read that hangs cannot be interrupted, so the provider is read in a second thread while the calling thread waits for it, up to `NEMOTRON_MCP_TIMEOUT` for the whole call, its one retry included. On leaving it hangs up (`_hang_up`) and closes the client. `cancel.check()` only works in the calling thread: the reader looks at its `stopped` event instead.
- **Calls run in parallel, each in a worker thread** (`_delegate`): shared state needs a lock. `_turn` makes calls that write the same file take turns, from reading it to writing it.
- **Cancellation is cooperative** (`cancel.py`): a thread cannot be interrupted, so a call asks `cancel.check()` while it waits for its turn, before the provider call, every 50 ms while the provider answers and just before each write. Put one before any new write. `_delegate` must not return an answer for a cancelled request: the MCP layer has already answered it.
- **Settings are loaded on every call**, never cached at import.
- **Errors are returned as text** to Claude, not raised, and recorded as a short code in `entry["error"]`.
- **Text is processed with `\n` line endings** and `writeback._restore_endings` puts the file's own back. Write through it, or CRLF files get converted.
- **Failed writes leave the target untouched.** Failed edits and whole-file answers that shrink a file by more than 40 % go to `<file>.nemotron`; cut whole-file answers go to the overflow folder. A syntax error does not block the write: it is reported in the receipt.

- **`plugin/` is the Claude Code plugin**, installed from this repository (`.claude-plugin/marketplace.json`). `plugin/nemotron_mcp`, `pyproject.toml` and `uv.lock` there are generated: after a change in `src/` or in the dependencies, run `uv run python scripts/sync_plugin.py`.

### Strings and fields that must change together

- The prompts in `server.py` and their parsers: `MISSING` and the SEARCH/REPLACE markers in `edits.py`, "(not provided)" in `checks.NOT_SENT_RE`.
- The log fields set through `entry` (`server.py`, `writeback.py`) and those read by `stats.py`.
- The docstring of `_delegate`, the function under `@mcp.tool`, is what Claude sees as the tool description: update it when behaviour changes. Its parameters are repeated on `delegate_to_nemotron`, the synchronous function the tests call; a test checks that the two match.
- A new environment variable: `config.load`, the list cleared in `tests/conftest.py`, and the configuration table in both READMEs.
- The version is in `pyproject.toml`, `src/nemotron_mcp/__init__.py`, `mcpb/manifest.json` and `plugin/.claude-plugin/plugin.json`.
- `mcpb/manifest.json` (the Claude Desktop extension) names env variables and the tool: `tests/test_manifest.py` checks them against `config.py` and `server.py`.

## Tests

No test reaches a real provider: `tests/test_complete.py` runs `_complete` against a local HTTP server; `tests/test_server.py` replaces `server._complete` with `FakeProvider`, so keep its signature in sync. `tests/test_wizard.py` drives setup through a `FakeTerminal` that fails on any question it was not scripted to answer. An autouse fixture gives every test a fake `HOME` and clears the key, path and endpoint variables.

## Project rules (from CONTRIBUTING.md)

- Every character returned costs Claude tokens: receipts and errors stay short, and say what happened and what to do next.
- The policy only gets stricter. Letting a new kind of file reach the provider, or a write reach a new place, needs a clear reason and a test.
- A bug seen in a real session becomes a test.
- No silent fixes: when the server repairs a model's output (an anchor, an apostrophe, a comment header), the receipt says so.
- The log never holds task text, file contents or the API key.
- The server runs no command other than `git ls-files` and `node --check`.
- Code, messages and docs are in English. `README.fr.md` is a translation kept in sync by hand: change it with `README.md`.
- Add an entry under "Unreleased" in `CHANGELOG.md`.
