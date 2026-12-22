"""Apply SEARCH/REPLACE blocks to a file, all or nothing.

Why anchored blocks rather than line ranges: on large files, models give line numbers that are off by
one or two, repeat neighbouring lines, and escape characters. A block anchored on the file's own text,
applied by the server, either lands exactly or fails with a message that says why.
"""

from __future__ import annotations

import difflib
import re

EDIT_BLOCK_RE = re.compile(
    r"^<{5,9} ?SEARCH[^\n]*\n(.*?)^={5,9}[ \t]*\n(.*?)^>{5,9} ?REPLACE[^\n]*$", re.S | re.M
)
ENTITY_RE = re.compile(r"&(?:lt|gt|amp|quot|apos|#39);")
ENTITIES = {"&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'", "&#39;": "'", "&amp;": "&"}
MISSING = "MISSING"

# Models retype curly quotes as straight ones and non-breaking spaces as spaces: an anchor is also
# looked for line by line without that typography or indentation. Found exactly once, it applies, and
# lines the model copied keep the file's exact text.
TYPO = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "“": '"', "”": '"',
                      "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2007": " "})


class EditError(Exception):
    """A block that does not apply: nothing is written."""


def unescape(text: str) -> str:
    return ENTITY_RE.sub(lambda m: ENTITIES[m.group()], text)


def _closest(original: str, search: str) -> str:
    """The file line closest to the first non-empty line of the anchor (helps fix it)."""
    first = next((l for l in search.splitlines() if l.strip()), "")
    lines = original.splitlines()
    best = difflib.get_close_matches(first.strip(), [l.strip() for l in lines], n=1, cutoff=0.6)
    if not best:
        return ""
    n = next(i for i, l in enumerate(lines, 1) if l.strip() == best[0])
    return f"; closest line: {n}: {lines[n - 1].strip()[:100]}"


def _loose(line: str) -> str:
    """A line compared without typography (curly quotes, non-breaking spaces) or surrounding blanks."""
    return line.translate(TYPO).strip()


def _lines(block: str) -> list[str]:
    """The lines of a block's text (which ends with a newline, unless empty)."""
    return (block[:-1] if block.endswith("\n") else block).split("\n")


def _loose_find(text: str, search: str) -> list[int]:
    """0-based indexes of the lines of `text` where the anchor starts, compared line by line."""
    lines = text.split("\n")
    want = [_loose(l) for l in _lines(search)]
    n = len(want)
    return [i for i in range(len(lines) - n + 1)
            if all(_loose(lines[i + j]) == want[j] for j in range(n))]


def _loose_apply(text: str, search: str, replace: str, at: int) -> str:
    """Replace the anchor's lines found at `at`. A replacement line equal (typography aside) to an
    anchor line takes the file's line; a new line follows the indentation shift between anchor and
    file, when that shift is constant."""
    lines = text.split("\n")
    s_lines = _lines(search)
    region = lines[at:at + len(s_lines)]
    variants: dict[str, set[str]] = {}
    shift: int | None = None
    for s, f in zip(s_lines, region, strict=False):
        key = _loose(s)
        if key:
            variants.setdefault(key, set()).add(f)
            d = (len(f) - len(f.lstrip())) - (len(s) - len(s.lstrip()))
            shift = d if shift is None or shift == d else 0
    keep = {k: next(iter(v)) for k, v in variants.items() if len(v) == 1}
    shift = shift or 0
    new: list[str] = []
    for r in ([] if replace == "" else _lines(replace)):
        key = _loose(r)
        if key in keep:
            new.append(keep[key])
        elif r.strip() and shift > 0:
            new.append(" " * shift + r)
        elif r.strip() and shift < 0:
            lead = len(r) - len(r.lstrip(" "))
            new.append(r[min(lead, -shift):])
        else:
            new.append(r)
    return "\n".join(lines[:at] + new + lines[at + len(s_lines):])


def _divergence(text: str, search: str) -> str:
    """Where the anchor stops matching: its longest run of first lines found in the file, and the
    next line, which differs (more useful than the closest line alone)."""
    lines = text.split("\n")
    s_lines = _lines(search)
    want = [_loose(l) for l in s_lines]
    best_i = best_k = 0
    for i in range(len(lines)):
        k = 0
        while k < len(want) and i + k < len(lines) and _loose(lines[i + k]) == want[k]:
            k += 1
        if k > best_k:
            best_i, best_k = i, k
    if best_k == 0 or best_k == len(want):
        return ""
    at = best_i + best_k
    there = f"line {at + 1} \"{lines[at].strip()[:90]}\"" if at < len(lines) else "the end of the file"
    return (f"; its first {best_k} line(s) are at line {best_i + 1}, then its line {best_k + 1} "
            f"\"{s_lines[best_k].strip()[:90]}\" differs from the file, {there}")


def apply_edits(original: str, answer: str) -> tuple[str, int, list[str]]:
    """Apply the SEARCH/REPLACE blocks of `answer`, in order. Returns (text, blocks, notes); raises
    EditError at the first block that does not apply (anchor missing, or present several times)."""
    stripped = answer.strip()
    if stripped.startswith(MISSING):
        raise EditError(f"the model reports a missing fact: {stripped[:600]}")
    blocks = list(EDIT_BLOCK_RE.finditer(answer))
    if not blocks:
        raise EditError("no SEARCH/REPLACE block in the answer")
    notes: list[str] = []
    outside = EDIT_BLOCK_RE.sub("", answer)
    if any(l.strip() and not l.strip().startswith("```") for l in outside.splitlines()):
        notes.append("text outside the blocks ignored")
    file_has_entities = bool(ENTITY_RE.search(original))
    file_has_tabs = bool(re.search(r"^\t", original, re.M))
    text = original
    decoded = tabbed = loose = 0
    for k, m in enumerate(blocks, 1):
        search, replace = m.group(1), m.group(2)
        if not search.strip():
            raise EditError(f"block {k}/{len(blocks)}: empty SEARCH text")
        if text.count(search) != 1 and ENTITY_RE.search(search) and text.count(unescape(search)) == 1:
            search = unescape(search)
            decoded += 1
        if not file_has_entities and ENTITY_RE.search(replace):
            replace = unescape(replace)
            decoded += 1
        if not file_has_tabs and re.search(r"^\t", replace, re.M):
            replace = re.sub(r"^\t+", lambda t: "  " * len(t.group()), replace, flags=re.M)
            tabbed += 1
        n = text.count(search)
        if n == 1:
            text = text.replace(search, replace, 1)
            continue
        hits = _loose_find(text, search) if n == 0 else []
        if len(hits) == 1:
            text = _loose_apply(text, search, replace, hits[0])
            loose += 1
            continue
        head = next((l for l in search.splitlines() if l.strip()), "").strip()[:100]
        if n > 1 or len(hits) > 1:
            where = f"found {max(n, len(hits))} times (anchor too short)"
        else:
            where = "not found" + (_divergence(text, search) or _closest(text, search))
        raise EditError(f"block {k}/{len(blocks)}: SEARCH text {where} — it starts with \"{head}\"")
    if loose:
        notes.append(f"anchor matched despite typography or indentation in {loose} block(s), "
                     "copied lines taken from the file")
    if decoded:
        notes.append(f"HTML entities decoded in {decoded} block(s)")
    if tabbed:
        notes.append(f"tabs converted to spaces in {tabbed} block(s)")
    return text, len(blocks), notes
