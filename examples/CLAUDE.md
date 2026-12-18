<!-- Copy this section into ~/.claude/CLAUDE.md (all projects) or a project's CLAUDE.md, and adapt it. -->

## Delegating to Nemotron (`delegate_to_nemotron`)

You are the architect and orchestrator. To save your context, delegate large or lower-complexity work to the `delegate_to_nemotron` MCP tool.

### When to delegate
- **Exploring and summarizing:** reading large files, whole folders, mapping dependencies (`reasoning_effort="none"` or `"medium"`).
- **Raw analysis:** finding errors in large logs, stack traces or documentation (`"medium"`).
- **Repetitive writing:** unit tests, docstrings and types, mechanical changes across files (`"high"`, with `output_path` or `edit_path`).
- **Threshold:** count the total size, not the number of files. Delegate when what you would read adds up to more than about 1,500 lines (check with `wc -l`), or when you need only part of a file over 400 lines (ask for locations, see below). Below that, read it yourself: a call also costs tokens (your instructions and its answer) and often takes more than 30 seconds.
- **With the read hook:** a full `Read` of a file over 400 lines is refused. To read one whole on purpose (security, tricky debugging), pass an explicit `limit`.
- **Do not pay twice:** if you will have to read the files anyway, to check the answer or to edit them (security, tricky logic), read them directly instead of delegating first.

### When to keep the work
- Architecture and critical technical decisions.
- Tricky debugging, security, concurrency, delicate business logic.
- Validating and integrating the final changes.
- Multi-step exploration (search, follow imports, run commands): the tool answers in one shot, without tools.

### Protocol
- **Do not read large files yourself:** pass their paths in `file_paths`. A folder or a glob (`/project/src/**/*.py`) saves listing files first; dependencies, binaries and lockfiles are skipped.
- **Locate, then read:** to change a large file, ask for `path:start-end` locations (the files arrive numbered), then read only those ranges.
- **Write without copying through your context:** for generated code, pass `output_path` (a new or whole file) or `edit_path` (anchored edits to an existing file). One file per call. Then check with tests or `git diff --stat`, not by rereading everything. If the receipt says "NOT REPLACED", "NOT WRITTEN" or "NOT APPLIED", look at the `.nemotron` proposal or the draft first.
- **Ask for short answers:** say in `task` that you want only a concise summary, the exact lines, or the final code.
- **Citation check:** an answer may end with "[citation check: N point(s) to verify]". Check each point in the file before using it. No footer does not prove the answer is right.
- **Truncated answers:** past ~12,000 characters, the full text is in the file named; read only the part you need.

### Privacy
Everything in `file_paths` is sent to the model provider. Secrets are refused by the server, but business or personal data is not detected: never delegate it.
