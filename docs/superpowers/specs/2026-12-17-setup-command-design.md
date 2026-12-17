# `nemotron-mcp setup`: ask for the key instead of making people write a file

## Intent

Today a new user creates `~/.config/nemotron-mcp/env` by hand, with the right permissions, before the server works. The author wants installation to be fluid: the user is shown where to get a key, pastes it, and is done. Python packages cannot run anything during `uv tool install`, and an MCP server has no terminal (and must not ask for secrets inside the client), so the question comes from a command run right after installing.

## Goals

- One command, `nemotron-mcp setup`, takes a new user from installed to working.
- It shows the NVIDIA page where the key is created, before asking for it.
- The key is checked before it is saved, and saved where the server already looks, readable only by the user.
- It offers to register the server with Claude Code.
- When the key is missing, the server and `check` point to `nemotron-mcp setup`.

## Non-goals

- A Claude Code plugin or a Claude Desktop extension (possible later, separate work).
- Installing the read hook or editing `CLAUDE.md`: setup only points to them.

## Anti-goals

- The key shown on screen, written to shell history, the log, `~/.claude.json`, or a command line.
- An existing key replaced without asking.

## Approaches

- **A. A setup command (chosen).** Works with every MCP client; one more command to type.
- **B. A Claude Code plugin** that asks for the key on install and installs hook and instructions too. More fluid, Claude Code only, needs `uv`. Left for later.
- **C. Asking from the MCP server** at the first call. Ruled out: no terminal, and the MCP specification forbids asking for secrets through the client.

## Design

1. Print what the tool does with files (sent to the provider, NVIDIA's API trial by default) in two lines, with the link to the privacy section.
2. If a key is already found (environment or key file), say so with only its last 4 characters and ask before replacing it. If `NVIDIA_API_KEY` or `NEMOTRON_MCP_API_KEY` is set in the environment, warn that it wins over the file.
3. Print the model page, `https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b`, and what to do there (sign in, "Get API Key", copy the key that starts with `nvapi-`). Offer to open it in the browser; carry on if no browser opens.
4. Ask for the key with hidden input. Empty input stops without changing anything. With the default endpoint, a key that does not start with `nvapi-` is refused; another endpoint (`NEMOTRON_MCP_BASE_URL`) accepts any key. Three tries.
5. Check the key with a one-token request to the configured endpoint and model; no file content is sent. Refused key: ask again. Network error: ask whether to save it anyway.
6. Write `NVIDIA_API_KEY=<key>` to the key file the server reads (`NEMOTRON_MCP_KEY_FILE`, default `~/.config/nemotron-mcp/env`): folder 0700, file created 0600 then moved into place, so it is never readable by others, even briefly.
7. If `claude` is on the PATH and no server named `nemotron` is registered, offer `claude mcp add --scope user nemotron -- <absolute path of nemotron-mcp>`. Already registered: say so. No `claude`, or `nemotron-mcp` not installed (run through `uvx`): print the command to run instead.
8. End with what is optional (the read hook, the `CLAUDE.md` example) as links, and "restart Claude Code".
9. Without a terminal (key piped on stdin), read the key from stdin, check and save it, ask nothing else.

The "no API key" error of the tool and `nemotron-mcp check` name `nemotron-mcp setup`. The README quick start becomes: install, then `nemotron-mcp setup`; the manual key file stays documented as an alternative.

## Left to the builder

Module layout, prompt wording, exit codes, and how tests replace the terminal, the network and `claude`. No test reaches the network.
