# Use TALOS from your agent

The desktop app runs agents with its own engine. If you prefer your usual program (Claude Code, Codex, Grok Build, Hermes…),
you can give it the TALOS commands over MCP and keep seeing the result in the desktop app. The design is in
[`contracts/app/MOTOR.md`](../contracts/app/MOTOR.md) (section 5) and decision D-247 of
[`DECISIONS.md`](../DECISIONS.md).

## How

1. Open the project in the desktop app.
2. Settings (`Ctrl ,`) → **Use TALOS from your agent**.
3. Copy the block for your program and paste it where it says. Each block carries the documentation page it comes from.

What it gives is the `talos-mcp` command for that project: `talos-mcp --root <project folder>`, with `TALOS_STATE` pointing to the
same state folder as the desktop app (otherwise your agent's jobs would not show up in it). If you opened the app with another data
folder in `TALOS_DATA`, that goes in too (otherwise `talos-mcp` would not find what `setup` left there). When packaged, it uses the copy that
`setup` leaves in `~/.local/share/talos/bin/talos-mcp`, because the AppImage's own copy moves every time it is opened. Without `setup`, it says so.

| Program | Where it goes | Documentation (read on 20-12-2026) |
|---|---|---|
| Claude Code | `claude mcp add --env TALOS_STATE=… --transport stdio talos -- <talos-mcp> --root <project folder>`, in the project folder | https://code.claude.com/docs/en/mcp |
| Claude Desktop | `mcpServers.talos` in `claude_desktop_config.json` (Linux: `~/.config/Claude/`); reopen it completely | https://modelcontextprotocol.io/docs/develop/connect-local-servers |
| Codex | `[mcp_servers.talos]` in `~/.codex/config.toml` (or `codex mcp add`) | https://learn.chatgpt.com/docs/extend/mcp?surface=cli (formerly developers.openai.com/codex/mcp) |
| Hermes Agent | `mcp_servers.talos` in `~/.hermes/config.yaml`; then `/reload mcp` | https://hermesagent.com/docs/user-guide/features/mcp (formerly hermes-agent.nousresearch.com) |
| Grok Build (Cursor until 30-11-2026) | `mcpServers.talos` with `"type": "stdio"` in the project's `.cursor/mcp.json`: the name changed, the folder did not. Restart it and approve the server; in the terminal, open `grok` in the project folder and trust it (`grok --trust`) | https://docs.grok.com/build/agents-window/mcp (formerly cursor.com/docs/context/mcp, which now redirects there; read on 22-12-2026) |
| Other | the command, with `TALOS_STATE` (and `TALOS_DATA`, if you use another data folder) in its environment; stdio MCP server called `talos` | https://modelcontextprotocol.io/docs/develop/connect-local-servers |

## What it does not cover

- **The sandbox and the permissions are your program's.** With the TALOS engine each shell command is sandboxed (no network,
  and nothing from your home folder except the project and TALOS's own programs) and each write is asked about on the
  card; with your program, whatever it does applies.
- **The spend and the caps are its own**: the application neither sees them nor stops it.
- **The conversation does not show up in the desktop app.** What stays on disk does: the parts in the viewer and the receipts in their column.
- **It is for one project**: with another, the command changes (`--root`).
- The TALOS skill: if the project was prepared from the application («new brief»), it is in `.claude/skills/talos` (Claude Code
  loads it); the other programs do not load it on their own.

## Unverified

- That each program starts `talos-mcp` with these blocks: the tests check that the text comes out well formed (the commands with `sh`,
  the TOML with `tomllib`, the JSON with `JSON.parse`, the YAML with PyYAML by hand), not that Claude Desktop, Codex, Hermes or Grok Build load it.
- The time each program gives a tool. No TALOS tool holds a call for more than 30 s: a longer job answers «in progress» and is
  followed with `status` (D-025). That is under the 60 s Codex gives by default, but it has not been tried with Codex.
