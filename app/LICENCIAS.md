# Licences of what the desktop app uses

Versions pinned by `package-lock.json`. Licence read in the `LICENSE` file of each installed package
(`node_modules/<package>/LICENSE*`), not only in its `package.json`. Reviewed on 4-12-2026 (the packaging part, at the
end, on 7-12-2026).

## What goes inside the page

| Package | Version | Licence | What for |
|---|---|---|---|
| react | 19.3.1 | MIT (Meta Platforms) | the page's components |
| react-dom | 19.3.1 | MIT (Meta Platforms) | painting the components in the DOM |
| scheduler | 0.28.0 | MIT (Meta Platforms) | brought in by react-dom |
| three | 0.187.0 | MIT (three.js authors) | the 3D viewer: scene, camera, orbit, section, picking by colour |
| fluorokit | 0.2.0 | MIT (Abby Bigaouette); the font used from it, **Selawik 1.01, OFL-1.1** (© 2015 Microsoft, reserved name «Selawik») | only its four files `dist/fonts/selawik/*.woff2` (semilight, regular, semibold, bold): the interface font. Font licence read in `node_modules/fluorokit/dist/fonts/selawik/LICENSE.txt`. Its bytes are the same as those of the official Selawik the sketch used (sha256 compared on 4-12) |
| @fontsource/jetbrains-mono | 5.3.0 | **OFL-1.1** (© 2020 The JetBrains Mono Project Authors), read in `node_modules/@fontsource/jetbrains-mono/LICENSE` | the fixed-width font (paths, data): only the Latin subset, weights 400 and 500 |

Both fonts are OFL-1.1, outside the MIT / Apache-2.0 / BSD / ISC list: the session accepted them for the fonts
(`DUDAS-pagina.md` §2). The OFL allows distributing them inside a program as long as its licence goes along: `npm run
construir` copies both to `dist/pagina/licencias/`. They are not modified or sold separately. There is no font file in
the repo (D-004): they come in through `package-lock.json` from `registry.npmjs.org`, with their `integrity`.

There is no package of its own for Selawik in the registry (`selawik`, `@fontsource/selawik` and similar give 404 on
4-12). Of the two that carry it, `fluorokit` (interface theme, 55 files, 320 kB, without install scripts that run from
the registry) was preferred to `@reductoai/portable-fonts` (102 files, 26 MB, carries it as TTF). It is by a single
person and is at 0.2.0: it is pinned to that version with its fingerprint; only its four `.woff2` are used.

**«turbo» colour map** (`src/dominio/turbo.ts`, for painting the simulations): it is not a package, it is 256 colours
copied from matplotlib 3.10.9 (`matplotlib/_cm_listed.py`, `_turbo_data`), the same table the images of the
finite-element demonstration were made with (pyvista, `cmap="turbo"`). Matplotlib comes with its own licence (PSF/BSD
style, no copyleft). The map is Google's (Anton Mikhailov, 2019), published as Apache-2.0: checked on 22-12-2026 at the
original source (https://gist.github.com/mikhailov-work/6a308c20e494d9e0ccc29036b28faa7a, `turbo_colormap.c`), and the 256
colours are the same. Its notice and the licence go in the package.

## The desktop app

| Package | Version | Licence | What for |
|---|---|---|---|
| electron | 45.6.1 | MIT (Electron contributors, GitHub Inc.) | the desktop window. It carries Chromium and Node inside: their licences go in `node_modules/electron/dist/LICENSES.chromium.html`; the package (AppImage and .deb) carries it next to the executable (below, «What the package distributes») |

## Only for building and testing (not in the app)

| Package | Version | Licence | What for |
|---|---|---|---|
| vite | 8.4.1 | MIT (VoidZero, Vite contributors) | building the page and the main process |
| typescript | 7.0.2 | Apache-2.0 (Microsoft) | type checking (`npm run tipos`) |
| @playwright/test, playwright, playwright-core | 1.65.0 | Apache-2.0 (Microsoft) | tests in Chromium and with the Electron app |
| ajv | 8.20.0 | MIT (Evgeny Poberezkin) | validating the fake server's responses against the contract's schemas |
| @types/node | 22.20.7 | MIT (Microsoft) | types |
| @types/react | 19.3.3 | MIT (Microsoft) | types |
| @types/react-dom | 19.3.0 | MIT (Microsoft) | types |
| @types/three | 0.187.0 | MIT (Microsoft) | types |

Without the packaging tools (below), `package-lock.json` has 102 packages: 57 MIT, 27 Apache-2.0, 2 BSD-3-Clause, 2 ISC,
the font `@fontsource/jetbrains-mono` (OFL-1.1, above) and these two that are **not** on the MIT/Apache-2.0/BSD/ISC list
(both build-only, neither goes into the app):

| Package | Version | Licence | Brought in by | What it means |
|---|---|---|---|---|
| lightningcss (and 12 optional per-platform binaries) | 1.33.0 | MPL-2.0 | vite 8 (a direct dependency of it: minifies the CSS) | per-file copyleft: it binds if its files are modified; the CSS it produces is not affected. It is not modified or distributed |
| graceful-fs | 4.2.12 | BlueOak-1.0.0 | electron → @electron/get (downloads the binary on install) | permissive licence (like MIT), not on the literal list |

Removing them would take another build tool instead of Vite 8, or another Electron installer: still to be decided.

## What the package distributes (AppImage and .deb from `empaquetar.sh`)

Where each licence goes inside the package (in the .deb, under `/opt/TALOS/`; in the AppImage, at its root). The texts are
gathered by `empaquetar.sh` from what is really inside; if one is missing, there is no package, and
`paquete/autocomprobacion.mjs` looks for them again in the two finished packages:

| What | Licence | Where its text goes |
|---|---|---|
| TALOS itself | MIT | `resources/licencias/TALOS-LICENSE.txt` (the repo's `LICENSE`) |
| Electron 45.6.1 and what it carries (Chromium, Node, V8, ffmpeg, SwiftShader…) | MIT and Chromium's | `LICENSE.electron.txt` and `LICENSES.chromium.html`, next to the `talos` executable (electron-builder leaves them there) |
| The page (react, react-dom, scheduler, three, fluorokit…), the small helper Rolldown (Vite's bundler) adds to it, and electron-builder (its `AppRun` and the .deb's install scripts) | those of the tables above; Rolldown and electron-builder, MIT | `resources/licencias/ventana-npm.txt`: the text of each package's licence files, extracted by `paquete/licencias-npm.mjs` from the list of what Vite really bundled (`dist/npm-dentro.json`) plus the non-development packages of `package-lock.json`. And this same document, in `ventana-LICENCIAS.md` |
| The Selawik and JetBrains Mono fonts | OFL-1.1 | `dist/pagina/licencias/` inside `resources/app.asar`, and also in `ventana-npm.txt` |
| The «turbo» colour map | Apache-2.0 | `resources/licencias/turbo-colormap-LICENSE.txt` |
| The `talos-ventana` service, the `talos` and `talos-mcp` commands and their 118 external crates | MIT, Apache-2.0, Unlicense, Zlib, MIT-0… (each one's) | `resources/licencias/servicio-talos-ventana-crates.txt` (the text of each crate's licence files, extracted by `paquete/licencias-servicio.mjs` with `cargo metadata`) and `resources/licencias/servicio-talos-ventana-LICENCIAS.md` |
| The parts of «Electronics» (`resources/workers/talos_trabajadores/electronics/library/`) that come from others: the boards of mjbots (Apache-2.0), the pins of the STM32 of ST (BSD-3-Clause) and a solid of Adafruit (MIT) | those three | `licences/`, in that same folder: `Apache-2.0.txt`, `STM32_open_pin_data.txt` and `Adafruit_CAD_Parts.txt`. Which part comes from where, and what was changed, in its `README.md` |
| The Rust standard library, compiled into those three programs | MIT OR Apache-2.0, and those of its parts | `resources/licencias/rust-standard-library.html` (the `COPYRIGHT-library.html` that the Rust toolchain ships) |
| The AppImage launcher (only in the AppImage) | MIT, with libfuse (LGPL-2.1) and others inside | `resources/licencias/lanzador-appimage/` (below) |

Read at their source, because the package that arrives here does not carry them (D-016):

- Four crates of the programs carry no licence file in their published package: `jsonschema-regex` 0.63.2,
  `jsonschema-value` 0.63.2, `uuid-simd` 0.8.0 and `vsimd` 0.8.0. Their text was read in their repositories, at the commit
  each crate says it comes from, and is kept in `paquete/textos-de-licencias/crates/` (all MIT). They are pinned by version
  in `paquete/licencias-servicio.mjs`: another version, or another crate without a licence file, stops the packaging.
- **Only in the AppImage** goes the AppImage launcher (`runtime-x64` in electron-builder's `appimage@1.0.3` tools). It is,
  byte for byte, the `runtime-x86_64` that AppImage/type2-runtime publishes in its release 20251108 (sha256 `2fca8b44…260d`,
  compared with the one GitHub gives for it): a static executable with libfuse 3.15.0 with a patch (**LGPL-2.1**),
  squashfuse 0.5.2 (BSD-2-Clause), musl 1.2.5 (MIT), zstd 1.5.6 (BSD-3-Clause), zlib 1.3.1 (zlib) and mimalloc (MIT;
  type2-runtime's own licence list leaves it out, but its Makefile links it) inside. The versions come from its build scripts
  and from the binary; musl's, from Alpine 3.21, where it is built; mimalloc's is not known. The seven texts and a notice that
  says what the launcher is, that it uses libfuse under the LGPL-2.1, and where the source code and the build scripts are, go
  in the package (`paquete/textos-de-licencias/lanzador-appimage/`). `paquete/construir.mjs` refuses to build with any other
  launcher until its licences are read again.
- **The launcher's source code goes next to the program (D-307).** Section 6 of the LGPL-2.1 asks for it with a statically
  linked libfuse, and 6(d) speaks of offering it «from the same place». Every release with an AppImage attaches
  `appimage-launcher-source.tar.xz`: type2-runtime 20251108 with its change to libfuse and its build scripts, libfuse 3.15.0
  and squashfuse 0.5.2. With another launcher, that file is made again.
- The six libraries electron-builder used to put in the AppImage's `usr/lib` (in `appimage@1.0.3`: `libappindicator3`,
  `libgconf-2`, `libindicator3`, `libnotify`, `libXss`, `libXtst`, with no licence or provenance) **no longer go**:
  `paquete/construir.mjs` gives it a tools folder (`APPIMAGE_TOOLS_PATH`) with an empty `lib/x64`, and
  `paquete/autocomprobacion.mjs` requires an empty `usr/lib`. The executable does not link them (`readelf -d`) and on
  Ubuntu 24.04, opening a project, no process of the app asks for them or loads them (`LD_DEBUG=libs`;
  `paquete/probar-en-ubuntu.sh`, by hand on the machine).

## Only for packaging (not in the app)

`electron-builder` 26.18.0 (npm's `latest` tag on 7-12-2026), a development dependency of `empaquetar.sh`, brings 262
new packages into `package-lock.json` (itself and its 261 transitive ones). None goes inside `app.asar`, which only carries
`dist/` and `package.json` (checked by `paquete/autocomprobacion.mjs`); of electron-builder itself, the package has the
scripts it writes (the AppImage's `AppRun`, the .deb's install scripts), and its licence goes along. Licence read in each installed
package's file; where it carries no file, that is said, with the field from its `package.json`.

Count by file: 184 MIT, 31 ISC, 8 BSD-3-Clause, 8 BlueOak-1.0.0, 5 BSD-2-Clause, 3 Apache-2.0, 2 ISC with MIT, 1 MIT with
the Apache-2.0 text beside it, 1 0BSD, 1 Python-2.0 (PSF), 1 WTFPL or ISC, 1 MIT or WTFPL, and **16 without a file** (13
say MIT in their field, 2 Apache-2.0 and 1 WTFPL; among them `app-builder-lib` and `dmg-builder`, from electron-builder).
Outside the MIT / Apache-2.0 / BSD / ISC list: BlueOak-1.0.0, 0BSD, Python-2.0 and WTFPL, all permissive, no copyleft. No
GPL or LGPL among the npm packages.

What electron-builder **downloads when building** (the first time; afterwards it takes it from the cache). All from
`https://github.com/electron-userland/electron-builder-binaries/releases/download/…`, with its sha256 cross-checked (the
fingerprints are in `node_modules/app-builder-lib/out/toolsets/`):

| Download | Size | What it is | Licence | Does it go in the package? |
|---|---|---|---|---|
| `appimage@1.0.3/appimage-tools-runtime-20251108.tar.gz` (sha256 `84021a78…7665`) | 12 MB | `mksquashfs` 4.6.1, `desktop-file-validate` 0.28 and `opj_decompress` for each system, the AppImage launchers (type2-runtime 20251108) and the six libraries above | `mksquashfs` and `desktop-file-validate`, GPL-2.0 according to their projects (not read here: the tool does not carry the text); they run separately when building (D-006). The launcher, above | only the `runtime-x64` launcher (in the AppImage); the libraries, no |
| `7zip@1.0.0/7zip-linux-x64.tar.gz` | 1.3 MB | 7-Zip, to open the above | LGPL-2.1 with the unRAR restriction and BSD-3-Clause in parts (`LICENSE.txt` and `COPYING` of the package itself) | no |
| `fpm@2.1.4/fpm-1.17.0-ruby-3.4.3-linux-amd64.7z` | 9.8 MB | fpm 1.17.0 with portable Ruby 3.4.3, to make the .deb | fpm MIT and Ruby its own (from their projects, not read here); its gems each carry their `LICENSE` | no |

Electron (`electron-v45.6.1-linux-x64.zip`, 124 MB) is not downloaded if it is already in the `@electron/get` cache
(`~/.cache/electron`, the same one the `electron` package uses when it downloads): it is cross-checked with the
fingerprint in `node_modules/electron/checksums.json` without asking the network for anything. The electron-builder
cache stays in `~/.cache/electron-builder` (about 130 MB with the above already unpacked, measured on 9-12) or in
`ELECTRON_BUILDER_CACHE`.

| Package | Version | Licence read (file) |
|---|---|---|
| @electron/asar | 3.4.1 | MIT (`LICENSE.md`) |
| balanced-match (nested in @electron/asar) | 1.0.2 | MIT (`LICENSE.md`) |
| brace-expansion (nested in @electron/asar) | 1.1.22 | MIT (`LICENSE`) |
| minimatch (nested in @electron/asar) | 3.1.5 | ISC (`LICENSE`) |
| @electron/fuses | 1.8.0 | MIT (`LICENSE`) |
| fs-extra (nested in @electron/fuses) | 9.1.0 | MIT (`LICENSE`) |
| @electron/notarize | 2.5.0 | MIT (`LICENSE`) |
| fs-extra (nested in @electron/notarize) | 9.1.0 | MIT (`LICENSE`) |
| @electron/osx-sign | 1.3.3 | BSD-2-Clause (`LICENSE`) |
| isbinaryfile (nested in @electron/osx-sign) | 4.0.10 | MIT (`LICENSE.txt`) |
| @electron/rebuild | 4.2.1 | MIT (`LICENSE`) |
| @electron/universal | 2.0.3 | MIT (`LICENSE`) |
| balanced-match (nested in @electron/universal) | 1.0.2 | MIT (`LICENSE.md`) |
| brace-expansion (nested in @electron/universal) | 2.1.8 | MIT (`LICENSE`) |
| fs-extra (nested in @electron/universal) | 11.4.1 | MIT (`LICENSE`) |
| minimatch (nested in @electron/universal) | 9.0.9 | ISC (`LICENSE`) |
| @electron/windows-sign | 1.2.2 | BSD-2-Clause (`LICENSE`) |
| fs-extra (nested in @electron/windows-sign) | 11.4.1 | MIT (`LICENSE`) |
| @isaacs/fs-minipass | 4.0.1 | ISC (`LICENSE`) |
| @malept/cross-spawn-promise | 2.0.0 | Apache-2.0 (`LICENSE`) |
| @malept/flatpak-bundler | 0.4.0 | MIT (`LICENSE`) |
| fs-extra (nested in @malept/flatpak-bundler) | 9.1.0 | MIT (`LICENSE`) |
| @noble/hashes | 1.8.2 | MIT (`LICENSE`) |
| @peculiar/asn1-schema | 2.11.1 | MIT (`LICENSE`) |
| @peculiar/json-schema | 1.1.12 | MIT (`LICENSE`) |
| @peculiar/utils | 2.0.3 | MIT (`LICENSE`) |
| @peculiar/webcrypto | 1.7.2 | MIT (`LICENSE.md`) |
| @sindresorhus/is | 4.6.0 | MIT (`license`) |
| @szmarczak/http-timer | 4.0.6 | MIT (`LICENSE`) |
| @types/cacheable-request | 6.0.3 | MIT (`LICENSE`) |
| @types/debug | 4.1.13 | MIT (`LICENSE`) |
| @types/fs-extra | 9.0.13 | MIT (`LICENSE`) |
| @types/http-cache-semantics | 4.2.0 | MIT (`LICENSE`) |
| @types/keyv | 3.1.4 | MIT (`LICENSE`) |
| @types/ms | 2.1.0 | MIT (`LICENSE`) |
| @types/responselike | 1.0.3 | MIT (`LICENSE`) |
| @xmldom/xmldom | 0.8.15 | MIT (`LICENSE`) |
| abbrev | 4.0.0 | ISC or MIT, your choice (`LICENSE`) |
| agent-base | 7.1.4 | MIT (`LICENSE`) |
| ansi-regex | 5.0.1 | MIT (`license`) |
| ansi-styles | 4.3.0 | MIT (`license`) |
| app-builder-lib | 26.18.0 | no file; field: MIT |
| @electron/get (nested in app-builder-lib) | 3.1.0 | MIT (`LICENSE`) |
| fs-extra (nested in app-builder-lib/@electron/get) | 8.1.0 | MIT (`LICENSE`) |
| semver (nested in app-builder-lib/@electron/get) | 6.3.2 | ISC (`LICENSE`) |
| ci-info (nested in app-builder-lib) | 4.3.1 | MIT (`LICENSE`) |
| env-paths (nested in app-builder-lib) | 2.2.1 | MIT (`license`) |
| jsonfile (nested in app-builder-lib) | 4.0.0 | MIT (`LICENSE`) |
| semver (nested in app-builder-lib) | 7.7.4 | ISC (`LICENSE`) |
| universalify (nested in app-builder-lib) | 0.1.2 | MIT (`LICENSE`) |
| argparse | 2.0.1 | Python-2.0, the PSF one (`LICENSE`) |
| asn1js | 3.1.0 | BSD-3-Clause (`LICENSE`) |
| async | 3.2.6 | MIT (`LICENSE`) |
| async-exit-hook | 2.0.1 | MIT (`license`) |
| asynckit | 0.4.0 | MIT (`LICENSE`) |
| at-least-node | 1.0.0 | ISC (`LICENSE`) |
| aws4 | 1.13.2 | MIT (`LICENSE`) |
| balanced-match | 4.0.4 | MIT (`LICENSE.md`) |
| base64-js | 1.5.1 | MIT (`LICENSE`) |
| bluebird | 3.7.2 | MIT (`LICENSE`) |
| boolean | 3.2.0 | MIT (`LICENSE.txt`) |
| brace-expansion | 5.1.4 | MIT (`LICENSE`) |
| buffer-from | 1.1.2 | MIT (`LICENSE`) |
| builder-util | 26.16.0 | MIT (`LICENSE`) |
| builder-util-runtime | 9.7.0 | MIT (`LICENSE`) |
| bytestreamjs | 2.0.1 | BSD-3-Clause (`LICENSE`) |
| cacheable-lookup | 5.0.4 | MIT (`LICENSE`) |
| cacheable-request | 7.0.4 | MIT (`LICENSE`) |
| call-bind-apply-helpers | 1.0.2 | MIT (`LICENSE`) |
| chalk | 4.1.2 | MIT (`license`) |
| chownr | 3.0.0 | BlueOak-1.0.0 (`LICENSE.md`) |
| chromium-pickle-js | 0.2.0 | no file; field: MIT |
| ci-info | 4.5.0 | MIT (`LICENSE`) |
| cliui | 8.0.1 | ISC (`LICENSE.txt`) |
| clone-response | 1.0.3 | MIT (`LICENSE`) |
| color-convert | 2.0.1 | MIT (`LICENSE`) |
| color-name | 1.1.4 | MIT (`LICENSE`) |
| combined-stream | 1.0.8 | MIT (`License`) |
| commander | 5.1.0 | MIT (`LICENSE`) |
| compare-version | 0.1.2 | no file; field: MIT |
| concat-map | 0.0.1 | MIT (`LICENSE`) |
| core-util-is | 1.0.3 | MIT (`LICENSE`) |
| cross-dirname | 0.1.0 | no file; field: MIT |
| cross-spawn | 7.1.2 | MIT (`LICENSE`) |
| isexe (nested in cross-spawn) | 2.0.0 | ISC (`LICENSE`) |
| which (nested in cross-spawn) | 2.0.2 | ISC (`LICENSE`) |
| decompress-response | 6.0.0 | MIT (`license`) |
| mimic-response (nested in decompress-response) | 3.1.0 | MIT (`license`) |
| defer-to-connect | 2.0.1 | MIT (`LICENSE`) |
| define-data-property | 1.1.4 | MIT (`LICENSE`) |
| define-properties | 1.2.1 | MIT (`LICENSE`) |
| delayed-stream | 1.0.0 | MIT (`License`) |
| detect-node | 2.1.0 | MIT (`LICENSE`) |
| dir-compare | 4.2.0 | MIT (`LICENSE`) |
| balanced-match (nested in dir-compare) | 1.0.2 | MIT (`LICENSE.md`) |
| brace-expansion (nested in dir-compare) | 1.1.22 | MIT (`LICENSE`) |
| minimatch (nested in dir-compare) | 3.1.5 | ISC (`LICENSE`) |
| dmg-builder | 26.18.0 | no file; field: MIT |
| dotenv | 16.6.1 | BSD-2-Clause (`LICENSE`) |
| dotenv-expand | 11.0.7 | BSD-2-Clause (`LICENSE`) |
| dunder-proto | 1.0.1 | MIT (`LICENSE`) |
| duplexer2 | 0.1.4 | BSD-3-Clause (`LICENSE.md`) |
| ejs | 3.1.10 | Apache-2.0 (`LICENSE`) |
| electron-builder | 26.18.0 | MIT (`LICENSE`) |
| electron-builder-squirrel-windows | 26.18.0 | MIT (`LICENSE`) |
| electron-publish | 26.18.0 | MIT (`LICENSE`) |
| electron-winstaller | 5.4.0 | MIT (`LICENSE`) |
| fs-extra (nested in electron-winstaller) | 7.0.1 | MIT (`LICENSE`) |
| jsonfile (nested in electron-winstaller) | 4.0.0 | MIT (`LICENSE`) |
| universalify (nested in electron-winstaller) | 0.1.2 | MIT (`LICENSE`) |
| emoji-regex | 8.0.0 | MIT (`LICENSE-MIT.txt`) |
| end-of-stream | 1.4.5 | MIT (`LICENSE`) |
| err-code | 2.0.3 | no file; field: MIT |
| es-define-property | 1.0.1 | MIT (`LICENSE`) |
| es-errors | 1.3.0 | MIT (`LICENSE`) |
| es-object-atoms | 1.1.2 | MIT (`LICENSE`) |
| es-set-tostringtag | 2.1.0 | MIT (`LICENSE`) |
| es6-error | 4.1.1 | MIT (`LICENSE.md`) |
| escalade | 3.2.0 | MIT (`license`) |
| escape-string-regexp | 4.0.0 | MIT (`license`) |
| exponential-backoff | 3.1.3 | Apache-2.0 (`LICENSE`) |
| filelist | 1.0.6 | no file; field: Apache-2.0 |
| balanced-match (nested in filelist) | 1.0.2 | MIT (`LICENSE.md`) |
| brace-expansion (nested in filelist) | 2.1.8 | MIT (`LICENSE`) |
| minimatch (nested in filelist) | 5.1.9 | ISC (`LICENSE`) |
| form-data | 4.0.6 | MIT (`License`) |
| fs-extra | 10.1.0 | MIT (`LICENSE`) |
| fs.realpath | 1.0.0 | ISC, with parts of Node.js under MIT (`LICENSE`) |
| function-bind | 1.1.2 | MIT (`LICENSE`) |
| get-caller-file | 2.0.5 | ISC (`LICENSE.md`) |
| get-intrinsic | 1.3.0 | MIT (`LICENSE`) |
| get-proto | 1.0.1 | MIT (`LICENSE`) |
| get-stream | 5.2.0 | MIT (`license`) |
| glob | 7.2.3 | ISC (`LICENSE`; its logo, CC BY-SA 4.0) |
| balanced-match (nested in glob) | 1.0.2 | MIT (`LICENSE.md`) |
| brace-expansion (nested in glob) | 1.1.22 | MIT (`LICENSE`) |
| minimatch (nested in glob) | 3.1.5 | ISC (`LICENSE`) |
| global-agent | 3.0.0 | BSD-3-Clause (`LICENSE`) |
| globalthis | 1.0.4 | MIT (`LICENSE`) |
| gopd | 1.2.0 | MIT (`LICENSE`) |
| got | 11.8.6 | MIT (`license`) |
| has-flag | 4.0.0 | MIT (`license`) |
| has-property-descriptors | 1.0.2 | MIT (`LICENSE`) |
| has-symbols | 1.1.0 | MIT (`LICENSE`) |
| has-tostringtag | 1.0.2 | MIT (`LICENSE`) |
| hasown | 2.0.4 | MIT (`LICENSE`) |
| hosted-git-info | 4.1.0 | ISC (`LICENSE`) |
| http-cache-semantics | 4.3.0 | BSD-2-Clause (`LICENSE`) |
| http-proxy-agent | 7.0.2 | MIT (`LICENSE`) |
| http2-wrapper | 1.0.3 | MIT (`LICENSE`) |
| https-proxy-agent | 7.0.6 | MIT (`LICENSE`) |
| inflight | 1.0.6 | ISC (`LICENSE`) |
| inherits | 2.0.4 | ISC (`LICENSE`) |
| is-fullwidth-code-point | 3.0.0 | MIT (`license`) |
| isarray | 1.0.0 | no file; field: MIT |
| isbinaryfile | 5.0.7 | MIT (`LICENSE.txt`) |
| isexe | 3.1.5 | BlueOak-1.0.0 (`LICENSE.md`) |
| jake | 10.9.4 | no file; field: Apache-2.0 |
| jiti | 2.7.0 | MIT (`LICENSE`) |
| js-yaml | 4.3.3 | MIT (`LICENSE`) |
| json-buffer | 3.0.1 | MIT (`LICENSE`) |
| json-stringify-safe | 5.0.1 | ISC (`LICENSE`) |
| json5 | 2.2.3 | MIT (`LICENSE.md`) |
| jsonfile | 6.2.1 | MIT (`LICENSE`) |
| keyv | 4.5.4 | no file; field: MIT |
| lazy-val | 1.0.5 | no file; field: MIT |
| lodash | 4.18.1 | MIT (`LICENSE`; the example code, CC0) |
| lowercase-keys | 2.0.0 | MIT (`license`) |
| lru-cache | 6.0.0 | ISC (`LICENSE`) |
| matcher | 3.0.0 | MIT (`license`) |
| math-intrinsics | 1.1.0 | MIT (`LICENSE`) |
| mime | 2.6.0 | MIT (`LICENSE`) |
| mime-db | 1.52.0 | MIT (`LICENSE`) |
| mime-types | 2.1.35 | MIT (`LICENSE`) |
| mimic-response | 1.0.1 | MIT (`license`) |
| minimatch | 10.2.6 | BlueOak-1.0.0 (`LICENSE.md`) |
| minimist | 1.2.8 | MIT (`LICENSE`) |
| minipass | 7.1.3 | BlueOak-1.0.0 (`LICENSE.md`) |
| minizlib | 3.1.0 | MIT (`LICENSE`) |
| mkdirp | 0.5.6 | MIT (`LICENSE`) |
| node-abi | 4.43.0 | MIT (`LICENSE`) |
| node-api-version | 0.2.1 | no file; field: MIT |
| node-gyp | 12.4.0 | MIT (`LICENSE`) |
| env-paths (nested in node-gyp) | 2.2.1 | MIT (`license`) |
| isexe (nested in node-gyp) | 4.0.0 | BlueOak-1.0.0 (`LICENSE.md`) |
| undici (nested in node-gyp) | 6.29.2 | MIT (`LICENSE`) |
| which (nested in node-gyp) | 6.0.1 | ISC (`LICENSE`) |
| node-int64 | 0.4.0 | MIT (`LICENSE`) |
| nopt | 9.0.0 | ISC (`LICENSE`) |
| normalize-url | 6.1.0 | MIT (`license`) |
| object-keys | 1.1.1 | MIT (`LICENSE`) |
| once | 1.4.0 | ISC (`LICENSE`) |
| p-cancelable | 2.1.1 | MIT (`license`) |
| p-limit | 3.1.0 | MIT (`license`) |
| path-is-absolute | 1.0.1 | MIT (`license`) |
| path-key | 3.1.1 | MIT (`license`) |
| pe-library | 0.4.1 | MIT (`LICENSE`) |
| pkijs | 3.4.3 | BSD-3-Clause (`LICENSE`) |
| @noble/hashes (nested in pkijs) | 1.8.0 | MIT (`LICENSE`) |
| plist | 3.1.0 | MIT (`LICENSE`) |
| postject | 1.0.0-alpha.6 | MIT, and in the same `LICENSE` the Apache-2.0 text (field: MIT) |
| commander (nested in postject) | 9.5.0 | MIT (`LICENSE`) |
| proc-log | 6.1.0 | ISC (`LICENSE`) |
| process-nextick-args | 2.0.1 | MIT (`license.md`) |
| promise-retry | 2.0.1 | MIT (`LICENSE`) |
| proper-lockfile | 4.1.2 | MIT (`LICENSE`) |
| pump | 3.0.4 | MIT (`LICENSE`) |
| pvtsutils | 1.3.6 | MIT (`LICENSE`) |
| pvutils | 1.2.0 | MIT (`LICENSE`) |
| quick-lru | 5.1.1 | MIT (`license`) |
| read-binary-file-arch | 1.0.6 | no file; field: MIT |
| readable-stream | 2.3.8 | MIT (`LICENSE`) |
| require-directory | 2.1.1 | MIT (`LICENSE`) |
| resedit | 1.7.2 | MIT (`LICENSE`) |
| resolve-alpn | 1.2.1 | MIT (`LICENSE`) |
| responselike | 2.0.1 | MIT (`LICENSE`) |
| retry | 0.12.0 | MIT (`License`) |
| rimraf | 2.6.3 | ISC (`LICENSE`) |
| roarr | 2.15.4 | BSD-3-Clause (`LICENSE`) |
| safe-buffer | 5.1.2 | MIT (`LICENSE`) |
| sanitize-filename | 1.6.5 | WTFPL or ISC, your choice (`LICENSE.md`) |
| sax | 1.6.1 | BlueOak-1.0.0 (`LICENSE.md`) |
| semver-compare | 1.0.0 | MIT (`LICENSE`) |
| serialize-error | 7.0.1 | MIT (`license`) |
| shebang-command | 2.0.0 | MIT (`license`) |
| shebang-regex | 3.0.0 | MIT (`license`) |
| signal-exit | 3.0.7 | ISC (`LICENSE.txt`) |
| simple-update-notifier | 2.0.0 | MIT (`LICENSE`) |
| source-map | 0.6.1 | BSD-3-Clause (`LICENSE`) |
| source-map-support | 0.5.21 | MIT (`LICENSE.md`) |
| sprintf-js | 1.1.3 | BSD-3-Clause (`LICENSE`) |
| stat-mode | 1.0.0 | MIT (`LICENSE`) |
| string-width | 4.2.3 | MIT (`license`) |
| string_decoder | 1.1.1 | MIT (`LICENSE`) |
| strip-ansi | 6.0.1 | MIT (`license`) |
| supports-color | 7.2.0 | MIT (`license`) |
| tar | 7.5.24 | BlueOak-1.0.0 (`LICENSE.md`) |
| yallist (nested in tar) | 5.0.0 | BlueOak-1.0.0 (`LICENSE.md`) |
| temp | 0.9.4 | MIT (`LICENSE`) |
| temp-file | 3.4.0 | no file; field: MIT |
| tiny-async-pool | 1.3.0 | MIT (`LICENSE-MIT`) |
| semver (nested in tiny-async-pool) | 5.7.3 | ISC (`LICENSE`) |
| tmp | 0.2.7 | MIT (`LICENSE`) |
| tmp-promise | 3.0.3 | no file; field: MIT |
| truncate-utf8-bytes | 1.0.2 | no file; field: WTFPL |
| tslib | 2.9.1 | 0BSD (`LICENSE.txt`) |
| type-fest | 0.13.1 | MIT (`license`) |
| universalify | 2.0.1 | MIT (`LICENSE`) |
| unzipper | 0.12.5 | MIT (`LICENSE`) |
| fs-extra (nested in unzipper) | 11.3.1 | MIT (`LICENSE`) |
| utf8-byte-length | 1.0.5 | MIT or WTFPL (`LICENSE.MIT.txt`, `LICENSE.WTFPL.txt`) |
| util-deprecate | 1.0.2 | MIT (`LICENSE`) |
| webcrypto-core | 1.9.2 | MIT (`LICENSE`) |
| which | 5.0.0 | ISC (`LICENSE`) |
| wrap-ansi | 7.0.0 | MIT (`license`) |
| wrappy | 1.0.2 | ISC (`LICENSE`) |
| xmlbuilder | 15.1.1 | MIT (`LICENSE`) |
| y18n | 5.0.8 | ISC (`LICENSE`) |
| yallist | 4.0.0 | ISC (`LICENSE`) |
| yargs | 17.7.3 | MIT (`LICENSE`) |
| yargs-parser | 21.1.1 | ISC (`LICENSE.txt`) |
| yocto-queue | 0.1.0 | MIT (`license`) |
