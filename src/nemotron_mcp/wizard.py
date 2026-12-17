"""`nemotron-mcp setup`: ask for the API key, check it, and save it where the server reads it."""

from __future__ import annotations

import os
from pathlib import Path

from nemotron_mcp.config import Settings


def save_key(path: Path, key: str) -> None:
    """Write the key file: folder 0700, file created 0600 then moved into place, so the key is never
    readable by others, even for a moment."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"NVIDIA_API_KEY={key}\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def check_key(settings: Settings, key: str) -> tuple[str, str]:
    """One tiny request to the endpoint: ("ok", ""), ("refused", why) when the key is rejected, or
    ("failed", why) for anything else. No file content is sent, and `why` never holds the key."""
    import openai

    client = openai.OpenAI(base_url=settings.base_url, api_key=key, timeout=30)
    try:
        client.chat.completions.create(model=settings.model, max_tokens=1,
                                       messages=[{"role": "user", "content": "Reply OK."}])
    except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
        return "refused", _detail(e, key)
    except Exception as e:  # noqa: BLE001 - any other failure is reported, never raised
        return "failed", _detail(e, key)
    return "ok", ""


def _detail(error: Exception, key: str) -> str:
    return f"{type(error).__name__}: {error}".replace(key, "<key>")[:160]
