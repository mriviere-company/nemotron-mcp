---
name: delegate
description: How to hand a large read or a repetitive edit to Nemotron with delegate_to_nemotron, and how to check the result. Use when the user asks to delegate to Nemotron, or wants large files, folders or logs summarized or searched without loading them into the conversation.
---

# Delegating to Nemotron

`delegate_to_nemotron` reads files on this machine, sends them to the model provider (NVIDIA by default) and returns only the answer, or writes the result to disk.

## Good uses
- Summarizing or searching large files, whole folders and long logs: `reasoning_effort` `none` or `medium`.
- Repetitive writing, such as unit tests, docstrings or mechanical changes: `high`, with `output_path` (one whole file) or `edit_path` (anchored edits to an existing file).
- Rough threshold: more than about 1,500 lines to read in total. Below that, reading directly is faster and costs about the same.

## Poor uses
- Architecture, delicate debugging, security or concurrency.
- Files that must be read in full anyway to check or change them.
- Work in several steps: the tool answers in one shot and has no tools of its own.
- Business data, personal data, or code that may not be shared with the provider. Known secrets are refused, but this kind of data is not detected: ask the user if in doubt.

## Protocol
1. Pass full paths in `file_paths`: files, folders or globs such as `/project/src/**/*.py`.
2. Say in `task` what to return, and ask for it short: a summary, or `path:start-end` locations to read afterwards. To see those lines at once, pass `quote: true`: the server adds their real text.
3. Check every point listed under `[citation check: ...]` before relying on it. No such line does not prove that the answer is right.
4. After a write, run the tests or look at `git diff --stat`. On "NOT REPLACED", "NOT WRITTEN" or "NOT APPLIED", look at the `.nemotron` proposal first.
