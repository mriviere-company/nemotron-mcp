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
    ".claude/projects/-home-me-app/0b1c.jsonl", ".claude/history.jsonl", ".claude/file-history/0b1c/a.py",
    ".claude/paste-cache/1a2b.txt", ".claude/shell-snapshots/snapshot-bash-1.sh",
    "project/prod.env", "project/secrets.env", "project/app.env.local", "project/credentials.yml",
    "project/credentials.csv", "project/credentials.json.bak", "project/secrets.py", "project/.secrets",
    "project/k8s/secret.yaml", "project/prod-secrets.yaml", "project/client_secret_123.json",
    "project/infra/prod.auto.tfvars.json", "project/service-account-prod.json",
    "project/my_service_account.json", "site/wp-config.php", "project/.env\nodd",
    "claude-config/.claude.json", "project/id_token.txt", "project/auth/id_token.json",
    ".my.cnf", "project/.my.cnf", "keys/server.ppk", ".vault-token", "project/config.env.production",
    "project/app.env.staging",
])
def test_sensitive_files_are_blocked(isolated_home, rel):
    assert blocked((isolated_home / rel).resolve())


@pytest.mark.parametrize("rel", [
    ".claude/CLAUDE.md", ".claude/agents/reviewer.md", ".claude/skills/deploy/SKILL.md",
    "project/src/main.py", "project/.env.example", "project/.env.sample", "project/src/token.ts",
    "project/src/id_generator.py", "project/README.md", "project/.github/workflows/ci.yml",
    "project/src/env.ts", "project/src/vite-env.d.ts", "project/prod.env.example",
    "project/config/secrets.yaml.example", "project/src/CredentialsForm.tsx",
    "project/src/secret.service.ts", "project/src/secret_manager.py",
    "project/helm/templates/serviceaccount.yaml", "site/wp-config-sample.php",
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


def test_claude_config_dir_records_are_blocked(isolated_home, tmp_path, monkeypatch):
    custom = tmp_path / "claude-config"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom))
    assert blocked((custom / "projects" / "app" / "session.jsonl").resolve())
    assert not blocked((custom / "CLAUDE.md").resolve())


def test_custom_key_file_is_blocked(isolated_home, tmp_path, monkeypatch):
    key_file = tmp_path / "keys" / "nemotron.env.txt"
    monkeypatch.setenv("NEMOTRON_MCP_KEY_FILE", str(key_file))
    assert blocked(key_file.resolve(), config.load().extra_blocked)
