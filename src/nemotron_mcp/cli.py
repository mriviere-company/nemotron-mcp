"""Command line: `nemotron-mcp` (serve), `setup`, `check`, `stats`, `read-hook`."""

from __future__ import annotations

import argparse
import sys

from nemotron_mcp import __version__


def _check() -> int:
    """Show the effective settings and whether a key is found (never the key itself)."""
    from nemotron_mcp import config

    s = config.load()
    key = config.api_key(s)
    print(f"nemotron-mcp {__version__}")
    print(f"model       {s.model}")
    print(f"base URL    {s.base_url}")
    print(f"API key     {'found' if key else 'MISSING'} (env NEMOTRON_MCP_API_KEY / NVIDIA_API_KEY, "
          f"or {s.key_file})")
    if not key:
        print("            run `nemotron-mcp setup` to add one")
    print(f"log         {s.log_file or 'off'}")
    print(f"write roots {', '.join(str(r) for r in s.write_roots)}")
    if s.extra_blocked:
        print(f"blocked +   {', '.join(str(p) for p in s.extra_blocked)}")
    return 0 if key else 1


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="nemotron-mcp",
        description="MCP server that hands big reads and repetitive edits to another model.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="run the MCP server on stdio (default)")
    stats = sub.add_parser("stats", help="what delegation saved, from the local call log")
    stats.add_argument("--json", action="store_true", help="machine-readable output")
    sub.add_parser("read-hook", help="Claude Code PreToolUse hook for Read (reads JSON on stdin)")
    sub.add_parser("check", help="show settings and whether an API key is found")
    sub.add_parser("setup", help="ask for the API key, check it and save it; register with Claude Code")
    args = parser.parse_args(argv)

    if args.command == "stats":
        from nemotron_mcp import stats as stats_cmd

        sys.exit(stats_cmd.main(as_json=args.json))
    if args.command == "read-hook":
        from nemotron_mcp import hook

        sys.exit(hook.main())
    if args.command == "check":
        sys.exit(_check())
    if args.command == "setup":
        from nemotron_mcp import wizard

        sys.exit(wizard.main())
    from nemotron_mcp import server

    server.serve()
