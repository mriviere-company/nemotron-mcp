"""Copy the package into plugin/, the folder Claude Code installs, and refresh its lockfile.

    uv run python scripts/sync_plugin.py

Users get only the plugin folder, without links to the rest of the repository, so it needs its own copy.
Never edit plugin/nemotron_mcp by hand: tests/test_plugin.py fails when it differs from src/.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Without Python 3.10, uv.lock stays under the 256 KiB the plugin directory accepts without a review.
PYTHON = 'requires-python = ">=3.11"'


def project_file(repo: Path) -> str:
    """plugin/pyproject.toml: same version and dependencies, without the tables the directory refuses."""
    text = (repo / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'(?m)^version = .*$', text).group(0)
    dependencies = re.search(r"(?ms)^dependencies = \[.*?^\]$", text).group(0)
    return f'[project]\nname = "nemotron-mcp-plugin"\n{version}\n{PYTHON}\n{dependencies}\n'


def main() -> None:
    plugin = ROOT / "plugin"
    package = plugin / "nemotron_mcp"
    if package.exists():
        shutil.rmtree(package)
    shutil.copytree(ROOT / "src" / "nemotron_mcp", package, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "LICENSE", plugin / "LICENSE")
    (plugin / "pyproject.toml").write_text(project_file(ROOT), encoding="utf-8", newline="\n")
    subprocess.run(["uv", "lock", "--directory", str(plugin)], check=True)


if __name__ == "__main__":
    main()
