# Security

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private reporting instead: **Security → Report a vulnerability** on this repository. You will get an answer within a week.

Include the version (`nemotron-mcp --version`), your OS, and the smallest reproduction you can. Never include a real API key or real secrets: a fake value shows the problem just as well.

## In scope

- A file the [policy](src/nemotron_mcp/policy.py) should refuse that still reaches the provider (a secret, a key, a credential file).
- A write outside the write roots, into a blocked file, a `.git` folder or a hidden folder at the top of the home directory.
- The API key, file contents or task text appearing in the log, in an error message or anywhere else on disk.
- A model answer that makes the server write somewhere Claude did not ask for, or run anything. The server only runs `git ls-files` and `node --check`.

## Out of scope

- What the model provider does with the data you send. See the README, section "Privacy and terms".
- The quality of the model's answers. Claude is expected to check them; the citation check is a help, not a guarantee.
- Files the policy does not know as sensitive, in folders you chose to delegate, such as a clear-text password in ordinary code: the content check only recognizes private keys and tokens in known formats. Add them with `NEMOTRON_MCP_BLOCKED_PATHS`.

## Threat model in one paragraph

Claude decides what to send and where to write; the model only produces text. The server enforces the limits that do not depend on either of them: sensitive files never leave the machine, writes stay inside the write roots, and a write is all or nothing. A file you delegate may contain instructions aimed at the model (prompt injection). The worst it can do is shape the answer, which Claude reads and the server writes only to the path Claude chose.
