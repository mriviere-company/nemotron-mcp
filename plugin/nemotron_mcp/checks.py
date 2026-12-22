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
CITE_RE = re.compile(
    rf"(?<![\w/.@-])((?:[\w.@-]+/)*[\w.@-]+\.(?:{CITE_EXT}))(?::(\d+)(?:\s*[-–]\s*(\d+))?)?(?![\w/])"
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
MAX_FLAGS = 12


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


def _match(cited: str, paths: list[str]) -> list[str]:
    """The paths a citation points to: exact path ending first, else a shortened form."""
    c = cited.removeprefix("./")
    exact = [p for p in paths if p == c or p.endswith("/" + c)]
    if exact:
        return exact
    parts = c.split("/")
    return [p for p in paths if _subseq(parts, p.split("/"))]


def _resolve(cited: str, sent: dict[Path, list[str]]) -> list[Path]:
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


def check(content: str, sent: dict[Path, list[str]]) -> list[str]:
    """The points of the answer that no sent file supports. Empty when everything checks out."""
    if not sent:
        return []
    flags: list[str] = []
    seen = set()
    tracked: list[str] | None = None  # `git ls-files`, read at the first citation of an unsent file
    for m in CITE_RE.finditer(content):
        cited, a, b = m.groups()
        # A bare name without a line ("Vue.js", "Banner.vue") is too noisy to judge. A relative path
        # ("../config/index.ts") is an import in returned code, not a citation.
        if (a is None and "/" not in cited) or cited.startswith(("./", "../")) or (cited, a, b) in seen:
            continue
        seen.add((cited, a, b))
        label = f"`{cited}{':' + a if a else ''}{'-' + b if b else ''}`"
        hits = _resolve(cited, sent)
        if not hits:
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


def footer(flags: list[str]) -> str:
    if not flags:
        return ""
    shown = flags[:MAX_FLAGS]
    more = f"\n- … and {len(flags) - MAX_FLAGS} more" if len(flags) > MAX_FLAGS else ""
    return (f"\n\n[citation check: {len(flags)} point(s) to verify before relying on them]\n"
            + "\n".join(f"- {f}" for f in shown) + more)
