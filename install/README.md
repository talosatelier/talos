# Installing TALOS without the repo

What makes the package (AppImage or `.deb`, `app/README.md`) work on an x86_64 Linux without Rust, without Python and
without the repo (D-145 to D-149). The code of the commands is in `core/talos-instalacion/`.

## For whoever uses it

With the AppImage, `TALOS` is the path of the AppImage; with the `.deb`, `talos`. After setting up, in both cases,
`~/.local/share/talos/bin/talos`.

```sh
TALOS setup --bambu ~/Downloads/Bambu_Studio….AppImage      # says how much it downloads and how much space it takes, and asks
TALOS doctor                                                 # what is there, what is missing and which checks can already run
TALOS example ~/rodilla                                      # a project of ours that goes through the five checks
~/rodilla/probar.sh
TALOS uninstall                                              # removes what «setup» put in
```

- `setup` downloads its own Python (3.10) and the workers' libraries, checks each fingerprint and sets them up in
  `~/.local/share/talos` (or `TALOS_DATA`, or `$XDG_DATA_HOME/talos`). It does not ask for administrator rights or touch the
  machine's Python. Without a terminal, or with `--json`, it needs `--yes`. It can be stopped and run again: what was
  downloaded is reused, and until the end nothing looks ready. It exits with 0 ready · 1 failure · 2 nothing was done
  (arguments, or no permission) · 3 no network · 4 no space.
- `--bambu` points to Bambu Studio; it can be given later, and it downloads nothing. Without it, the `BAMBU_APPIMAGE`
  variable works.
- **Bambu Studio, OrcaSlicer, Claude Code and bubblewrap are neither included nor downloaded**: `doctor` says which one is
  missing, what it is for and where it comes from. No check uses OrcaSlicer today.
- `setup` also copies the TALOS programs to that folder: the AppImage is mounted at a different path each time, and a
  job can finish after it is closed. With a new TALOS and the old one set up, the checks do not run and `doctor` says so;
  running `setup` again fixes it, and it only downloads what has changed.
- What the beta (v0.1.0-beta) set up is brought up to date in the same way, with nothing to empty by hand: `setup` puts this version
  in the same folder, with its own Python (a whole download), and then removes the beta's. Bambu Studio has to be pointed to again
  with `--bambu`.
- With the beta in another folder, by its `TALOS_DATOS` variable, nothing of that happens by itself: that name is no longer read. `setup`,
  `doctor` and `uninstall` say so, whether what the beta set up is still there, and the two commands to go on in that folder or to remove
  it. The same with `TALOS_ESTADO`, the folder of the jobs, which is now `TALOS_STATE`; the jobs of the beta stay there, and this version
  does not read them (D-385).
- `uninstall` deletes the folders of TALOS in the data folder with all that is in them, also what somebody has put there (in `bin/`, for
  instance). A file or a folder of yours next to them stays.
- The **jobs** folder (`TALOS_STATE`, `~/.local/state/talos`) cannot contain spaces, quotes or accented letters or «ñ» if
  Bambu Studio is used: it does not start with them in its temporary folder. The project folders and the data folder can.

## What is here

| File | What it is |
|---|---|
| `environment.json` | The Python and the wheels that are downloaded: address, bytes and sha256 of each one (`talos-environment/1`) |
| `fijar_entorno.py` | Rebuilds it when `workers/requirements.lock` changes (by hand, with network) |
| `montar_programa.py` | Gathers what goes into the package and its `talos-package.json`; `app/empaquetar.sh` calls it |
| `ejemplo/` | The project of `talos example`: it is generated on the person's machine, with their Bambu Studio |
| `probar-en-limpio.sh` | The whole test, inside a freshly installed Ubuntu: install, set up, the five checks from the terminal and over MCP, and the failures |
| `cliente_mcp.py` | The MCP client that test uses to go through the example |

When `requirements.lock` changes: `fijar_entorno.py`, and if the space it takes changes, with `--size-mb`.
`scripts/pruebas/test_instalacion.py` fails if they do not match. The licences, in `docs/licencias-python.md`.
