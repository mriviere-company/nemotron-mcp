"""`nemotron-mcp stats`: what delegation saved Claude, week by week, from the local call log."""

from __future__ import annotations

import json
from datetime import date, datetime

from nemotron_mcp import config

CHARS_PER_TOKEN = 4  # rough average for code and English prose; the log stores characters


def _tokens(rows: list[dict]) -> tuple[float, float, float, float]:
    """(avoided, written, cost, net) in thousands of tokens.

    avoided: file content the model read instead of Claude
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
    secs = sorted(r["seconds"] for r in rows if "seconds" in r)
    median = secs[len(secs) // 2] if secs else 0
    if as_json:
        out = {
            "since": rows[0]["ts"][:10], "calls": len(rows), "errors": errors,
            "weeks": {w: dict(zip(("avoided_k", "written_k", "cost_k", "net_k"), _tokens(g), strict=True),
                         calls=len(g))
                      for w, g in weeks.items()},
            "provider": provider, "median_seconds": median,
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
    print("\n¹ file content the model read instead of Claude   ² code written to disk without Claude")
    print("  (both from successful calls only)")
    print(f"³ task text written and answers read by Claude, failed calls included   (k = thousand tokens, "
          f"≈ {CHARS_PER_TOKEN} characters per token)")
    print(f"Provider: {provider['input_tokens']:,} input tokens, "
          f"{provider['output_tokens']:,} output tokens, median {median:.0f} s per call")
    return 0
