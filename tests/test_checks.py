import json
import shutil
import subprocess

import pytest

from nemotron_mcp.checks import check, footer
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
