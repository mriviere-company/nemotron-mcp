# Privacy policy

Last updated: December 22, 2026. It covers nemotron-mcp in all its forms: the command line tool, the Claude Code plugin and the Claude Desktop extension.

**The author collects nothing.** The software runs on your machine, has no telemetry, and never contacts a server of the author.

**What is sent, and to whom.** When Claude calls the tool, the task text and the files it names are sent to the model provider, with your API key. By default that is NVIDIA (`integrate.api.nvidia.com`); you can choose another provider with `NEMOTRON_MCP_BASE_URL`. `nemotron-mcp setup` also sends a one-token request to check your key. Known kinds of secret files are refused, but personal or confidential data in ordinary files is not detected.

**What the provider does with it.** The provider's own terms apply. NVIDIA's API trial terms, read in December 2026, let NVIDIA use what you send to improve its products. See the terms linked from the [model page](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b) and [NVIDIA's privacy policy](https://www.nvidia.com/en-us/about-nvidia/privacy-policy/).

**What stays on your machine**, until you delete it:
- your API key: in `~/.config/nemotron-mcp/env`, or in the credential store of Claude Code or Claude Desktop;
- a log of sizes, durations and error codes, never contents: `~/.local/state/nemotron-mcp/calls.jsonl` (`NEMOTRON_MCP_LOG=off` turns it off);
- long answers: `~/.cache/nemotron-mcp`, and refused edits: `<file>.nemotron` beside the file.

**Contact:** [GitHub issues](https://github.com/mriviere-company/nemotron-mcp/issues), or a [private security report](https://github.com/mriviere-company/nemotron-mcp/security/advisories/new).
