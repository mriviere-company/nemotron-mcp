"""What never leaves the machine, and where the server may write.

No third-party imports: the read hook loads this module on every Read call.
The lists err on the side of blocking. Add your own paths with NEMOTRON_MCP_BLOCKED_PATHS;
nothing here can be unblocked by configuration.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from fnmatch import fnmatchcase
from pathlib import Path, PurePath, PureWindowsPath

from nemotron_mcp.config import _xdg, config_dir

# Relative to the home directory: credentials, keys, cloud and browser profiles, and Claude Desktop's
# folders (claude_desktop_config.json holds the env of every MCP server, extension settings too).
BLOCKED_HOME_DIRS = (
    ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".terraform.d",
    ".config/gcloud", ".config/gh", ".config/hub", ".config/op", ".config/nvidia",
    ".local/share/keyrings", ".mozilla", ".config/google-chrome", ".config/chromium", ".config/Claude",
    "Library/Keychains", "Library/Application Support/Google/Chrome", "Library/Cookies",
    "Library/Application Support/Claude", "Library/Application Support/Firefox",
    "Library/Application Support/Microsoft Edge",
    "AppData/Roaming/Claude", "AppData/Roaming/GitHub CLI", "AppData/Roaming/gcloud",
    "AppData/Roaming/Mozilla",
    "AppData/Local/Google/Chrome/User Data", "AppData/Local/Microsoft/Edge/User Data",
    "AppData/Local/Chromium/User Data",
)
# Claude Desktop from the Microsoft Store keeps its folder in a package folder named after it.
BLOCKED_HOME_GLOBS = ("AppData/Local/Packages/Claude_*",)
# Home folders treated like hidden ones (skipped by folder walks, never written): Windows and macOS keep
# application settings, startup programs and login agents there.
HIDDEN_HOME_NAMES = {"appdata", "library"}
# A Windows-side server reaches WSL files as \\wsl.localhost\<distro>\... or \\wsl$\<distro>\...
WSL_HOSTS = {"wsl.localhost", "wsl$"}
BLOCKED_HOME_FILES = (".claude.json", ".claude/.credentials.json")
# Claude Code's own records: session transcripts, prompt history, file snapshots, pasted text, shell
# environment snapshots. They keep everything Claude has read, including the files blocked here.
CLAUDE_RECORDS = (
    "projects", "history.jsonl", "file-history", "paste-cache", "shell-snapshots", "session-env",
    "sessions", "jobs", "todos", "backups",
)
# Shell profiles often export tokens, and histories keep what was typed.
SHELL_FILES = {
    ".bashrc", ".bash_profile", ".bash_login", ".profile", ".zshrc", ".zshenv", ".zprofile", ".zlogin",
    ".bash_history", ".zsh_history", ".python_history", ".node_repl_history", ".psql_history",
    ".mysql_history", ".sqlite_history", ".lesshst", ".viminfo",
}
BLOCKED_NAMES = SHELL_FILES | {
    ".netrc", ".npmrc", ".pypirc", ".pgpass", ".git-credentials", ".htpasswd", "wp-config.php", ".my.cnf",
    ".vault-token",
    ".claude.json",  # Claude Code's config, with the env of MCP servers; also under CLAUDE_CONFIG_DIR
}
BLOCKED_SUFFIXES = (
    ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".tfvars", ".tfvars.json", ".ovpn", ".ppk",
)
# .env and secrets files hold secrets; their documented templates do not.
TEMPLATE_SUFFIXES = (".example", ".sample", ".template", ".dist")
_COPY = r"(\.(local|bak|old|orig|backup))?"
_STAGE = r"(\.(local|bak|old|orig|backup|prod|production|dev|development|stage|staging|test))?"
SECRET_NAME_RE = re.compile(
    r"\.env.*|.*\.env" + _STAGE +                           # .env.production, config.env.production
    r"|\.?(secrets?|credentials?)(\.\w+)?"                  # secrets.py, not secret.service.ts
    r"|(.*[._-])?(secrets?|credentials?)([._-].*)?"         # prod-secrets.yaml, client_secret_123.json
    r"\.(json|ya?ml|toml|ini|cfg|conf|properties|xml|csv|txt)" + _COPY +
    r"|(.*[._-])?service[-_]?account([._-].*)?\.json",      # Google Cloud keys
    re.S,
)
# SSH keys (id_rsa, id_ed25519.pub) and identity tokens (id_token.json), not code (id_generator.py).
SSH_KEY_RE = re.compile(r"id_[\w-]+(\.(pub|txt|json))?")
# Secrets recognized inside a file, whatever its name: only formats precise enough not to stop ordinary
# code. A password in clear text has no such format and is not seen.
SECRET_FORMATS = tuple((kind, re.compile(rx)) for kind, rx in (
    # With the start of its body, so that code which only mentions the header goes through.
    ("private key", r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----(?:\\[rn]|[\s\"'+,])*"
                    r"(?:[\w-]+: [^\n]*\n\s*)*[A-Za-z0-9+/=]{40}"),
    ("AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{60})"),
    ("GitLab token", r"\bglpat-[\w-]{20}"),
    ("Slack token", r"\bxox[abeprs]-[\w-]{20}"),
    ("Stripe key", r"\b[rs]k_live_[A-Za-z0-9]{20}"),
    ("Google API key", r"\bAIza[\w-]{35}"),
    ("NVIDIA key", r"\bnvapi-[\w-]{40}"),
    ("Anthropic key", r"\bsk-ant-[\w-]{40}"),
    ("OpenAI key", r"\bsk-(?:(?:proj|svcacct|admin)-[\w-]{40}|[A-Za-z0-9]{40})"),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}\b"),
))


def _home() -> Path:
    return Path.home().resolve()


def claude_dir() -> Path:
    """Claude Code's folder: ~/.claude, or CLAUDE_CONFIG_DIR when set."""
    custom = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(custom).expanduser() if custom else _home() / ".claude").resolve()


def _wsl_drive(path: PurePath) -> bool:
    return (isinstance(path, PureWindowsPath) and path.drive.startswith("\\\\")
            and path.drive[2:].split("\\")[0].lower() in WSL_HOSTS)


def canonical(path: PurePath) -> PurePath:
    r"""\\wsl$\<distro>\... spelled \\wsl.localhost\<distro>\..., so both spellings match the same rules."""
    if _wsl_drive(path) and path.drive[2:].split("\\")[0].lower() == "wsl$":
        distro = path.drive[2:].split("\\")[1]
        return type(path)(f"\\\\wsl.localhost\\{distro}\\", *path.parts[1:])
    return path


def windows_home(path: PurePath) -> PurePath | None:
    r"""The Windows home of a path seen from WSL: /mnt/c/Users/<name>, or the same through \\wsl.localhost."""
    parts = path.parts
    if isinstance(path, PureWindowsPath) and not _wsl_drive(path):
        return None
    if not isinstance(path, PureWindowsPath) and parts[:1] != ("/",):
        return None
    if len(parts) >= 5 and parts[1].lower() == "mnt" and len(parts[2]) == 1 and parts[3].lower() == "users":
        return type(path)(*parts[:5])
    return None


def wsl_home(path: PurePath) -> PurePath | None:
    r"""The WSL home (\\wsl.localhost\<distro>\home\<user>, or ...\root) of a Windows path into WSL.

    Pure: never touches the filesystem (listing \\wsl.localhost would start WSL)."""
    if not _wsl_drive(path):
        return None
    parts = path.parts
    if len(parts) >= 3 and parts[1].lower() == "home":
        return type(path)(*parts[:3])
    if len(parts) >= 2 and parts[1].lower() == "root":
        return type(path)(*parts[:2])
    return None


def homes(path: PurePath) -> list[PurePath]:
    """The home folders whose rules apply to this path: the user's, and its WSL or Windows home if any."""
    return [_home(), *(h for h in (wsl_home(path), windows_home(path)) if h)]


def hidden_home_folder(path: PurePath) -> PurePath | None:
    """The hidden top-level home folder (.config, AppData, Library…) that is or holds this path."""
    for home in homes(path):
        if home in path.parents:
            top = home / path.relative_to(home).parts[0]
            if top.name.startswith(".") or top.name.lower() in HIDDEN_HOME_NAMES:
                return top
    return None


def blocked_dirs(extra: Iterable[Path] = ()) -> list[Path]:
    home, claude = _home(), claude_dir()
    desktop = [_xdg("XDG_CONFIG_HOME", ".config").resolve() / "Claude"]
    if os.environ.get("APPDATA", "").strip():
        desktop.append(Path(os.environ["APPDATA"]).expanduser().resolve() / "Claude")
    return (
        [home / d for d in BLOCKED_HOME_DIRS]
        + [claude / r for r in CLAUDE_RECORDS]
        + desktop
        + [config_dir().resolve(), *extra]
    )


def _other_home_dirs(home: PurePath) -> list[PurePath]:
    """The same rules under a WSL or Windows home (CLAUDE_CONFIG_DIR and XDG variables concern the local home
    only)."""
    return ([home / d for d in BLOCKED_HOME_DIRS] + [home / ".claude" / r for r in CLAUDE_RECORDS]
            + [home / ".config" / "nemotron-mcp"])


def _in_blocked_glob(path: PurePath, home: PurePath) -> bool:
    if home not in path.parents:
        return False
    rel = [p.lower() for p in path.relative_to(home).parts]
    for glob in BLOCKED_HOME_GLOBS:
        pattern = [p.lower() for p in glob.split("/")]
        head = rel[:len(pattern)]
        if len(head) == len(pattern) and all(fnmatchcase(r, g) for r, g in zip(head, pattern, strict=True)):
            return True
    return False


def _blocked_name(name: str) -> bool:
    if SECRET_NAME_RE.fullmatch(name) and not name.endswith(TEMPLATE_SUFFIXES):
        return True
    if name in BLOCKED_NAMES or name.endswith(BLOCKED_SUFFIXES) or SSH_KEY_RE.fullmatch(name):
        return True
    # Terraform state holds secrets in clear text, dated backups included (terraform.tfstate.2026-10-28).
    return ".tfstate" in name


class Blocklist:
    """`blocked()` for many paths: the blocked folders are worked out once, not for each path. Build one
    per call and never keep it: the home folder and the environment change between calls."""

    def __init__(self, extra: Iterable[Path] = ()) -> None:
        self.home = _home()
        self.dirs: frozenset[PurePath] = frozenset(canonical(d) for d in blocked_dirs(extra))

    def __call__(self, path: PurePath) -> bool:
        if _blocked_name(path.name.lower()):
            return True
        path = canonical(path)
        dirs = self.dirs
        parents = frozenset(path.parents)
        for home in (self.home, wsl_home(path), windows_home(path)):
            if home is None:
                continue
            if any(path == home / f for f in BLOCKED_HOME_FILES):
                return True
            if home in parents and _in_blocked_glob(path, home):
                return True
            if home != self.home:
                dirs = dirs.union(_other_home_dirs(home))
        return path in dirs or not dirs.isdisjoint(parents)


def blocked(path: PurePath, extra: Iterable[Path] = ()) -> bool:
    """True if this file (already resolved) must never be sent to an external API."""
    return Blocklist(extra)(path)


def find_secret(text: str) -> tuple[int, str] | None:
    """(line, kind) of a secret found in `text`, or None. Documentation placeholders (AKIA…EXAMPLE,
    ghp_xxxx…) do not count."""
    for kind, rx in SECRET_FORMATS:
        for m in rx.finditer(text):
            if "EXAMPLE" not in m.group() and len(set(m.group()[-16:])) >= 8:
                return text.count("\n", 0, m.start()) + 1, kind
    return None


def writable(path: PurePath, roots: Iterable[PurePath], extra: Iterable[Path] = (),
             wsl: bool = False) -> bool:
    """True if the server may write this file (already resolved).

    It must sit inside a write root, never be blocked, never be inside a .git directory (hooks there run
    code), and never be in a hidden folder at the top of a home directory (shell profiles, tool settings,
    AppData startup programs, Library login agents) unless a write root explicitly points inside that
    folder. With `wsl`, the path's WSL home counts as a write root.
    """
    if blocked(path, extra) or ".git" in path.parts:
        return False
    path = canonical(path)
    roots = [canonical(r) for r in roots]
    if wsl and (home := wsl_home(path)):
        roots.append(home)
    inside = [r for r in roots if path == r or r in path.parents]
    if not inside:
        return False
    top = hidden_home_folder(path)
    if top is not None:
        return any(r == top or top in r.parents for r in inside)
    return True
