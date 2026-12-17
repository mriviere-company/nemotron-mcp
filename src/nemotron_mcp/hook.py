"""`nemotron-mcp read-hook`: a Claude Code PreToolUse hook for the Read tool.

It refuses a full Read of a large text file, so that Claude delegates the reading or reads a targeted
range instead. A Read with an explicit offset or limit always goes through, and so does any file the
server would refuse to send (Claude must be able to read it itself). On any doubt or error, it lets the
Read through. No third-party imports: it runs on every Read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from nemotron_mcp import config
from nemotron_mcp.policy import blocked

PASS_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".ipynb")


def count_lines(path: Path, stop: int) -> int:
    """Count lines until past `stop`; -1 for a binary file."""
    with path.open("rb") as f:
        chunk = f.read(8192)
        if b"\0" in chunk:
            return -1
        n = chunk.count(b"\n")
        while n <= stop and (chunk := f.read(1 << 20)):
            n += chunk.count(b"\n")
    return n


def decide(payload: dict, settings: config.Settings) -> dict | None:
    tool_input = payload.get("tool_input") or {}
    if tool_input.get("offset") is not None or tool_input.get("limit") is not None:
        return None
    raw = tool_input.get("file_path")
    if not raw:
        return None
    path = Path(raw).expanduser()
    if path.suffix.lower() in PASS_SUFFIXES or not path.is_file():
        return None
    if blocked(path.resolve(), settings.extra_blocked):
        return None
    limit = settings.read_line_limit
    if count_lines(path, limit) <= limit:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"{path} has more than {limit} lines: do not read it whole. Delegate to "
                "delegate_to_nemotron (a summary, or path:start-end locations, then a targeted Read), or "
                "read a range with offset/limit. If you need the whole file (security review, tricky "
                "debugging), Read it again with an explicit limit."
            ),
        }
    }


def main() -> int:
    try:
        out = decide(json.load(sys.stdin), config.load())
    except Exception:  # noqa: BLE001 - a hook must never block work because of its own bug
        return 0
    if out:
        print(json.dumps(out, ensure_ascii=False))
    return 0
