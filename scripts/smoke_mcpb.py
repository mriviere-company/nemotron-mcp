"""Start a built Claude Desktop extension, or the Claude Code plugin, as its host does, and list its tools.

    python scripts/smoke_mcpb.py dist/nemotron-mcp-<version>.mcpb
    python scripts/smoke_mcpb.py plugin

Stdlib only; needs uv. No API key and no call to the provider: it proves that the bundle starts.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

LIMIT = 180  # seconds: the first launch downloads the dependencies


def main(bundle: str) -> int:
    with tempfile.TemporaryDirectory(prefix="nemotron-smoke-", ignore_cleanup_errors=True) as d:
        if Path(bundle).is_dir():
            shutil.copytree(bundle, d, dirs_exist_ok=True)
            manifest = json.loads((Path(d) / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
            cfg = manifest["mcpServers"]["nemotron"]
        else:
            zipfile.ZipFile(bundle).extractall(d)
            manifest = json.loads((Path(d) / "manifest.json").read_text(encoding="utf-8"))
            cfg = manifest["server"]["mcp_config"]
        cmd = [cfg["command"], *(a.replace("${__dirname}", d).replace("${CLAUDE_PLUGIN_ROOT}", d)
                                 for a in cfg["args"])]
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                encoding="utf-8", env={**env, "NVIDIA_API_KEY": "fake"})
        timer = threading.Timer(LIMIT, proc.kill)
        timer.start()

        def send(**message) -> None:
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
            proc.stdin.flush()

        def answer() -> dict:
            line = proc.stdout.readline()
            if not line:
                raise SystemExit("The server stopped, or did not answer in time (see its error above).")
            return json.loads(line)["result"]

        try:
            send(id=1, method="initialize", params={
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "smoke", "version": "0"}})
            answer()
            send(method="notifications/initialized")
            send(id=2, method="tools/list")
            tools = [t["name"] for t in answer()["tools"]]
        finally:
            timer.cancel()
            try:
                proc.stdin.close()  # the server stops when its input ends
                proc.wait(timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait()
    expected = ["delegate_to_nemotron"]
    if tools != expected:
        raise SystemExit(f"Tools {tools}, expected {expected}.")
    print(f"OK: {Path(bundle).name} starts and lists {', '.join(tools)}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
