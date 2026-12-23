#!/usr/bin/env python3
"""Auxiliar: fichero de aceptados con un aceptado de verdad (`uno.json`): lamina `hueco_0_38` con el proyecto que se
le da (Bambu Studio: `--appimage` o BAMBU_APPIMAGE), lo mira con la puerta y acepta con motivo el grupo de su hueco (o
su familia, si el hueco sale en varios grupos), como haría `python -m talos_trabajadores.puerta aceptar`. La aceptación
guarda la huella de esa pieza, ese proyecto y las reglas de serie: vale para el caso que lamina lo mismo.

Uso: python test_parts/aceptados_uno.py --salida DIR --proyecto PROYECTO.3mf [--appimage RUTA]"""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

if __package__:
    from . import _auxiliares, _malla, hueco_0_38
else:
    import _auxiliares
    import _malla
    import hueco_0_38

MOTIVO = ("probeta hueco_0_38: hueco uniforme de 0,38 mm que queda a mirar; aceptado a propósito para el caso "
          "aceptados-cambian-el-id")
HORA = datetime(2026, 11, 28, 12, 0, tzinfo=ZoneInfo("Europe/Madrid"))

FICHA = {
    "nombre": "aceptados_uno",
    "que_prueba": "Un fichero de aceptados con un aceptado de verdad: el hueco de 0,38 mm de hueco_0_38.",
    "cotas": {"hueco_mm": hueco_0_38.HUECO, "aceptados": 1},
    "caso": "aceptados-cambian-el-id",
}


def _reloj():
    return HORA


def generar(carpeta: Path, proyecto: Path | None = None, appimage: Path | None = None) -> list[Path]:
    from talos_trabajadores import puerta as PU
    from talos_trabajadores.laminado import ErrorLaminado, laminar_proyecto

    carpeta = _malla.carpeta_de_salida(carpeta)
    if proyecto is None:
        raise _malla.ErrorProbeta("hace falta --proyecto: el proyecto 3MF con el que se laminará el caso")
    with tempfile.TemporaryDirectory(prefix="aceptados_uno_") as d:
        d = Path(d)
        (d / "stl").mkdir()
        stls = hueco_0_38.generar(d / "stl")
        tmf = d / "laminado" / "laminado.3mf"
        try:
            laminar_proyecto(Path(proyecto), tmf, d / "laminado", {}, stls, appimage=appimage, tiempo_max=600)
        except ErrorLaminado as e:
            raise _malla.ErrorProbeta(f"no se pudo laminar hueco_0_38: {e}") from e
        res = PU.mirar(tmf, stls, base=d, reloj=_reloj)
        rec = PU.guardar(res, d / "puerta", base=d, reloj=_reloj)
        c = res["comprobaciones"]["huecos"]
        grupos, familias = c.get("grupos", []), c.get("familias", [])
        if len(grupos) == 1:
            ident = grupos[0]["id"]
        elif len(familias) == 1:
            ident = familias[0]["id"]
        else:
            raise _malla.ErrorProbeta(f"hueco_0_38 da {len(grupos)} grupos y {len(familias)} familias de huecos: no "
                                      "sé cuál aceptar")
        PU.aceptar(rec, ident, MOTIVO, d / "uno.json", base=d, reloj=_reloj)
        datos = (d / "uno.json").read_bytes()
    return [_auxiliares.escribir(carpeta, "uno.json", datos)]


if __name__ == "__main__":
    sys.exit(_malla.principal("aceptados_uno", generar, FICHA, argumentos=(
        ("--proyecto", Path, None, "proyecto 3MF con el que se lamina (el del caso)"),
        ("--appimage", Path, None, "Bambu Studio (si no, la variable BAMBU_APPIMAGE)"))))
