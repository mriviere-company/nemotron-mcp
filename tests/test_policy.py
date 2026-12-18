import os
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from nemotron_mcp import config
from nemotron_mcp.policy import blocked, hidden_home_folder, writable, wsl_home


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


# --- Claude Desktop, AppData and Library, WSL homes ----------------------------------------------

@pytest.mark.parametrize("rel", [
    "AppData/Roaming/Claude/claude_desktop_config.json",
    "AppData/Local/Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude/claude_desktop_config.json",
    "Library/Application Support/Claude/claude_desktop_config.json",
    ".config/Claude/claude_desktop_config.json",
    "AppData/Roaming/GitHub CLI/hosts.yml", "AppData/Roaming/gcloud/credentials.db",
    "AppData/Roaming/Mozilla/Firefox/Profiles/x/logins.json",
    "AppData/Local/Google/Chrome/User Data/Default/Cookies",
    "AppData/Local/Microsoft/Edge/User Data/Default/Login Data",
    "Library/Application Support/Firefox/Profiles/x/logins.json",
    "Library/Application Support/Microsoft Edge/Default/Cookies",
])
def test_desktop_and_app_data_secrets_blocked(isolated_home, rel):
    assert blocked((isolated_home / rel).resolve())


def test_appdata_env_claude_folder_blocked(isolated_home, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert blocked((tmp_path / "roaming" / "Claude" / "config.json").resolve())


@pytest.mark.parametrize("rel", [
    "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/run.bat",
    "Library/LaunchAgents/evil.plist",
])
def test_no_writes_in_appdata_or_library(isolated_home, rel):
    assert not writable((isolated_home / rel).resolve(), [isolated_home.resolve()])
    assert writable((isolated_home / rel).resolve(), [(isolated_home / rel).parent.resolve()])


W = PureWindowsPath


@pytest.mark.parametrize("p", [
    r"\\wsl.localhost\Ubuntu\home\edr\.ssh\config", r"\\wsl$\Ubuntu\home\edr\.claude\projects\s.jsonl",
    r"\\wsl.localhost\Ubuntu\home\edr\.claude.json", r"\\wsl.localhost\Ubuntu\home\edr\.config\nemotron-mcp\env",
    r"\\WSL.LOCALHOST\ubuntu\home\edr\.config\gh\hosts.yml", "//wsl.localhost/Ubuntu/home/edr/.aws/config",
    r"\\wsl.localhost\Ubuntu\root\.kube\config",
])
def test_wsl_home_spellings(p):
    assert blocked(W(p))


def test_wsl_project_file_sent_and_writable():
    f = W(r"\\wsl.localhost\Ubuntu\home\edr\proj\main.py")
    assert not blocked(f)
    assert writable(f, [W(r"C:\Users\u")], wsl=True)
    assert not writable(f, [W(r"C:\Users\u")], wsl=False)
    assert not writable(W(r"\\wsl.localhost\Ubuntu\home\edr\.config\app.toml"), [], wsl=True)
    assert wsl_home(W(r"C:\Users\u\x.py")) is None
    assert wsl_home(f) == W(r"\\wsl.localhost\Ubuntu\home\edr")


def test_wsl_roots_only_with_default_roots(isolated_home, monkeypatch):
    assert config.load().wsl_write_roots
    monkeypatch.setenv("NEMOTRON_MCP_WRITE_ROOTS", str(isolated_home))
    assert not config.load().wsl_write_roots


def test_blocked_paths_quoted_or_padded(isolated_home, tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    monkeypatch.setenv("NEMOTRON_MCP_BLOCKED_PATHS", f' "{a}" {os.pathsep} {b} {os.pathsep}')
    extra = config.load().extra_blocked
    assert blocked((a / "x.txt").resolve(), extra) and blocked((b / "y.txt").resolve(), extra)


def test_unsubstituted_placeholder_ignored(isolated_home, monkeypatch):
    monkeypatch.setenv("NEMOTRON_MCP_BLOCKED_PATHS", "${user_config.blocked_paths}")
    assert all("user_config" not in str(p) for p in config.load().extra_blocked)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths are case-insensitive")
def test_case_variants_blocked_on_windows(isolated_home):
    p = Path(str(isolated_home / "AppData/Roaming/Claude/x.json").lower())
    assert blocked(p.resolve())



# --- Found by the final review ---------------------------------------------------------------------

def test_blocked_paths_pasted_together(isolated_home, tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c d"
    for value in (f'"{a}"\r\n"{b}"\r\n"{c}"', f'"{a}""{b}""{c}"', f"{a}\n{b}\n{c}"):
        assert config._paths(value) == (a.resolve(), b.resolve(), c.resolve()), value


def test_both_wsl_spellings_match_blocked_entries():
    for entry, f in ((r"\\wsl$\Ubuntu\home\edr\docs", r"\\wsl.localhost\Ubuntu\home\edr\docs\a.txt"),
                     (r"\\wsl.localhost\Ubuntu\home\edr\docs", r"\\wsl$\ubuntu\home\edr\docs\a.txt")):
        assert blocked(W(f), (W(entry),)), (entry, f)


@pytest.mark.parametrize("p", [
    PurePosixPath("/mnt/c/Users/u/AppData/Local/Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude/x.json"),
    PurePosixPath("/mnt/c/Users/u/AppData/Roaming/Claude/claude_desktop_config.json"),
    PurePosixPath("/mnt/d/users/u/.ssh/config"),
    W(r"\\wsl.localhost\Ubuntu\mnt\c\Users\u\AppData\Roaming\Claude\claude_desktop_config.json"),
])
def test_windows_home_seen_from_wsl(p):
    assert blocked(p)


def test_windows_home_seen_from_wsl_hides_appdata():
    appdata = PurePosixPath("/mnt/c/Users/u/AppData")
    assert hidden_home_folder(appdata / "Roaming" / "x") == appdata
    assert not blocked(PurePosixPath("/mnt/c/Users/u/projects/app/main.py"))
