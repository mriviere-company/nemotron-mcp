# Nemotron MCP for Claude Code

Hand big reads and repetitive edits to NVIDIA Nemotron 3.5 Super VL, so they stay out of Claude's context. Claude passes file paths and a task; a local server reads the files, sends them to the model, and gives Claude only the answer, or writes the result to disk.

This is an independent project, not affiliated with NVIDIA or Anthropic.

## Before you install

- **[uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.11 or later** must be installed.
- **An NVIDIA API key**: sign in at [build.nvidia.com](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b), then "Get API Key". Claude Code asks for it when you enable the plugin and keeps it in its credential store.

## Install

In Claude Code:

```
/plugin install nemotron-mcp --marketplace mriviere-company/nemotron-mcp
```

## Examples

- "Use Nemotron to summarize the `src` folder in ten lines, with the main entry points."
- "Ask Nemotron where `server.log` shows the first database error, and give me the lines."
- "Have Nemotron write unit tests for `utils/dates.py` in `tests/test_dates.py`, then run them."

## What it runs, sends and writes

- **Runs** a local MCP server with `uv`, from the source in this folder. The first start downloads the packages pinned in `uv.lock` from PyPI. The server itself runs only `git ls-files` and `node --check`.
- **Sends** the task and the files you delegate to NVIDIA's API (`integrate.api.nvidia.com`), and to no one else. With NVIDIA's API trial, the terms rule out production use and let NVIDIA use what you send to improve its models: do not delegate code or data you may not share.
- **Refuses to send** `.env` files, keys, credentials, shell profiles, browser and cloud profiles, and any file holding a private key or a known kind of token. A clear-text password in an ordinary file is not recognized.
- **Writes** only the file Claude names, inside your home or temp folder, never in `.git` or in hidden folders at the top of your home folder.
- **Logs** sizes, durations and error codes in `~/.local/state/nemotron-mcp/calls.jsonl`, never the task or file contents.

See the [privacy policy](https://github.com/mriviere-company/nemotron-mcp/blob/main/PRIVACY.md).

## Troubleshooting

- **The server does not start:** check that `uv --version` works in the terminal where you start Claude Code, and that Python 3.11 or later is installed.
- **No API key, or error 401 or 403:** enter the key again in the plugin's settings (`/plugin`).
- **Error 400 with no explanation:** often an outage on NVIDIA's side. Try again later.

Questions and bugs: [GitHub issues](https://github.com/mriviere-company/nemotron-mcp/issues). Security: [private report](https://github.com/mriviere-company/nemotron-mcp/security/advisories/new).
