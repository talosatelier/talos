# Licences of the Python side

What TALOS uses in Python, at the versions pinned in the repo, read on 22-12-2026 (Linux x86-64, Python 3.10). The licence
is the one in the licence file each package carries, not the registry field (D-016). It is a reading of the texts, not
legal advice, and it has not had a legal review.

**None of this is inside the TALOS packages.** The AppImage and the `.deb` carry only TALOS's own Python code, under MIT.
Everything below is downloaded on the user's machine from its publisher (PyPI, or GitHub for Python itself), and TALOS
neither modifies it nor hosts a copy:

| What | Who downloads it | List |
|---|---|---|
| Python and the wheels of the checks | `talos preparar`; from the source code, `trabajadores/probar.sh` (the wheels) | `instalacion/entorno.json`, `trabajadores/requirements.lock` |
| gmsh, a separate program | whoever wants simulations: `trabajadores/montar_gmsh.sh`, or on their own | `trabajadores/requirements-gmsh.lock` |
| The wheels of the tests | only whoever develops TALOS | `trabajadores/requirements-pruebas.lock`, `contratos/pruebas/requisitos.txt` |
| `usd-core` (218 MB), to export USD | whoever wants USD puts it in by hand (`trabajadores/README.md`, *Export*); it is also among the wheels of the tests | `trabajadores/pyproject.toml`, extra `usd` |

If one day a TALOS package carries any of these inside, that changes: the licence texts have to go along, and for the
copyleft ones, their source code too. Do not do it without going through the next table again.

## Copyleft, and what each one asks

«Loaded»: it was in the memory of a process that had imported the five checks and their libraries (`/proc/self/maps`).
All the libraries below are separate shared files (`.so`) that the user can replace, except where it says otherwise.

| # | Where | What | Licence | Loaded | What it asks, and where TALOS stands |
|---|---|---|---|---|---|
| 1 | `cadquery-ocp` | Open CASCADE Technology 7.8.1 (`libTK*.so`) | LGPL-2.1 with the Open CASCADE exception (its repo, tag `V7_8_1`; the wheel does not carry the text) | yes | Whoever distributes it gives its source and lets it be replaced. TALOS does not distribute it. TALOS uses Open CASCADE Technology, and says so here |
| 2 | `cadquery-ocp` | JBIG-KIT 2.1 (`libjbig`), pulled in by FreeImage and libtiff | **GPL**: the library itself says «Licence: GPL»; GPL-2.0-or-later in Debian's copyright file | **yes** | Whoever distributes a program joined to it does so under the GPL. TALOS distributes neither, and MIT is compatible with the GPL, but it is a GPL library in the same process: **open question 1** |
| 3 | `cadquery-ocp` | FreeImage 3.18.0; LibRaw (`libraw.so.19`) | FreeImage: GPL-2.0, GPL-3.0 or FIPL-1.0. LibRaw: LGPL-2.1 or CDDL-1.0. User's choice (Debian's copyright files and LibRaw's repo) | yes | With FIPL and LGPL or CDDL: source of the library itself to whoever receives it. TALOS does not distribute them |
| 4 | `cadquery-ocp` | GCC's `libgomp` | GPL-3.0 with the GCC runtime exception | yes | The exception allows using it from programs under any licence |
| 5 | `nlopt` | The compiled library (Luksan's code) | LGPL-2.1-or-later. Its metadata says only MIT | yes, with `cadquery` | As 1. The library is one file with the Python module |
| 6 | `casadi` | CasADi (`libcasadi.so`) | LGPL-3.0-or-later | yes, with `cadquery` | As 1 |
| 6 | `casadi` | Solvers that come with it: qpOASES (LGPL-2.1), alpaqa and SLEQP (LGPL-3.0), Ipopt, Bonmin, Cbc, Clp, Cgl, Osi, CoinUtils and part of Fatrop (EPL), MUMPS (CeCILL-C) | the one in brackets (`casadi/include/licenses/`) | no | TALOS does not call them. **METIS 4.0** (`libcoinmetis.so`) is not free software according to its text: **open question 2** |
| 7 | `shapely` | GEOS 3.13.1 | LGPL-2.1 (`licenses/LICENSE_GEOS`) | yes | As 1 |
| 8 | `numpy`, `scipy`, `casadi` | GCC's `libquadmath`; `libgfortran` | LGPL-2.1-or-later; GPL-3.0 with the GCC runtime exception | yes (`casadi`'s, no) | As 1; as 4 |
| 9 | `mujoco` | Eigen, compiled into MuJoCo | MPL-2.0 (`licenses/LICENSES_THIRD_PARTY.md`) | yes | Source of the Eigen files, modified or not, to whoever receives the binary; the rest is not affected. TALOS does not distribute it |
| 10 | `vtk` | gl2ps | LGPL-2.0-or-later or the GL2PS licence, at your choice (VTK's repo, tag `v9.3.1`) | yes, with `cadquery` | The GL2PS one only asks for the notice and the source of any changes |
| 11 | `ezdxf`, `networkx`, `pillow` | `ezdxf/math/rtree.py` says it is based on code under **AGPL-3.0**; `networkx/algorithms/bipartite/matching.py` takes material from Wikipedia (CC BY-SA 3.0); Pillow's own list marks its FriBiDi loader as LGPL-2.1-or-later | the packages say MIT, BSD-3-Clause and MIT-CMU | `rtree.py`, no; the others, yes | TALOS neither copies nor distributes them. For the first: **open question 3** |
| 12 | Python | Berkeley DB 6.0.19, in the `_dbm` module | Sleepycat (the notice in python-build-standalone, tag `20261009`) | no: nothing in TALOS uses `dbm` | Whoever redistributes a program that uses it gives the source of the whole program. TALOS does neither |
| 13 | gmsh | The whole program | GPL-2.0-or-later, with an exception for Netgen, METIS, Open CASCADE and ParaView | no: it runs as another process | TALOS writes it a `.geo` and reads a `.msh` (D-006, D-117); nothing imports it, and a test checks that. Whoever ships it has to bring its source |

### Open questions

Not decided, and without a legal reading:

1. **JBIG-KIT (GPL) against D-006**, which says that anything GPL is used as a separate program, never linked. It arrives
   inside the `cadquery-ocp` wheel and loads by itself whenever a check uses CadQuery.
2. **METIS 4.0** inside `casadi`: its text allows only non-profit and US government use, evaluation for the rest, and no
   redistribution without permission. It is not loaded, but `talos preparar` downloads the wheel that has it.
3. **`ezdxf/math/rtree.py`**: whether a Python version of AGPL code can be under MIT is for its author to answer. It is
   not loaded.
4. **D-075 rules out linking anything LGPL or MPL**, and rows 1, 3 and 5 to 9 are linked: either the rule or the
   list has to change.

## Python

| Program | Version | Licence | File read |
|---|---|---|---|
| `cpython` | 3.10.22 | PSF-2.0; the libraries inside, each their own | `lib/python3.10/LICENSE.txt` |

It is the build by [python-build-standalone](https://github.com/astral-sh/python-build-standalone), release 20261009. The
file `talos preparar` downloads carries Python's licence but not those of the libraries built into it. Its project
gives them in its `LICENSE.*.txt` files: Berkeley DB (row 12), OpenSSL 3.5 (Apache-2.0), libedit and libuuid
(BSD-3-Clause), libffi and expat (MIT), ncurses (X11), Tcl/Tk (TCL), mpdecimal (BSD-2-Clause), bzip2, zlib, liblzma and
SQLite (permissive or public domain). It uses libedit, not readline, which is GPL. It also brings `pip` and `setuptools`
(MIT).

## Wheels of the checks (`requirements.lock`)

The numbers in brackets are the rows of the copyleft table. The file is inside the wheel's `.dist-info` folder.

| Wheel | Version | Licence | File read |
|---|---|---|---|
| `absl-py` | 2.5.1 | Apache-2.0 | `licenses/LICENSE` |
| `aiohappyeyeballs` | 2.7.1 | PSF-2.0 | `licenses/LICENSE` |
| `aiohttp` | 3.14.5 | Apache-2.0; llhttp inside, MIT | `licenses/LICENSE.txt` |
| `aiosignal` | 1.4.0 | Apache-2.0 | `licenses/LICENSE` |
| `async-timeout` | 5.0.1 | Apache-2.0 | `LICENSE` |
| `attrs` | 26.1.0 | MIT | `licenses/LICENSE` |
| `cadquery` | 2.7.0 | Apache-2.0 | `licenses/LICENSE` |
| `cadquery-ocp` | 7.8.1.1.post1 | Apache-2.0; **copyleft inside** (1–4) | `cadquery_ocp/LICENSE` (not in `.dist-info`) |
| `casadi` | 3.8.2 | **LGPL-3.0-or-later**; more copyleft inside (6) | `casadi/include/licenses/casadi/LICENSE/LICENSE.txt` (not in `.dist-info`) |
| `contourpy` | 1.3.2 | BSD-3-Clause | `LICENSE` |
| `cycler` | 0.12.1 | BSD-3-Clause | `LICENSE` |
| `etils` | 1.13.0 | Apache-2.0 | `licenses/LICENSE` |
| `ezdxf` | 1.4.5 | MIT; one file to look at (11) | `licenses/LICENSE` |
| `fonttools` | 4.65.0 | MIT; test fonts, OFL-1.1 | `licenses/LICENSE` |
| `frozenlist` | 1.8.0 | Apache-2.0 | `licenses/LICENSE` |
| `fsspec` | 2026.9.0 | BSD-3-Clause | `licenses/LICENSE` |
| `glfw` | 2.11.0 | MIT | `licenses/LICENSE.txt` |
| `idna` | 3.20 | BSD-3-Clause | `licenses/LICENSE.md` |
| `importlib-resources` | 7.1.0 | Apache-2.0 | `licenses/LICENSE` |
| `kiwisolver` | 1.5.1 | BSD-3-Clause | `licenses/LICENSE` |
| `manifold3d` | 3.5.5 | Apache-2.0 | `licenses/LICENSE` |
| `matplotlib` | 3.10.9 | Matplotlib (PSF style); its fonts and parts, each their own | `LICENSE` |
| `more-itertools` | 11.1.0 | MIT | `licenses/LICENSE` |
| `msgpack` | 1.2.4 | Apache-2.0 | `licenses/COPYING` |
| `mujoco` | 3.17.0 | Apache-2.0; **MPL-2.0 inside** (9) | `licenses/LICENSE` |
| `multidict` | 7.1.0 | Apache-2.0 | `licenses/LICENSE` |
| `multimethod` | 1.12 | Apache-2.0 | `LICENSE.txt` |
| `networkx` | 3.4.2 | BSD-3-Clause; one file CC BY-SA 3.0 (11) | `LICENSE.txt` |
| `nlopt` | 2.11.0 | **LGPL-2.1-or-later** the compiled library, MIT the rest (5) | `licenses/LICENSE` |
| `numpy` | 2.2.6 | BSD-3-Clause; **copyleft inside** (8) | `LICENSE.txt` |
| `packaging` | 26.4 | Apache-2.0 or BSD-2-Clause | `licenses/LICENSE` |
| `path` | 17.1.1 | MIT | `licenses/LICENSE` |
| `pillow` | 12.3.0 | MIT-CMU; a file marked LGPL (11) | `licenses/LICENSE` |
| `propcache` | 0.5.4 | Apache-2.0 | `licenses/LICENSE` |
| `pyopengl` | 3.1.10 | BSD-3-Clause | none in the wheel: `license.txt` of its repo, tag 3.1.10 |
| `pyparsing` | 3.3.3 | MIT | `licenses/LICENSE` |
| `python-dateutil` | 3.0.0 | Apache-2.0; BSD-3-Clause the older parts | `licenses/LICENSE` |
| `pyyaml` | 6.0.4 | MIT | `licenses/LICENSE` |
| `rtree` | 1.4.1 | MIT; libspatialindex inside, MIT | `licenses/LICENSE.txt` |
| `runtype` | 0.5.3 | MIT | `LICENSE` |
| `scikit-fem` | 12.0.2 | BSD-3-Clause | `licenses/LICENSE` |
| `scipy` | 1.15.3 | BSD-3-Clause; **copyleft inside** (8) | `LICENSE.txt` |
| `shapely` | 2.1.2 | BSD-3-Clause; **LGPL-2.1 inside** (7) | `licenses/LICENSE.txt` |
| `six` | 1.17.0 | MIT | `LICENSE` |
| `trame` | 4.0.0 | Apache-2.0 | `licenses/LICENSE` |
| `trame-client` | 4.1.4 | MIT | `licenses/LICENSE` |
| `trame-common` | 1.3.0 | Apache-2.0 | `licenses/LICENSE` |
| `trame-components` | 2.5.0 | Apache-2.0 | `LICENSE` |
| `trame-server` | 4.1.3 | Apache-2.0 | `licenses/LICENSE` |
| `trame-vtk` | 2.11.17 | BSD-3-Clause | `licenses/LICENSE` |
| `trame-vuetify` | 3.3.0 | MIT | `licenses/LICENSE` |
| `trimesh` | 5.2.2 | MIT | `licenses/LICENSE.md` |
| `typing-extensions` | 4.16.0 | PSF-2.0 | `licenses/LICENSE` |
| `tzdata` | 2026.6 | Apache-2.0 | `licenses/LICENSE` |
| `vtk` | 9.3.1 | BSD-3-Clause; a library with an LGPL option inside (10) | `LICENSE` |
| `websockets` | 16.1.1 | BSD-3-Clause | `licenses/LICENSE` |
| `wslink` | 2.6.0 | BSD-3-Clause | `licenses/LICENSE` |
| `yarl` | 1.25.1 | Apache-2.0 | `licenses/LICENSE` |
| `zipp` | 4.1.2 | MIT | `licenses/LICENSE` |

## Separate program (`requirements-gmsh.lock`)

| Program | Version | Licence | File read |
|---|---|---|---|
| `gmsh` | 4.15.2 | **GPL-2.0-or-later** with an exception (13) | `share/doc/gmsh/LICENSE.txt` |

Bambu Studio, the other separate program the checks use, is not downloaded by TALOS.

## Wheels of the tests (`requirements-pruebas.lock`)

They also use `attrs` and `typing-extensions`, from the table above.

| Wheel | Version | Licence | File read |
|---|---|---|---|
| `jsonschema` | 4.26.0 | MIT | `licenses/COPYING` |
| `jsonschema-specifications` | 2025.9.1 | MIT | `licenses/COPYING` |
| `referencing` | 0.37.0 | MIT | `licenses/COPYING` |
| `rpds-py` | 0.30.0 | MIT; the Rust crates inside, not verified | `licenses/LICENSE` |
| `usd-core` | 26.8 | TOST-1.0; the libraries inside that its file lists, permissive; oneTBB 2020.3 inside, not listed, Apache-2.0 | `licenses/LICENSE.txt` |

**`usd-core`** is the only one here that TALOS itself imports, and only with `exportar --formato usd`. The *Tomorrow Open
Source Technology License 1.0* is Apache-2.0 with another section 6 (trademarks): it drops the permission to use the
names in the customary way to say where the work comes from. It is not copyleft. TALOS does not distribute it, and says
«USD» only as the name of a file format. A TALOS package that carried it would have to bring that text and the
`NOTICE.txt` of its repo, which the wheel leaves out. oneTBB is `usd_core.libs/libtbb-….so.2`: its version is the one the
file itself gives, and its licence, the one of its repo; the wheel does not carry that text.

## Not verified

- What wheels carry compiled inside without saying so. Known gaps: `cadquery-ocp` lists nothing (the rows above come from
  its file names; it also has OpenEXR, libjpeg, libtiff, libpng, libwebp, OpenJPEG, JPEG XR, Little CMS, FreeType,
  Fontconfig, liblzma, zstd and libuuid, whose texts were not read), `vtk` gives only its own licence for more than
  thirty third-party libraries, and the `trame-*` ones carry minified JavaScript and fonts.
- What `manifold3d` has inside was read in its repositories, not in the wheel (D-075).
- `setuptools`, which `probar.sh` uses to install TALOS's own package, is not pinned or listed.
- Other platforms and other Python versions: their wheels carry other libraries.

`scripts/pruebas/test_licencias_python.py` fails if a pinned version changes and its row does not. It does not read
licences: whoever changes the version reads the new file.
