"""El proceso que calcula, aparte del que habla con la ventana (`__main__.py`): así se puede parar en seco y, si se queda sin
memoria, el otro lo cuenta. Escribe en la carpeta que le dan y contesta por su salida, una línea JSON cada vez.

    python -m talos_trabajadores.generar.hijo <proyecto> <conjunto> <pieza> <id> <gmsh> <carpeta nueva> <trabajo>"""

from __future__ import annotations

import errno
import json
import os
import sys
import traceback
from pathlib import Path

from .fallos import Fallo

FASES = ("leyendo", "mallando", "calculando", "mallando más fino", "calculando más fino", "guardando")


def calcular(proyecto: str, conjunto: str, pieza: str, ident: str, gmsh: str, nueva: str, trabajo: str, fase):
    fase("leyendo")
    from . import calculo, mallador, proyecto as PR, simulacion
    datos = PR.reunir(Path(proyecto), conjunto, pieza)
    from importlib.metadata import version
    from . import caso
    programas = [{"nombre": "gmsh", "version": mallador.version(gmsh), "licencia": "GPL-2.0-or-later"},
                 {"nombre": "scikit-fem", "version": version("scikit-fem"), "licencia": "BSD-3-Clause"},
                 {"nombre": "SciPy", "version": version("scipy"), "licencia": "BSD-3-Clause"}]
    lec = caso.Lectura(datos)
    p = caso.plantear(lec, pieza)
    material = simulacion.rigidez(p.material)
    paso = lec.step(pieza)
    final = calculo.calcular(p, paso.camino, gmsh, Path(trabajo), material["young_xy_mpa"], calculo.POISSON, fase)
    fase("guardando")
    simulacion.guardar(Path(nueva), ident, datos, p, paso.sha256, final, material, calculo.POISSON, programas)


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    # Las bibliotecas de CAD escriben en la salida 1: las líneas JSON van por una copia suya y lo demás, a la de errores
    salida = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)

    def decir(x: dict):
        salida.write(json.dumps(x, ensure_ascii=False) + "\n")
        salida.flush()

    def fase(nombre: str):
        decir({"fase": nombre, "hecho": FASES.index(nombre), "total": len(FASES)})
    try:
        calcular(*args, fase)
        decir({"listo": True})
        return 0
    except Fallo as e:
        decir({"fallo": {"codigo": e.codigo, "texto": e.texto}})
        return e.salida
    except MemoryError:
        decir({"fallo": {"codigo": "sin_memoria", "texto": "No hay memoria para calcular esta pieza."}})
        return 1
    except OSError as e:
        if e.errno in (errno.ENOSPC, errno.EDQUOT, errno.EFBIG):
            decir({"fallo": {"codigo": "sin_sitio", "texto": "No queda sitio en el disco."}})
            return 1
        traceback.print_exc()
    except Exception:  # noqa: BLE001 — fallo nuestro: la traza, al registro de la ventana
        traceback.print_exc()
    decir({"fallo": {"codigo": "interno", "texto": "TALOS ha fallado al calcular. El detalle está en el registro."}})
    return 1


if __name__ == "__main__":
    sys.exit(main())
