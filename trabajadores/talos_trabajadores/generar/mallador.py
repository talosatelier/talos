"""La malla de tetraedros de un STEP con gmsh (GPL), lanzado como programa aparte (D-006): aquí no se importa nada suyo.
TALOS le escribe un guion `.geo`, lo arranca sin pantalla y lee la malla que deja en la carpeta de trabajo."""

from __future__ import annotations

import ctypes
import os
import shutil
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .fallos import Fallo

VARIABLE = "TALOS_GMSH"            # dónde está gmsh, si no es el de trabajadores/montar_gmsh.sh
PLAZO_S = 300
TETRAEDROS_MAX = 130_000           # por encima, más de 3 GB de memoria: se malla más grueso
VUELTA = 12                        # elementos por vuelta en una cara curva
SIN_GMSH = "gmsh, the program that makes the mesh, is missing."


class Aparte(Fallo):
    """gmsh falta o no ha podido."""


def localizar() -> str | None:
    """El gmsh que se usa: el de TALOS_GMSH (y solo ese, si está puesta), el de `.gmsh/` junto al entorno o el del PATH."""
    puesto = os.environ.get(VARIABLE)
    if puesto is not None:
        return puesto if os.path.isfile(puesto) and os.access(puesto, os.X_OK) else None
    suyo = Path(sys.prefix).parent / ".gmsh" / "gmsh"
    if suyo.is_file() and os.access(suyo, os.X_OK):
        return str(suyo)
    return shutil.which("gmsh")


def version(exe: str) -> str:
    """La versión que contesta el programa."""
    try:
        p = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError) as e:
        raise Aparte("sin_gmsh", f"gmsh does not start ({type(e).__name__}).") from None
    x = (p.stdout + p.stderr).strip().splitlines()
    if p.returncode != 0 or not x or not x[-1][:1].isdigit():
        raise Aparte("sin_gmsh", "gmsh does not start: it does not reply with its version.")
    return x[-1].strip()


@dataclass
class Fina:
    """Un cilindro donde la malla va más fina (un tornillo)."""
    centro: np.ndarray             # el punto medio del cilindro
    eje: np.ndarray                # unitario
    medio_largo: float
    radio: float
    h: float


def morir_con_el_padre():
    """Para `preexec_fn`: si quien lo lanzó muere (aunque sea con SIGKILL), este proceso también."""
    try:
        ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL)      # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        pass


def guion(h: float, finas: list, vuelta: int = VUELTA) -> str:
    lineas = ['SetFactory("OpenCASCADE");', 'Geometry.OCCTargetUnit = "MM";', 'v() = ShapeFromFile("pieza.step");',
              'Physical Volume("pieza") = v();', f"Mesh.MeshSizeMax = {h:.6g};", f"Mesh.MeshSizeMin = {h / 8:.6g};",
              f"Mesh.MeshSizeFromCurvature = {vuelta};", "Mesh.MshFileVersion = 2.2;", "Mesh.SaveAll = 0;",
              "Mesh.Binary = 0;", "General.NumThreads = 1;"]
    for i, f in enumerate(finas, 1):
        c, e = f.centro, f.eje * f.medio_largo
        lineas.append(f"Field[{i}] = Cylinder; Field[{i}].VIn = {f.h:.6g}; Field[{i}].VOut = {h:.6g}; "
                      f"Field[{i}].Radius = {f.radio:.6g}; "
                      + " ".join(f"Field[{i}].{k}Center = {c[j]:.9g}; Field[{i}].{k}Axis = {e[j]:.9g};"
                                 for j, k in enumerate("XYZ")))
    if finas:
        n = len(finas) + 1
        lineas += [f"Field[{n}] = Min; Field[{n}].FieldsList = {{{', '.join(map(str, range(1, n)))}}};",
                   f"Background Field = {n};"]
    return "\n".join(lineas) + "\n"


def mallar(exe: str, carpeta: Path, h: float, finas: list, nombre: str) -> tuple:
    """(puntos n × 3 mm, tetraedros m × 4, h que ha servido) de `carpeta/pieza.step`."""
    for intento in range(4):
        puntos, tetraedros = _una(exe, carpeta, h, finas, VUELTA if intento == 0 else 8, f"{nombre}{intento}")
        if len(tetraedros) <= TETRAEDROS_MAX:
            return puntos, tetraedros, h
        h *= max(1.2, (len(tetraedros) / (0.8 * TETRAEDROS_MAX)) ** (1 / 3))
        finas = [Fina(f.centro, f.eje, f.medio_largo, f.radio, f.h * 1.3) for f in finas]
    raise Aparte("demasiado_detalle", "The part has too much fine detail to calculate it on this computer.")


def _una(exe: str, carpeta: Path, h: float, finas: list, vuelta: int, nombre: str) -> tuple:
    geo, msh, diario = carpeta / f"{nombre}.geo", carpeta / f"{nombre}.msh", carpeta / f"{nombre}.log"
    geo.write_text(guion(h, finas, vuelta), encoding="utf-8")
    entorno = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    entorno["HOME"] = str(carpeta)                  # gmsh escribe sus preferencias en la carpeta personal
    with open(diario, "wb") as f:
        try:
            p = subprocess.Popen([exe, "-3", geo.name, "-o", msh.name, "-v", "2"], cwd=carpeta, env=entorno, stdout=f,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, preexec_fn=morir_con_el_padre)
        except OSError as e:
            raise Aparte("sin_gmsh", f"gmsh does not start ({e.strerror}).") from None
        try:
            rc = p.wait(timeout=PLAZO_S)
        except subprocess.TimeoutExpired:
            raise Aparte("malla_tarda", "The mesh does not finish: the part has too much fine detail.") from None
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
    if rc != 0 or not msh.is_file():
        resto = diario.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:]
        print(f"gmsh exited with {rc}: " + " | ".join(resto), file=sys.stderr)
        raise Aparte("sin_malla", "gmsh could not make the mesh of this part.")
    leido = leer_msh(msh.read_text(encoding="ascii"))
    msh.unlink()
    return leido


def leer_msh(texto: str) -> tuple:
    """(puntos, tetraedros) de un `.msh` 2.2 en texto que solo trae tetraedros lineales."""
    def bloque(nombre: str) -> np.ndarray:
        a = texto.find(f"${nombre}\n")
        b = texto.find(f"$End{nombre}", a)
        if a < 0 or b < 0:
            raise Aparte("sin_malla", "The gmsh mesh cannot be read.")
        return np.array(texto[a + len(nombre) + 2:b].split(), dtype=float)
    n, e = bloque("Nodes"), bloque("Elements")
    if len(n) < 1 or len(n) != 1 + 4 * int(n[0]) or len(e) < 1 or len(e) != 1 + 9 * int(e[0]) or int(e[0]) == 0:
        raise Aparte("sin_malla", "gmsh could not fill the part with tetrahedra.")
    n = n[1:].reshape(-1, 4)
    e = e[1:].reshape(-1, 9).astype(np.int64)
    if not (e[:, 1] == 4).all():
        raise Aparte("sin_malla", "The gmsh mesh cannot be read.")
    sitio = np.full(int(n[:, 0].max()) + 1, -1, dtype=np.int64)
    sitio[n[:, 0].astype(np.int64)] = np.arange(len(n))
    t = sitio[e[:, 5:]]
    usados, t = np.unique(t, return_inverse=True)
    return n[usados, 1:], t.reshape(-1, 4)
