import json

import pytest

from nemotron_mcp import config, hook, stats


def payload(path, **extra):
    return {"tool_name": "Read", "tool_input": {"file_path": str(path), **extra}}


def test_hook_denies_full_read_of_a_big_file(isolated_home):
    big = isolated_home / "big.py"
    big.write_text("x = 1\n" * 500, encoding="utf-8")
    out = hook.decide(payload(big), config.load())
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_hook_lets_through_ranges_small_files_and_blocked_files(isolated_home):
    s = config.load()
    big = isolated_home / "big.py"
    big.write_text("x = 1\n" * 500, encoding="utf-8")
    small = isolated_home / "small.py"
    small.write_text("x = 1\n", encoding="utf-8")
    secret = isolated_home / ".env"
    secret.write_text("A=1\n" * 500, encoding="utf-8")
    assert hook.decide(payload(big, limit=50), s) is None
    assert hook.decide(payload(small), s) is None
    assert hook.decide(payload(secret), s) is None
    assert hook.decide(payload(isolated_home / "missing.py"), s) is None


def test_stats_reads_the_log(isolated_home, capsys):
    log = config.load().log_file
    log.parent.mkdir(parents=True)
    rows = [
        {"ts": "2026-12-14T10:00:00", "files_chars": 400_000, "task_chars": 400, "returned_chars": 3600,
         "prompt_tokens": 100_000, "completion_tokens": 900, "seconds": 30.0},
        {"ts": "2026-12-15T10:00:00", "files_chars": 0, "task_chars": 400, "returned_chars": 100,
         "error": "no_key", "seconds": 0.1},
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert stats.main(as_json=True) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["calls"] == 2 and out["errors"] == 1
    assert out["weeks"]["2026-12-14"]["avoided_k"] == 100.0


def test_failed_calls_save_nothing_but_still_cost(isolated_home, capsys):
    log = config.load().log_file
    log.parent.mkdir(parents=True)
    rows = [
        {"ts": "2026-12-14T10:00:00", "files_chars": 400_000, "task_chars": 400, "returned_chars": 3600},
        # The model read the files, but its whole-file answer went to <file>.nemotron.
        {"ts": "2026-12-14T11:00:00", "files_chars": 800_000, "written_chars": 40_000, "task_chars": 400,
         "returned_chars": 200, "error": "shrink_guard"},
        {"ts": "2026-12-14T12:00:00", "files_chars": 800_000, "task_chars": 400, "returned_chars": 300,
         "error": "APITimeoutError"},
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    stats.main(as_json=True)
    week = json.loads(capsys.readouterr().out)["weeks"]["2026-12-14"]
    assert week["avoided_k"] == 100.0 and week["written_k"] == 0
    assert week["cost_k"] == pytest.approx(5.3 / 4)
    assert week["net_k"] == pytest.approx(100 - 5.3 / 4)
