"""Genera una simulación (contrato `generar-simulacion-v1`): lo arranca la ventana, sin IA.

    python -m talos_trabajadores.generar que-se-puede
    python -m talos_trabajadores.generar hacer --tipo elementos_finitos --proyecto CARPETA --conjunto ID --pieza ID

`que-se-puede` contesta una línea JSON con cada tipo y, si no se puede, por qué. `hacer` contesta una línea por fase
(`{"fase", "hecho", "total"}`) y al final `{"hecho": {"id"}}` o `{"fallo": {"codigo", "texto"}}`. Sale con 0 hecho, 1 no
se pudo calcular, 2 petición mala, y 128 + señal si lo paran (SIGTERM, SIGINT).

Deja `<proyecto>/simulaciones/<pieza>_<tipo>/` de golpe: la escribe en una carpeta oculta al lado y la cambia de nombre;
si había una, la sustituye. Parado o caído, la que había sigue como estaba y no queda nada a medias."""

from __future__ import annotations

import argparse
import ctypes
import errno
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

from . import mallador
from .fallos import Fallo, PeticionMala
from .proyecto import Carpeta, leer_conjunto

TIPOS = ("elementos_finitos", "fluidos", "calor", "movimiento", "vibracion")
TODAVIA = "TALOS aún no sabe hacerla."
ID_MAX = 64
SIMULACIONES = "simulaciones"
TURNO_S = 20                       # lo que se espera a que otro acabe de poner la suya (es un cambio de nombre)
TEMPORAL = re.compile(r"\.?talos-generar-(\d+)-[A-Za-z0-9_]+")


class Parado(BaseException):
    def __init__(self, senal: int):
        super().__init__(senal)
        self.senal = senal


def _parar(senal, _marco):
    for s in (signal.SIGTERM, signal.SIGINT):                       # una segunda señal no corta la limpieza
        signal.signal(s, signal.SIG_IGN)
    raise Parado(senal)


def decir(x: dict):
    sys.stdout.write(json.dumps(x, ensure_ascii=False) + "\n")
    sys.stdout.flush()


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
        raise Fallo("sin_calculo", "Falta scikit-fem, con lo que se calcula.")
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
    raise Fallo("sin_nombre", f"No hay un nombre libre para la simulación de {pieza} en «{SIMULACIONES}»: quita o cambia "
                              "de nombre la que lo ocupa.")


@contextmanager
def _turno(todas: Path):
    """Uno a uno para elegir nombre y ponerla: dos a la vez elegían el mismo y la segunda borraba a la primera. Es un cierre
    del sistema sobre la carpeta: si el que lo tiene muere, se suelta solo. Donde el disco no sabe cerrar, sin turno."""
    fd = os.open(todas, os.O_RDONLY)
    try:
        limite = time.monotonic() + TURNO_S
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > limite:
                    raise Fallo("ocupado", "Otra simulación de este proyecto se está guardando y no acaba: prueba otra vez."
                                ) from None
                time.sleep(0.05)
            except OSError:
                break
        yield
    finally:
        os.close(fd)


def _llamar(nueva: Path, ident: str):
    """El `id` de dentro es el nombre de la carpeta: se cambia si ese nombre lo ha cogido otro mientras se calculaba."""
    f = nueva / "simulacion.json"
    x = json.loads(f.read_text(encoding="utf-8"))
    if x["id"] != ident:
        x["id"] = ident
        f.write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1) + "\n", encoding="utf-8")


def _cambiar(a: Path, b: Path) -> bool:
    """a ↔ b de una vez (renameat2 con RENAME_EXCHANGE); False si el sistema de ficheros no sabe."""
    try:
        return ctypes.CDLL(None, use_errno=True).renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2) == 0
    except (OSError, AttributeError):
        return False


def _quitar(x: Path):
    if x.is_symlink() or x.is_file():
        x.unlink(missing_ok=True)
    else:
        shutil.rmtree(x, ignore_errors=True)


def poner(nueva: Path, sitio: Path):
    """`nueva` pasa a ser `sitio`; lo que hubiera, fuera."""
    if not os.path.lexists(sitio):
        os.rename(nueva, sitio)
    elif _cambiar(nueva, sitio):
        _quitar(nueva)
    else:
        vieja = nueva.with_name(nueva.name + "_vieja")
        os.rename(sitio, vieja)
        try:
            os.rename(nueva, sitio)
        except OSError:
            os.rename(vieja, sitio)
            raise
        _quitar(vieja)


def _restos(carpeta: Path):
    """Fuera las carpetas a medias de procesos que ya no existen (los mataron sin avisar)."""
    for nombre in os.listdir(carpeta):
        m = TEMPORAL.fullmatch(nombre)
        if m and not os.path.exists(f"/proc/{m[1]}"):
            _quitar(carpeta / nombre)


def hacer(tipo: str, proyecto: str, conjunto: str, pieza: str | None) -> str:
    """Calcula y deja la simulación; contesta su id."""
    if tipo not in TIPOS:
        raise PeticionMala("tipo_desconocido", f"TALOS no conoce la simulación «{tipo}».")
    if tipo != "elementos_finitos":
        raise Fallo("todavia_no", TODAVIA)
    carpeta = Carpeta(Path(proyecto))
    _, c = leer_conjunto(carpeta, conjunto)
    if pieza is None:
        raise PeticionMala("falta_pieza", "Elige una pieza: las tensiones se calculan de una en una.")
    piezas = c.get("piezas") if isinstance(c.get("piezas"), list) else []
    if pieza not in [p.get("id") for p in piezas if isinstance(p, dict)]:
        raise PeticionMala("pieza_no_existe", f"La pieza {pieza} no está en ese conjunto.")
    exe = _gmsh()
    raiz = carpeta.raiz.resolve()
    todas = raiz / SIMULACIONES
    estaba = os.path.lexists(todas)
    if estaba and (not todas.is_dir() or raiz not in todas.resolve().parents):
        raise Fallo("carpeta_mala", f"«{SIMULACIONES}» no es una carpeta de este proyecto: no se escribe en ella.")
    nueva = trabajo = None
    try:
        todas.mkdir(exist_ok=True)
        _restos(todas)
        _restos(Path(tempfile.gettempdir()))
        ident = elegir_id(raiz, conjunto, pieza, tipo)
        nueva = Path(tempfile.mkdtemp(prefix=f".talos-generar-{os.getpid()}-", dir=todas))
        trabajo = Path(tempfile.mkdtemp(prefix=f"talos-generar-{os.getpid()}-"))
        _hijo([str(raiz), conjunto, pieza, ident, exe, str(nueva), str(trabajo)])
        os.chmod(nueva, 0o755)                                      # mkdtemp la hace solo del dueño
        with _turno(todas):
            for s in (signal.SIGTERM, signal.SIGINT):               # desde aquí ya no se para: un cambio de nombre
                signal.signal(s, signal.SIG_IGN)
            ident = elegir_id(raiz, conjunto, pieza, tipo)
            _llamar(nueva, ident)
            poner(nueva, todas / ident)
        return ident
    except OSError as e:
        if isinstance(e, PermissionError) or e.errno == errno.EROFS:
            raise Fallo("sin_permiso", "No se puede escribir en la carpeta del proyecto.") from None
        if e.errno in (errno.ENOSPC, errno.EDQUOT):
            raise Fallo("sin_sitio", "No queda sitio en el disco.") from None
        raise
    finally:
        for x in (nueva, trabajo):
            if x is not None and os.path.lexists(x):
                _quitar(x)
        if not estaba and todas.is_dir():
            try:
                todas.rmdir()                                       # la creamos y no ha quedado nada en ella
            except OSError:
                pass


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
        raise Fallo("cortado", "El cálculo se ha cortado a medias: puede que falte memoria.")
    if "fallo" in fin:
        tipo = PeticionMala if p.returncode == 2 else Fallo
        raise tipo(fin["fallo"]["codigo"], fin["fallo"]["texto"])


class _Argumentos(argparse.ArgumentParser):
    def error(self, message):
        raise PeticionMala("peticion_mala", f"No se entiende la petición: {message}.")


def main(argv=None) -> int:
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, _parar)
    try:
        a = _Argumentos(prog="python -m talos_trabajadores.generar", description="Genera una simulación del proyecto.")
        ordenes = a.add_subparsers(dest="orden", required=True, parser_class=_Argumentos)
        ordenes.add_parser("que-se-puede", help="qué tipos se pueden generar aquí")
        h = ordenes.add_parser("hacer", help="calcula una y la deja en el proyecto")
        h.add_argument("--tipo", required=True)
        h.add_argument("--proyecto", required=True)
        h.add_argument("--conjunto", required=True)
        h.add_argument("--pieza")
        x = a.parse_args(argv)
        if x.orden == "que-se-puede":
            decir({"tipos": que_se_puede()})
        else:
            decir({"hecho": {"id": hacer(x.tipo, x.proyecto, x.conjunto, x.pieza)}})
        return 0
    except Fallo as e:
        decir({"fallo": {"codigo": e.codigo, "texto": e.texto}})
        return e.salida
    except OSError:                # algo del disco que no se esperaba: la traza al registro, y a la ventana su línea
        traceback.print_exc()
        decir({"fallo": {"codigo": "interno", "texto": "TALOS ha fallado al guardar. El detalle está en el registro."}})
        return 1
    except Parado as e:
        print("generar: parado; no queda nada a medias.", file=sys.stderr)
        return 128 + e.senal


if __name__ == "__main__":
    sys.exit(main())
