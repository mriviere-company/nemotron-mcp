"""Read the files Claude names, here and not in Claude's context, and prepare them for the model."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from nemotron_mcp.policy import Blocklist, find_secret, hidden_home_folder

# Applied to files found through a folder or a glob. An explicit file path always goes through,
# unless it is blocked. Hidden folders (.git, .venv, .idea…) are skipped too.
SKIP_DIRS = {
    "node_modules", "vendor", "var", "dist", "build", "coverage", "target", "__pycache__", "venv",
    "site-packages", "bower_components", "Pods", "DerivedData",
}
SKIP_FILES = {
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "go.sum", "Cargo.lock",
    "poetry.lock", "uv.lock", "composer.lock", "Gemfile.lock",
}
SKIP_SUFFIXES = (
    ".min.js", ".min.css", ".map", ".lock", ".sqlite", ".sqlite3", ".db", ".png", ".jpg", ".jpeg", ".gif",
    ".webp", ".ico", ".pdf", ".zip", ".gz", ".tgz", ".jar", ".so", ".dylib", ".dll", ".exe", ".woff",
    ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".mov", ".wasm", ".pyc", ".class", ".o",
)
GLOB_CHARS = "*?["
MAX_FOUND_FILE_BYTES = 400_000  # a bigger file found through a folder is usually generated or minified
MAX_LISTED = 5                  # files named in a note, which Claude reads
MAX_SCANNED_FILES = 50_000      # stop walking a folder that is clearly too broad (a home directory, /)


@dataclass
class Collected:
    text: str = ""                                   # what the model receives
    notes: list[str] = field(default_factory=list)   # short report for Claude
    raw_chars: int = 0                               # characters read, before numbering
    lines: dict[Path, list[str]] = field(default_factory=dict)  # each sent file, to check citations


def glob_regex(pattern: str) -> re.Pattern[str]:
    """Glob pattern → regex on a relative POSIX path: ** crosses folders, * stays in one."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        elif pattern[i] == "[" and (j := pattern.find("]", i + 2)) != -1:
            body = pattern[i + 1:j]
            out.append("[" + ("^" + body[1:] if body.startswith("!") else body) + "]")
            i = j + 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out))


def _walk(base: Path, blocked: Blocklist) -> Iterator[Path]:
    for root, dirs, files in os.walk(base):
        kept = []
        for d in dirs:
            if d in SKIP_DIRS or d.startswith("."):
                continue
            rp = Path(root, d).resolve()
            # Skip AppData or Library when the walk meets them, not what a walk started inside them finds.
            if not blocked(rp) and hidden_home_folder(rp) != rp:
                kept.append(d)
        dirs[:] = sorted(kept)
        for name in sorted(files):
            yield Path(root, name)


def _skip_reason(f: Path, real: Path, blocked: Blocklist) -> str | None:
    name = f.name.lower()
    if blocked(real):
        return "sensitive"
    if name in {s.lower() for s in SKIP_FILES} or name.endswith(SKIP_SUFFIXES):
        return "generated or binary"
    try:
        if f.stat().st_size > MAX_FOUND_FILE_BYTES:
            return "too big"
        with f.open("rb") as fh:
            if b"\0" in fh.read(8192):
                return "generated or binary"
    except OSError:
        return "unreadable"
    return None


def _read(path: Path) -> tuple[str, bool]:
    """(text, whether the file is valid UTF-8). Bytes that are not UTF-8 are left out, and the caller
    says so."""
    try:
        return path.read_text(encoding="utf-8"), True
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="ignore"), False


def expand(p: Path, raw: str, skipped: dict[str, int], blocked: Blocklist) -> list[tuple[Path, Path]]:
    """A folder or a glob pattern → text files, without dependencies, binaries or sensitive files, each
    with its resolved path."""
    base, regex = p, None
    if any(c in raw for c in GLOB_CHARS):
        parts = p.parts
        n = next(i for i, part in enumerate(parts) if any(c in part for c in GLOB_CHARS))
        base = Path(*parts[:n]) if n else Path(".")
        regex = glob_regex("/".join(parts[n:]))
    found: list[tuple[Path, Path]] = []
    for scanned, f in enumerate(_walk(base, blocked), 1):
        if scanned > MAX_SCANNED_FILES:
            skipped[f"scan stopped after {MAX_SCANNED_FILES:,} files (narrow the path)"] = 0
            break
        if regex and not regex.fullmatch(f.relative_to(base).as_posix()):
            continue
        real = f.resolve()
        reason = _skip_reason(f, real, blocked)
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
        else:
            found.append((f, real))
    return found


def collect(file_paths: list[str] | None, numbered: bool, max_chars: int,
            extra: tuple[Path, ...] = ()) -> Collected:
    """Read the requested files. Numbered lines let the model cite path:start-end."""
    out = Collected()
    blocked = Blocklist(extra)  # once for this call, never kept: HOME and the environment change
    chunks: list[str] = []
    skipped: dict[str, int] = {}
    secrets: list[str] = []
    not_utf8: list[str] = []
    seen: set[Path] = set()  # a file named twice, or named and found in a folder, is sent once
    sent = size = over_budget = 0
    for raw in file_paths or []:
        p = Path(raw).expanduser()
        if any(c in raw for c in GLOB_CHARS) or p.is_dir():
            paths = expand(p, raw, skipped, blocked)
            if not paths:
                out.notes.append(f"no file kept: {raw}")
        elif blocked(real := p.resolve()):
            chunks.append(f"\n--- REFUSED (sensitive file): {raw} ---\n")
            out.notes.append(f"refused (sensitive): {raw}")
            continue
        else:
            paths = [(p, real)]
        for path, real in paths:
            if real in seen:
                continue
            seen.add(real)
            try:
                text, utf8 = _read(path)
            except OSError as e:
                chunks.append(f"\n--- READ ERROR {path}: {e} ---\n")
                out.notes.append(f"read error: {path}")
                continue
            lines = text.splitlines()
            body = "\n".join(f"{i}\t{line}" for i, line in enumerate(lines, 1)) if numbered else text
            if size + len(body) > max_chars:
                over_budget += 1
                continue
            # A UTF-16 file read as UTF-8 has a NUL between characters, which hides a token from the check.
            if found := find_secret(text) or ("\0" in text and find_secret(text.replace("\0", ""))):
                chunks.append(f"\n--- REFUSED (contains a secret): {path} ---\n")
                secrets.append(f"{path}:{found[0]} ({found[1]})")
                continue
            chunks.append(f"\n--- FILE: {path} ---\n{body}\n")
            out.lines[real] = lines
            size += len(body)
            out.raw_chars += len(text)
            sent += 1
            if not utf8:
                not_utf8.append(str(path))
    if skipped:
        out.notes.append("skipped: " + ", ".join(f"{n} {r}" if n else r for r, n in skipped.items()))
    if secrets:
        more = f" and {len(secrets) - MAX_LISTED} more" if len(secrets) > MAX_LISTED else ""
        out.notes.append(f"not sent, contains a secret (read it yourself): "
                         f"{', '.join(secrets[:MAX_LISTED])}{more}")
    if not_utf8:
        more = f" and {len(not_utf8) - MAX_LISTED} more" if len(not_utf8) > MAX_LISTED else ""
        out.notes.append(f"{len(not_utf8)} file(s) not valid UTF-8, sent without the bytes that are not: "
                         f"{', '.join(not_utf8[:MAX_LISTED])}{more}")
    if over_budget:
        out.notes.append(f"{over_budget} file(s) not sent, {max_chars:,}-character budget reached")
    if file_paths:
        out.notes.insert(0, f"{sent} file(s), {out.raw_chars / 1000:.0f}k characters")
    out.text = "".join(chunks)
    return out
