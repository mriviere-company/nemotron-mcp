# Claude Desktop extension — design

## Intent

`nemotron-mcp` installs today through a terminal (`uv tool install`, then `nemotron-mcp setup`). The goal is that someone who never opens a terminal can install it in Claude Desktop with a double-click, be asked for their NVIDIA key at install with the link to get one, and never edit a file. The author's own Claude Desktop is the Windows (Microsoft Store / MSIX) build, so the extension must work on Windows, and on macOS where most other Desktop users are.

## Goals

- A `.mcpb` file, attached to each GitHub Release, that installs the server in Claude Desktop on Windows and macOS.
- At install, Claude Desktop asks for the NVIDIA key (required, stored as a sensitive value) with the key page link, and optionally extra paths never to send.
- The server and its test suite run on Windows: CI gains `windows-latest` on Python 3.10–3.13 and stays green on all platforms.
- The policy also refuses Claude Desktop's own configuration folders, which hold the keys of other extensions.

## Non-goals

- Linux in the extension's `compatibility.platforms`: Claude Desktop for Linux is a beta and extension support there is unconfirmed. Add it after a real test.
- Anthropic's extension directory: it no longer accepts `.mcpb` submissions.
- Automatic updates, a PyPI release, an icon, signing the bundle.
- Changing how Claude Code users install (`setup` stays the terminal path).

## Anti-goals

- The key ending up anywhere but Claude Desktop's sensitive storage: never in the bundle, the repo, the log or a file the extension writes.
- A release whose `.mcpb` was never installed in a real Claude Desktop.
- Loosening the policy to make Windows tests pass.

## Constraints (from the MCPB research, mcpb CLI 2.1.2, repo commit d66d732)

- Claude Desktop ships no Python. `server.type: "uv"` (manifest_version `"0.4"`) makes Desktop fetch uv if missing, then `uv run` installs Python and the locked dependencies on first launch (network needed, slow once). The bundle must contain `pyproject.toml` and must not contain `server/lib` or `.venv`.
- The strict 0.4 schema requires `mcp_config` even for `uv`; `mcpb init` cannot write a 0.4 manifest, so it is written by hand.
- `user_config` fields need `title` and `description`. An optional field without a value may be left as the literal `${user_config.x}`: give it `"default": ""` (the server treats `""` as unset). A multi-select `directory` cannot feed an env string, so blocked paths are one `string` field.
- In `mcp_config`, only `${__dirname}`, `${pathSeparator}`/`${/}` and `${user_config.*}` are safe (unreleased validation rejects others).
- Known Desktop bugs we cannot fix: the settings panel shows sensitive values in plain text (mcpb #244); `$` in a value is mangled (#258); a Windows race while `uv run` installs (claude-code #38266); MSIX path virtualization breaking external processes (claude-code #47977, reported for `python` type).
- Tool-call timeout in Desktop is unconfirmed (TS SDK default 60 s, one report of ~4 min); Nemotron calls can take minutes.
- In Desktop chat, Claude only has local paths the user types or another extension (Filesystem) supplies; chat attachments are not on disk.

## Approaches

1. **`uv` type (chosen).** One small bundle for every OS and architecture; uv resolves the right wheels on the user's machine. Costs: first launch needs network, and we depend on Desktop's uv handling, which had real bugs in 2026.
2. **`binary` type (PyInstaller/Nuitka).** Offline, no Python. Costs: one build per OS and architecture (4–6 files users must choose between), large files, macOS signing and notarization. Kept as the fallback if `uv` fails in the acceptance test.
3. **`python` type.** Not viable: needs the user's own Python at the exact minor version, and compiled wheels (pydantic-core) cannot be bundled portably.

A Node.js rewrite was dismissed: it throws away a tested codebase for an install path.

## Design

### Windows support

- Add `windows-latest` to the CI matrix (same Python versions, with Node 22 and git as on the others).
- Fix what fails. Expected areas, to confirm on CI rather than guess: tests that set only `HOME` (Windows uses `USERPROFILE`), text written without `encoding="utf-8"`, POSIX-only paths in tests (`/etc/...`), symlink and file-mode tests (skip on Windows with a reason), path separators in `checks.py` citations and in `collect.py` globs (the model will see and cite `C:\...` paths).
- `setup`'s "make a kept key file private" step only runs on POSIX: on Windows `chmod` only toggles read-only, so it would claim a change it did not make.
- `pyproject.toml` gains the `Operating System :: Microsoft :: Windows` classifier.

### Policy

- `blocked()` also refuses Claude Desktop's configuration folder on every OS: `%APPDATA%\Claude` (Windows), `~/Library/Application Support/Claude` (macOS), `$XDG_CONFIG_HOME/Claude` or `~/.config/Claude` (Linux), and the MSIX location `%LOCALAPPDATA%\Packages\Claude_*\LocalCache\Roaming\Claude`. They hold `claude_desktop_config.json` (env of every MCP server) and extension settings. Test per OS layout, using the fake home.
- Path comparisons on Windows are case-insensitive through `WindowsPath`; name rules already lowercase. A test pins `C:\...\SECRETS.JSON`-style names on Windows.
- **`AppData` and `~/Library` are treated like hidden home folders** (my call, builder check): today the policy assumes Linux dot-folders, so on Windows and macOS a folder walk of the home enters `AppData`/`Library`, and `output_path` could write to `AppData\...\Startup` or `~/Library/LaunchAgents`, which run code at login. So: folder and glob walks skip the home's `AppData` (Windows) and `Library` (macOS) like dot-folders; `writable()` refuses anything under them like the home's top-level dot-folders; and `blocked()` refuses, when named explicitly, the Windows and macOS equivalents of each `BLOCKED_HOME_DIRS` entry (gh, gcloud, browser profiles, keychains, cookies…) plus the Claude folders above. An explicitly named file elsewhere in them (an iCloud Drive document) can still be sent, as a named file in `~/.something` can on Linux.
- **WSL homes get the same rules as the home** (author's decision): a Windows-side server reaches WSL files as `\\wsl.localhost\<distro>\...` or `\\wsl$\<distro>\...`, where none of the home rules apply. For such a path, its WSL home is `<distro root>\home\<user>` (or `\root`), and every home rule applies relative to it: hidden folders skipped by walks and refused for writes, `BLOCKED_HOME_DIRS`/`BLOCKED_HOME_FILES`, `~/.claude`, `~/.config/nemotron-mcp`. A WSL home is also a default write root, so `edit_path` works on WSL projects (clear reason: the author's projects live there; a test pins it). The logic works on path parts, so it is tested on every OS with `PureWindowsPath`. Business folders are not known to the policy: they go in the `blocked_paths` field (the author gets the exact value to paste, e.g. `\\wsl.localhost\Ubuntu\home\edr\founder;...`).

### The extension

- `mcpb/manifest.json` in the repo: manifest_version `"0.4"`, `name` `nemotron-mcp`, `display_name` `Nemotron MCP`, version equal to the package version, `author.name` from `pyproject.toml`, repository, MIT, `privacy_policies` with NVIDIA's privacy policy, `compatibility.platforms` `["darwin", "win32"]`, `runtimes.python` `">=3.10"`, one `tools` entry `delegate_to_nemotron`.
- `server`: `type` `uv`, `entry_point` `src/nemotron_mcp/__main__.py`, `mcp_config` `uv run --directory ${__dirname} --no-dev --frozen nemotron-mcp serve`, env `NVIDIA_API_KEY=${user_config.nvidia_api_key}` and `NEMOTRON_MCP_BLOCKED_PATHS=${user_config.blocked_paths}`.
- `user_config`:
  - `nvidia_api_key`: string, sensitive, required. Description: starts with `nvapi-`, get one free at the key page (sign in, then Get API Key), files you pass are sent to NVIDIA.
  - `blocked_paths`: string, optional, `"default": ""`. Description: extra files or folders never sent, separated by `;` on Windows and `:` on macOS.
- Write roots stay the defaults (home, temp, and WSL homes), with the new `AppData`/`Library` protection; no field for them (my call, builder check): Desktop asks the user before each tool call by default, and the defaults match Claude Code's. The README says so.
- The manifest also sets `NEMOTRON_MCP_MAX_RETURN_CHARS=30000` (my call, builder check): in Desktop, Claude usually cannot open the overflow file an answer is cut to, so answers are cut later. No new environment variable and no "Desktop mode": the server is identical (the no-key error cannot show, since the key is required).
- `long_description` (markdown): the key page as a link, the privacy warning, that Claude needs full paths (type them, or use the Filesystem extension), and that the first launch downloads Python and takes a while.
- The bundle holds exactly `manifest.json`, `pyproject.toml`, `uv.lock`, `src/`, `LICENSE`, `README.md`. Built by `scripts/build_mcpb.py` (stdlib only): stage those files in a temporary folder, then run `npx -y @anthropic-ai/mcpb@2.1.2 validate` and `pack` into `dist/nemotron-mcp-<version>.mcpb`. Works on any OS with Node.
- Tests (no network, no npx): the manifest's version equals `pyproject.toml` and `__init__.__version__`; the env names it sets are read by `config.load` / `config.KEY_VARS`; the tool name matches the server's tool; every `user_config` placeholder used is declared and every optional field has `"default": ""`. The `CLAUDE.md` list of strings that must change together gains the manifest.

### Release

- `.github/workflows/release.yml`, on a pushed `v*` tag: check the tag equals the manifest and package version, build the `.mcpb`, create a **draft** GitHub Release with the `CHANGELOG.md` section and the file attached (`permissions: contents: write`). The author installs that exact file in Claude Desktop, then publishes the draft by hand (my call, builder check: the tested file is the shipped file).
- CI also builds the `.mcpb` on one Linux job and uploads it as a workflow artifact, so every pull request yields an installable file to test.

### Documentation

- README and README.fr: a "Claude Desktop (no terminal)" section near the quick start: download the `.mcpb` from the latest release, double-click it (or Settings › Extensions › Install), paste the key; the limits (full paths, files go to NVIDIA, slow first launch, key visible in the settings panel); how to update (install the new file).
- CHANGELOG entry; CONTRIBUTING: how to build and test the extension.

## Verification

- CI green on Linux, macOS and Windows, Python 3.10–3.13.
- Acceptance test, by the author, on Windows Claude Desktop (MSIX), with a `.mcpb` built from the branch, before any release:
  1. Double-click installs; the dialog asks for the key with the link; an empty key cannot be saved.
  2. First launch finishes and the tool appears.
  3. In chat: delegate a summary of an absolute path (e.g. the repo's `LICENSE` on the Windows side): an answer comes back.
  4. A blocked file (a `.env`) is refused.
  5. Through WSL: delegate a file under `\\wsl.localhost\Ubuntu\home\edr\...`; a WSL `~/.ssh` or `~/.claude` file is refused; a folder listed in `blocked_paths` is refused; an `edit_path` on a WSL project file is applied.
  6. A long call (a large folder, `reasoning_effort="high"`) to see whether Desktop times out.
- macOS: no machine available. The release notes say macOS is built the same way but untested in Desktop, until someone confirms.

## Left to the builder

- The exact Windows fixes, driven by CI failures.
- The wording of descriptions and README text, within the points above.
- If the acceptance test shows a timeout: whether MCP progress notifications keep Desktop waiting, and if not, documenting the limit.
- If `uv` fails under MSIX: stop and report; switching to the `binary` fallback is a new decision for the author.
- Releasing (tag, version bump to 0.2.0) is the author's decision, asked separately.
