"""The Claude Code plugin: its copy of the package matches src/, and it keeps to the directory's rules."""

import importlib.util
import json
from pathlib import Path

import anyio
import pytest

import nemotron_mcp
from nemotron_mcp import config, policy, server

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"
_spec = importlib.util.spec_from_file_location("sync_plugin", ROOT / "scripts" / "sync_plugin.py")
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)


def sources(folder):
    return {p.name: p.read_text(encoding="utf-8") for p in folder.glob("*.py")}


def manifest():
    return json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))


def test_copy_is_in_step():
    hint = "run: uv run python scripts/sync_plugin.py"
    assert sources(PLUGIN / "nemotron_mcp") == sources(ROOT / "src" / "nemotron_mcp"), hint
    assert (PLUGIN / "pyproject.toml").read_text(encoding="utf-8") == sync.project_file(ROOT), hint
    assert (PLUGIN / "LICENSE").read_text(encoding="utf-8") == (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_manifest():
    m = manifest()
    assert m["version"] == nemotron_mcp.__version__
    assert m["userConfig"]["nvidia_api_key"]["sensitive"] is True
    env = m["mcpServers"]["nemotron"]["env"]
    assert env == {config.PLUGIN_KEY_VAR: "${user_config.nvidia_api_key}",
                   config.PLUGIN_BLOCKED_VAR: "${user_config.blocked_paths}"}
    assert "network" not in m  # only declarative, and the directory reports it as unknown
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert market["plugins"][0]["name"] == m["name"]


def test_directory_rules_on_the_project_file():
    text = (PLUGIN / "pyproject.toml").read_text(encoding="utf-8")
    assert "[build-system]" not in text and "[tool" not in text and "dynamic" not in text
    assert "--frozen" in manifest()["mcpServers"]["nemotron"]["args"] and (PLUGIN / "uv.lock").stat().st_size < 256 * 1024


@pytest.mark.parametrize("var", ["NVIDIA_API_KEY", config.PLUGIN_KEY_VAR])
def test_unfilled_key_placeholder_is_not_a_key(monkeypatch, var):
    monkeypatch.setenv(var, "${user_config.nvidia_api_key}")
    assert config.api_key(config.load()) == ""


def test_plugin_key_beats_a_generic_one(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "from-shell")
    monkeypatch.setenv(config.PLUGIN_KEY_VAR, "from-plugin")
    assert config.api_key(config.load()) == "from-plugin"
    monkeypatch.setenv("NEMOTRON_MCP_API_KEY", "explicit")
    assert config.api_key(config.load()) == "explicit"


def test_plugin_blocked_paths_add_to_the_others(monkeypatch, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    monkeypatch.setenv("NEMOTRON_MCP_BLOCKED_PATHS", str(a))
    monkeypatch.setenv(config.PLUGIN_BLOCKED_VAR, str(b))
    extra = config.load().extra_blocked
    assert a.resolve() in extra and b.resolve() in extra
    assert policy.blocked((b / "x.txt").resolve(), extra)


def test_tool_annotations():
    """What a client receives from tools/list. Directories refuse a tool with a hint missing or not a
    boolean, and the hints must match the handler: it can overwrite a file and it calls a provider."""
    [tool] = anyio.run(server.mcp.list_tools)
    sent = tool.model_dump(mode="json", by_alias=True, exclude_none=True)["annotations"]
    hints = {name: sent.get(name) for name in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")}
    assert tool.title and hints == {
        "readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": True}


def test_description_says_it_writes():
    """A host may show only the start of the description: writing must not be left to the argument list."""
    [tool] = anyio.run(server.mcp.list_tools)
    assert "WRITES to disk" in tool.description[:600]
