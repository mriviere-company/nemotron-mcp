"""Settings, read from environment variables.

No third-party imports: the read hook loads this module on every Read call and must start fast.
Settings are read on each call (not cached at import), so tests and long-running servers see changes.
"""

from __future__ import annotations

import math
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

_N = TypeVar("_N", int, float)

DEFAULT_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
KEY_VARS = ("NEMOTRON_MCP_API_KEY", "NVIDIA_API_KEY")
# How the Claude Code plugin hands over its options: the plugin directory accepts no other names.
PLUGIN_KEY_VAR = "CLAUDE_PLUGIN_OPTION_NVIDIA_API_KEY"
PLUGIN_BLOCKED_VAR = "CLAUDE_PLUGIN_OPTION_BLOCKED_PATHS"
# Where NVIDIA API keys are created (sign in, then "Get API Key").
KEY_PAGE = "https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b"
REPO_URL = "https://github.com/mriviere-company/nemotron-mcp"
OFF = {"", "0", "off", "none", "false", "no"}


def _xdg(var: str, fallback: str) -> Path:
    base = os.environ.get(var, "").strip()
    return Path(base).expanduser() if base else Path.home() / fallback


def config_dir() -> Path:
    """Where the optional key file lives. Always blocked from being sent anywhere."""
    return _xdg("XDG_CONFIG_HOME", ".config") / "nemotron-mcp"


def _paths(value: str) -> tuple[Path, ...]:
    """Paths separated by os.pathsep or line breaks, or each in double quotes ("Copy as path" on Windows,
    several at once). An unsubstituted ${...} placeholder left by an extension host is dropped."""
    out = []
    for m in re.finditer(rf'"([^"]*)"|([^"\r\n{re.escape(os.pathsep)}]+)', value):
        p = (m.group(1) if m.group(1) is not None else m.group(2)).strip().strip("'").strip()
        if p and not p.startswith("${"):
            out.append(Path(p).expanduser().resolve())
    return tuple(out)


def _number(name: str, default: _N) -> _N:
    """A positive, finite number of the default's type; anything else (zero, negative, nan, inf, not a
    number) is the default: a zero timeout or budget would refuse every call."""
    try:
        value = type(default)(os.environ.get(name, "").strip() or default)
    except (ValueError, OverflowError):
        return default
    return value if 0 < value < math.inf else default


def _default_write_roots() -> tuple[Path, ...]:
    roots = [Path.home().resolve(), Path(tempfile.gettempdir()).resolve()]
    if Path("/tmp").is_dir():
        roots.append(Path("/tmp").resolve())
    return tuple(dict.fromkeys(roots))


@dataclass(frozen=True)
class Settings:
    model: str
    base_url: str
    key_file: Path
    log_file: Path | None
    overflow_dir: Path
    timeout: float
    max_input_chars: int
    max_return_chars: int
    extra_blocked: tuple[Path, ...]
    write_roots: tuple[Path, ...]
    read_line_limit: int
    wsl_write_roots: bool = False  # the default roots also include the WSL home of a \\wsl.localhost path


def load() -> Settings:
    env = os.environ
    state = _xdg("XDG_STATE_HOME", ".local/state") / "nemotron-mcp"
    log = env.get("NEMOTRON_MCP_LOG", str(state / "calls.jsonl")).strip()
    roots = env.get("NEMOTRON_MCP_WRITE_ROOTS", "")
    key_file = Path(env.get("NEMOTRON_MCP_KEY_FILE", "").strip() or config_dir() / "env").expanduser()
    extra = _paths(env.get("NEMOTRON_MCP_BLOCKED_PATHS", "")) + _paths(env.get(PLUGIN_BLOCKED_VAR, ""))
    if config_dir().resolve() not in key_file.resolve().parents:  # a key file elsewhere is never sent either
        extra += (key_file.resolve(),)
    return Settings(
        model=env.get("NEMOTRON_MCP_MODEL", "").strip() or DEFAULT_MODEL,
        base_url=env.get("NEMOTRON_MCP_BASE_URL", "").strip() or DEFAULT_BASE_URL,
        key_file=key_file,
        log_file=None if log.lower() in OFF else Path(log).expanduser(),
        overflow_dir=_xdg("XDG_CACHE_HOME", ".cache") / "nemotron-mcp",
        timeout=_number("NEMOTRON_MCP_TIMEOUT", 900.0),
        max_input_chars=_number("NEMOTRON_MCP_MAX_INPUT_CHARS", 2_500_000),
        max_return_chars=_number("NEMOTRON_MCP_MAX_RETURN_CHARS", 12_000),
        extra_blocked=extra,
        write_roots=_paths(roots) if roots.strip() else _default_write_roots(),
        read_line_limit=_number("NEMOTRON_MCP_READ_LINE_LIMIT", 400),
        wsl_write_roots=not roots.strip(),
    )


def api_key(settings: Settings) -> str:
    """The key from the environment, or else from the key file (read on each call, never logged)."""
    for var in (KEY_VARS[0], PLUGIN_KEY_VAR, *KEY_VARS[1:]):  # plugin beats a generic key
        key = os.environ.get(var, "").strip()
        if key and not key.startswith("${"):  # a placeholder the host left unfilled
            return key
    try:
        lines = settings.key_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        line = line.strip().removeprefix("export ").strip()
        for var in KEY_VARS:
            if line.startswith(var + "="):
                value = line.split("=", 1)[1].strip().strip("'\"")
                if value and not value.startswith("<"):
                    return value
    return ""


def model_unavailable(settings: Settings) -> str:
    """What a 404 means: the model was withdrawn or misspelled, or the endpoint's address is wrong."""
    return (f"{settings.model} is not available at this endpoint. Set NEMOTRON_MCP_MODEL to another model, "
            "or check NEMOTRON_MCP_BASE_URL.")
