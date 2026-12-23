"""Lanzar Bambu Studio aislado: sin interfaz, sin la configuración del usuario y sin dejar procesos ni carpetas.

Cada llamada usa carpetas NUEVAS dentro de la carpeta de trabajo (`.bambu_home_*` para HOME y XDG_*, `.bambu_tmp_*`
para TMPDIR, `.bambu_datadir_*` para `--datadir`): se pueden lanzar varios a la vez en la misma carpeta, lo que ya
hubiera en ella no se toca, y al acabar se borran solo esas. El programa se ejecuta como ejecutable aparte (D-006)."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from .errores import LaminadorNoDisponible

VARIABLE = "BAMBU_APPIMAGE"
PREFIJOS = (".bambu_home_", ".bambu_tmp_", ".bambu_datadir_")
PASAN = ("PATH", "LANG", "TZ")    # lo único del entorno de quien llama que llega a Bambu Studio (y LC_*)
ESPERA_MONTAJE = 10.0    # s: lo que se espera a que el AppImage desmonte su imagen de TMPDIR antes de borrarlo


def ruta_programa(appimage: Path | str | None = None) -> Path:
    """Bambu Studio: el argumento, si no la variable BAMBU_APPIMAGE. Sin ninguno, o si no es un fichero ejecutable,
    LaminadorNoDisponible."""
    dada = appimage or os.environ.get(VARIABLE)
    if not dada:
        raise LaminadorNoDisponible("the path of Bambu Studio is missing: pass it as an argument (--appimage) or in "
                                    f"the variable {VARIABLE}")
    ruta = Path(dada)
    if not ruta.is_file():
        raise LaminadorNoDisponible(f"the slicer program {ruta.name} does not exist")
    if not os.access(ruta, os.X_OK):
        raise LaminadorNoDisponible(f"the slicer program {ruta.name} cannot be run (it has no execute permission)")
    return ruta


def es_appimage(ruta: Path) -> bool:
    """¿Es un AppImage (tipo 2: «AI\\x02» en el byte 8 de su cabecera ELF)?"""
    try:
        with open(ruta, "rb") as f:
            return f.read(11)[8:11] == b"AI\x02"
    except OSError:
        return False


# Lo que el AppRun del AppImage de Bambu Studio 02.08.02.61 no aguanta en la ruta de su montaje (TMPDIR, dentro de la
# carpeta de trabajo): hace `DIR=$(readlink -f "$0" | xargs dirname)` (xargs parte por espacios y tabuladores y se
# para con comillas y barras invertidas), `LD_LIBRARY_PATH="$DIR/bin"` (se parte por «:» y «;») y `LC_ALL=C` (Bambu
# Studio aborta, SIGABRT, con una letra fuera de ASCII en la ruta). Medido el 29-11-2026 con `--help` y laminando:
# espacio, tabulador, ', ", \, : y ; → código 127; «ñ» → SIGABRT; $ * & ( # % = sí arrancan.
NO_AGUANTA = ((r"\s", "spaces"), (r"['\"]", "quotation marks"), (r"\\", "backslashes"), (r"[:;]", "“:” or “;”"),
              (r"[^\x00-\x7f]", "non-ASCII letters"))


def ruta_que_no_arranca(ruta: Path) -> str | None:
    """Lo que tiene `ruta` que el AppRun del AppImage no aguanta (NO_AGUANTA), en llano, o None."""
    malos = [que for patron, que in NO_AGUANTA if re.search(patron, str(ruta))]
    return " and ".join(malos) if malos else None


class Aislamiento:
    """HOME, XDG_*, TMPDIR y datadir de UNA llamada, dentro de `trabajo`. Se borran con `borrar()`."""

    def __init__(self, trabajo: Path, nombre: str):
        trabajo = Path(trabajo)
        self.carpetas: list[Path] = []
        try:
            self.home = self._nueva(trabajo, ".bambu_home_")
            self.tmp = self._nueva(trabajo, ".bambu_tmp_")
            self.datadir = self._nueva(trabajo, f".bambu_datadir_{nombre}_")
        except BaseException:
            self.borrar()
            raise

    def _nueva(self, trabajo: Path, prefijo: str) -> Path:
        d = Path(tempfile.mkdtemp(dir=trabajo, prefix=prefijo)).resolve()
        self.carpetas.append(d)
        return d

    def entorno(self) -> dict:
        """Entorno hecho desde cero: de el de ahora solo PATH, LANG, LC_* y TZ (ni DISPLAY ni WAYLAND_DISPLAY: sin
        interfaz, si la pidiera, que falle en vez de abrir una ventana; ni bus de sesión, agente SSH, XAUTHORITY,
        LD_LIBRARY_PATH ni claves), con HOME y XDG_* (también XDG_RUNTIME_DIR, 0700) en su HOME y TMPDIR en su carpeta
        (Bambu Studio deja ahí `bamboo_model`)."""
        env = {k: v for k, v in os.environ.items() if k in PASAN or k.startswith("LC_")}
        h = self.home
        run = h / ".run"
        run.mkdir(mode=0o700, exist_ok=True)
        env.update(HOME=str(h), XDG_CONFIG_HOME=str(h / ".config"), XDG_CACHE_HOME=str(h / ".cache"),
                   XDG_DATA_HOME=str(h / ".local" / "share"), XDG_STATE_HOME=str(h / ".local" / "state"),
                   XDG_RUNTIME_DIR=str(run), TMPDIR=str(self.tmp))
        return env

    def borrar(self, espera: float = ESPERA_MONTAJE):
        """Borra sus carpetas. Antes espera (hasta `espera` s) a que no quede ningún `.mount_*` en su TMPDIR: el
        AppImage monta su imagen ahí desde un proceso que se pone en su propio grupo y la desmonta unas décimas después
        de salir el principal (medido: ~0,06 s tras `--help`); borrar antes deja la carpeta."""
        tmp = getattr(self, "tmp", None)
        fin = time.monotonic() + espera
        while tmp is not None and time.monotonic() < fin and any(tmp.glob(".mount_*")):
            time.sleep(0.02)
        for d in self.carpetas:
            shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------------------------------------------------------
# Ejecutar y parar
# ------------------------------------------------------------------------------------------------------------------
def _matar_grupo(pgid: int):
    """Solo sobre el Popen vivo que acaba de lanzar ejecutar() (sin recoger: su PID no se puede reutilizar). Para una
    marca de disco, _matar_si_es_el_mismo()."""
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _arranque(pid: int) -> int | None:
    """Hora de arranque del proceso en ticks desde el arranque del sistema (campo 22 de /proc/<pid>/stat), o None."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        return int(stat[stat.rindex(")") + 2:].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _escribir_marca(marca: Path, pid: int, ejecutable: str):
    marca.write_text(json.dumps({"pid": pid, "arranque": _arranque(pid), "ejecutable": ejecutable}))


def _matar_si_es_el_mismo(marca: Path) -> bool:
    """Mata el grupo apuntado en `marca` solo si /proc/<pid> existe, su hora de arranque es la apuntada y es líder de
    su grupo. Si no (PID reutilizado por otro proceso, marca rota): no toca nada → False."""
    try:
        d = json.loads(marca.read_text())
        pid, arranque = int(d["pid"]), d["arranque"]
    except (OSError, ValueError, TypeError, KeyError):
        return False
    if arranque is None or _arranque(pid) != arranque:
        return False
    try:
        if os.getpgid(pid) != pid:
            return False
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def ejecutar(orden: list, entorno: dict, cwd: Path, tiempo_max: float) -> tuple:
    """(código o "timeout", salida y errores juntos). Con tiempo agotado, o si llega una excepción mientras espera
    (Ctrl-C, SIGTERM: la orden los convierte en KeyboardInterrupt), se mata el grupo de procesos entero ANTES de seguir
    (el AppImage lanza hijos: que no quede ninguno vivo ni escribiendo en `cwd`). Mientras corre, el grupo queda
    apuntado en `cwd/.bambu_grupo_<pid>` (PID, hora de arranque y ejecutable): si a quien espera lo matan sin poder
    recoger (SIGKILL, falta de memoria), limpiar_restos() lo mata después, si sigue siendo ese proceso."""
    p = subprocess.Popen(orden, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                         cwd=str(cwd), env=entorno, start_new_session=True)
    marca = Path(cwd) / f".bambu_grupo_{p.pid}"
    try:
        _escribir_marca(marca, p.pid, str(orden[0]))
        out, _ = p.communicate(timeout=tiempo_max)
        return p.returncode, out or ""
    except subprocess.TimeoutExpired:
        _matar_grupo(p.pid)
        out, _ = p.communicate()
        return "timeout", out or ""
    except BaseException:
        _matar_grupo(p.pid)
        p.wait()
        raise
    finally:
        marca.unlink(missing_ok=True)


def limpiar_restos(carpeta: Path) -> list:
    """Lo que deja en `carpeta` un laminado cuyo proceso murió sin recoger (SIGKILL, falta de memoria): mata el grupo
    de Bambu Studio apuntado en .bambu_grupo_<pid> (si sigue siendo ese proceso: _matar_si_es_el_mismo) y borra
    .bambu_home_*, .bambu_tmp_* y .bambu_datadir_*. Devuelve lo hecho."""
    hecho = []
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return hecho
    for f in sorted(carpeta.glob(".bambu_grupo_*")):
        if _matar_si_es_el_mismo(f):
            hecho.append(f"group {f.name.removeprefix('.bambu_grupo_')} stopped")
        else:
            hecho.append("expired mark: not touched")
        f.unlink(missing_ok=True)
    for prefijo in PREFIJOS:
        for d in sorted(carpeta.glob(prefijo + "*")):
            shutil.rmtree(d, ignore_errors=True)
            hecho.append(f"{d.name} deleted")
    return hecho


# ------------------------------------------------------------------------------------------------------------------
# Lo que dice la salida
# ------------------------------------------------------------------------------------------------------------------
PATRONES_AVISO = re.compile(r"(warning|error|floating|overhang|support|first layer|empty layer|not on bed|"
                            r"outside|exceed|collision|fail|invalid|too small|thin|brim)", re.I)

# líneas que salen en TODOS los laminados, también en el de un cubo de 20 mm: no hablan de la pieza. Las de libwayland
# («socket path "<XDG_RUNTIME_DIR>/wayland-0" plus null terminator exceeds 108 bytes» con la ruta larga del aislamiento,
# «XDG_RUNTIME_DIR not set» sin la variable) cambian entre pasadas y no cambian el laminado (revisión del 29-11-2026)
RUIDO = re.compile(r"(cli mode, Current BambuStudio Version|no filament colors found in projects|Invalid T command|"
                   r"Wayland: Failed to connect to display|glfwInit return error|"
                   r"tree support default to organic support|plus null terminator exceeds 108 bytes|"
                   r"XDG_RUNTIME_DIR not set)")

# Avisos de laminado que Bambu Studio da al acabar: «[warning] plate N: found NON_CRITICAL slicing warnings: <texto>»
# (también «CRITICAL» o sin nivel: «found slicing warnings: …»).
AVISO_DE_LAMINADO = re.compile(r"found (?:(?:NON_)?CRITICAL )?slicing warnings?: (.*)")
# Lista CERRADA de los que dicen que la pieza tiene voladizos o partes en el aire sin soporte (no se imprime como está).
# Medidos el 29-11-2026 con Bambu Studio 02.08.02.61 y el proyecto neutro X1C (soporte apagado): «floating cantilever»
# con voladizo_10, un voladizo de 30 mm, una seta (techo de 30 × 30 o 40 × 40 sobre un pie de 4 × 4) y una parte
# flotando junto a otra apoyada; «floating regions» con una punta de cono flotando junto a otra parte y con las 13
# partes de banco_rasgos juntas; «empty layer between» (y además código 156) con una parte 2 mm por encima de otra o
# flotando a 20 mm. Con soporte, voladizo_10 no da ninguno; tampoco un puente de 20 o 60 mm, un cono con la punta
# abajo (45° y 76°), una torre de 1 × 1 × 30 ni una rampa de 70°. «large overhangs» no salió con ninguna pieza.
AVISOS_VOLADIZO = re.compile(r"^It seems object .* has floating (?:cantilever|regions)\. Please re-orient the object "
                             r"or enable support generation\.$|^Object can't be printed for empty layer between \S+ "
                             r"and \S+\.$")


def avisos_de_salida(texto: str) -> list:
    """Líneas de la salida del laminador que avisan o fallan (literal, sin repetir)."""
    vistas, out = set(), []
    for ln in texto.splitlines():
        s = ln.strip()
        if not s or not PATRONES_AVISO.search(s):
            continue
        if "[trace]" in s or "[debug]" in s:
            continue
        clave = re.sub(r"^\[[^\]]*\]\s*\[[^\]]*\]\s*", "", s)
        if clave in vistas:
            continue
        vistas.add(clave)
        out.append(clave[:400])
    return out
