"""Genera una simulación (contrato `generar-simulacion-v1`): lo arranca la ventana, sin IA.

    python -m talos_trabajadores.generar que-se-puede
    python -m talos_trabajadores.generar hacer --tipo elementos_finitos --proyecto CARPETA --conjunto ID --pieza ID

`que-se-puede` contesta una línea JSON con cada tipo y, si no se puede, por qué. `hacer` contesta una línea por fase
(`{"fase", "hecho", "total"}`) y al final `{"hecho": {"id"}}` o `{"fallo": {"codigo", "texto"}}`. Sale con 0 hecho, 1 no
se pudo calcular, 2 petición mala, y 128 + señal si lo paran (SIGTERM, SIGINT).

Deja `<proyecto>/simulaciones/<pieza>_<tipo>/` de golpe: la escribe en una carpeta oculta al lado y la cambia de nombre;
si había una, la sustituye. Parado o caído, la que había sigue como estaba y no queda nada a medias."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from ..comun import demostracion as D
from ..comun.demostracion import decir
from . import mallador
from .fallos import Fallo, PeticionMala
from .proyecto import Carpeta, leer_conjunto

TIPOS = ("elementos_finitos", "fluidos", "calor", "movimiento", "vibracion")
TODAVIA = "TALOS cannot do it yet."
ID_MAX = 64
SIMULACIONES = "simulaciones"
TURNO_S = 20                       # lo que se espera a que otro acabe de poner la suya (es un cambio de nombre)
MARCA = "talos-generar"            # el nombre de sus carpetas a medias


def que_se_puede() -> list:
    out = []
    for t in TIPOS:
        if t != "elementos_finitos":
            # `todavia`: no hay con qué calcularla en ningún equipo. Sin él, falta algo en este, y `motivo` dice qué.
            out.append({"tipo": t, "se_puede": False, "todavia": True, "motivo": TODAVIA})
            continue
        try:
            _gmsh()
            out.append({"tipo": t, "se_puede": True})
        except Fallo as e:
            out.append({"tipo": t, "se_puede": False, "motivo": e.texto})
    return out


def _gmsh() -> str:
    from importlib.util import find_spec
    if find_spec("skfem") is None:
        raise Fallo("sin_calculo", "scikit-fem, which does the calculation, is missing.")
    exe = mallador.localizar()
    if exe is None:
        raise Fallo("sin_gmsh", mallador.SIN_GMSH)
    mallador.version(exe)
    return exe


def elegir_id(raiz: Path, conjunto: str, pieza: str, tipo: str) -> str:
    """`<pieza>_<tipo>`; si ese nombre ya es de otra cosa (la misma pieza en otro conjunto, o dos que solo cambian en las
    mayúsculas), `<conjunto>_<pieza>_<tipo>`. Nunca se pisa la simulación de otro."""
    for nombre in (f"{pieza}_{tipo}", f"{conjunto}_{pieza}_{tipo}"):
        ident = re.sub(r"[^a-z0-9_-]", "-", nombre.lower())
        if len(ident) > ID_MAX:
            continue
        sitio = raiz / SIMULACIONES / ident
        if not os.path.lexists(sitio):
            return ident
        try:
            x = json.loads((sitio / "simulacion.json").read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            continue
        if isinstance(x, dict) and (x.get("conjunto"), x.get("pieza"), x.get("tipo")) == (conjunto, pieza, tipo):
            return ident
    raise Fallo("sin_nombre", f"There is no free name for the simulation of {pieza} in “{SIMULACIONES}”: remove or "
                              "rename the one that takes it.")


def _turno(todas: Path):
    return D.turno(todas, TURNO_S, "Another simulation of this project is being saved and does not finish: try again.")


def _llamar(nueva: Path, ident: str):
    """El `id` de dentro es el nombre de la carpeta: se cambia si ese nombre lo ha cogido otro mientras se calculaba."""
    f = nueva / "simulacion.json"
    x = json.loads(f.read_text(encoding="utf-8"))
    if x["id"] != ident:
        x["id"] = ident
        f.write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1) + "\n", encoding="utf-8")


_cambiar = D.cambiar


def poner(nueva: Path, sitio: Path):
    D.poner(nueva, sitio, _cambiar)


def hacer(tipo: str, proyecto: str, conjunto: str, pieza: str | None) -> str:
    """Calcula y deja la simulación; contesta su id."""
    if tipo not in TIPOS:
        raise PeticionMala("tipo_desconocido", f"TALOS does not know the simulation “{tipo}”.")
    if tipo != "elementos_finitos":
        raise Fallo("todavia_no", TODAVIA)
    carpeta = Carpeta(Path(proyecto))
    _, c = leer_conjunto(carpeta, conjunto)
    if pieza is None:
        raise PeticionMala("falta_pieza", "Choose a part: stresses are calculated one part at a time.")
    piezas = c.get("piezas") if isinstance(c.get("piezas"), list) else []
    if pieza not in [p.get("id") for p in piezas if isinstance(p, dict)]:
        raise PeticionMala("pieza_no_existe", f"The part {pieza} is not in that assembly.")
    exe = _gmsh()
    raiz = carpeta.raiz.resolve()
    with D.nueva(raiz, SIMULACIONES, MARCA) as (todas, nueva):
        trabajo = None
        try:
            D.restos(Path(tempfile.gettempdir()), MARCA)
            ident = elegir_id(raiz, conjunto, pieza, tipo)
            trabajo = Path(tempfile.mkdtemp(prefix=f"{MARCA}-{os.getpid()}-"))
            _hijo([str(raiz), conjunto, pieza, ident, exe, str(nueva), str(trabajo)])
            with _turno(todas):
                D.ya_no_se_para()                                   # desde aquí ya no se para: un cambio de nombre
                ident = elegir_id(raiz, conjunto, pieza, tipo)
                _llamar(nueva, ident)
                poner(nueva, todas / ident)
            return ident
        finally:
            if trabajo is not None:
                D.quitar(trabajo)


def _hijo(args: list):
    """Corre el cálculo en su proceso y repite sus fases. Si paran a este, aquel y su gmsh mueren antes de seguir."""
    senales = (signal.SIGTERM, signal.SIGINT)

    def antes():
        mallador.morir_con_el_padre()
        for s in senales:
            signal.signal(s, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, senales)
    p = None
    fin = None
    signal.pthread_sigmask(signal.SIG_BLOCK, senales)               # que no llegue entre el arranque y tener su pid
    try:
        p = subprocess.Popen([sys.executable, "-m", "talos_trabajadores.generar.hijo", *args], stdout=subprocess.PIPE,
                             stdin=subprocess.DEVNULL, text=True, encoding="utf-8", start_new_session=True,
                             preexec_fn=antes)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, senales)
        for linea in p.stdout:
            x = json.loads(linea)
            if "fase" in x:
                decir(x)
            else:
                fin = x
        p.wait()
    finally:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, senales)
        if p is not None:
            try:
                os.killpg(p.pid, signal.SIGKILL)                    # también el gmsh que hubiera quedado
            except (ProcessLookupError, PermissionError):
                pass
            p.wait()
            p.stdout.close()
    if fin is None or (p.returncode != 0 and "fallo" not in fin):
        raise Fallo("cortado", "The calculation stopped halfway: there may not be enough memory.")
    if "fallo" in fin:
        tipo = PeticionMala if p.returncode == 2 else Fallo
        raise tipo(fin["fallo"]["codigo"], fin["fallo"]["texto"])


def main(argv=None) -> int:
    def atender():
        a = D.Argumentos(prog="python -m talos_trabajadores.generar", description="Generates a simulation of the project.")
        ordenes = a.add_subparsers(dest="orden", required=True, parser_class=D.Argumentos)
        ordenes.add_parser("que-se-puede", help="which types can be generated here")
        h = ordenes.add_parser("hacer", help="calculates one and leaves it in the project")
        h.add_argument("--tipo", required=True)
        h.add_argument("--proyecto", required=True)
        h.add_argument("--conjunto", required=True)
        h.add_argument("--pieza")
        x = a.parse_args(argv)
        if x.orden == "que-se-puede":
            decir({"tipos": que_se_puede()})
        else:
            decir({"hecho": {"id": hacer(x.tipo, x.proyecto, x.conjunto, x.pieza)}})
    return D.correr("generar", atender)


if __name__ == "__main__":
    sys.exit(main())
