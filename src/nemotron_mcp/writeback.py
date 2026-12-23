"""Write the model's answer to disk: a whole file (output_path) or anchored blocks (edit_path).

Safety rules, in order: never outside the write roots, never a blocked file; a truncated or empty answer
is never written; a whole-file answer that shrinks an existing file by more than 40 % goes next to it,
not over it; anchored blocks apply all or nothing. After writing, the syntax of JS/TS (through Node),
Python and JSON is checked, and lost comments are reported.
"""

from __future__ import annotations

import ast
import difflib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from nemotron_mcp import cancel, edits
from nemotron_mcp.config import Settings
from nemotron_mcp.policy import writable

SHRINK_GUARD = 0.6  # a whole-file answer may not drop more than 40 % of the lines
NODE_SUFFIXES = {".ts": True, ".mts": True, ".cts": True, ".js": False, ".mjs": False, ".cjs": False}
JSONC_NAME_RE = re.compile(r"^(tsconfig|jsconfig)[\w.-]*\.json$|\.jsonc$|^devcontainer\.json$", re.I)
APOS_IN_WORD = re.compile(r"(?<=[^\W\d_])'(?=[^\W\d_])")
HASH_COMMENT_SUFFIXES = {".py", ".sh", ".bash", ".zsh", ".yml", ".yaml", ".toml", ".conf", ".ini", ".rb"}
SLASH_COMMENT_RE = re.compile(r"^\s*(//|/\*|\*)")
HASH_COMMENT_RE = re.compile(r"^\s*#(?!!)")
SIDE_SUFFIX = ".nemotron"
OVERFLOW_DAYS = 30  # answers saved to the overflow folder are deleted after that long


def save_overflow(text: str, settings: Settings) -> Path:
    from datetime import datetime

    cancel.check()
    settings.overflow_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    # A random part in the name: two calls may end at the same instant.
    fd, name = tempfile.mkstemp(prefix=f"answer-{datetime.now():%Y%m%d-%H%M%S}-", suffix=".md",
                                dir=settings.overflow_dir)
    with open(fd, "w", encoding="utf-8") as f:
        f.write(text)
    _forget_old_answers(settings.overflow_dir)
    return Path(name)


def _forget_old_answers(folder: Path) -> None:
    """Delete the answer-*.md files saved here more than OVERFLOW_DAYS ago, and nothing else: no other
    name, no folder, no link. Housekeeping never fails the call."""
    limit = time.time() - OVERFLOW_DAYS * 86_400
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                try:
                    if (entry.name.startswith("answer-") and entry.name.endswith(".md")
                            and entry.is_file(follow_symlinks=False)
                            and entry.stat(follow_symlinks=False).st_mtime < limit):
                        os.unlink(entry.path)
                except OSError:
                    continue
    except OSError:
        pass


def strip_fences(text: str) -> str:
    m = re.fullmatch(r"\s*```[^\n]*\n(.*?)\n?```\s*", text, re.S)
    return m.group(1) if m else text


# --- Syntax -----------------------------------------------------------------------------------------

def _node_error(text: str, suffix: str) -> tuple[int, str] | None:
    node = shutil.which("node")
    if not node:
        return None
    with tempfile.TemporaryDirectory(prefix="nemotron-mcp-check-") as d:
        f = Path(d).resolve() / f"check{suffix}"  # node prints the real path (macOS: /private/var/…)
        f.write_text(text, encoding="utf-8")
        args = [node, "--check", "--no-warnings"]
        if NODE_SUFFIXES[suffix]:
            args.append("--experimental-transform-types")
        try:
            r = subprocess.run(args + [str(f)], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return None
    if r.returncode == 0 or "bad option" in r.stderr:
        return None
    err = r.stderr.replace(str(f), "")
    m = re.search(rf"^(?:.*{re.escape(f.name)})?:(\d+)", err, re.M)
    msg = next((l.strip() for l in err.splitlines() if "Error" in l), err.strip()[:120] or "rejected")
    return (int(m.group(1)) if m else 0), msg[:160]


def _python_error(text: str) -> tuple[int, str] | None:
    try:
        ast.parse(text)
    except SyntaxError as e:
        v = sys.version_info
        return e.lineno or 0, f"{e.msg} (as parsed by Python {v.major}.{v.minor})"
    except ValueError as e:  # null bytes
        return 0, str(e)[:160]
    return None


def _json_error(text: str) -> tuple[int, str] | None:
    try:
        json.loads(text)
    except json.JSONDecodeError as e:
        return e.lineno, e.msg
    return None


def _checker(target: Path) -> Callable[[str], tuple[int, str] | None] | None:
    suffix = target.suffix.lower()
    if suffix in NODE_SUFFIXES:
        return lambda text: _node_error(text, suffix)
    if suffix in (".py", ".pyi"):
        return _python_error
    if suffix == ".json" and not JSONC_NAME_RE.search(target.name):
        return _json_error
    return None


def added_lines(old: str, new: str) -> set[int]:
    """1-based numbers of the lines of `new` that are not in `old` (added or rewritten)."""
    sm = difflib.SequenceMatcher(None, old.split("\n"), new.split("\n"))
    added: set[int] = set()
    for tag, _, _, j1, j2 in sm.get_opcodes():
        if tag in ("replace", "insert"):
            added.update(range(j1 + 1, j2 + 1))
    return added


def syntax_pass(text: str, old: str | None, target: Path) -> tuple[str, list[str]]:
    """Check the syntax of `text`. In JS/TS, a straight apostrophe inside a word that closes a
    single-quoted string on an added line is escaped (\\'), but only if that removes the error on that
    line. Anything else is reported, never fixed. A file that already failed before is not checked."""
    check = _checker(target)
    if check is None or (old is not None and check(old) is not None):
        return text, []
    added = added_lines(old or "", text)
    fixed = 0
    notes: list[str] = []
    for _ in range(40):
        err = check(text)
        if err is None:
            break
        line, msg = err
        lines = text.split("\n")
        if (target.suffix.lower() in NODE_SUFFIXES and 0 < line <= len(lines) and line in added
                and APOS_IN_WORD.search(lines[line - 1])):
            lines[line - 1] = APOS_IN_WORD.sub(r"\\'", lines[line - 1])
            candidate = "\n".join(lines)
            after = check(candidate)
            if after is None or after[0] != line:
                text = candidate
                fixed += 1
                continue
        notes.append(f"SYNTAX ERROR line {line}: {msg}; fix it before anything else")
        break
    if fixed:
        notes.insert(0, f"straight apostrophe escaped as \\' on {fixed} added line(s): it closed a string")
    return text, notes


# --- Comments ---------------------------------------------------------------------------------------

def _is_comment(line: str, suffix: str) -> bool:
    rx = HASH_COMMENT_RE if suffix in HASH_COMMENT_SUFFIXES else SLASH_COMMENT_RE
    return bool(rx.match(line))


def lost_comments(old: str, new: str, suffix: str) -> list[tuple[int, str]]:
    """Comment lines of `old` (over 3 characters) found nowhere in `new`."""
    have = {l.strip() for l in new.splitlines()}
    return [(n, l.strip()) for n, l in enumerate(old.splitlines(), 1)
            if _is_comment(l, suffix) and len(l.strip()) > 3 and l.strip() not in have]


def restore_header(old: str, new: str, suffix: str) -> tuple[str, int]:
    """Put back the comment header of `old` (2 lines or more at the top) if `new` lost all of it and does
    not start with a comment. Returns (text, restored lines)."""
    old_lines = old.split("\n")
    head: list[str] = []
    for l in old_lines:
        if not _is_comment(l, suffix):
            break
        head.append(l)
    if len(head) < 2:
        return new, 0
    first = next((l for l in new.split("\n") if l.strip()), "")
    have = {l.strip() for l in new.split("\n")}
    if _is_comment(first, suffix) or any(len(l.strip()) > 3 and l.strip() in have for l in head):
        return new, 0
    gap = "\n" if len(old_lines) > len(head) and not old_lines[len(head)].strip() else ""
    return "\n".join(head) + "\n" + gap + new, len(head)


def comment_notes(old: str, new: str, suffix: str) -> list[str]:
    lost = lost_comments(old, new, suffix)
    if not lost:
        return []
    n, first = lost[0]
    return [f"{len(lost)} comment line(s) removed or rewritten, including line {n} \"{first[:70]}\": "
            "review them in the diff"]


# --- Writing ----------------------------------------------------------------------------------------

def _read(path: Path) -> tuple[str, str]:
    """(text with \\n line endings, text as it is on disk)"""
    with path.open(encoding="utf-8", newline="") as f:
        raw = f.read()
    return re.sub(r"\r\n?", "\n", raw), raw


def _restore_endings(text: str, raw: str) -> str:
    """Give `text` (\\n line endings) those of `raw`: an unchanged line keeps its own, a new one takes the
    most common."""
    if "\r" not in raw:
        return text
    parts = re.split(r"(\r\n|\r|\n)", raw)
    old_lines, old_ends = parts[::2], parts[1::2]
    common = max(set(old_ends), key=old_ends.count)
    lines = text.split("\n")
    ends = [common] * (len(lines) - 1)
    if len(set(old_ends)) > 1:
        for i, j, n in difflib.SequenceMatcher(None, old_lines, lines, autojunk=False).get_matching_blocks():
            for k in range(n):
                if i + k < len(old_ends) and j + k < len(ends):
                    ends[j + k] = old_ends[i + k]
    return "".join(l + e for l, e in zip(lines, [*ends, ""], strict=True))


# Windows refuses to replace a file that anything holds open, even for an instant: an antivirus, or the
# next call in the queue looking the path up. Elsewhere a refusal is final.
REPLACE_TRIES = 20 if os.name == "nt" else 1


def _create_new(folder: Path, name: str, mode: int) -> tuple[int, Path]:
    """Create a temporary file that did not exist, under a name nobody can plant in advance. O_EXCL
    never opens an existing file and never follows a link."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    for left in reversed(range(10)):
        tmp = folder / f".{name}.{secrets.token_hex(8)}.nemotron-tmp"
        try:
            return os.open(tmp, flags, mode), tmp
        except FileExistsError:
            if not left:
                raise
    raise AssertionError("unreachable")


def _replace_atomically(target: Path, text: str) -> None:
    """Put `text` at `target`, byte for byte, through a new file moved into place: a link at `target`
    is replaced, never written through. An existing file keeps its mode; a new one gets the mode of an
    ordinary create (0666 less the umask, applied by the system)."""
    cancel.check()  # the last moment to give up: from here the write goes to its end
    data = text.encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        found = os.lstat(target)
    except OSError:
        found = None
    keep = stat.S_IMODE(found.st_mode) if found and stat.S_ISREG(found.st_mode) else None
    # The content of a private file is never readable by others, even for a moment.
    fd, tmp = _create_new(target.parent, target.name, 0o666 if keep is None else 0o600)
    try:
        try:
            f = os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)
            raise
        with f:
            f.write(data)
        if keep is not None:
            os.chmod(tmp, keep)
        for left in reversed(range(REPLACE_TRIES)):
            try:
                os.replace(tmp, target)
                break
            except PermissionError:
                if not left:
                    raise
                time.sleep(0.05)
    except BaseException:
        tmp.unlink(missing_ok=True)  # a failed write leaves the folder as it was
        raise


def utf8_refusal(target: Path) -> str:
    """Why an existing `target` cannot be rewritten: read as UTF-8 it would lose characters, and be
    written back in another encoding. Empty when it is valid UTF-8, missing or unreadable."""
    try:
        target.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return f"REFUSED: {target} is not valid UTF-8 and would be damaged; edit it yourself."
    except OSError:
        pass
    return ""


def _refused(target: Path) -> str:
    return (f"REFUSED: writing is not allowed here ({target}). Allowed: inside the write roots "
            "(NEMOTRON_MCP_WRITE_ROOTS), never a sensitive file, a .git folder or a hidden folder at the top "
            "of the home directory.")


def output_target(output_path: str, settings: Settings) -> tuple[Path | None, str]:
    """The file output_path points to, or (None, refusal) when writing there is not allowed."""
    target = Path(output_path).expanduser().resolve()
    if not writable(target, settings.write_roots, settings.extra_blocked, settings.wsl_write_roots):
        return None, _refused(target)
    return target, ""


def write_output(output_path: str, content: str, cut: bool, entry: dict, settings: Settings) -> str:
    target, refusal = output_target(output_path, settings)
    if target is None:
        entry["error"] = "blocked_output"
        return refusal
    if cut or not content.strip():
        entry["error"] = "cut" if cut else "empty"
        draft = f"; draft in {save_overflow(content, settings)}" if content.strip() else ""
        return f"NOT WRITTEN: answer {'cut by the model output limit' if cut else 'empty'}{draft}."
    if content.strip().startswith(edits.MISSING):
        entry["error"] = "missing_fact"
        return f"NOT WRITTEN: the model reports a missing fact: {content.strip()[:600]}"
    text = strip_fences(content)
    if not text.endswith("\n"):
        text += "\n"
    if refusal := utf8_refusal(target):
        entry["error"] = "not_utf8"
        return refusal
    old, raw = _read(target) if target.exists() else (None, "")
    notes: list[str] = []
    if old is not None:
        text = text.replace("\r\n", "\n")
        text, restored = restore_header(old, text, target.suffix)
        if restored:
            notes.append(f"comment header restored ({restored} lines): the answer had dropped it")
    new_lines = text.count("\n")
    note = "created"
    if old is not None:
        old_lines = old.count("\n")
        if old_lines and new_lines < SHRINK_GUARD * old_lines:
            side = target.with_name(target.name + SIDE_SUFFIX)
            _replace_atomically(side, _restore_endings(text, raw))
            entry["error"] = "shrink_guard"
            entry["written_chars"] = len(text)
            return (f"NOT REPLACED: {target} would go from {old_lines} to {new_lines} lines "
                    f"(shortened answer?). Proposal written to {side}.")
        note = f"replaced, {old_lines} → {new_lines} lines"
        notes += comment_notes(old, text, target.suffix)
    text, syntax = syntax_pass(text, old, target)
    notes = syntax + notes
    if any(n.startswith("SYNTAX ERROR") for n in syntax):
        entry["syntax"] = "error"
    _replace_atomically(target, _restore_endings(text, raw))
    entry["written_chars"] = len(text)
    extra = f"; {'; '.join(notes)}" if notes else ""
    return f"Written: {target} ({new_lines} lines, {note}){extra}."


def edit_target(edit_path: str, settings: Settings) -> tuple[Path | None, str]:
    """The file edit_path points to, or (None, refusal): it must exist, and writing there be allowed."""
    target = Path(edit_path).expanduser().resolve()
    if not writable(target, settings.write_roots, settings.extra_blocked, settings.wsl_write_roots):
        return None, _refused(target)
    if not target.is_file():
        return None, (f"REFUSED: edit_path must be an existing file ({target}); "
                      "for a new file use output_path.")
    return target, ""


def write_edits(target: Path, content: str, cut: bool, entry: dict) -> str:
    """Apply the answer's blocks to `target`, all or nothing. On failure the file is untouched and the
    answer goes to <file>.nemotron, to fix the anchor or retry with the error message."""
    side = target.with_name(target.name + SIDE_SUFFIX)
    if refusal := utf8_refusal(target):
        entry["error"] = "not_utf8"
        return refusal
    if cut or not content.strip():
        entry["error"] = "cut" if cut else "empty"
        if content.strip():
            _replace_atomically(side, content)
        why = "cut by the model output limit" if cut else "empty"
        return f"NOT APPLIED: answer {why}{f'; draft in {side}' if content.strip() else ''}."
    original, raw = _read(target)
    try:
        text, count, notes = edits.apply_edits(original, content)
    except edits.EditError as e:
        _replace_atomically(side, content)
        entry["error"] = "edit_failed"
        return f"NOT APPLIED: {e}. Nothing written; answer in {side}."
    text, syntax = syntax_pass(text, original, target)
    notes = syntax + notes + comment_notes(original, text, target.suffix)
    if any(n.startswith("SYNTAX ERROR") for n in syntax):
        entry["syntax"] = "error"
    added = removed = added_chars = 0
    for line in difflib.unified_diff(original.splitlines(), text.splitlines(), lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
            added_chars += len(line)
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    _replace_atomically(target, _restore_endings(text, raw))
    if side.exists():
        side.unlink()  # a proposal from an earlier failed call: out of date
    entry["written_chars"] = added_chars
    entry["edit_blocks"] = count
    extra = f"; {'; '.join(notes)}" if notes else ""
    return (f"Applied: {target}, {count} block(s), +{added} −{removed} lines{extra}. "
            f"Review the diff (git diff -- {target.name}).")
