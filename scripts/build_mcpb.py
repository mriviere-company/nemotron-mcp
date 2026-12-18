"""Build the Claude Desktop extension (dist/nemotron-mcp-<version>.mcpb).

    uv run python scripts/build_mcpb.py [--tag vX.Y.Z] [--out dist] [--notes notes.md]

Stdlib only. Needs Node (npx) for the official mcpb CLI, which validates the manifest and packs the bundle.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MCPB = "@anthropic-ai/mcpb@2.1.2"
ROOT = Path(__file__).resolve().parent.parent
BUNDLE_FILES = ("pyproject.toml", "uv.lock", "LICENSE", "README.md")


def version(repo: Path) -> str:
    """The version shared by the manifest, pyproject.toml and the package; exits if they disagree."""
    manifest = json.loads((repo / "mcpb" / "manifest.json").read_text(encoding="utf-8"))
    init = repo / "src" / "nemotron_mcp" / "__init__.py"
    found = {
        "mcpb/manifest.json": manifest["version"],
        "pyproject.toml": _match(r'(?m)^version = "([^"]+)"', repo / "pyproject.toml"),
        "src/nemotron_mcp/__init__.py": _match(r'__version__ = "([^"]+)"', init),
    }
    if len(set(found.values())) != 1:
        raise SystemExit("Versions disagree: " + ", ".join(f"{k} {v}" for k, v in found.items()))
    return next(iter(found.values()))


def _match(pattern: str, path: Path) -> str:
    m = re.search(pattern, path.read_text(encoding="utf-8"))
    if not m:
        raise SystemExit(f"No version in {path}")
    return m.group(1)


def check_tag(repo: Path, tag: str) -> str:
    ver = version(repo)
    if tag != f"v{ver}":
        raise SystemExit(f"Tag {tag} does not match version {ver}: expected v{ver}.")
    return ver


def stage(repo: Path, dest: Path) -> None:
    """Copy exactly what the bundle needs: the manifest, the project files and the package sources."""
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(repo / "mcpb" / "manifest.json", dest / "manifest.json")
    for name in BUNDLE_FILES:
        shutil.copy2(repo / name, dest / name)
    shutil.copytree(repo / "src", dest / "src", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def changelog_section(repo: Path, ver: str) -> str:
    """The CHANGELOG.md text under `## [ver]`, up to the next `## ` heading."""
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"(?ms)^## \[{re.escape(ver)}\][^\n]*\n(.*?)(?=^## |\Z)", text)
    if not m or not m.group(1).strip():
        raise SystemExit(f"No CHANGELOG.md section for {ver}.")
    return m.group(1).strip()


def _npx(*args: str) -> None:
    npx = shutil.which("npx")
    if not npx:
        raise SystemExit("npx not found: install Node.js 18 or later.")
    subprocess.run([npx, "-y", MCPB, *args], check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Claude Desktop extension.")
    parser.add_argument("--tag", help="release tag; must be v<version>")
    parser.add_argument("--out", default="dist", help="output folder (default: dist)")
    parser.add_argument("--notes", help="also write this version's CHANGELOG section to this file")
    args = parser.parse_args(argv)
    ver = check_tag(ROOT, args.tag) if args.tag else version(ROOT)
    if args.notes:
        notes = Path(args.notes)
        notes.parent.mkdir(parents=True, exist_ok=True)
        notes.write_text(changelog_section(ROOT, ver) + "\n", encoding="utf-8")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"nemotron-mcp-{ver}.mcpb"
    with tempfile.TemporaryDirectory(prefix="nemotron-mcpb-") as d:
        staged = Path(d) / "nemotron-mcp"
        stage(ROOT, staged)
        _npx("validate", str(staged / "manifest.json"))
        _npx("pack", str(staged), str(target))
    print(f"Built {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
