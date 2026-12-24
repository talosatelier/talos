#!/usr/bin/env python3
"""Probeta de medir: como `solido_cubo_20_laminado_de_stl`, con la malla laminada al 100 % de relleno (zig-zag, el
patrón de serie no admite el 100 %): con Bambu Studio, el recibo de verdad de esa malla en
`receipts/pieza.prints.json`; sin él, solo el STEP y la malla, y el recibo en `not_generated`.

Uso: python test_parts/solido_cubo_20_macizo.py --output DIR [--appimage PATH]"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _solido as S
else:
    import _malla
    import _solido as S

CAMBIOS = {"sparse_infill_density": "100%", "sparse_infill_pattern": "zig-zag"}

FICHA = {
    "name": "solido_cubo_20_macizo",
    "what_it_tests": "The 20 mm cube with the receipt of its mesh sliced at 100 % infill.",
    "upper_bounds": {"lado_mm": 20.0, "volume_mm3": 8000.0, "infill_pct": 100},
    "case": "cubo-macizo-masa-cuadra",
}


def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    app = S.bambu(appimage)
    step = S.texto_step(S.cubo())
    malla = S.malla_de_medir(step)
    ficheros = {S.SOLIDO: step, S.MALLA: malla}
    if app is not None:
        ficheros[S.IMPRESION] = S.recibo_real(S.MALLA, malla, app, CAMBIOS)
    return S.dejar(carpeta, ficheros)


def no_generados(appimage: Path | None = None) -> dict:
    return S.sin_bambu((S.IMPRESION,), appimage)


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_cubo_20_macizo", generar, FICHA, argumentos=(S.APPIMAGE,),
                              no_generados=no_generados))
