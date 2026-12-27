# Installing TALOS

[Install](#install) · [Coming from `v0.2.0-beta`](#coming-from-v020-beta) · [Coming from `v0.1.0-beta`](#coming-from-v010-beta) · [Build it yourself](#build-it-yourself) · [From source](#from-source)

## Install

From the [`v0.3.0-beta` release](https://github.com/talosatelier/talos/releases/tag/v0.3.0-beta), for Linux x86_64 with
systemd. Agents in the app also need `bubblewrap` (the `.deb` recommends it, and `apt` normally brings it), and `prints`
needs Bambu Studio (AppImage).

**`.deb`** (recommended on Ubuntu 24.04):

```sh
sudo apt update                                           # with an old list of packages, the next line can fail
sudo apt install ./TALOS-0.3.0-amd64.deb
talos setup --bambu <path to Bambu_Studio….AppImage>    # its own Python and libraries (asks first); --bambu can wait
talos doctor                                              # what is installed, what is missing
talos                                                     # opens the app
```

**AppImage:**

```sh
chmod +x TALOS-0.3.0-x86_64.AppImage
./TALOS-0.3.0-x86_64.AppImage setup --bambu <path to Bambu_Studio….AppImage>
./TALOS-0.3.0-x86_64.AppImage                             # opens the app
```

On Ubuntu 24.04 the AppImage does not open until it has an AppArmor profile: it says so, with the command to copy.

**To remove it:** `talos uninstall` (or `./TALOS-0.3.0-x86_64.AppImage uninstall`) takes away what `setup` put in. Then,
`sudo apt purge talos`, or delete the AppImage. Your settings stay in `~/.config/TALOS`, and the jobs in
`~/.local/state/talos`. If you gave the AppImage an AppArmor profile, [how to remove it](../app/README.md#packaging-and-installing).

### Coming from `v0.2.0-beta`

- **Run `setup` again, that of the new TALOS**: `/usr/bin/talos setup` with the `.deb`, or the new AppImage with `setup`. `talos` alone
  may still be that of 0.2.0, if you put its folder on your `PATH`. Until then the checks do not run and *Electronics* opens no
  design. It only downloads what has changed. Your projects and your accounts stay as they are; the receipts of `prints` are
  marked as of an earlier version, and that check has to be run again.
- **An AppImage with an AppArmor profile needs a new one**: the profile is for one path, and the file has another name.

### Coming from `v0.1.0-beta`

- **Run `setup` again**, with `--bambu`: it downloads its Python whole and removes what the old version had set up.
- **An AppImage with an AppArmor profile needs a new one**: the profile is for one path, and the file has another name.
- **Your projects have to be converted.** Their files and fields are in Spanish, and this version does not read them.
  `talos convert <project> <new folder>` makes a copy with today's names and does not touch yours; the app offers it too when
  you open one. The receipts and the sign-offs do not pass: run the checks again and sign off again.
- **Scripts and agents of yours** have to use the names in English, of commands, fields and variables. The
  [release notes](https://github.com/talosatelier/talos/releases/tag/v0.2.0-beta) have the list of the commands.
- **The jobs of before are not read**, and stay where they were.

## Build it yourself

> **Requirements:** Linux x86_64. To build: `git`, a C compiler and linker (on Ubuntu, `sudo apt install git
> build-essential`: without it, Rust stops at «linker `cc` not found»), Rust 1.94.1 (with
> [rustup](https://rustup.rs), `cargo` downloads that version by itself:
> [`rust-toolchain.toml`](../rust-toolchain.toml)), Python 3.10 (or [`uv`](https://docs.astral.sh/uv/), which can
> download it: Ubuntu 24.04 does not ship 3.10) and Node ≥ 22.18. For agents in the app: bubblewrap (`bwrap`).
> On Ubuntu 24.04, running from source needs [one more step](#ubuntu-2404-from-source).
> Bambu Studio (AppImage) is needed only for `prints`.

### Build the app (AppImage and `.deb`)

```sh
cd app && npm ci && bash empaquetar.sh       # → AppImage and .deb in app/salidas/paquete/
```

Then, with `TALOS` being the path of the AppImage (or `talos` with the `.deb`):

```sh
TALOS setup --bambu <path to Bambu_Studio….AppImage>   # downloads its own Python and libraries (asks first)
TALOS doctor                                             # what is installed, what is missing
TALOS example ~/knee                                      # an example project for the five checks (needs Bambu Studio)
~/knee/probar.sh
```

`setup` needs no admin rights and does not touch the system Python. Details in
[`install/README.md`](../install/README.md) and [`app/README.md`](../app/README.md).

### From source

From the repository root, in this order (the same as the CI):

```sh
bash workers/probar.sh --setup-only        # Python environment for the checks in .venv/ (first run: downloads CadQuery, MuJoCo…)
bash scripts/check.sh                       # core: cargo fmt, clippy and tests (uses .venv/)
bash workers/probar.sh                      # the checks' tests (uses the talos binary built above)
cd app && npm ci && npm run construir
npx --no install-electron                   # downloads Electron, about 120 MB, without showing progress
npx electron . --project <project folder> --server ../core/target/debug/talos-ventana     # built by check.sh
```

The last line opens a window. On an Ubuntu without a desktop, the checks also need `libgl1 libxrender1`, and Electron
`libgtk-3-0t64 libnss3 libasound2t64 libgbm1` (on 22.04, `libgtk-3-0` and `libasound2`) and a display.

#### Ubuntu 24.04, from source

Ubuntu 24.04 only lets programs with an AppArmor profile create user namespaces, and both Electron's sandbox and the
agent's need them: without a profile the window does not open («The SUID sandbox helper binary was found, but is not
configured correctly»). The `.deb` installs its own. From source, give one to this copy's Electron, once, from the
repository root:

```sh
electron="$(readlink -e app/node_modules/electron/dist/electron)" &&
  printf '%s\n' 'abi <abi/4.0>,' 'include <tunables/global>' \
    "profile talos-electron \"$electron\" flags=(unconfined) { userns, }" |
    sudo tee /etc/apparmor.d/talos-electron &&
  sudo apparmor_parser -r /etc/apparmor.d/talos-electron
```

If it writes nothing, you are in another folder or Electron is not downloaded yet. It also covers the agents the app
launches. The profile names a file in your folder: any program of yours could take its place and use that permission. It
serves one copy of the repository, whose path cannot have `"`, `\`, `*`, `?`, `@` or brackets. If you move it, run it
again; to remove it,
`sudo apparmor_parser -R /etc/apparmor.d/talos-electron && sudo rm /etc/apparmor.d/talos-electron`. Do not start the app
with `--no-sandbox`, and there is no need to turn the restriction off for the whole system.

Calling a check from the terminal, from the repository root after the build:

```sh
export PATH="$PWD/core/target/debug:$PWD/.venv/bin:$PATH"             # the talos you just built, and the checks' Python
export TALOS_EXECUTORS="$PWD/workers/ejecutores.ejemplo.json"        # which program runs each check
talos explain                                  # which checks can run here
talos explain prints                       # what it needs: fields, files, codes
talos measure args.json --until-done            # run a check and wait for its receipt (prints also needs BAMBU_APPIMAGE)
talos stages .                                  # which stage of the project comes next
talos export . assembly                       # assembly.json as a robot for MuJoCo (USD: --format usd); a demo, not a check
```

In the last two, `.` is the folder of a project: run them from there, not from the repository.
