"""What never leaves the machine, and where the server may write.

No third-party imports: the read hook loads this module on every Read call.
The lists err on the side of blocking. Add your own paths with NEMOTRON_MCP_BLOCKED_PATHS;
nothing here can be unblocked by configuration.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from pathlib import Path

from nemotron_mcp.config import config_dir

# Relative to the home directory: credentials, keys, cloud and browser profiles.
BLOCKED_HOME_DIRS = (
    ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".terraform.d",
    ".config/gcloud", ".config/gh", ".config/hub", ".config/op", ".config/nvidia",
    ".local/share/keyrings", ".mozilla", ".config/google-chrome", ".config/chromium",
    "Library/Keychains", "Library/Application Support/Google/Chrome", "Library/Cookies",
)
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
    ".netrc", ".npmrc", ".pypirc", ".pgpass", ".git-credentials", ".htpasswd", ".credentials.json",
    "credentials", "credentials.json", "secrets.json", "secrets.yml", "secrets.yaml", "secrets.toml",
    "service-account.json",
}
BLOCKED_SUFFIXES = (
    ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".tfvars", ".ovpn",
)
# .env files hold secrets; their documented templates do not.
ENV_TEMPLATES = (".example", ".sample", ".template", ".dist")
SSH_KEY_RE = re.compile(r"id_[\w-]+(\.pub)?")


def _home() -> Path:
    return Path.home().resolve()


def claude_dir() -> Path:
    """Claude Code's folder: ~/.claude, or CLAUDE_CONFIG_DIR when set."""
    custom = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(custom).expanduser() if custom else _home() / ".claude").resolve()


def blocked_dirs(extra: Iterable[Path] = ()) -> list[Path]:
    home, claude = _home(), claude_dir()
    return (
        [home / d for d in BLOCKED_HOME_DIRS]
        + [claude / r for r in CLAUDE_RECORDS]
        + [config_dir().resolve(), *extra]
    )


def blocked(path: Path, extra: Iterable[Path] = ()) -> bool:
    """True if this file (already resolved) must never be sent to an external API."""
    name = path.name.lower()
    if name.startswith(".env") and not name.endswith(ENV_TEMPLATES):
        return True
    if name in BLOCKED_NAMES or name.endswith(BLOCKED_SUFFIXES) or SSH_KEY_RE.fullmatch(name):
        return True
    # Terraform state holds secrets in clear text, dated backups included (terraform.tfstate.2026-10-28).
    if ".tfstate" in name:
        return True
    home = _home()
    if any(path == home / f for f in BLOCKED_HOME_FILES):
        return True
    return any(path == d or d in path.parents for d in blocked_dirs(extra))


def writable(path: Path, roots: Iterable[Path], extra: Iterable[Path] = ()) -> bool:
    """True if the server may write this file (already resolved).

    It must sit inside a write root, never be blocked, never be inside a .git directory (hooks there run
    code), and never be in a hidden file or folder at the top of the home directory (shell profiles, tool
    settings) unless a write root explicitly points inside that folder.
    """
    if blocked(path, extra) or ".git" in path.parts:
        return False
    inside = [r for r in roots if path == r or r in path.parents]
    if not inside:
        return False
    home = _home()
    if home in path.parents:
        top = home / path.relative_to(home).parts[0]
        if top.name.startswith("."):
            return any(r == top or top in r.parents for r in inside)
    return True
