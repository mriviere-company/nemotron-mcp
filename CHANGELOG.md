# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- A Claude Desktop extension (`.mcpb`, Windows and macOS): Claude Desktop asks for the NVIDIA key at install, with the link to get one, and stores it as a secret. CI builds it on every push; a `v*` tag drafts a GitHub Release with the file attached.
- Windows support: CI runs on Windows, Linux and macOS.
- `nemotron-mcp setup`: shows the NVIDIA page where keys are created, asks for the key without displaying it, checks it with a one-token request, saves it readable only by the user, and offers to register the server with Claude Code. A key piped on standard input is checked and saved with no question. A kept key file that others could read is made private; the check makes one try instead of three and says so; a key that cannot be saved is reported without a traceback. The "no API key" error and `nemotron-mcp check` point to it.

### Security
- Claude Desktop's configuration folders (`claude_desktop_config.json` holds the env of every MCP server), and the browser and tool secret folders under `AppData` and `~/Library`, are refused.
- `AppData` and `~/Library` are treated like hidden home folders: folder walks skip them and writes there are refused (startup programs, login agents).
- On Windows, files reached through `\\wsl.localhost` or `\\wsl$` get the home rules of their WSL home; from WSL, `/mnt/<drive>/Users/<name>` gets those of a Windows home.
- More secret files are refused by name: `*.env`, `credentials.*`, `secrets.*`, data files such as `prod-secrets.yaml` or `client_secret_123.json`, `*.tfvars.json`, service account keys, `wp-config.php`, `id_*.txt` and `id_*.json` tokens, `.my.cnf`, `.vault-token`, `*.ppk`, `*.env.production` and other stages, `.claude.json` wherever it is, and the key file wherever `NEMOTRON_MCP_KEY_FILE` puts it. The README already promised some of them.
- A file that contains a private key or a token in a known format is no longer sent, whatever its name or encoding (UTF-16 included).

### Changed
- The `examples/CLAUDE.md` threshold counts the total size (about 1,500 lines) instead of the number of files, and warns against delegating files Claude will read anyway. It also says to pass a `limit` for a deliberate full read when the read hook is on.

### Fixed
- The server did not start with `mcp` 2.x, which removed `mcp.server.fastmcp`: the dependency is limited to 1.x again.
- `NEMOTRON_MCP_BLOCKED_PATHS` entries in quotes ("Copy as path" on Windows) or pasted several at once were not blocked, and a `\\wsl$` entry did not match the same folder reached through `\\wsl.localhost` (or the reverse).
- `edit_path` and `output_path` keep the line endings of the file. A CRLF file was silently converted to LF.
- A forbidden `output_path`, or an `edit_path` file that cannot be sent, is refused before the provider call instead of after.
- `nemotron-mcp stats` no longer counts the files read or the code written by a failed or refused call as saved. The README figure goes from 3.4 to 3.2 million tokens.
- Mixed-ending files of 200 lines or more could get one untouched line's ending changed near an edit.
- On macOS, a JS or TS syntax error was reported at line 0 and straight apostrophes in test titles were not repaired: node prints the temporary file's real path (`/private/var/…`).

## [0.1.0] - unreleased

First public version, extracted from the author's private tool (used daily since December 11, 2026).

### Added
- `delegate_to_nemotron` MCP tool: answer mode with numbered files, `output_path` (whole file) and `edit_path` (SEARCH/REPLACE blocks, all or nothing).
- Citation check of answers against the files sent and the Git repository.
- Syntax check after writing: JS/TS through `node --check`, Python, JSON.
- Policy of files never sent (secrets, keys, credentials, shell profiles and histories, cloud and browser profiles, Claude Code session records), extensible with `NEMOTRON_MCP_BLOCKED_PATHS`.
- Write roots (`NEMOTRON_MCP_WRITE_ROOTS`); no writes into `.git` or hidden folders at the top of the home directory.
- Any OpenAI-compatible endpoint (`NEMOTRON_MCP_BASE_URL`, `NEMOTRON_MCP_MODEL`); `reasoning_effort` dropped automatically if the provider rejects it.
- `nemotron-mcp stats`, `nemotron-mcp check`, and `nemotron-mcp read-hook` for Claude Code.

### Changed from the private tool
- English prompts, messages and docs.
- The JS/TS apostrophe repair escapes the apostrophe (`\'`) instead of replacing it with a typographic one, and is kept only if it removes the error.
- Logs no longer contain any part of the task text.
