import json
import shutil
import subprocess
import sys
from pathlib import Path, PureWindowsPath

import pytest

from nemotron_mcp.checks import check, footer, quotes
from nemotron_mcp.collect import collect

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


@pytest.fixture
def sent(tmp_path):
    repo = tmp_path / "repo"
    (repo / "packages" / "shared" / "src" / "config").mkdir(parents=True)
    (repo / "packages" / "client" / "src").mkdir(parents=True)
    (repo / "package.json").write_text(json.dumps({"scripts": {"classify": "x", "wire-audit": "y"}}), encoding="utf-8")
    config = "\n".join(f"export const C{i} = {i};" for i in range(1, 41)) + "\n"
    (repo / "packages" / "shared" / "src" / "config" / "index.ts").write_text(config, encoding="utf-8")
    (repo / "packages" / "client" / "src" / "renderer.ts").write_text("let x = 1;\n" * 100, encoding="utf-8")
    (repo / "packages" / "client" / "src" / "atlas.ts").write_text("export {};\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    files = [repo / "package.json", repo / "packages/shared/src/config/index.ts",
             repo / "packages/client/src/renderer.ts"]
    return collect([str(f) for f in files], numbered=True, max_chars=1_000_000).lines


@pytest.mark.parametrize("text", [
    "Render: `packages/client/src/renderer.ts:10-20`, `renderer.ts:50`. "
    "Gates: `pnpm classify`, `pnpm install`, `npm run wire-audit`.",
    "`packages/client/src/atlas.ts` (not provided): to review.",
    "neither `shared/src/sim/tutorial.ts`, the file does not exist",
    "```ts\nimport { C1 } from '../config/index.ts';\nimport { x } from './kill-notes.ts';\n```",
])
def test_supported_answers_raise_no_flag(sent, text):
    assert check(text, sent) == []


@pytest.mark.parametrize(("text", "want"), [
    ("Gates: `pnpm classifier-gate`.", "classifier-gate"),
    ("`packages/client/src/renderer.ts:5000-5010`", "lines outside the file"),
    ("See `packages/client/src/atlas.ts:10`.", "was not sent"),
    ("See `packages/shared/src/constants.ts:12`.", "invented path"),
    ("A short spec (`docs/specs/2099-01-01-x.md`) to create.", "proposed for creation"),
])
def test_unsupported_points_are_flagged(sent, text, want):
    flags = check(text, sent)
    assert any(want in f for f in flags), flags


def test_footer():
    assert footer([]) == ""
    assert "[citation check: 2 point(s)" in footer(["a", "b"])


R = "packages/client/src/renderer.ts"
C = "packages/shared/src/config/index.ts"


def test_quotes_copy_the_files_and_merge_ranges(sent):
    out = quotes(f"`{C}:10-12`, then `{C}:12-13` and `config/index.ts:30`; again `{C}:10-12`.", sent, 5000)
    assert f"--- {C}:10-13 ---\n10\texport const C10 = 10;\n" in out and out.count("C11 = 11") == 1
    assert f"--- {C}:28-32 ---" in out  # a single line comes with two lines around it


@pytest.mark.parametrize("text", [
    "no location", f"`{R}`", f"`{R}:90-500`", f"`{R}:0-3`", f"`{R}:20-10`", "`packages/client/src/atlas.ts:1`"])
def test_nothing_is_quoted_without_a_valid_citation(sent, text):
    assert quotes(text, sent, 5000) == "\n\n[quote: the answer cites no usable path:start-end]"


def test_ambiguous_file_is_not_quoted(tmp_path):
    assert "no usable" in quotes("`a.py:1`", {tmp_path / "x/a.py": ["1"], tmp_path / "y/a.py": ["2"]}, 5000)


def test_quotes_stay_within_the_budget(sent):
    out = quotes(f"`{R}:1-100` and `{C}:1-2`", sent, 200)
    assert f"[not quoted, no room left: {R}:1-100]" in out and "C2 = 2" in out and "let x" not in out
    assert quotes(f"`{C}:1-2`", sent, -5).strip() == f"[not quoted, no room left: {C}:1-2]"


def test_long_lines_are_shortened(tmp_path):
    out = quotes("`min.js:1`", {tmp_path / "min.js": ["x" * 9000]}, 1000)
    assert "x" * 300 + "…" in out and len(out) < 400


@pytest.fixture
def two(tmp_path):
    (tmp_path / "config.py").write_text("def config_dir():\n    return 1\n\n\ndef load():\n    return 2\n", encoding="utf-8")
    (tmp_path / "wizard.py").write_text("import x\n\n\ndef save_key(key):\n    x.write(key)\n", encoding="utf-8")
    return collect([str(tmp_path)], numbered=True, max_chars=10_000).lines


@pytest.mark.parametrize("text", [
    "1. **config.py:1** `save_key()` - writes the key",  # seen in a real answer
    "- `wizard.save_key(key)` at config.py:1-2: writes the key",
    "| `save_key` | config.py:1 | writes the key |",
    "config.py:1  save_key (writes the key)",
])
def test_a_function_in_the_wrong_file_is_flagged(two, text):
    flags = check(text, two)
    assert len(flags) == 1 and "`save_key` is not in this file; defined at " in flags[0], flags
    assert flags[0].endswith("wizard.py:4")


@pytest.mark.parametrize("text", [
    "`save_key()` (`wizard.py:4`)",
    "`load()` at config.py:5, then `save_key()` stores it",  # not next to the citation
    "config.py:5. `save_key()` comes later",
    "`load()` is called before `save_key()`; see config.py:5",
    "`unknown_name` at config.py:5",  # defined nowhere: no proof
    "| `load` | config.py:5 | `save_key` runs next |",  # the name before the citation wins
])
def test_a_doubtful_name_is_not_flagged(two, text):
    assert check(text, two) == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX absolute paths")
def test_absolute_paths_are_checked_and_quoted(two, tmp_path):
    config = tmp_path.resolve() / "config.py"
    assert check(f"`{config}:1-2`", two) == []
    assert "lines outside the file" in check(f"`{config}:900`", two)[0]
    assert "invented path" in check(f"`{config.parent}/nope.py:3`", two)[0]
    assert f"--- {config}:1-2 ---\n1\tdef config_dir():" in quotes(f"`{config}:1-2`", two, 1000)
    assert check("GET /api/data.json, then https://example.com/a/b.html", two) == []
    link = tmp_path.parent / "link-to-project"
    link.symlink_to(tmp_path)
    assert check(f"`{link}/config.py:1-2`", two) == []
    (tmp_path / "late.py").write_text("x = 1\n", encoding="utf-8")
    assert "was not sent" in check(f"`{config.parent}/late.py:1`", two)[0]


WIN = {PureWindowsPath(r"C:\project\config.py"): ["a = 1", "b = 2"],
       PureWindowsPath(r"\\wsl.localhost\Ubuntu\home\u\app\main.py"): ["c = 3"],
       PureWindowsPath(r"\\wsl$\Ubuntu\home\u\app\other.py"): ["d = 4"]}


@pytest.fixture
def no_disk(monkeypatch):
    """Windows paths are compared as text here: no test may look for them on disk."""
    monkeypatch.setattr("nemotron_mcp.checks._git_files", lambda sent: [])
    if sys.platform != "win32":
        monkeypatch.setattr("nemotron_mcp.checks._local", lambda cited: None)


@pytest.mark.parametrize(("cited", "text"), [
    (r"C:\project\config.py:1-2", "b = 2"), (r"c:\Project\config.py:1-2", "b = 2"),
    ("C:/project/config.py:1-2", "b = 2"), (r"C:\\project\\config.py:1-2", "b = 2"),
    (r"project\config.py:1-2", "b = 2"), ("config.py:1-2", "b = 2"),
    (r"\\wsl.localhost\Ubuntu\home\u\app\main.py:1", "c = 3"), (r"\\wsl$\Ubuntu\home\u\app\other.py:1", "d = 4"),
])
def test_windows_paths_are_checked_and_quoted(no_disk, cited, text):
    assert check(f"see `{cited}`", WIN) == []
    out = quotes(f"see `{cited}`", WIN, 1000)
    assert text in out and f"--- {cited.split('.py')[0]}.py:" in out


@pytest.mark.parametrize("cited", [
    r"C:\other\config.py:1", r"D:\project\config.py:1", "C:/other/config.py:1", r"other\config.py:1",
    r"\\wsl.localhost\Debian\home\u\app\main.py:1"])
def test_same_file_name_in_another_windows_folder_is_not_accepted(no_disk, cited):
    assert "invented path" in check(f"see `{cited}`", WIN)[0]
    assert "no usable" in quotes(f"see `{cited}`", WIN, 1000)


def test_a_network_share_named_by_the_model_is_never_opened(monkeypatch):
    def touched(self, *a, **k):
        raise AssertionError(f"looked at {self}")

    monkeypatch.setattr("nemotron_mcp.checks._git_files", lambda sent: [])
    monkeypatch.setattr(Path, "is_file", touched)
    monkeypatch.setattr(Path, "resolve", touched)
    assert "invented path" in check(r"see \\attacker\share\x.py:1 and \\\\attacker\\share\\y.py:1", WIN)[0]


@pytest.mark.skipif(sys.platform != "win32", reason="real Windows paths")
def test_real_windows_path(two, tmp_path):
    config = tmp_path.resolve() / "config.py"
    assert "\\" in str(config) and check(f"`{config}:1-2`", two) == []
    assert "def config_dir" in quotes(f"`{config}:1-2`", two, 2000)
    assert "invented path" in check(f"`{config.parent}\\sub\\config.py:1`", two)[0]
