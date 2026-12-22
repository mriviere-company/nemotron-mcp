import dataclasses

import pytest

from nemotron_mcp import config


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test runs with a fake home and no real key, log or config."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # what Path.home() reads on Windows
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "NEMOTRON_MCP_API_KEY",
                "NVIDIA_API_KEY", "NEMOTRON_MCP_KEY_FILE", "NEMOTRON_MCP_LOG", "NEMOTRON_MCP_WRITE_ROOTS",
                "NEMOTRON_MCP_BLOCKED_PATHS", "NEMOTRON_MCP_MODEL", "NEMOTRON_MCP_BASE_URL",
                "CLAUDE_CONFIG_DIR", config.PLUGIN_KEY_VAR, config.PLUGIN_BLOCKED_VAR):
        monkeypatch.delenv(var, raising=False)
    return home


@pytest.fixture
def settings(tmp_path):
    return dataclasses.replace(config.load(), write_roots=(tmp_path.resolve(),),
                               overflow_dir=tmp_path / "overflow")
