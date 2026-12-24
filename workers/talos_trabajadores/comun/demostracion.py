"""Lo que comparten las órdenes de terminal que dejan una demostración en el proyecto (`generar`, `exportar`): contestar
en líneas JSON con su código de salida, parar con una señal y poner una carpeta entera de golpe.

La carpeta se escribe oculta al lado de su sitio y se cambia de nombre; si había una, la sustituye. Parado o caído, la que
había sigue como estaba y no queda nada a medias (lo de un proceso matado sin avisar lo recoge el siguiente)."""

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
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

SENALES = (signal.SIGTERM, signal.SIGINT)


class Fallo(Exception):
    """No se puede hacer: un código, una frase en llano para la ventana y salida 1 (contrato `generar-simulacion-v1`)."""
    salida = 1

    def __init__(self, codigo: str, texto: str):
        super().__init__(texto)
        self.codigo, self.texto = codigo, texto


class PeticionMala(Fallo):
    """Lo que se pide no existe o no tiene sentido: salida 2."""
    salida = 2


# ------------------------------------------------------------------------------------------------------------------
# Lo que contesta la orden
# ------------------------------------------------------------------------------------------------------------------
class Parado(BaseException):
    def __init__(self, senal: int):
        super().__init__(senal)
        self.senal = senal


class Argumentos(argparse.ArgumentParser):
    def error(self, message):
        raise PeticionMala("bad_request", f"The request cannot be understood: {message}.")


def _parar(senal, _marco):
    ya_no_se_para()                                                 # una segunda señal no corta la limpieza
    raise Parado(senal)


def ya_no_se_para():
    for s in SENALES:
        signal.signal(s, signal.SIG_IGN)


@contextmanager
def sin_parar():
    """Lo de dentro no se corta: si llega una señal, espera a que acabe. Para cargar bibliotecas, que en medio de un `import` se
    tragan un `Parado` o lo convierten en que falta algo. La señal se apunta, y no se bloquea en el sistema (pthread_sigmask),
    porque un bloqueo lo heredan los procesos que se lancen, y mujoco lanza uno al cargarse."""
    llegadas: list = []
    antes = {s: signal.signal(s, lambda senal, _marco: llegadas.append(senal)) for s in SENALES}
    try:
        yield
    finally:
        for s, como in antes.items():
            signal.signal(s, como)
        if llegadas:
            signal.raise_signal(llegadas[0])


def decir(x: dict):
    sys.stdout.write(json.dumps(x, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def correr(orden: str, atender) -> int:
    """`atender()` dice sus líneas; un Fallo, algo del disco o una señal, la suya. → el código de salida."""
    for s in SENALES:
        signal.signal(s, _parar)
    try:
        atender()
        return 0
    except Fallo as e:
        decir({"failure": {"code": e.codigo, "text": e.texto}})
        return e.salida
    except OSError:                # algo del disco que no se esperaba: la traza al registro, y a la ventana su línea
        traceback.print_exc()
        decir({"failure": {"code": "internal", "text": "TALOS failed while saving. The details are in the log."}})
        return 1
    except Parado as e:
        print(f"{orden}: stopped; nothing is left half done.", file=sys.stderr)
        return 128 + e.senal


# ------------------------------------------------------------------------------------------------------------------
# Poner una carpeta de golpe
# ------------------------------------------------------------------------------------------------------------------
@contextmanager
def nueva(raiz: Path, nombre: str, marca: str):
    """(`root/name`, una carpeta oculta dentro de ella donde escribir). Al salir, fuera lo que quede de la oculta, y también
    `root/name` si se creó aquí y no ha quedado nada en ella. `marca`: el nombre de las carpetas a medias."""
    todas = raiz / nombre
    estaba = os.path.lexists(todas)
    if estaba and (not todas.is_dir() or raiz not in todas.resolve().parents):
        raise Fallo("bad_folder", f"“{nombre}” is not a folder of this project: nothing is written in it.")
    oculta = None
    try:
        todas.mkdir(exist_ok=True)
        restos(todas, marca, oculta=True)
        oculta = Path(tempfile.mkdtemp(prefix=f".{marca}-{os.getpid()}-", dir=todas))
        os.chmod(oculta, 0o755)                                     # mkdtemp la hace solo del dueño
        yield todas, oculta
    except OSError as e:
        if isinstance(e, PermissionError) or e.errno == errno.EROFS:
            raise Fallo("no_permission", "The project folder cannot be written to.") from None
        if e.errno in (errno.ENOSPC, errno.EDQUOT):
            raise Fallo("no_space", "There is no room left on the disk.") from None
        raise
    finally:
        if oculta is not None and os.path.lexists(oculta):
            quitar(oculta)
        if not estaba and todas.is_dir():
            try:
                todas.rmdir()                                       # la creamos y no ha quedado nada en ella
            except OSError:
                pass


@contextmanager
def turno(todas: Path, espera_s: float, ocupado: str):
    """Uno a uno para elegir nombre y ponerla: dos a la vez elegían el mismo y la segunda borraba a la primera. Es un cierre
    del sistema sobre la carpeta: si el que lo tiene muere, se suelta solo. Donde el disco no sabe cerrar, sin turno."""
    fd = os.open(todas, os.O_RDONLY)
    try:
        limite = time.monotonic() + espera_s
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > limite:
                    raise Fallo("busy", ocupado) from None
                time.sleep(0.05)
            except OSError:
                break
        yield
    finally:
        os.close(fd)


def cambiar(a: Path, b: Path) -> bool:
    """a ↔ b de una vez (renameat2 con RENAME_EXCHANGE); False si el sistema de ficheros no sabe."""
    try:
        return ctypes.CDLL(None, use_errno=True).renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2) == 0
    except (OSError, AttributeError):
        return False


def quitar(x: Path):
    if x.is_symlink() or x.is_file():
        x.unlink(missing_ok=True)
    else:
        shutil.rmtree(x, ignore_errors=True)


def poner(escrita: Path, sitio: Path, intercambiar=cambiar):
    """`escrita` pasa a ser `sitio`; lo que hubiera, fuera."""
    if not os.path.lexists(sitio):
        os.rename(escrita, sitio)
    elif intercambiar(escrita, sitio):
        quitar(escrita)
    else:
        vieja = escrita.with_name(escrita.name + "_vieja")
        os.rename(sitio, vieja)
        try:
            os.rename(escrita, sitio)
        except OSError:
            os.rename(vieja, sitio)
            raise
        quitar(vieja)


def apartar(escrita: Path, sitio: Path) -> str:
    """Como `poner`, sin quitar lo que hubiera en `sitio`: pasa a llamarse `<sitio>_1`, `_2`… (el primero libre). → ese nombre.
    Se hace en dos pasos y no de golpe: matado en medio, la vieja está entera en su nombre nuevo."""
    n = 1
    while os.path.lexists(vieja := sitio.with_name(f"{sitio.name}_{n}")):
        n += 1
    os.rename(sitio, vieja)
    try:
        os.rename(escrita, sitio)
    except OSError:
        os.rename(vieja, sitio)
        raise
    return vieja.name


def restos(carpeta: Path, marca: str, oculta: bool = False):
    """Fuera las carpetas a medias de procesos que ya no existen (los mataron sin avisar). Only in folders of TALOS or in the temporary one,
    and only a real folder with the exact name `mkdtemp` gives, with a dot if `oculta`: anything else may be of the person."""
    temporal = re.compile(rf"{re.escape('.' if oculta else '')}{re.escape(marca)}-(\d+)-[a-z0-9_]{{8}}")
    with os.scandir(carpeta) as dentro:
        nombres = [x.name for x in dentro if x.is_dir(follow_symlinks=False)]
    for nombre in nombres:
        m = temporal.fullmatch(nombre)
        if m and not os.path.exists(f"/proc/{m[1]}"):
            quitar(carpeta / nombre)
