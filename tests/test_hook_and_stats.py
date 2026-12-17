import json

from nemotron_mcp import config, hook, stats


def payload(path, **extra):
    return {"tool_name": "Read", "tool_input": {"file_path": str(path), **extra}}


def test_hook_denies_full_read_of_a_big_file(isolated_home):
    big = isolated_home / "big.py"
    big.write_text("x = 1\n" * 500)
    out = hook.decide(payload(big), config.load())
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_hook_lets_through_ranges_small_files_and_blocked_files(isolated_home):
    s = config.load()
    big = isolated_home / "big.py"
    big.write_text("x = 1\n" * 500)
    small = isolated_home / "small.py"
    small.write_text("x = 1\n")
    secret = isolated_home / ".env"
    secret.write_text("A=1\n" * 500)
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
    log.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert stats.main(as_json=True) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["calls"] == 2 and out["errors"] == 1
    assert out["weeks"]["2026-12-14"]["avoided_k"] == 100.0
