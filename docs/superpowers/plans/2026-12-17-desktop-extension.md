# Claude Desktop Extension Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship nemotron-mcp as a Claude Desktop `.mcpb` extension for Windows and macOS, with a server and policy that hold on Windows and through WSL paths.

**Architecture:** CI gains Windows and the server is fixed until green. `policy.py` learns the Desktop config folders, treats `AppData`/`Library` like hidden home folders, and applies home rules to WSL homes, using pure path logic tested on every OS with `PureWindowsPath`. A hand-written 0.4 manifest (`server.type: "uv"`) plus a stdlib build script produce the bundle; CI uploads it per push and a tag builds a draft release.

**Tech Stack:** Python 3.10–3.13, pytest, ruff, uv, GitHub Actions (ubuntu, macos, windows), Node 22, `@anthropic-ai/mcpb@2.1.2` through `npx`.

**Spec:** `docs/superpowers/specs/2026-12-17-desktop-extension-design.md`

## Global Constraints

- The policy only gets stricter; a new write location needs a clear reason and a test (CONTRIBUTING).
- `config.py`, `policy.py`, `hook.py` stay free of third-party imports.
- Messages, code and docs in English; `README.fr.md` changed with `README.md`; a CHANGELOG entry under Unreleased.
- No test reaches a real provider or the network (`npx` is never run by pytest).
- Manifest: `manifest_version` `"0.4"`, `server.type` `"uv"`, `mcp_config` `uv run --directory ${__dirname} --no-dev --frozen nemotron-mcp serve`, platforms `["darwin", "win32"]`, mcpb CLI pinned at `2.1.2`.
- The manifest version equals `pyproject.toml` and `nemotron_mcp.__version__` (today `0.1.0`; the bump is the author's call at release).
- In `mcp_config` use only `${__dirname}` and `${user_config.*}`; every optional `user_config` field has `"default": ""`.

## Review Focus

1. `blocked_paths` pasted from Windows Explorer's "Copy as path" arrives quoted (`"\\wsl.localhost\Ubuntu\home\edr\founder"`), possibly with a trailing `;` or spaces: every listed folder must still be blocked. (Task 2: `test_blocked_paths_quoted_or_padded`)
2. An optional field left unsubstituted reaches the server as the literal `${user_config.blocked_paths}`: it must be ignored, not resolved as a relative path. (Task 2: `test_unsubstituted_placeholder_ignored`)
3. WSL path spellings: `\\wsl$\`, `\\WSL.LOCALHOST\ubuntu\`, forward slashes `//wsl.localhost/Ubuntu/...`, and `\root`: all get the home rules. (Task 2: `test_wsl_home_spellings`)
4. On Windows, a differently cased path to a protected folder (`c:\users\x\appdata\roaming\claude\...`) is still refused. (Task 2: `test_case_variants_blocked_on_windows`, Windows-only)
5. The bundle must not carry dev or local files (`.venv`, `__pycache__`, tests, `.env`, the `dist` folder), whatever is lying in the working tree. (Task 3: `test_stage_holds_only_the_bundle_files`)

---

### Task 1: Windows support

**Files:**
- Modify: `.github/workflows/ci.yml`, `tests/conftest.py`, `src/nemotron_mcp/wizard.py` (`_tighten`), `pyproject.toml` (classifier), any file a Windows CI failure points to
- Test: `tests/test_wizard.py`, existing suite on `windows-latest`

**Interfaces:**
- Produces: `wizard.POSIX: bool` (module constant, `os.name == "posix"`); CI matrix `os: [ubuntu-latest, macos-latest, windows-latest]`.

- [ ] **Step 1: Write the failing test**

```python
def test_kept_key_file_left_alone_off_posix(monkeypatch):
    monkeypatch.setattr(wizard, "POSIX", False)
    settings = config.load()
    wizard.save_key(settings.key_file, KEY)
    settings.key_file.chmod(0o644)
    term = FakeTerminal(answers=[""], claude=False)
    setup(term)
    assert mode(settings.key_file) == 0o644 and "readable only by you" not in term.text
```

- [ ] **Step 2: Run it** — `uv run pytest tests/test_wizard.py::test_kept_key_file_left_alone_off_posix -q` → FAIL (`POSIX` missing).
- [ ] **Step 3: Implement** — `POSIX = os.name == "posix"` in `wizard.py`; `_tighten` returns at once when not `POSIX` (on Windows `chmod` only toggles read-only).
- [ ] **Step 4: Run it** → PASS; full suite green on Linux.
- [ ] **Step 5: Windows groundwork** — `conftest.isolated_home` also sets `USERPROFILE` to the fake home (Windows `Path.home()` ignores `HOME`); add `windows-latest` to the CI matrix; add a `uv lock --check` step; add classifier `Operating System :: Microsoft :: Windows`. Commit.
- [ ] **Step 6: RED on Windows** — `git push -u origin feat/desktop-extension`; read the `windows-latest` failures (`gh run view --log-failed`).
- [ ] **Step 7: Fix each failure at its cause.** Rules: tests write and read text with `encoding="utf-8"` (no `PYTHONUTF8` in CI: it would hide server bugs); `subprocess.run(..., text=True)` in `src` gets `encoding="utf-8", errors="replace"`; symlink and file-mode tests get `pytest.mark.skipif(sys.platform == "win32", reason=...)`; POSIX-only literal paths in tests become `tmp_path`-based; real server bugs (separators in `checks.py` citations or `collect.py` globs) get a test reproducing them on every OS where possible. Never relax a policy assertion.
- [ ] **Step 8: GREEN** — push; Expected: all 12 jobs (3 OS × 4 Python) green. Commit per fix group.

### Task 2: Policy for Desktop folders, AppData/Library and WSL homes

**Files:**
- Modify: `src/nemotron_mcp/policy.py`, `src/nemotron_mcp/config.py`, `src/nemotron_mcp/collect.py` (`_walk`), `src/nemotron_mcp/writeback.py` (two `writable` calls)
- Test: `tests/test_policy.py`, `tests/test_collect.py`

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces:
  - `policy.wsl_home(path: PurePath) -> PurePath | None` — for a path whose drive is `\\wsl.localhost\<distro>` or `\\wsl$\<distro>` (case-insensitive), `<drive>\home\<user>` or `<drive>\root`; else `None`. Pure: no filesystem access (listing `\\wsl.localhost` would start WSL).
  - `policy.homes(path: PurePath) -> list[PurePath]` — `[_home()]` plus `wsl_home(path)` when not `None`.
  - `policy.hidden_home_folder(path: PurePath) -> PurePath | None` — the top-level folder of one of `homes(path)` containing `path` if its name starts with `.` or, lowercased, is `appdata` or `library`; else `None`.
  - `policy.writable(path, roots, extra=(), wsl: bool = False) -> bool` — with `wsl=True`, `wsl_home(path)` counts as a write root.
  - `config.Settings.wsl_write_roots: bool` — `True` when `NEMOTRON_MCP_WRITE_ROOTS` is unset or blank.
  - `policy.blocked` and `writable` accept any `PurePath` (tests pass `PureWindowsPath` on Linux and macOS).

- [ ] **Step 1: Write the failing tests** (in `tests/test_policy.py`; `home = isolated_home`)

```python
@pytest.mark.parametrize("rel", [
    "AppData/Roaming/Claude/claude_desktop_config.json",
    "AppData/Local/Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude/claude_desktop_config.json",
    "Library/Application Support/Claude/claude_desktop_config.json",
    ".config/Claude/claude_desktop_config.json",
    "AppData/Roaming/GitHub CLI/hosts.yml", "AppData/Roaming/gcloud/credentials.db",
    "AppData/Roaming/Mozilla/Firefox/Profiles/x/logins.json",
    "AppData/Local/Google/Chrome/User Data/Default/Cookies",
    "AppData/Local/Microsoft/Edge/User Data/Default/Login Data",
    "Library/Application Support/Firefox/Profiles/x/logins.json",
    "Library/Application Support/Microsoft Edge/Default/Cookies",
])
def test_desktop_and_app_data_secrets_blocked(isolated_home, rel):
    assert blocked((isolated_home / rel).resolve())

def test_appdata_env_claude_folder_blocked(isolated_home, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert blocked((tmp_path / "roaming" / "Claude" / "config.json").resolve())

@pytest.mark.parametrize("rel", [
    "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/run.bat",
    "Library/LaunchAgents/evil.plist",
])
def test_no_writes_in_appdata_or_library(isolated_home, rel):
    assert not writable((isolated_home / rel).resolve(), [isolated_home.resolve()])
    assert writable((isolated_home / rel).resolve(), [(isolated_home / rel).parent.resolve()])

W = PureWindowsPath
@pytest.mark.parametrize("p", [
    r"\\wsl.localhost\Ubuntu\home\edr\.ssh\config", r"\\wsl$\Ubuntu\home\edr\.claude\projects\s.jsonl",
    r"\\wsl.localhost\Ubuntu\home\edr\.claude.json", r"\\wsl.localhost\Ubuntu\home\edr\.config\nemotron-mcp\env",
    r"\\WSL.LOCALHOST\ubuntu\home\edr\.config\gh\hosts.yml", "//wsl.localhost/Ubuntu/home/edr/.aws/config",
    r"\\wsl.localhost\Ubuntu\root\.kube\config",
])
def test_wsl_home_spellings(p):
    assert blocked(W(p))

def test_wsl_project_file_sent_and_writable():
    f = W(r"\\wsl.localhost\Ubuntu\home\edr\proj\main.py")
    assert not blocked(f)
    assert writable(f, [W(r"C:\Users\u")], wsl=True)
    assert not writable(f, [W(r"C:\Users\u")], wsl=False)
    assert not writable(W(r"\\wsl.localhost\Ubuntu\home\edr\.config\app.toml"), [], wsl=True)
    assert wsl_home(W(r"C:\Users\u\x.py")) is None

def test_wsl_roots_only_with_default_roots(isolated_home, monkeypatch):
    assert config.load().wsl_write_roots
    monkeypatch.setenv("NEMOTRON_MCP_WRITE_ROOTS", str(isolated_home))
    assert not config.load().wsl_write_roots

def test_blocked_paths_quoted_or_padded(isolated_home, tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    monkeypatch.setenv("NEMOTRON_MCP_BLOCKED_PATHS", f' "{a}" {os.pathsep} {b} {os.pathsep}')
    extra = config.load().extra_blocked
    assert blocked((a / "x.txt").resolve(), extra) and blocked((b / "y.txt").resolve(), extra)

def test_unsubstituted_placeholder_ignored(isolated_home, monkeypatch):
    monkeypatch.setenv("NEMOTRON_MCP_BLOCKED_PATHS", "${user_config.blocked_paths}")
    assert all("user_config" not in str(p) for p in config.load().extra_blocked)

@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths are case-insensitive")
def test_case_variants_blocked_on_windows(isolated_home):
    p = Path(str(isolated_home / "AppData/Roaming/Claude/x.json").lower())
    assert blocked(p.resolve())
```

And in `tests/test_collect.py`:

```python
def test_home_walk_skips_appdata_and_library(isolated_home):
    for rel in ("AppData/Roaming/tool/conf.txt", "Library/LaunchAgents/a.plist", "proj/a.py"):
        (isolated_home / rel).parent.mkdir(parents=True, exist_ok=True)
        (isolated_home / rel).write_text("x = 1\n", encoding="utf-8")
    out = collect([str(isolated_home)], numbered=False, max_chars=1_000_000)
    assert "a.py" in out.text and "conf.txt" not in out.text and "a.plist" not in out.text
```

- [ ] **Step 2: Run them** — `uv run pytest tests/test_policy.py tests/test_collect.py -q` → the new tests FAIL (missing names, unblocked folders).
- [ ] **Step 3: Implement.**
  - `BLOCKED_HOME_DIRS` gains: `AppData/Roaming/Claude`, `AppData/Roaming/GitHub CLI`, `AppData/Roaming/gcloud`, `AppData/Roaming/Mozilla`, `AppData/Local/Google/Chrome/User Data`, `AppData/Local/Microsoft/Edge/User Data`, `AppData/Local/Chromium/User Data`, `Library/Application Support/Claude`, `Library/Application Support/Firefox`, `Library/Application Support/Microsoft Edge`, `.config/Claude`. `BLOCKED_HOME_GLOBS = ("AppData/Local/Packages/Claude_*",)`, matched case-insensitively on the path's parts relative to a home. `blocked_dirs` adds `$XDG_CONFIG_HOME/Claude` and `$APPDATA/Claude` when those are set.
  - `blocked()` applies the home rules (dirs, globs, `BLOCKED_HOME_FILES`, `.claude` records, `.config/nemotron-mcp`) for each of `homes(path)`; for a WSL home, `.claude` means `<wsl home>/.claude` (`CLAUDE_CONFIG_DIR` concerns the local home only).
  - `writable()` uses `hidden_home_folder(path)` in place of the dot-folder check (same exception: a root explicitly inside it), and adds `wsl_home(path)` to the roots when `wsl`.
  - `collect._walk` also prunes folders for which `hidden_home_folder(...)` is not `None`.
  - `writeback` passes `wsl=settings.wsl_write_roots` to both `writable` calls; `config.load` sets `wsl_write_roots`.
  - `config._paths` strips surrounding quotes from each entry and skips entries starting with `${`.
- [ ] **Step 4: Run** — full suite and ruff → PASS.
- [ ] **Step 5: Commit** — `git commit -m "Refuse Claude Desktop's folders, guard AppData and Library, apply home rules to WSL homes"`.

### Task 3: The manifest and the bundle build

**Files:**
- Create: `mcpb/manifest.json`, `scripts/build_mcpb.py`, `tests/test_manifest.py`
- Modify: `CLAUDE.md` (strings that must change together)

**Interfaces:**
- Consumes: env names read by `config.load` and `config.KEY_VARS`; the tool `server.delegate_to_nemotron`.
- Produces (in `scripts/build_mcpb.py`, stdlib only, importable by tests through `importlib.util.spec_from_file_location`):
  - `MCPB = "@anthropic-ai/mcpb@2.1.2"`
  - `version(repo: Path) -> str` — the common version; `SystemExit` naming the files if manifest, `pyproject.toml` and `__init__.py` disagree.
  - `check_tag(repo: Path, tag: str) -> str` — `SystemExit` unless `tag == "v" + version(repo)`.
  - `stage(repo: Path, dest: Path) -> None` — copies `mcpb/manifest.json` as `manifest.json`, `pyproject.toml`, `uv.lock`, `LICENSE`, `README.md`, and `src/` without `__pycache__` or `*.pyc`.
  - `changelog_section(repo: Path, ver: str) -> str` — the text under `## [<ver>]` up to the next `## `; `SystemExit` if missing.
  - `main(argv: list[str] | None = None) -> int` — options `--tag`, `--out` (default `dist`), `--notes FILE` (writes `changelog_section`); stages into a temp folder, runs `npx -y MCPB validate <stage>/manifest.json` then `npx -y MCPB pack <stage> <out>/nemotron-mcp-<ver>.mcpb` (`shutil.which("npx")`, so `npx.cmd` works on Windows).

- [ ] **Step 1: Write the failing tests** — `tests/test_manifest.py`:
  - `test_versions_agree`: `build.version(ROOT) == nemotron_mcp.__version__`.
  - `test_env_names_are_read_by_the_server`: each `mcp_config.env` key is in `config.KEY_VARS` or appears quoted in `inspect.getsource(config)`.
  - `test_tool_is_the_server_tool`: manifest `tools[*].name == ["delegate_to_nemotron"]` and `hasattr(server, "delegate_to_nemotron")`.
  - `test_placeholders_declared_and_optional_fields_default_empty`: every `${user_config.X}` in `mcp_config` is a declared key; every field with `required` false has `default == ""`; `nvidia_api_key` is `sensitive` and `required`; every field has `title` and `description`.
  - `test_manifest_shape`: `manifest_version == "0.4"`, `server.type == "uv"`, `compatibility.platforms == ["darwin", "win32"]`, `"--frozen" in args and "--no-dev" in args`, `env["NEMOTRON_MCP_MAX_RETURN_CHARS"] == "30000"`, `config.KEY_PAGE` in the key field's description.
  - `test_stage_holds_only_the_bundle_files(tmp_path)`: copy the repo's bundle inputs into a fake repo that also has `.venv/x`, `src/nemotron_mcp/__pycache__/a.pyc`, `tests/t.py`, `.env`, `dist/old.mcpb`; after `stage`, the staged file set is exactly `manifest.json`, `pyproject.toml`, `uv.lock`, `LICENSE`, `README.md` and the `src/nemotron_mcp/*.py` files.
  - `test_check_tag`: `check_tag(ROOT, "v" + __version__)` returns the version; `"v9.9.9"` raises `SystemExit`.
  - `test_changelog_section(tmp_path)`: a changelog with `## [0.2.0] - 2026-12-20\n### Added\n- x\n## [0.1.0]` gives `"### Added\n- x"`; a missing version raises `SystemExit`.
- [ ] **Step 2: Run** — `uv run pytest tests/test_manifest.py -q` → FAIL (files missing).
- [ ] **Step 3: Write `mcpb/manifest.json`** per the spec's "The extension" section (start from the research draft `/tmp/claude-1000/s/747703110573/scratchpad/mcpb-research/bundle/manifest.json`: drop `model` and the `NEMOTRON_MCP_MODEL` env, platforms `["darwin", "win32"]`, add `NEMOTRON_MCP_MAX_RETURN_CHARS: "30000"`, `long_description` with the key link, privacy warning, full paths or the Filesystem extension, slow first launch). **Write `scripts/build_mcpb.py`** with the interfaces above.
- [ ] **Step 4: Run** — test file PASS, full suite and ruff PASS (ruff covers `scripts`: run `uv run ruff check src tests scripts`).
- [ ] **Step 5: Build for real** — `uv run python scripts/build_mcpb.py`; Expected: validate passes, `dist/nemotron-mcp-0.1.0.mcpb` exists. Smoke-run it: unzip into a temp folder, start `uv run --directory <dir> --no-dev --frozen nemotron-mcp serve` with a fake `NVIDIA_API_KEY`, send `initialize` then `tools/list` over stdio; Expected: `delegate_to_nemotron` listed, nothing but JSON on stdout.
- [ ] **Step 6: Commit** — CLAUDE.md's "change together" list gains: the manifest's version, env names and tool name (checked by `tests/test_manifest.py`); its commands gain the build command. `git commit -m "Add the Claude Desktop extension manifest and its build"`.

### Task 4: CI artifact and draft release

**Files:**
- Modify: `.github/workflows/ci.yml`
- Create: `.github/workflows/release.yml`

**Interfaces:**
- Consumes: `scripts/build_mcpb.py` options `--tag`, `--out`, `--notes`.

- [ ] **Step 1: CI job `extension`** (ubuntu-latest, Node 22, setup-uv): `uv run python scripts/build_mcpb.py`, then `actions/upload-artifact@v4` with `dist/*.mcpb`, name `nemotron-mcp-extension`. CI ruff step covers `scripts`.
- [ ] **Step 2: `release.yml`** — on `push: tags: ["v*"]`, `permissions: contents: write`; checkout, Node 22, setup-uv; `uv run python scripts/build_mcpb.py --tag "$GITHUB_REF_NAME" --notes notes.md`; `gh release create "$GITHUB_REF_NAME" dist/*.mcpb --draft --title "$GITHUB_REF_NAME" --notes-file notes.md` with `GH_TOKEN: ${{ github.token }}`.
- [ ] **Step 3: Verify** — push; Expected: CI green on all jobs and the `nemotron-mcp-extension` artifact listed on the run (`gh run view --json artifacts`). `release.yml` is not triggered here (no tag); its build command is covered by Step 1 and `test_check_tag`/`test_changelog_section`.
- [ ] **Step 4: Commit** — `git commit -m "Build the extension in CI, draft a release on each tag"`.

### Task 5: Documentation

**Files:**
- Modify: `README.md`, `README.fr.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `CLAUDE.md` (architecture note)

- [ ] **Step 1: README and README.fr** — section "Claude Desktop (no terminal)" right after "Quick start": download the `.mcpb` from the latest release, double-click it (or Settings › Extensions › Install Extension), paste the key from the key page; optional never-sent paths (`;` on Windows), with "Copy as path" allowed; limits: Claude needs full paths (type them, or use the Filesystem extension), files go to NVIDIA, first launch downloads Python and takes a while, the key shows in plain text in Desktop's settings panel (Desktop bug), Desktop asks before each tool call, writes go to the home folder, the temp folder and WSL homes; update = install the new file; macOS untested. Safety section: Claude Desktop's folders, `AppData`/`Library`, WSL homes. Same in French.
- [ ] **Step 2: CHANGELOG** (Unreleased): Added — the extension and its draft-release build; Windows support (CI). Security — Claude Desktop's configuration folders and the Windows/macOS browser and tool secret folders refused; walks skip and writes refuse `AppData`/`Library`; WSL homes get the home rules. Fixed — quoted or padded `NEMOTRON_MCP_BLOCKED_PATHS` entries.
- [ ] **Step 3: CONTRIBUTING** — "Building the extension": `uv run python scripts/build_mcpb.py`, needs Node; install the `.mcpb` in Claude Desktop to test; releases are drafts published after installing their own file. **CLAUDE.md** — one line on home rules applying to WSL homes and `AppData`/`Library` (pure path logic, tested with `PureWindowsPath`).
- [ ] **Step 4: Verify and commit** — `uv run pytest -q` and ruff green; `git commit -m "Document the Claude Desktop extension and Windows support"`.

### After the final review (author)

The acceptance test in the spec's Verification section, on Windows Claude Desktop, with the `.mcpb` built from this branch. Release (version bump, tag) is asked separately.
