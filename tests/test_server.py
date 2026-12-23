"""The tool end to end, with a fake provider instead of the network."""

import json
from types import SimpleNamespace

import pytest

from nemotron_mcp import server


class FakeProvider:
    def __init__(self, content, finish_reason="stop"):
        self.content, self.finish_reason, self.prompts = content, finish_reason, []

    def __call__(self, settings, key, system, prompt, effort):
        self.prompts.append((system, prompt, effort))
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=50),
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.content),
                                     finish_reason=self.finish_reason)],
        )


@pytest.fixture
def project(isolated_home, monkeypatch):
    root = isolated_home / "project"
    root.mkdir()
    (root / "app.py").write_text("# The app.\n# Two comment lines.\n\nx = 1\n", encoding="utf-8")
    (root / ".env").write_text("TOKEN=s3cr3t-value\n", encoding="utf-8")
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")
    return root


def install(monkeypatch, content, finish_reason="stop"):
    fake = FakeProvider(content, finish_reason)
    monkeypatch.setattr(server, "_complete", fake)
    return fake


def test_answer_mode_never_sends_secrets_and_logs_no_content(project, monkeypatch, isolated_home):
    fake = install(monkeypatch, "x is set at `app.py:4`.")
    out = server.delegate_to_nemotron("Where is x set?", [str(project)], "none")
    assert out.startswith("x is set at")
    _, prompt, effort = fake.prompts[0]
    assert "4\tx = 1" in prompt and "s3cr3t" not in prompt and effort == "none"
    log = (isolated_home / ".local/state/nemotron-mcp/calls.jsonl").read_text(encoding="utf-8")
    entry = json.loads(log)
    assert entry["prompt_tokens"] == 1000 and "Where is x" not in log and "s3cr3t" not in log


def test_output_path_writes_the_file(project, monkeypatch):
    install(monkeypatch, "# The app.\n# Two comment lines.\n\nx = 2\n")
    out = server.delegate_to_nemotron("Set x to 2", [str(project / "app.py")], "high",
                                      output_path=str(project / "app.py"))
    assert out.startswith("Written:")
    assert (project / "app.py").read_text(encoding="utf-8").endswith("x = 2\n")


def test_edit_path_applies_blocks(project, monkeypatch):
    install(monkeypatch, "<<<<<<< SEARCH\n\nx = 1\n=======\n\nx = 3\n>>>>>>> REPLACE\n")
    out = server.delegate_to_nemotron("Set x to 3", None, "high", edit_path=str(project / "app.py"))
    assert out.startswith("Applied:"), out
    assert "x = 3" in (project / "app.py").read_text(encoding="utf-8")


def test_python_syntax_error_is_reported(project, monkeypatch):
    install(monkeypatch, "# The app.\n# Two comment lines.\n\nx = (\n")
    out = server.delegate_to_nemotron("Break it", None, "high", output_path=str(project / "app.py"))
    assert "SYNTAX ERROR line 4" in out


def test_cut_answer_is_not_written(project, monkeypatch):
    install(monkeypatch, "x = 9\n", finish_reason="length")
    out = server.delegate_to_nemotron("Rewrite", None, "high", output_path=str(project / "app.py"))
    assert out.startswith("NOT WRITTEN")
    assert (project / "app.py").read_text(encoding="utf-8").endswith("x = 1\n")


def test_refusals(project, monkeypatch):
    install(monkeypatch, "unused")
    assert server.delegate_to_nemotron("t", None, "high", output_path="/etc/x.conf").startswith("REFUSED")
    assert server.delegate_to_nemotron("t", None, "high",
                                       output_path=str(project / ".env")).startswith("REFUSED")
    assert server.delegate_to_nemotron("t", None, "extreme").startswith("REFUSED")
    both = server.delegate_to_nemotron("t", None, "high", output_path="a", edit_path="b")
    assert both.startswith("REFUSED")


@pytest.mark.parametrize("rel", [".env", ".git/hooks/pre-commit", "/etc/x.conf"])
def test_forbidden_output_path_costs_no_provider_call(project, monkeypatch, rel):
    fake = install(monkeypatch, "x = 2\n")
    out = server.delegate_to_nemotron("t", [str(project)], "high", output_path=str(project / rel))
    assert out.startswith("REFUSED: writing is not allowed here")
    assert fake.prompts == []


def test_edit_path_that_cannot_be_sent_costs_no_provider_call(project, monkeypatch):
    fake = install(monkeypatch, "unused")
    f = project / "settings.py"
    f.write_text("KEY = 'ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8" + "'\n", encoding="utf-8")
    out = server.delegate_to_nemotron("t", None, "high", edit_path=str(f))
    assert out.startswith("REFUSED: edit_path") and "settings.py:1 (GitHub token)" in out
    assert fake.prompts == []


def test_missing_key(isolated_home, monkeypatch):
    install(monkeypatch, "unused")
    out = server.delegate_to_nemotron("t")
    assert out.startswith("ERROR: no API key") and "nemotron-mcp setup" in out
    assert "own terminal" in out and "never ask" in out.lower()


def test_key_file(isolated_home, monkeypatch):
    from nemotron_mcp import config

    key_file = isolated_home / ".config" / "nemotron-mcp" / "env"
    key_file.parent.mkdir(parents=True)
    key_file.write_text("export NVIDIA_API_KEY='nvapi-from-file'\n", encoding="utf-8")
    assert config.api_key(config.load()) == "nvapi-from-file"


def test_long_answer_is_truncated_to_a_file(project, monkeypatch):
    install(monkeypatch, "word " * 5000)
    monkeypatch.setenv("NEMOTRON_MCP_MAX_RETURN_CHARS", "1000")
    out = server.delegate_to_nemotron("Summarize", None, "none")
    assert "truncated" in out and len(out) < 1500


def test_quote_adds_the_cited_lines(project, monkeypatch):
    fake = install(monkeypatch, "x is set at `app.py:3-4`.")
    out = server.delegate_to_nemotron("Where?", [str(project)], "none", quote=True)
    assert out.startswith("x is set at") and "--- app.py:3-4 ---\n3\t\n4\tx = 1" in out
    assert server.SYSTEM_QUOTE in fake.prompts[0][0]
    out = server.delegate_to_nemotron("Where?", [str(project)], "none")
    assert "quoted" not in out and server.SYSTEM_QUOTE not in fake.prompts[1][0]


def test_quotes_leave_the_answer_within_its_limit(project, monkeypatch):
    install(monkeypatch, "See `app.py:4`. " + "word " * 5000)
    monkeypatch.setenv("NEMOTRON_MCP_MAX_RETURN_CHARS", "1000")
    out = server.delegate_to_nemotron("Where?", [str(project)], "none", quote=True)
    assert "truncated" in out and "[not quoted, no room left: app.py:2-4]" in out and len(out) < 1500


LATIN = "# Café\nprix = 'élevé'\n".encode("cp1252")


def test_answer_mode_says_which_files_are_not_utf8(project, monkeypatch):
    fake = install(monkeypatch, "ok")
    (project / "legacy.py").write_bytes(LATIN)
    out = server.delegate_to_nemotron("Summarize", [str(project / "legacy.py"), str(project / "app.py")], "none")
    assert "prix = 'lev'" in fake.prompts[0][1]  # sent as before
    assert f"1 file(s) not valid UTF-8, sent without the bytes that are not: {project / 'legacy.py'}" in out


def test_edit_path_on_a_file_that_is_not_utf8_costs_no_provider_call(project, monkeypatch, isolated_home):
    fake = install(monkeypatch, "<<<<<<< SEARCH\nprix\n=======\nprice\n>>>>>>> REPLACE\n")
    (project / "legacy.py").write_bytes(LATIN)
    out = server.delegate_to_nemotron("Rename", None, "high", edit_path=str(project / "legacy.py"))
    assert out.startswith("REFUSED:") and "not valid UTF-8" in out and "yourself" in out and len(out) < 250
    assert fake.prompts == [] and (project / "legacy.py").read_bytes() == LATIN
    log = (isolated_home / ".local/state/nemotron-mcp/calls.jsonl").read_text(encoding="utf-8")
    assert json.loads(log)["error"] == "not_utf8"


def test_output_path_on_a_file_that_is_not_utf8_costs_no_provider_call(project, monkeypatch, isolated_home):
    fake = install(monkeypatch, "# Café\nprice = 'élevé'\n")
    (project / "legacy.py").write_bytes(LATIN)
    out = server.delegate_to_nemotron("Rename", [str(project / "legacy.py")], "high",
                                      output_path=str(project / "legacy.py"))
    assert out.startswith("REFUSED:") and "not valid UTF-8" in out and "yourself" in out
    assert fake.prompts == [] and (project / "legacy.py").read_bytes() == LATIN
    log = (isolated_home / ".local/state/nemotron-mcp/calls.jsonl").read_text(encoding="utf-8")
    assert json.loads(log)["error"] == "not_utf8"


def test_edit_target_also_found_in_a_folder_is_sent_once(project, monkeypatch):
    fake = install(monkeypatch, "<<<<<<< SEARCH\n\nx = 1\n=======\n\nx = 3\n>>>>>>> REPLACE\n")
    out = server.delegate_to_nemotron("Set x to 3", [str(project)], "high", edit_path=str(project / "app.py"))
    assert out.startswith("Applied:"), out
    prompt = fake.prompts[0][1]
    assert prompt.count(f"--- FILE: {project / 'app.py'} ---") == 1 and prompt.count("x = 1") == 1
