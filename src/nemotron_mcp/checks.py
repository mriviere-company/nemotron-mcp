"""Check the model's answer against the files it was sent.

Mistakes seen in real sessions: invented or shortened paths, line numbers past the end of a file, a CI
job name presented as a project command. The server fixes none of them: it lists them under the answer,
so Claude checks those points before relying on them.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

CITE_EXT = (
    "ts|tsx|js|jsx|mjs|cjs|vue|svelte|py|php|json|md|yml|yaml|css|scss|html|sh|sql|go|rs|java|kt|rb|"
    "toml|twig|xml|c|h|cpp|hpp|cs|swift|dart|ex|exs|lua"
)
_SEP = r"(?:/|\\{1,2})"  # a backslash may be doubled, as in JSON
# /project, C:\project or C:/project, \\wsl$\Ubuntu
_ROOT = rf"(?:(?:[A-Za-z]:)?{_SEP}|\\{{2,4}}[\w.$-]+\\{{1,2}})?"
CITE_RE = re.compile(
    rf"(?<![\w/\\.@-])({_ROOT}(?:[\w.@-]+{_SEP})*[\w.@-]+\.(?:{CITE_EXT}))(?::(\d+)(?:\s*[-–]\s*(\d+))?)?(?![\w/])"
)
SCRIPT_RE = re.compile(r"\b(npm|pnpm|yarn|bun)\s+(?:run\s+)?([A-Za-z][\w:.-]*)")
BUILTINS = {
    "install", "i", "ci", "add", "remove", "rm", "uninstall", "update", "up", "upgrade", "exec", "x", "dlx",
    "create", "init", "list", "ls", "why", "outdated", "store", "link", "unlink", "prune", "publish",
    "pack", "audit", "rebuild", "import", "fetch", "patch", "env", "setup", "config", "root", "bin",
    "start", "test", "run", "recursive", "version", "view", "info", "cache", "doctor", "login", "logout",
    "workspace", "workspaces", "global", "help", "dedupe", "set", "plugin", "build",
}
NOT_SENT_RE = re.compile(r"not provided|does not exist|doesn't exist|missing file", re.I)
CREATE_RE = re.compile(r"creat|new file|to be written|to write|add(?:ing)? a|propos", re.I)
# A name right next to a citation: `save_key()`, `config.load`, or a bare save_key.
_NAME = (r"(?:`(?:\w+(?:\.|::|->))*(\w{3,})(?:\([^`\n]*\))?`|"
         r"(?<![\w.`])(?:\w+\.)*([A-Za-z]\w*_\w+)(?:\(\))?(?![\w`]))")
NAME_BEFORE_RE = re.compile(_NAME + r"[\s*|:(—–-]*(?:(?:defined )?(?:at|in)\s+)?[\s*`]*$")
NAME_AFTER_RE = re.compile(r"[\s*`|:—–-]*?(?<![\w.])" + _NAME)
MAX_FLAGS = 12
MAX_QUOTED_LINE = 300  # a minified line would use up the whole budget
AROUND = 2  # lines added on each side of a citation of a single line


def _line_at(content: str, pos: int) -> str:
    start = content.rfind("\n", 0, pos) + 1
    end = content.find("\n", pos)
    return content[start:] if end < 0 else content[start:end]


def _subseq(parts: list[str], full: list[str]) -> bool:
    """Can `parts` be read in `full`, in order, with the same file name? (`shared/config/index.ts` in
    `…/packages/shared/src/config/index.ts`: a shortened path, not an invented one)."""
    if not parts or not full or parts[-1] != full[-1]:
        return False
    it = iter(full)
    return all(any(p == q for q in it) for p in parts)


def _posix(cited: str) -> str:
    """A cited path with forward slashes, as the paths sent are compared: C:/project, //server/share."""
    share = "/" if cited.startswith("\\\\") else ""
    return share + re.sub(r"\\+", "/", cited)


def _absolute(cited: str) -> bool:
    return cited.startswith("/") or cited[1:3] == ":/"


def _local(cited: str) -> Path | None:
    """The absolute path to look at on disk, or None. Never a network share: the model chose the name, and
    Windows would send the user's credentials to that server."""
    return Path(cited) if _absolute(cited) and not cited.startswith("//") else None


def _match(cited: str, paths: list[str]) -> list[str]:
    """The paths a citation points to: exact path ending first, else a shortened form."""
    c = cited.removeprefix("./")
    if c[1:3] == ":/":  # Windows ignores case
        return [p for p in paths if p.lower() == c.lower()]
    exact = [p for p in paths if p == c or p.endswith("/" + c)]
    if exact:
        return exact
    parts = c.split("/")
    return [p for p in paths if _subseq(parts, p.split("/"))]


def _resolve(cited: str, sent: dict[Path, list[str]]) -> list[Path]:
    if (local := _local(cited)) and (real := local.resolve()) in sent:
        return [real]  # cited through a symbolic link: the files sent are known by their real path
    by_str = {p.as_posix(): p for p in sent}
    return [by_str[p] for p in _match(cited, list(by_str))]


def _git_files(sent: dict[Path, list[str]]) -> list[str]:
    """Files tracked by Git under the repository root of each sent file (absolute POSIX paths)."""
    roots = set()
    for f in sent:
        for d in f.parents:
            if (d / ".git").exists():
                roots.add(d)
                break
    files: list[str] = []
    for root in roots:
        try:
            out = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True,
                                 timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        files += [f"{root.as_posix()}/{rel}" for rel in out.splitlines()]
    return files


def _misplaced(content: str, m: re.Match, cited: Path, sent: dict[Path, list[str]]) -> str:
    """A name written right next to a citation, absent from the cited file but defined in another file
    sent: "`name` is not in this file; defined at path:line". Any doubt gives "" (seen in a real answer:
    the right function, with the wrong file)."""
    start = content.rfind("\n", 0, m.start()) + 1
    near = NAME_BEFORE_RE.search(content[max(start, m.start() - 150):m.start()]) or NAME_AFTER_RE.match(
        _line_at(content, m.start())[m.end() - start:])
    if not near:
        return ""
    name = near[1] or near[2]
    if any(name in line for line in sent[cited]):
        return ""
    definition = re.compile(rf"\b(?:def|class|function|fn|func|const|let|interface|type|struct|enum)\s+"
                            rf"{re.escape(name)}\b")
    for path, lines in sent.items():
        for n, line in enumerate(lines, 1):
            if definition.search(line):
                return f"`{name}` is not in this file; defined at {path.as_posix()}:{n}"
    return ""


def check(content: str, sent: dict[Path, list[str]]) -> list[str]:
    """The points of the answer that no sent file supports. Empty when everything checks out."""
    if not sent:
        return []
    flags: list[str] = []
    seen = set()
    tracked: list[str] | None = None  # `git ls-files`, read at the first citation of an unsent file
    for m in CITE_RE.finditer(content):
        raw, a, b = m.groups()
        cited = _posix(raw)
        # A bare name without a line ("Vue.js", "Banner.vue") is too noisy to judge. A relative path
        # ("../config/index.ts") is an import in returned code, not a citation.
        # An absolute path without a line may be a web route ("/api/data.json").
        if a is None and ("/" not in cited or _absolute(cited)):
            continue
        if cited.startswith(("./", "../")) or (cited, a, b) in seen:
            continue
        seen.add((cited, a, b))
        label = f"`{raw}{':' + a if a else ''}{'-' + b if b else ''}`"
        hits = _resolve(cited, sent)
        if not hits:
            if (local := _local(cited)) and local.is_file():
                real = [raw]
            else:
                if tracked is None:
                    tracked = _git_files(sent)
                real = _match(cited, tracked)
            line = _line_at(content, m.start())
            if NOT_SENT_RE.search(line):
                continue  # the model said so itself: the rule was followed
            if len(real) == 1:
                flags.append(f"{label}: exists ({real[0]}) but was not sent, so the model did not read it")
            elif real:
                flags.append(f"{label}: not sent, and ambiguous ({len(real)} files in the repository)")
            elif CREATE_RE.search(line):
                flags.append(f"{label}: not in the repository; a file proposed for creation?")
            else:
                flags.append(f"{label}: not found, neither sent nor in the repository; invented path")
            continue
        if len(hits) > 1 and "/" in cited:
            flags.append(f"{label}: ambiguous ({len(hits)} files sent); ask for the full path")
        if a:
            lo, hi = int(a), int(b or a)
            longest = max(len(sent[h]) for h in hits)
            if lo > hi or hi > longest:
                flags.append(f"{label}: lines outside the file ({longest} lines)")
            elif len(hits) == 1 and (why := _misplaced(content, m, hits[0], sent)):
                flags.append(f"{label}: {why}")
    scripts: set[str] = set()
    for path, lines in sent.items():
        if path.name == "package.json":
            try:
                scripts |= set(json.loads("\n".join(lines)).get("scripts", {}))
            except (ValueError, AttributeError):
                pass
    if scripts:
        for tool, name in sorted({m.groups() for m in SCRIPT_RE.finditer(content)}):
            if name not in scripts and name not in BUILTINS:
                flags.append(f"`{tool} {name}`: not among the scripts of the package.json files sent")
    return flags


def quotes(content: str, sent: dict[Path, list[str]], budget: int) -> str:
    """The text of the ranges the answer cites, copied from the files as they were sent, never from the
    model. Overlapping ranges are merged. A range that does not fit in `budget` characters is left out
    whole and named, as half an excerpt could mislead."""
    ranges: dict[Path, list[tuple[int, int]]] = {}
    labels: dict[Path, str] = {}
    for m in CITE_RE.finditer(content):
        raw, a, b = m.groups()
        hits = _resolve(_posix(raw), sent) if a else []
        if len(hits) != 1:
            continue  # nothing to quote, or no way to tell which file: check() reports it
        total, lo, hi = len(sent[hits[0]]), int(a), int(b or a)
        if not 1 <= lo <= hi <= total:
            continue
        if lo == hi:
            lo, hi = max(1, lo - AROUND), min(total, hi + AROUND)
        ranges.setdefault(hits[0], []).append((lo, hi))
        labels.setdefault(hits[0], raw)
    if not ranges:
        return "\n\n[quote: the answer cites no usable path:start-end]"
    parts: list[str] = []
    left_out: list[str] = []
    for path, found in ranges.items():
        merged: list[tuple[int, int]] = []
        for lo, hi in sorted(found):
            if merged and lo <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
            else:
                merged.append((lo, hi))
        for lo, hi in merged:
            name = f"{labels[path]}:{lo}-{hi}"
            body = "\n".join(f"{n}\t{line[:MAX_QUOTED_LINE]}{'…' if len(line) > MAX_QUOTED_LINE else ''}"
                             for n, line in enumerate(sent[path][lo - 1:hi], lo))
            part = f"--- {name} ---\n{body}"
            if len(part) + 1 > budget:
                left_out.append(name)
                continue
            budget -= len(part) + 1
            parts.append(part)
    out = "\n\n[quoted from the files]\n" + "\n".join(parts) if parts else ""
    if left_out:
        more = f" and {len(left_out) - MAX_FLAGS} more" if len(left_out) > MAX_FLAGS else ""
        out += f"\n\n[not quoted, no room left: {', '.join(left_out[:MAX_FLAGS])}{more}]"
    return out


def footer(flags: list[str]) -> str:
    if not flags:
        return ""
    shown = flags[:MAX_FLAGS]
    more = f"\n- … and {len(flags) - MAX_FLAGS} more" if len(flags) > MAX_FLAGS else ""
    return (f"\n\n[citation check: {len(flags)} point(s) to verify before relying on them]\n"
            + "\n".join(f"- {f}" for f in shown) + more)
