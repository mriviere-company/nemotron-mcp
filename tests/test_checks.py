import json
import shutil
import subprocess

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
