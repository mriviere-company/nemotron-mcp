"""Starts the MCP server from the plugin folder."""

import os

from nemotron_mcp.server import serve

if __name__ == "__main__":
    # uv starts in the plugin folder: relative paths must mean the user's project.
    project = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if os.path.isdir(project):
        os.chdir(project)
    serve()
