"""`nemotron-mcp stats`: what delegation saved Claude, week by week, from the local call log."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime

from nemotron_mcp import config

MODES = ("answers", "files", "edits")  # no path, output_path, edit_path
CHARS_PER_TOKEN = 4  # rough average for code and English prose; the log stores characters


def _tokens(rows: list[dict]) -> tuple[float, float, float, float]:
    """(avoided, written, cost, net) in thousands of tokens.

    avoided: file content the model read instead of Claude; at most, as Claude might have read only parts
    written: code written to disk that Claude did not have to write
    cost:    task text Claude wrote plus the answers Claude read

    A failed or refused call saves nothing, even when the model read the files: its cost still counts.
    """
    k = CHARS_PER_TOKEN * 1000
    ok = [r for r in rows if not r.get("error")]
    avoided = sum(r.get("files_chars", 0) for r in ok) / k
    written = sum(r.get("written_chars", 0) for r in ok) / k
    cost = sum(r.get("task_chars", 0) + r.get("returned_chars", 0) for r in rows) / k
    return avoided, written, cost, avoided + written - cost


def _median(rows: list[dict]) -> float | None:
    """None without any timed call: 0 would read as an instant answer."""
    secs = sorted(r["seconds"] for r in rows if "seconds" in r)
    return secs[len(secs) // 2] if secs else None


def _mode(row: dict) -> str:
    return "edits" if row.get("edit") else "files" if row.get("output") else "answers"


def _by_mode(rows: list[dict]) -> dict[str, dict]:
    """Per mode: calls, failures by error code, median time of the successful calls, and tokens."""
    out = {}
    for mode in MODES:
        group = [r for r in rows if _mode(r) == mode]
        if group:
            avoided, written, cost, net = _tokens(group)
            out[mode] = {
                "calls": len(group), "errors": dict(Counter(r["error"] for r in group if r.get("error"))),
                "median_seconds": _median([r for r in group if not r.get("error")]),
                "avoided_k": avoided, "written_k": written, "cost_k": cost, "net_k": net,
            }
    return out


def _week(ts: str) -> str:
    day = datetime.fromisoformat(ts).date()
    return str(date.fromordinal(day.toordinal() - day.weekday()))


def main(as_json: bool = False) -> int:
    settings = config.load()
    log = settings.log_file
    if log is None or not log.exists():
        print("No call logged yet." if log else "Logging is off (NEMOTRON_MCP_LOG).")
        return 0
    rows = []
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    if not rows:
        print("No call logged yet.")
        return 0
    weeks: dict[str, list[dict]] = {}
    for r in rows:
        weeks.setdefault(_week(r["ts"]), []).append(r)
    errors = sum(1 for r in rows if r.get("error"))
    provider = {
        "input_tokens": sum(r.get("prompt_tokens", 0) for r in rows),
        "output_tokens": sum(r.get("completion_tokens", 0) for r in rows),
        "seconds": round(sum(r.get("seconds", 0) for r in rows)),
    }
    median = _median(rows) or 0
    modes = _by_mode(rows)
    quoting = [r for r in rows if "quoted_chars" in r]
    quoted = {"calls": len(quoting),
              "quoted_k": sum(r["quoted_chars"] for r in quoting) / (CHARS_PER_TOKEN * 1000)}
    if as_json:
        out = {
            "since": rows[0]["ts"][:10], "calls": len(rows), "errors": errors,
            "weeks": {w: dict(zip(("avoided_k", "written_k", "cost_k", "net_k"), _tokens(g), strict=True),
                         calls=len(g))
                      for w, g in weeks.items()},
            "modes": modes, "quote": quoted, "provider": provider, "median_seconds": median,
        }
        print(json.dumps(out, indent=1))
        return 0
    print(f"Since {rows[0]['ts'][:10]}: {len(rows)} calls ({errors} failed or refused)\n")
    fmt = "{:<12} {:>7} {:>10} {:>10} {:>10} {:>10}"
    print(fmt.format("Week of", "Calls", "Avoided¹", "Written²", "Cost³", "Net"))
    for week, group in weeks.items():
        print(fmt.format(week, len(group), *(f"{v:,.1f} k" for v in _tokens(group))))
    print("-" * 64)
    print(fmt.format("Total", len(rows), *(f"{v:,.1f} k" for v in _tokens(rows))))
    print("\n" + fmt.format("By mode", "Calls", "Failed", "Median", "Avoided¹", "Net"))
    for mode, m in modes.items():
        failed = sum(m["errors"].values())
        secs = m["median_seconds"]
        print(fmt.format(mode, m["calls"], f"{failed} ({failed / m['calls']:.0%})",
                         "N/A" if secs is None else f"{secs:.0f} s",
                         f"{m['avoided_k']:,.1f} k", f"{m['net_k']:,.1f} k"))
    for mode, m in modes.items():
        if m["errors"]:
            print(f"Failed {mode}: "
                  + ", ".join(f"{n} {e}" for e, n in sorted(m["errors"].items(), key=lambda x: -x[1])))
    if quoting:
        print(f"Quoted lines: {quoted['calls']} answer(s), {quoted['quoted_k']:,.1f} k, included in the cost")
    print("\n¹ at most: file content the model read, as if Claude would have read all of it")
    print("² code written to disk without Claude   (both from successful calls only)")
    print(f"³ task text written and answers read by Claude, failed calls included   (k = thousand tokens, "
          f"≈ {CHARS_PER_TOKEN} characters per token)")
    print(f"Provider: {provider['input_tokens']:,} input tokens, "
          f"{provider['output_tokens']:,} output tokens, median {median:.0f} s per call")
    return 0
