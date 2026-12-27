# Contributing to TALOS

Thanks for your interest. TALOS is in **beta** and maintained by a very small team, so this guide is short and strict
about one thing: **talk first, code second.**

> **Licence:** TALOS is [MIT](LICENSE). By sending a pull request you agree that your contribution is published under
> the same licence.

Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## Where to start

- [`ROADMAP.md`](ROADMAP.md) splits the project into areas (core, MCP server, checks, desktop app, agent engine,
  security, simulators, docs, catalog, packaging) and says, for each one, what is done, what is missing and how to
  start.
- Issues labelled [`good first issue`](https://github.com/talosatelier/talos/labels/good%20first%20issue) are small and
  well described. [`help wanted`](https://github.com/talosatelier/talos/labels/help%20wanted) means accepted work that
  nobody on the team is doing.
- Each area has its label (`area/core`, `area/app`, `area/catalog`…), so you can filter by what you know.

## How work is organised

- **An issue is an accepted task** that someone can pick up. **Comment on it to take it**, so two people do not do the
  same work. If you stop, say so in the issue.
- **You do not need a listed task to contribute.** A small fix (a typo, a broken link, a bug with its test, a datasheet)
  can go straight to a pull request.
- **Ideas, questions and big changes start as an idea issue** (template *Idea or proposal*), also when they are on no
  list. They become tasks once a maintainer accepts them. A large pull request that was not agreed first may be closed,
  and we would rather not waste your work.
  Issues labelled `needs-decision` are waiting for the maintainers: please do not start on them yet.
- **Bugs** use the *Bug report* template: what you did, what you expected, what happened, and the receipt or log if
  there is one.
- **Security problems are never reported in public.** Follow [`SECURITY.md`](SECURITY.md): GitHub private
  vulnerability reporting, or email talosteam.dev@gmail.com with `[SECURITY]` in the subject.

This is a small team: an answer can take some days. A short reminder in the issue after a week is fine.

## Language

- **Issues, pull requests and reviews are written in English**, so that everyone can follow them.
- **Documentation** is in English.
- **Code:** new code is in English, names and comments, also in a file that is still in Spanish. Most of the
  codebase is: do not translate it in the same pull request as another change. The names that others use (commands,
  fields and codes of the contracts, file names) are all in English: a Spanish one is a mistake, and
  `scripts/old_names.py` fails if one of the old ones comes back.
- **New text that a person reads** (terminal, receipts, app) is in English too, even next to messages still in Spanish.
  In the app, add it in both languages.
- **Commit messages, branch names and new rows of [`DECISIONS.md`](DECISIONS.md)** are in English.

## Setting up

Linux x86_64. You need `git`, a C compiler and linker (on Ubuntu, `build-essential`; Rust links with it), Rust 1.94.1
(with [rustup](https://rustup.rs), `cargo` downloads the version pinned in [`rust-toolchain.toml`](rust-toolchain.toml)
by itself), Python 3.10, Node ≥ 22.18 and `bubblewrap` (`bwrap`: the agent engine does not start without it).
[`uv`](https://docs.astral.sh/uv/) is optional; with it, the Python environment is built with `uv venv --python 3.10`,
which can download Python 3.10 (Ubuntu 24.04 does not ship it); without it, with `python3.10 -m venv`. Bambu Studio
(AppImage) is needed only for `prints`, and gmsh only for simulations (`bash workers/montar_gmsh.sh`). [Installing
TALOS](docs/install.md#build-it-yourself) shows how to build and run from source.

Without a desktop, Ubuntu also needs the libraries that page names (`libgl1 libxrender1` for the checks' tests).

**On Ubuntu 24.04**, AppArmor does not let `bwrap` or `unshare` create user namespaces, and the tests that need them
(the agent's sandbox and the disk-full ones) skip themselves and say so; with `CI=true` they fail instead. To run them
all, add the profile of that page ([Ubuntu 24.04, from source](docs/install.md#ubuntu-2404-from-source)) and put
`aa-exec -p talos-electron --` in front of the command, for example:

```sh
aa-exec -p talos-electron -- bash scripts/check.sh
```

## Pull requests

- One task per pull request, linked to its issue if it has one (`Closes #123`).
- Run the same checks as CI before opening it, from the repository root and in this order (the Python environment
  that `workers/probar.sh` sets up in `.venv/` is needed by `scripts/check.sh`, and the checks' tests use the
  `talos` binary that `scripts/check.sh` builds):

  ```sh
  python3 scripts/prohibidos.py                       # after committing: it checks HEAD
  python3 scripts/old_names.py                        # the same: no Spanish name of the old ones comes back
  python3 -m unittest discover -s scripts/pruebas
  bash workers/probar.sh --setup-only                 # sets up .venv/ (Python 3.10 and the pinned libraries)
  .venv/bin/python -m unittest discover -s contracts/pruebas   # .venv/ already has jsonschema
  bash scripts/check.sh                               # Rust core: cargo fmt, clippy and tests
  bash workers/probar.sh                              # Python checks' tests
  cd app && npm ci                                    # the browser tests also need, once: npx playwright install chromium
  bash probar.sh --no-install                         # desktop app (includes browser and Electron tests)
  ```

- **The browser and Electron tests of the app do not run in CI.** If your change touches `app/`, paste the result
  of `bash probar.sh --no-install` in the pull request.
- If you add a time limit to a test, measure it on two cores (`taskset -c 2,3 <command>`) and leave a wide margin:
  CI runners have been about twice as slow as that.
- Say in the description what you could **not** test.
- Nothing goes directly to `main`; every change goes through a pull request.
- Design decisions are recorded in [`DECISIONS.md`](DECISIONS.md) with their reason. If your change makes one, say
  so in the pull request description, with the reason; it will be added there.

## What never goes into the repository

Third-party sources or cloned repositories, CAD or STEP files from manufacturers, sliced G-code, slicer profiles,
absolute paths of anyone's machine, and large binaries. `scripts/prohibidos.py` checks paths, extensions and sizes on
every pull request, and also personal paths (`/home/<user>`, `/Users/<user>`) and, where the CI has it, a private list
of names kept outside the repository (D-298). Videos are never committed: the demo plays on the front page, uploaded
to GitHub (D-297).

## Using AI tools

TALOS itself is built with AI agents, so AI tools are welcome. The rules:

- **A person answers for every contribution.** The person who opens the pull request has read and understood every
  line, built it and tested it, and answers the review themselves.
- **The commits are yours.** They go under your name; an agent can appear in a `Co-Authored-By:` line, never as the
  only author.
- **Say which tool you used** in the pull request description (the template asks for it).
- **No agent acts on its own**: no agent opens issues or pull requests, or writes comments or review answers, without
  a person who has read them first.

Contributions that do not follow these rules may be closed with the `ai-policy` label.
