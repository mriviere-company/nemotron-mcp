# Contributing

Thanks for helping. Bug reports, real-session failures and small focused pull requests are the most useful.

## Set up

```sh
git clone https://github.com/mriviere-company/nemotron-mcp && cd nemotron-mcp
uv sync                     # Python 3.10+; Node.js 22+ for the JS/TS syntax tests
uv run pytest
uv run ruff check src tests
```

The tests never call a real provider: `tests/test_server.py` replaces it with a fake one. To try the server for real, register your working copy:

```sh
claude mcp add --scope user nemotron-dev -- uv run --directory "$PWD" nemotron-mcp
```

### The Claude Desktop extension

`uv run python scripts/build_mcpb.py` builds `dist/nemotron-mcp-<version>.mcpb` (needs Node.js for `npx`). Double-click the file to install it in Claude Desktop and try it there. `python3 scripts/smoke_mcpb.py dist/nemotron-mcp-<version>.mcpb` checks that it starts. CI does the same on macOS and Windows, and attaches the file to every run.

A release: bump the version in `pyproject.toml`, `src/nemotron_mcp/__init__.py`, `mcpb/manifest.json` and `plugin/.claude-plugin/plugin.json`, run the sync script below, rename the CHANGELOG's Unreleased section to the version, then push a `v<version>` tag. The release is created as a draft: install its own `.mcpb` in Claude Desktop before publishing it. Publishing it also lists it on the MCP Registry (`registry.yml` fills `server.json` with the version, link and checksum).

### The Claude Code plugin

Users get only the `plugin/` folder, so it holds a copy of the package. After a change in `src/` or in the dependencies, run `uv run python scripts/sync_plugin.py`; a test fails if you forget. `claude plugin validate ./plugin --profile directory --strict` checks it, `python3 scripts/smoke_mcpb.py plugin` starts it. What is merged into `main` with a new version number reaches the plugin's users.

## Principles

1. **Every character returned costs Claude tokens.** Receipts and errors stay short, say what happened and what to do next.
2. **The policy only gets stricter.** A change that lets a new kind of file reach the provider, or a write reach a new place, needs a clear reason and a test.
3. **A bug seen in a real session becomes a test.** The edit and citation tests come from real failures; keep adding them.
4. **No silent fixes.** When the server repairs a model's output (an anchor, an apostrophe, a comment header), the receipt says so.
5. **English** for code, messages and docs. The French README is kept in sync by hand.

## Pull requests

- One topic per pull request, with a test when behaviour changes.
- Update `CHANGELOG.md` under "Unreleased".
- `uv run pytest` and `uv run ruff check src tests` pass.

By contributing, you agree that your contribution is licensed under the MIT license of this project.
