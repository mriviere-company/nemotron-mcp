from pathlib import Path

import pytest

from nemotron_mcp import config
from nemotron_mcp.policy import blocked, writable


@pytest.mark.parametrize("rel", [
    ".ssh/id_ed25519", ".aws/credentials", ".config/gh/hosts.yml", ".kube/config", ".claude.json",
    ".claude/.credentials.json", ".bashrc", ".zsh_history", ".config/nemotron-mcp/env",
    "project/.env", "project/.env.production", "project/certs/server.key", "project/infra/prod.tfvars",
    "project/infra/terraform.tfstate", "project/secrets.yaml", "project/id_rsa", "project/.npmrc",
    "project/infra/terraform.tfstate.backup", "backups/terraform.tfstate.2026-10-28", "android/upload.jks",
    "release.keystore", "app/config/service-account.json",
])
def test_sensitive_files_are_blocked(isolated_home, rel):
    assert blocked((isolated_home / rel).resolve())


@pytest.mark.parametrize("rel", [
    "project/src/main.py", "project/.env.example", "project/.env.sample", "project/src/token.ts",
    "project/src/id_generator.py", "project/README.md", "project/.github/workflows/ci.yml",
])
def test_ordinary_files_are_not_blocked(isolated_home, rel):
    assert not blocked((isolated_home / rel).resolve())


def test_extra_blocked_paths(isolated_home, monkeypatch):
    private = isolated_home / "clients"
    monkeypatch.setenv("NEMOTRON_MCP_BLOCKED_PATHS", str(private))
    extra = config.load().extra_blocked
    assert blocked((private / "a" / "notes.md").resolve(), extra)
    assert not blocked((isolated_home / "project" / "notes.md").resolve(), extra)


def test_writes_stay_inside_roots(isolated_home, tmp_path):
    roots = (isolated_home.resolve(),)
    assert writable((isolated_home / "project" / "src" / "a.py").resolve(), roots)
    assert not writable(Path("/etc/passwd"), roots)
    assert not writable((tmp_path / "elsewhere.py").resolve(), roots)


@pytest.mark.parametrize("rel", [
    ".bashrc", ".claude/settings.json", ".config/fish/config.fish", "project/.git/hooks/pre-commit",
    "project/.env",
])
def test_writes_refused_in_risky_places(isolated_home, rel):
    assert not writable((isolated_home / rel).resolve(), (isolated_home.resolve(),))


def test_hidden_home_folder_writable_only_when_named_as_root(isolated_home):
    skills = (isolated_home / ".claude" / "skills").resolve()
    target = skills / "mine" / "SKILL.md"
    assert not writable(target, (isolated_home.resolve(),))
    assert writable(target, (isolated_home.resolve(), skills))


def test_project_dot_folders_are_writable(isolated_home):
    target = (isolated_home / "project" / ".github" / "workflows" / "ci.yml").resolve()
    assert writable(target, (isolated_home.resolve(),))
