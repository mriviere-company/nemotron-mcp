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


def test_stats_by_mode(isolated_home, capsys):
    log = config.load().log_file
    log.parent.mkdir(parents=True)
    ts = {"ts": "2026-12-14T10:00:00", "task_chars": 0, "returned_chars": 0}
    rows = [
        {**ts, "files_chars": 40_000, "seconds": 10.0, "output": False, "edit": False, "quoted_chars": 8000},
        {**ts, "files_chars": 4000, "seconds": 20.0, "output": True, "edit": True},
        {**ts, "files_chars": 4000, "seconds": 900.0, "output": True, "edit": True, "error": "edit_failed"},
        {**ts, "files_chars": 4000, "seconds": 5.0, "output": True},  # early logs have no "edit"
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    stats.main(as_json=True)
    out = json.loads(capsys.readouterr().out)
    assert {m: v["calls"] for m, v in out["modes"].items()} == {"answers": 1, "files": 1, "edits": 2}
    edits = out["modes"]["edits"]
    assert edits["errors"] == {"edit_failed": 1} and edits["avoided_k"] == 1.0
    assert edits["median_seconds"] == 20.0  # successful calls only
    assert out["quote"] == {"calls": 1, "quoted_k": 2.0}
    stats.main()
    text = capsys.readouterr().out
    assert "1 (50%)" in text and "Failed edits: 1 edit_failed" in text and "Quoted lines: 1 answer(s), 2.0 k" in text


def test_a_mode_with_only_failures_has_no_median(isolated_home, capsys):
    log = config.load().log_file
    log.parent.mkdir(parents=True)
    row = {"ts": "2026-12-14T10:00:00", "task_chars": 0, "returned_chars": 0, "seconds": 3.0, "error": "no_key"}
    log.write_text(json.dumps(row) + "\n", encoding="utf-8")
    stats.main(as_json=True)
    assert json.loads(capsys.readouterr().out)["modes"]["answers"]["median_seconds"] is None
    stats.main()
    line = next(l for l in capsys.readouterr().out.splitlines() if l.startswith("answers"))
    assert "N/A" in line and " 0 s" not in line
