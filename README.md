# nemotron-mcp

![Claude sends a task to nemotron-mcp, which sends the files to Nemotron 3.5 Super VL and returns only a short answer](docs/assets/banner.svg)

[![CI](https://github.com/mriviere-company/nemotron-mcp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mriviere-company/nemotron-mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/mriviere-company/nemotron-mcp)](https://github.com/mriviere-company/nemotron-mcp/releases/latest)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](pyproject.toml)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![M8ven Score](https://m8ven.ai/badge/mcp/mriviere-company-nemotron-mcp-mh66qe?v=df08782bce04c59527140a3a8fe04b53)](https://m8ven.ai/mcp/mriviere-company-nemotron-mcp-mh66qe?s=readme)
[![Nemotron MCP (unofficial) MCP server](https://mcprush.com/badge/nemotron-mcp-unofficial/score.svg)](https://mcprush.com/to/nemotron-mcp-unofficial?ref=badge)

[Quick start](#quick-start) · [Claude Desktop](#claude-desktop-no-terminal) · [The tool](#the-tool) · [Safety](#safety) · [Privacy](#privacy-and-terms) · [Configuration](#configuration) · [Français](README.fr.md)

An [MCP](https://modelcontextprotocol.io) server that lets Claude Code hand big reads and repetitive edits to another model, so they stay out of Claude's context. By default it uses NVIDIA **Nemotron 3.5 Super VL** (120B parameters, 12B active, 1M-token context) through NVIDIA's API. Any OpenAI-compatible endpoint works too.

Claude re-reads its whole context on every request. A 100,000-token folder that Claude reads once keeps costing on every turn after that. With this server, Claude asks a question about the folder. The server reads the files on your machine, sends them to the other model, and hands Claude only the answer. For code, the server writes the result to disk itself, and Claude gets a one-line receipt.

> **Everything you delegate is sent to the model provider.** With the default endpoint, that is NVIDIA's API trial: its terms limit it to testing, not production, and let NVIDIA use what you send to improve its models. Do not delegate code you may not share with NVIDIA. For confidential work, use a paid endpoint or your own deployment. Details in [Privacy and terms](#privacy-and-terms).

## What it gave its author

One user, one week (Dec 11–17, 2026), 78 calls:

| | |
|---|---|
| Tokens kept out of Claude's context | 3.2 million, net of the instructions Claude wrote and the answers it read, failed calls saving nothing (estimated at ≈ 4 characters per token) |
| A typical read | 128,000 tokens read by Nemotron, about 2,000 returned to Claude |
| Average context per Claude request | 223k → 160k tokens (−28 %) |
| Time per call | 38 s median, 151 s at the 90th percentile |
| Failed or refused calls | 6 of 78 |

That is too short a period to conclude anything. The author also made twice as many requests that week, so the −28 % is a correlation, not proof. And it is not fast: delegate big, slow-to-read work, not quick questions.

## Quick start

**In Claude Code, the plugin is the easiest way.** With [uv](https://docs.astral.sh/uv/) and Python 3.11+ installed, type:

```
/plugin install nemotron-mcp --marketplace mriviere-company/nemotron-mcp
```

Claude Code asks for your NVIDIA key ([build.nvidia.com](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b): sign in, "Get API Key") and keeps it in its credential store. Read [Privacy and terms](#privacy-and-terms) first. Then try: *"Use Nemotron to summarize the src folder in ten lines."* Details in [plugin/README.md](plugin/README.md).

**In Claude Desktop,** install [the extension](#claude-desktop-no-terminal). Do not install the plugin and the command line tool together: Claude would see the same tool twice.

### Command line tool

It adds usage statistics, every setting, and the optional read hook.


You need Python 3.10+ and [uv](https://docs.astral.sh/uv/). Node.js is optional: it is used to check JS/TS syntax after writes.

1. **Install.**
   ```sh
   uv tool install git+https://github.com/mriviere-company/nemotron-mcp
   ```
2. **Add your key.** Read [Privacy and terms](#privacy-and-terms) first, then run:
   ```sh
   nemotron-mcp setup
   ```
   It shows the NVIDIA page where you create a key ([build.nvidia.com](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b): sign in, "Get API Key"), asks for the key without displaying it, checks it with a one-token request, and saves it in `~/.config/nemotron-mcp/env`, readable only by you. Then it offers to register the server with Claude Code (`claude mcp add --scope user nemotron -- nemotron-mcp`). `nemotron-mcp check` shows the settings at any time.
3. **Tell Claude when to delegate.** Copy [examples/CLAUDE.md](examples/CLAUDE.md) into your `~/.claude/CLAUDE.md` and adapt it. Without instructions, Claude rarely thinks of using the tool.
4. **Optional: the read hook.** [examples/claude-settings-hook.json](examples/claude-settings-hook.json) adds a hook to `~/.claude/settings.json`. It refuses full reads of files over 400 lines, so Claude delegates them or reads a targeted range instead.

**Without `setup`:** write `NVIDIA_API_KEY=nvapi-...` in `~/.config/nemotron-mcp/env` (mode 600), or set `NVIDIA_API_KEY` in the server's environment. In a script, `nemotron-mcp setup` reads the key from standard input, checks it and saves it without any question.

## Claude Desktop (no terminal)

On Windows and macOS, the server also installs as a Claude Desktop extension.

1. Download `nemotron-mcp-<version>.mcpb` from the [latest release](https://github.com/mriviere-company/nemotron-mcp/releases/latest).
2. Double-click it, or drag it into Claude Desktop (or Settings › Extensions › Advanced settings › Install Extension). It is an extension, not a plugin: the plugin upload refuses it. If your browser saved it as `.zip`, rename it to `.mcpb`.
3. Paste your NVIDIA key when asked ([build.nvidia.com](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b): sign in, "Get API Key"). Read [Privacy and terms](#privacy-and-terms) first.
4. Optional: list folders that must never be sent, separated by `;` on Windows and `:` on macOS. Paths copied with "Copy as path", quotes included and several at once, work. Give WSL folders as `\\wsl.localhost\<distro>\home\<you>\…`: a Linux path such as `/home/you/…` does nothing in the Windows extension.

What to know:
- **Claude needs full paths.** In a chat, Claude only knows the paths you type, or those another extension such as Filesystem gives it. Files attached to a chat are not on disk for the server.
- **The first launch is slow:** Claude Desktop downloads Python and the dependencies once.
- **Claude Desktop asks before each tool call.** Writes go to your home folder, the temp folder and, on Windows, the home folders of your WSL distributions; the [safety rules](#safety) apply as everywhere.
- **Your key shows in plain text** in Claude Desktop's extension settings panel (a Claude Desktop bug); it is stored in the system's credential store.
- **Updates:** install the new `.mcpb` file; extensions shared this way do not update themselves.
- macOS is built the same way as Windows but has not been tried in Claude Desktop yet.

## The tool

`delegate_to_nemotron(task, file_paths, reasoning_effort, output_path, edit_path, quote)`

| Parameter | |
|---|---|
| `task` | What to do and what to return. Ask for short answers: a summary, `path:start-end` locations, or code. |
| `file_paths` | Files, folders (recursive) or globs (`/project/src/**/*.py`). Folders and globs skip hidden folders, `node_modules`, `vendor`, `dist`, `build`, lockfiles, binaries and files over 400 KB. Lines are numbered, so the model can cite locations. |
| `reasoning_effort` | `none` for plain reading, `medium` for analysis, `high` for code. |
| `output_path` | Writes the answer (one whole file) to disk. Returns a one-line receipt. |
| `edit_path` | Edits an existing file through `SEARCH/REPLACE` blocks anchored on its text, applied by the server, all or nothing. Better than `output_path` for large files. |
| `quote` | Adds, under an answer, the real text of each `path:start-end` it cites, copied from the files and not from the model. Claude does not have to read them again. Ranges that would push the answer past its size limit are named instead. |

What the server checks for you:

- **Citations.** Each `path:line` in an answer is checked against the files sent. Invented paths, files that exist but were not sent, lines past the end of a file, functions attributed to the wrong file and `npm`/`pnpm`/`yarn`/`bun` scripts missing from `package.json` are listed under the answer.
- **Writes.** A truncated or empty answer is never written. A whole-file answer that would shrink a file by more than 40 % goes to `<file>.nemotron` instead. Edit blocks apply all or nothing, and they still match when the model retyped curly quotes or shifted the indentation. An existing file that is not valid UTF-8 is refused before the model is called: rewriting it would lose characters. In an answer such a file is still sent, and the answer names it.
- **After writing.** The syntax is checked: JS/TS through `node --check`, Python, JSON. Removed comments are reported, and a comment header dropped from a whole file is put back.

## Safety

**What never leaves your machine.** These files are refused even when Claude names them explicitly:
- `.env*` and `*.env` files (except `.env.example`, `.sample`, `.template` and `.dist`);
- keys and certificates (`*.pem`, `*.key`, `*.p12`, `*.ppk`, `id_*`), Terraform state and variables;
- credential files (`.netrc`, `.npmrc`, `.pypirc`, `.git-credentials`, `.my.cnf`, `.vault-token`, `credentials.*`, `secrets.*`, `wp-config.php`), data files with `secret` or `credentials` as a word in their name (`prod-secrets.yaml`, `client_secret_123.json`) and Google service account keys;
- shell profiles and histories (`.bashrc`, `.zshrc`, `.bash_history`…);
- `~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.azure`, `~/.kube`, `~/.docker`, `~/.config/gh`, `~/.config/gcloud`, browser profiles (also under `AppData` and `~/Library`), `~/.claude.json` and Claude's credentials;
- Claude Desktop's folders (`%APPDATA%\Claude`, `~/Library/Application Support/Claude`, `~/.config/Claude`): `claude_desktop_config.json` holds the keys of other MCP servers;
- Claude Code's own records (`~/.claude/projects`, `history.jsonl`, `file-history`, `paste-cache`, `shell-snapshots`…): they keep everything Claude has read, including the files above;
- this server's own key file, wherever `NEMOTRON_MCP_KEY_FILE` puts it;
- any file that contains a private key or a token in a known format (AWS, GitHub, GitLab, Slack, Stripe, Google, NVIDIA, Anthropic, OpenAI, npm), whatever its name. The answer says which file and which line.

A password written in clear text in an ordinary file is **not** recognized.

**WSL.** On Windows, a file reached through `\\wsl.localhost\<distro>\…` or `\\wsl$\…` gets the same rules, relative to its WSL home (`~/.ssh`, `~/.claude`, hidden folders…). The other way round, from WSL, `/mnt/c/Users/<name>` gets the rules of a Windows home (`AppData`, Claude Desktop's folders…).

Add your own folders with `NEMOTRON_MCP_BLOCKED_PATHS`. Nothing can be unblocked by configuration. The full list is in [src/nemotron_mcp/policy.py](src/nemotron_mcp/policy.py).

**Where it writes.** Only inside the write roots (your home folder and the temp folder by default; `NEMOTRON_MCP_WRITE_ROOTS` to narrow them). Never into a blocked file or a `.git` folder. Never into a hidden file or folder at the top of your home (`~/.bashrc`, `~/.claude/…`), nor into `AppData` or `~/Library` (startup programs, login agents), unless you name that folder as a write root. On Windows, with the default roots, the home folder of a WSL distribution is a write root too. Folder walks skip the same folders.

**Writes skip Claude Code's Edit prompts.** The server writes files itself, so Claude Code's permission prompts for its Write and Edit tools do not apply. Claude Code asks before each call of the MCP tool, unless you allow it. If you allow it, set `NEMOTRON_MCP_WRITE_ROOTS` to your projects folder, and review changes with `git diff`.

**Logs hold no content.** Each call adds one line to `~/.local/state/nemotron-mcp/calls.jsonl`, readable only by you. A line holds sizes, token counts, duration and errors. The task text and file contents are never logged.

## Privacy and terms

The author collects nothing: see the [privacy policy](PRIVACY.md).

Every file you delegate is sent to the model provider. With the default endpoint, that is NVIDIA's **API trial**. Its terms of service (linked from the [model page](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b), read in December 2026) say, among other things:

- §1.2 and §1.4: the trial is for "limited trial purposes only", "internal testing and evaluation purposes, not in production";
- §3.3 (iv): NVIDIA collects "User Content and Generated Content to improve NVIDIA products and services, including AI models".

The author paid nothing beyond creating a key, but read the current terms yourself. **Do not delegate code you may not share with NVIDIA.** For confidential or production work, point the server at a paid endpoint or at your own deployment of the model (`NEMOTRON_MCP_BASE_URL`, `NEMOTRON_MCP_MODEL`). The model weights are published under their own license (OpenMDW-1.1).

## Configuration

All settings are environment variables. Pass them with `claude mcp add -e NAME=value …` or set them in your shell.

| Variable | Default | |
|---|---|---|
| `NVIDIA_API_KEY` or `NEMOTRON_MCP_API_KEY` | none | The API key. If unset, read from the key file. The plugin passes its own as `CLAUDE_PLUGIN_OPTION_NVIDIA_API_KEY`. |
| `NEMOTRON_MCP_KEY_FILE` | `~/.config/nemotron-mcp/env` | A file with `NVIDIA_API_KEY=…`. Re-read on every call. |
| `NEMOTRON_MCP_BASE_URL` | `https://integrate.api.nvidia.com/v1` | Any OpenAI-compatible endpoint. |
| `NEMOTRON_MCP_MODEL` | `nvidia/nemotron-3.5-super-vl-120b-a12b` | The model name at that endpoint. |
| `NEMOTRON_MCP_WRITE_ROOTS` | home and temp folders | Where writes are allowed (separated by `:`). |
| `NEMOTRON_MCP_BLOCKED_PATHS` | none | More folders or files never sent (separated by `:`). The plugin adds its own through `CLAUDE_PLUGIN_OPTION_BLOCKED_PATHS`. |
| `NEMOTRON_MCP_MAX_INPUT_CHARS` | `2500000` | Characters of files sent per call (≈ 700k tokens). Lower it for smaller models. |
| `NEMOTRON_MCP_MAX_RETURN_CHARS` | `12000` | Longer answers go to a file in `~/.cache/nemotron-mcp`. Its `answer-*.md` files older than 30 days are deleted when a new one is saved. |
| `NEMOTRON_MCP_TIMEOUT` | `900` | Seconds before a call gives up, its retry included. |
| `NEMOTRON_MCP_LOG` | `~/.local/state/nemotron-mcp/calls.jsonl` | `off` to disable. |
| `NEMOTRON_MCP_READ_LINE_LIMIT` | `400` | Threshold of the read hook. |

`reasoning_effort` is NVIDIA's extension. If another provider rejects it, the server asks again without it.

## Measure it yourself

```sh
nemotron-mcp stats          # by week and by mode: tokens kept out of Claude's context, failures, time
nemotron-mcp stats --json
```

A failed or refused call counts as a cost, never as a saving.

## Limitations

- **It is slow.** 38 s per call at the median in the author's use, sometimes several minutes. It suits big reads, not quick lookups.
- **The trial endpoint can go down.** From December 19 to 21, 2026, it refused every call the author made. The server then says so, and Claude does the work itself.
- **The other model makes mistakes.** The citation check catches some of them, not all. Claude stays responsible for verifying, and for decisions: architecture, debugging, security, review.
- **Estimates.** The "tokens kept out" figure counts characters and divides by 4. It is an upper bound: it assumes Claude would have read every file in full.
- **Used daily on Linux only.** The tests also run on macOS and Windows in CI.

## Uninstall

```sh
claude mcp remove nemotron
uv tool uninstall nemotron-mcp
rm -r ~/.config/nemotron-mcp ~/.local/state/nemotron-mcp ~/.cache/nemotron-mcp
```

Remove the hook from `~/.claude/settings.json` and the delegation section from your `CLAUDE.md` if you added them.

## FAQ

**Why not a Claude subagent?** A subagent also runs on Claude and counts toward your Claude usage. Here the reading is done by another provider's model.

**Does it work outside Claude Code?** The server works with any MCP client. The read hook and the `CLAUDE.md` example are specific to Claude Code.

**Is this affiliated with NVIDIA or Anthropic?** No. NVIDIA and Nemotron are trademarks of NVIDIA Corporation; Claude is a trademark of Anthropic. This is an independent project.

## Contributing

Bug reports and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). To report a security issue, see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Matthieu Rivière
