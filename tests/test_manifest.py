"""The Claude Desktop extension: its manifest stays in step with the server, and the bundle holds only what
it needs. Nothing here runs npx or reaches the network."""

import importlib.util
import inspect
import json
import re
import shutil
from pathlib import Path

import pytest

import nemotron_mcp
from nemotron_mcp import config, server

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_mcpb", ROOT / "scripts" / "build_mcpb.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)


@pytest.fixture(scope="module")
def manifest():
    return json.loads((ROOT / "mcpb" / "manifest.json").read_text(encoding="utf-8"))


def test_versions_agree(manifest):
    assert build.version(ROOT) == nemotron_mcp.__version__ == manifest["version"]


def test_env_names_are_read_by_the_server(manifest):
    source = inspect.getsource(config)
    for name in manifest["server"]["mcp_config"]["env"]:
        assert name in config.KEY_VARS or f'"{name}"' in source, name


def test_tool_is_the_server_tool(manifest):
    assert [t["name"] for t in manifest["tools"]] == ["delegate_to_nemotron"]
    assert hasattr(server, "delegate_to_nemotron")


def test_placeholders_declared_and_optional_fields_default_empty(manifest):
    fields = manifest["user_config"]
    used = re.findall(r"\$\{user_config\.(\w+)\}", json.dumps(manifest["server"]["mcp_config"]))
    assert used and set(used) <= set(fields)
    for name, field in fields.items():
        assert field["title"] and field["description"], name
        if not field.get("required"):
            assert field.get("default") == "", name
    key = fields["nvidia_api_key"]
    assert key["sensitive"] is True and key["required"] is True and key["type"] == "string"


def test_manifest_shape(manifest):
    assert manifest["manifest_version"] == "0.4"
    srv = manifest["server"]
    assert srv["type"] == "uv" and (ROOT / srv["entry_point"]).is_file()
    args = srv["mcp_config"]["args"]
    assert srv["mcp_config"]["command"] == "uv" and "--frozen" in args and "--no-dev" in args
    assert args[args.index("--directory") + 1] == "${__dirname}"
    assert srv["mcp_config"]["env"]["NEMOTRON_MCP_MAX_RETURN_CHARS"] == "30000"
    assert manifest["compatibility"]["platforms"] == ["darwin", "win32"]
    assert config.KEY_PAGE in manifest["user_config"]["nvidia_api_key"]["description"]
    assert config.KEY_PAGE in manifest["long_description"]


def test_stage_holds_only_the_bundle_files(tmp_path):
    repo = tmp_path / "repo"
    for rel in ("mcpb/manifest.json", "pyproject.toml", "uv.lock", "LICENSE", "README.md"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, repo / rel)
    shutil.copytree(ROOT / "src", repo / "src", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for junk in (".venv/x", "src/nemotron_mcp/__pycache__/a.pyc", "tests/t.py", ".env", "dist/old.mcpb"):
        (repo / junk).parent.mkdir(parents=True, exist_ok=True)
        (repo / junk).write_text("x", encoding="utf-8")
    dest = tmp_path / "stage"
    build.stage(repo, dest)
    staged = {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()}
    sources = {f"src/nemotron_mcp/{p.name}" for p in (ROOT / "src" / "nemotron_mcp").glob("*.py")}
    assert staged == {"manifest.json", "pyproject.toml", "uv.lock", "LICENSE", "README.md"} | sources


def test_check_tag():
    assert build.check_tag(ROOT, "v" + nemotron_mcp.__version__) == nemotron_mcp.__version__
    with pytest.raises(SystemExit):
        build.check_tag(ROOT, "v9.9.9")


def test_changelog_section(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [0.2.0] - 2026-12-20\n### Added\n- x\n\n## [0.1.0]\n- y\n", encoding="utf-8")
    assert build.changelog_section(tmp_path, "0.2.0") == "### Added\n- x"
    with pytest.raises(SystemExit):
        build.changelog_section(tmp_path, "0.3.0")


def test_main_writes_notes_into_a_new_folder(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(build, "_npx", lambda *args: calls.append(args[0]))
    notes = tmp_path / "new" / "notes.md"
    assert build.main(["--tag", "v" + nemotron_mcp.__version__, "--notes", str(notes),
                       "--out", str(tmp_path / "out")]) == 0
    assert notes.read_text(encoding="utf-8").strip() and calls == ["validate", "pack"]


def test_release_checkout_drops_the_token():
    # mcpb and its npm dependencies run in this job: the write token must not stay in .git/config.
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "persist-credentials: false" in text


def test_own_privacy_policy_is_listed(manifest):
    """Directories look for the extension's own policy, not only the provider's."""
    own = [u for u in manifest["privacy_policies"] if u.endswith("/nemotron-mcp/blob/main/PRIVACY.md")]
    assert own and (ROOT / "PRIVACY.md").is_file()


def test_registry_entry():
    entry = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    assert entry["name"] == "io.github.mriviere-company/nemotron-mcp" and len(entry["description"]) <= 100
    source = inspect.getsource(config)
    for var in entry["packages"][0]["environmentVariables"]:
        assert var["name"] in config.KEY_VARS or f'"{var["name"]}"' in source
        assert var.get("isSecret", False) == var["name"].endswith("_KEY")
