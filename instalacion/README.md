# Installing TALOS without the repo

What makes the package (AppImage or `.deb`, `ventana/README.md`) work on an x86_64 Linux without Rust, without Python and
without the repo (D-145 to D-149). The code of the commands is in `nucleo/talos-instalacion/`.

## For whoever uses it

With the AppImage, `TALOS` is the path of the AppImage; with the `.deb`, `talos`. After setting up, in both cases,
`~/.local/share/talos/bin/talos`.

```sh
TALOS preparar --bambu ~/Downloads/Bambu_Studio….AppImage   # says how much it downloads and how much space it takes, and asks
TALOS revisar                                                # what is there, what is missing and which checks can already run
TALOS ejemplo ~/rodilla                                      # a project of ours that goes through the five checks
~/rodilla/probar.sh
TALOS quitar                                                 # removes what «preparar» put in
```

- `preparar` downloads its own Python (3.10) and the workers' libraries, checks each fingerprint and sets them up in
  `~/.local/share/talos` (or `TALOS_DATOS`, or `$XDG_DATA_HOME/talos`). It does not ask for administrator rights or touch the
  machine's Python. Without a terminal, or with `--json`, it needs `--si`. It can be stopped and run again: what was
  downloaded is reused, and until the end nothing looks ready. It exits with 0 ready · 1 failure · 2 nothing was done
  (arguments, or no permission) · 3 no network · 4 no space.
- `--bambu` points to Bambu Studio; it can be given later, and it downloads nothing. Without it, the `BAMBU_APPIMAGE`
  variable works.
- **Bambu Studio, OrcaSlicer, Claude Code and bubblewrap are neither included nor downloaded**: `revisar` says which one is
  missing, what it is for and where it comes from. No check uses OrcaSlicer today.
- `preparar` also copies the TALOS programs to that folder: the AppImage is mounted at a different path each time, and a
  job can finish after it is closed. With a new TALOS and the old one set up, the checks do not run and `revisar` says so;
  running `preparar` again fixes it, and it only downloads what has changed.
- The **jobs** folder (`TALOS_ESTADO`, `~/.local/state/talos`) cannot contain spaces, quotes or accented letters or «ñ» if
  Bambu Studio is used: it does not start with them in its temporary folder. The project folders and the data folder can.

## What is here

| File | What it is |
|---|---|
| `entorno.json` | The Python and the wheels that are downloaded: address, bytes and sha256 of each one (`talos-entorno/1`) |
| `fijar_entorno.py` | Rebuilds it when `trabajadores/requirements.lock` changes (by hand, with network) |
| `montar_programa.py` | Gathers what goes into the package and its `paquete.json`; `ventana/empaquetar.sh` calls it |
| `ejemplo/` | The project of `talos ejemplo`: it is generated on the person's machine, with their Bambu Studio |
| `probar-en-limpio.sh` | The whole test, inside a freshly installed Ubuntu: install, set up, the five checks from the terminal and over MCP, and the failures |
| `cliente_mcp.py` | The MCP client that test uses to go through the example |

When `requirements.lock` changes: `fijar_entorno.py`, and if the space it takes changes, with `--ocupa-mb`.
`scripts/pruebas/test_instalacion.py` fails if they do not match. The licences, in `docs/licencias-python.md`.
