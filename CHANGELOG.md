# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [0.3.2] - 2026-12-28

### Changed
- Saving an answer to the overflow folder (`~/.cache/nemotron-mcp`) also deletes the `answer-*.md` files there that are more than 30 days old. Nothing else in the folder is touched.
- CI also runs the tests on Python 3.14.
- Walking a large folder is several times faster (about 15 s down to 3 s for 5,000 small files on the test machine): the list of blocked folders is worked out once per call, no longer for every file and folder, and each path is resolved once. Which files are sent does not change.
- The tool description says near its start that `output_path` and `edit_path` write to disk, for hosts and directories that show or check only the beginning.
- The Claude Desktop extension lists the project's own privacy policy (`PRIVACY.md`) before NVIDIA's.
- The default model is now `nvidia/nemotron-3.5-super-vl-120b-a12b` (120B parameters, 12B active, 1M-token context). `nvidia/nemotron-3-ultra-550b-a55b` has answered 404 on NVIDIA's API since late December 2026, and its page there says it is unavailable. To choose another model, set `NEMOTRON_MCP_MODEL`.
- A 404 from the provider says that the model is not available there and which setting to change (`NEMOTRON_MCP_MODEL`, `NEMOTRON_MCP_BASE_URL`), in the tool's answer and in `nemotron-mcp setup`. It used to say only `Error code: 404`.

### Security
- A write no longer goes through a symbolic link planted in the project. A repository that shipped `.<name>.nemotron-tmp` or `<file>.nemotron` as a link could have the text written to the link's target, outside the write roots, and the temporary-file case then replaced the edited file with that link. The temporary file now has a random name and is created exclusively, and `<file>.nemotron` is written the same way: a link there is replaced by a regular file, never followed.

### Fixed
- `NEMOTRON_MCP_TIMEOUT`, `NEMOTRON_MCP_MAX_INPUT_CHARS`, `NEMOTRON_MCP_MAX_RETURN_CHARS` and `NEMOTRON_MCP_READ_LINE_LIMIT` set to zero, a negative number, `nan` or `inf` fall back to their default, as a value that is not a number already did. A zero made every call time out or refuse every file.
- The call log is created readable by its owner only, instead of being restricted just after its first line was written.
- A call now ends at `NEMOTRON_MCP_TIMEOUT`, its retry included. The limit was only checked when a chunk arrived: a provider that sent one chunk and went silent held the call, and the file's turn, for up to twice the limit, and a retry before the first byte could add as much again. Such a call now ends with `no complete answer in N s`, and the connection is closed. A cancelled call is also noticed while the provider is silent, not only at the next chunk.
- The provider client is closed when a call ends, cancelled or not, instead of being left to the garbage collector.
- A file reached twice is sent once: a folder and a file inside it, two globs that overlap, or `edit_path` with its folder in `file_paths`. It used to be sent, and counted against the input budget, each time.
- A file that is not valid UTF-8 (Latin-1, Windows-1252…) is no longer damaged or read in silence. `output_path` on such a file rewrote it as UTF-8 with its accented characters missing, and `edit_path` paid for the provider call before failing with a raw `UnicodeDecodeError`. Both are now refused before the call (error `not_utf8` in the log). In an answer the file is still sent without the bytes that are not UTF-8, and a note names it.
- Tools that read the source instead of asking the server, such as public directories, now find the tool's real description and typed parameters on the function registered as the tool. They used to find an internal note and no parameters. What a client receives is unchanged.
- On Windows, a write no longer fails with `PermissionError: [WinError 5]` when something holds the file open for an instant, such as an antivirus or the next call waiting for the same file: the replacement is retried for up to a second. A write that still fails no longer leaves its temporary file behind.
- A call cancelled by the client no longer goes on behind its back. It used to run to its end: the provider was read to the last token and the file was written, or a `<file>.nemotron` proposal or an overflow file left behind. Now nothing is written, the provider connection is closed at the next chunk, and a call that was waiting for its turn on a file never reaches the provider. A write already started still ends whole. The call is logged with the error `cancelled`, which `nemotron-mcp stats` counts as a failure.
- The answer of a cancelled call no longer stops the server, which took the other calls in progress down with it.

## [0.3.1] - 2026-12-22

### Added
- The citation check reports a function placed in the wrong file, when its name is right next to the citation, absent from the file cited and defined in another file sent.

### Changed
- `nemotron-mcp stats` also shows each mode (answers, whole files, edits) with its failures and their causes, and what `quote` added. It says that the tokens avoided are an upper bound.

### Fixed
- Locations given as absolute paths are now checked, and quoted by `quote`. Those like `/project/app.py:12` were ignored; Windows paths (`C:\project\app.py:12`) were matched by file name only, which could accept or quote the wrong file.

## [0.3.0] - 2026-12-22

### Added
- Each published release is listed on the [MCP Registry](https://registry.modelcontextprotocol.io) as `io.github.mriviere-company/nemotron-mcp`.
- `quote`: adds under an answer the real text of the lines it cites, so Claude does not have to read them again.

### Changed
- The plugin passes its options to the server as `CLAUDE_PLUGIN_OPTION_NVIDIA_API_KEY` and `CLAUDE_PLUGIN_OPTION_BLOCKED_PATHS`, the names the plugin directory asks for. Its blocked paths now add to `NEMOTRON_MCP_BLOCKED_PATHS` instead of replacing it.
- The plugin manifest no longer has a `network` field: it was only declarative, and the plugin directory reports it as unknown. The hosts are still listed in the plugin README.

### Fixed
- Calls sent together run in parallel: each one used to wait for the one before. Calls that write the same file still take turns.

## [0.2.0] - 2026-12-22

### Added
- A Claude Code plugin, installed with one command: it asks for the key, keeps it in Claude Code's credential store, and brings a skill that says when to delegate. The repository is its marketplace.
- The tool declares its title and annotations (it can write files and reaches an outside service).
- A [privacy policy](PRIVACY.md).

### Changed
- The "no API key" error also points to the settings of the plugin or extension.

## [0.1.0] - 2026-12-22

First public release, extracted from the author's private tool (used daily since December 11, 2026).

### The tool
- `delegate_to_nemotron`, an MCP tool with three modes: an answer with numbered files, `output_path` (writes a whole file) and `edit_path` (SEARCH/REPLACE blocks, all or nothing).
- Answers are streamed, so a long reasoning no longer loses its connection after a few minutes. An answer that stops midway is reported and never written.
- Citations are checked against the files sent and the Git repository. After a write, the syntax is checked: JS/TS through `node --check`, Python, JSON.
- Writes keep the file's own line endings. A forbidden target is refused before the provider is called.
- Any OpenAI-compatible endpoint (`NEMOTRON_MCP_BASE_URL`, `NEMOTRON_MCP_MODEL`). Optional parameters a provider rejects are dropped automatically, and a refusal with no explanation is reported as such.

### Installation
- `nemotron-mcp setup` shows where to get a key, checks it with a one-token request, saves it readable only by the user, and offers to register the server with Claude Code.
- A Claude Desktop extension (`.mcpb`, Windows and macOS). CI builds it and starts it on both systems.
- Linux, macOS and Windows, Python 3.10 to 3.13. `mcp` is limited to 1.x: 2.x removed the module the server uses.

### Safety
- Never sent: secrets, keys, credentials, shell profiles and histories, cloud and browser profiles, Claude Code's records, Claude Desktop's configuration, and any file that contains a private key or a token in a known format. `NEMOTRON_MCP_BLOCKED_PATHS` adds your own folders.
- Writes stay inside `NEMOTRON_MCP_WRITE_ROOTS`, never in `.git`, hidden folders at the top of the home directory, `AppData` or `~/Library`.
- The same rules apply to WSL homes seen from Windows, and to Windows homes seen from WSL.
- The log holds sizes, durations and error codes, never the task text or file contents.

### Command line
- `nemotron-mcp stats` measures what was kept out of Claude's context; a failed call counts as a cost, never as a saving.
- `nemotron-mcp check` shows the effective settings.
- `nemotron-mcp read-hook`, for Claude Code, refuses full reads of large files.
