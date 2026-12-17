import stat
from pathlib import Path
from types import SimpleNamespace

import httpx
import openai
import pytest

from nemotron_mcp import config, wizard

KEY = "nvapi-" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8s9T0"


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


# --- Saving and checking a key ---------------------------------------------------------------------

def test_save_key_writes_a_private_file(tmp_path):
    f = tmp_path / "cfg" / "env"
    wizard.save_key(f, "nvapi-abc")
    assert f.read_text() == "NVIDIA_API_KEY=nvapi-abc\n"
    assert mode(f) == 0o600 and mode(f.parent) == 0o700


def test_save_key_replaces_a_readable_file(tmp_path):
    f = tmp_path / "cfg" / "env"
    f.parent.mkdir()
    f.write_text("NVIDIA_API_KEY=old\n")
    f.chmod(0o644)
    wizard.save_key(f, "nvapi-new")
    assert f.read_text() == "NVIDIA_API_KEY=nvapi-new\n" and mode(f) == 0o600
    assert [p.name for p in f.parent.iterdir()] == ["env"]


class FakeOpenAI:
    error: Exception | None = None
    calls: list[dict] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        FakeOpenAI.calls.append({**self.kwargs, **kwargs})
        if FakeOpenAI.error:
            raise FakeOpenAI.error
        return SimpleNamespace(choices=[])


@pytest.fixture
def fake_openai(monkeypatch):
    FakeOpenAI.error, FakeOpenAI.calls = None, []
    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
    return FakeOpenAI


def test_check_key_classifies_provider_answers(fake_openai):
    settings = config.load()
    request = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
    assert wizard.check_key(settings, KEY) == ("ok", "")
    call = fake_openai.calls[0]
    assert call["max_tokens"] == 1 and call["model"] == settings.model and call["api_key"] == KEY

    fake_openai.error = openai.AuthenticationError(
        f"Invalid key {KEY}", response=httpx.Response(401, request=request), body=None)
    status, detail = wizard.check_key(settings, KEY)
    assert status == "refused" and KEY not in detail and len(detail) <= 160

    fake_openai.error = openai.APIConnectionError(request=request)
    status, detail = wizard.check_key(settings, KEY)
    assert status == "failed" and KEY not in detail
