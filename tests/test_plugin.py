"""The Claude Code plugin: its copy of the package matches src/, and it keeps to the directory's rules."""

import importlib.util
import json
from pathlib import Path

import nemotron_mcp
from nemotron_mcp import config, server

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
    assert set(env) == {"NVIDIA_API_KEY", "NEMOTRON_MCP_BLOCKED_PATHS"}
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert market["plugins"][0]["name"] == m["name"]


def test_directory_rules_on_the_project_file():
    text = (PLUGIN / "pyproject.toml").read_text(encoding="utf-8")
    assert "[build-system]" not in text and "[tool" not in text and "dynamic" not in text
    assert "--frozen" in manifest()["mcpServers"]["nemotron"]["args"] and (PLUGIN / "uv.lock").stat().st_size < 256 * 1024


def test_unfilled_key_placeholder_is_not_a_key(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "${user_config.nvidia_api_key}")
    assert config.api_key(config.load()) == ""


def test_tool_annotations():
    tool = server.mcp._tool_manager.list_tools()[0]
    assert tool.title and tool.annotations.destructiveHint is True and tool.annotations.readOnlyHint is False
