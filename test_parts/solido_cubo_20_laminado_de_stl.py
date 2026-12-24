#!/usr/bin/env python3
"""Probeta de medir: el cubo de 20 mm en `pieza.step`, su malla (la que saca `medir`) en `meshes/pieza.stl` y, con
Bambu Studio, en `receipts/pieza.prints.json` el recibo de `se_imprime` de verdad de esa malla con el proyecto
neutro (`_solido.recibo_real`): la cadena vieja medir(STEP) → se_imprime(STL). Sin Bambu Studio (ni `--appimage` ni
BAMBU_APPIMAGE) deja el STEP y la malla y dice el recibo en `not_generated`. El recibo no sale igual en cada pasada.

Uso: python test_parts/solido_cubo_20_laminado_de_stl.py --output DIR [--appimage PATH]"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

FICHA = {
    "name": "solido_cubo_20_laminado_de_stl",
    "what_it_tests": "The 20 mm cube with its mesh and the receipt of really slicing that mesh.",
    "upper_bounds": {"lado_mm": 20.0, "volume_mm3": 8000.0},
    "case": "cubo-con-laminado-de-stl",
}


def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    app = S.bambu(appimage)
    step = S.texto_step(S.cubo())
    malla = S.malla_de_medir(step)
    ficheros = {S.SOLIDO: step, S.MALLA: malla}
    if app is not None:
        ficheros[S.IMPRESION] = S.recibo_real(S.MALLA, malla, app)
    return S.dejar(carpeta, ficheros)


def no_generados(appimage: Path | None = None) -> dict:
    return S.sin_bambu((S.IMPRESION,), appimage)


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cubo_20_laminado_de_stl", generar, FICHA, argumentos=(S.APPIMAGE,),
                              no_generados=no_generados))
