# Security policy

TALOS runs AI agents on your computer: they write files in your project and run commands in a sandbox, and the app
stores provider API keys. We take reports about any of that seriously.

## Supported versions

TALOS is in **beta**. Only the latest release and `main` get security fixes.

## Reporting a vulnerability

**Do not report a security problem in a public issue, discussion, pull request or comment**, nor anywhere else in
public. Use one of these two private channels:

1. **GitHub private vulnerability reporting (preferred):**
   [report a vulnerability](https://github.com/talosatelier/talos/security/advisories/new) (tab *Security* →
   *Report a vulnerability*). Only you and the maintainers can see the report.
2. **Email:** **talosteam.dev@gmail.com**, with `[SECURITY]` at the start of the subject.

Please include:

- what you found and what an attacker could do with it;
- the steps to reproduce it (a project folder, a command, a provider response…);
- the TALOS version or commit, your Linux distribution, and whether you used the AppImage, the `.deb` or a source build.

Never send a real API key, even an expired one. If a key is part of the problem, describe it or use a fake one.

What happens next:

- We acknowledge your report within **7 days**.
- We confirm the problem, work on a fix and keep you posted on progress.
- We publish the fix and a GitHub security advisory, and credit you unless you would rather stay anonymous.
- Please give us up to **90 days** before disclosing the details publicly. If a fix ships earlier, you can disclose then.
- There is no bug bounty: we cannot pay for reports.

## What the sandbox covers, and what it does not

Every terminal command that TALOS's own agent runs goes through a sandbox: it has no network, it sees only the project
and TALOS's own files from your home folder, and it works on a copy of the project. When it ends, TALOS brings back what
the command changed and leaves out the files it recognises as something another program would run by itself.

**This lowers the risk; it does not remove it.** No sandbox covers everything, and this one has not had an independent
review yet. Keep a backup of your project, and look at what an agent changed before you run it, build it or commit it.

**Known limit in this beta: your Git configuration.** Git can run files of your project by itself if your configuration
tells it to. TALOS protects those files when it recognises that configuration. It recognises the usual ones, not all of
them: complex shell commands in the configuration and chains of symbolic links can be missed. If your Git configuration
runs scripts kept inside the project, review the agent's changes to them before you use Git there. We will work on this
after the beta (D-306 in [`DECISIONES.md`](DECISIONES.md)).

**If you find a case that gets through, we want to know: it is in scope.** Report it privately, as explained above.

## What is in scope

Especially welcome:

- escaping the agent's sandbox: commands reaching the network, files outside the project, or the user's home;
- an agent leaving in the project a file that git, an editor or another program then runs by itself, outside the sandbox;
- an agent writing or running something without the permission card asking for it;
- API keys leaking into logs, the page, error messages or session files;
- forging or changing a receipt so that TALOS takes it as the one it produced (receipts are cross-checked by the core
  before another check uses them);
- the app or `talos-mcp` running code from a project it opened, beyond what the person approved;
- package and update problems (AppImage, `.deb`, `talos preparar`).

## What is not a vulnerability

These are limits of the design, written down so that nobody spends time on them. Open a normal issue if you think one
of them should change.

- **An agent changing files inside the project folder you opened.** That is its job; what it writes and runs is asked
  for on the permission card, unless you chose to remember your yes for that tool. Files that other programs run by
  themselves are different: those are in scope (above).
- **A command you approved doing what the card showed**, inside the sandbox.
- **Prompt injection by itself:** text in a file, a PDF, a web page or a model response that tries to steer the agent.
  Every agent has this limit. It *is* in scope when it gets past the permission card or out of the sandbox.
- **Your own agent over MCP.** When you use TALOS from Claude Code, Codex, Grok Build or any other agent, that program's
  sandbox and permissions are its own. TALOS only controls what `talos-mcp` accepts, such as the project folders it
  was started with. Problems in those programs go to their authors.
- **Third-party programs** that TALOS calls but does not ship (slicers, gmsh, model providers).
- **Attacks that need someone who already controls your user account.**
- **Missing hardening without a way to exploit it** (for example, a stricter GitHub Actions setting): open a normal
  issue; the maintainers will label it `security`.
