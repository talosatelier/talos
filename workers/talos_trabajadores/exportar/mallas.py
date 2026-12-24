"""La malla de cada pieza: la de OCCT de su STEP ya colocado y girado, en el sistema de su cuerpo y en metros, en STL binario.

MuJoCo no lee un STL de más de TRIANGULOS_MAX triángulos (comprobado en la 3.17.0). A una pieza que se pasa se le dobla la
tolerancia, y el ángulo con ella, hasta que cabe; se apunta con cuál."""

from __future__ import annotations

import errno
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..comun.demostracion import Fallo
from ..comun.ficha import colocar

TOLERANCIA_MM = 0.05
ANGULO_RAD = 0.2
TRIANGULOS_MAX = 200_000
VECES_MAX = 4                      # las veces que se dobla la tolerancia (0,8 mm la última)
SITIO_BYTES = 100_000_000           # si OCCT no escribe y queda menos, es que no cabe: a 50 bytes el triángulo, dos millones
CABECERA = b"TALOS, in meters".ljust(80, b"\0")
TRIANGULO = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("atributo", "<u2")])


@dataclass
class Malla:
    pieza: str
    solido: object                 # el de OCCT, colocado en el conjunto y sin girar (mm)
    triangulos: int
    tolerancia_mm: float
    angulo_rad: float


def leer(camino: Path) -> np.ndarray:
    return np.frombuffer(Path(camino).read_bytes()[84:], TRIANGULO)


def hacer(S, pieza: str, solido, colocacion: dict, giro: dict | None, carpeta: Path) -> Malla:
    """Deja `<pieza>.stl` en `carpeta`. `solido`: el de su STEP, sin colocar; `giro`: el de robot.hacia_abajo."""
    destino = carpeta / f"{pieza}.stl"
    tolerancia, angulo = TOLERANCIA_MM, ANGULO_RAD
    for _ in range(VECES_MAX + 1):
        puesto = colocar(solido, colocacion)           # una copia cada vez: OCCT se queda con la malla más fina que tenga
        girado = puesto if giro is None else colocar(puesto, {"position_mm": [0, 0, 0], "rotation": giro})
        try:
            S.exportar_stl(girado, destino, tolerancia, angulo)
        except OSError as e:
            if e.errno is None and shutil.disk_usage(carpeta).free < SITIO_BYTES:      # OCCT no dice por qué no ha escrito
                raise OSError(errno.ENOSPC, str(e)) from None
            raise
        t = leer(destino).copy()
        t["vertices"] = t["vertices"].astype(float) / 1000
        v = t["vertices"]
        plano = (v == np.roll(v, 1, axis=1)).all(axis=2).any(axis=1)        # dos vértices iguales: no es un triángulo
        t = t[~plano]
        if len(t) <= TRIANGULOS_MAX:
            destino.write_bytes(CABECERA + np.uint32(len(t)).tobytes() + t.tobytes())
            return Malla(pieza, puesto, len(t), tolerancia, angulo)
        tolerancia, angulo = 2 * tolerancia, min(2 * angulo, 1.5)
    raise Fallo("mesh_too_large", f"The mesh of {pieza} has more than {TRIANGULOS_MAX} triangles, which "
                                f"is what MuJoCo reads, even with a tolerance of {tolerancia / 2:g} mm.")
