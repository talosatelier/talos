#!/usr/bin/env python3
"""Probeta de medir: la caja con agujero en `pieza.stl` y, con Bambu Studio, en
`recibos/pieza.se_imprime.json` el recibo de `se_imprime` de verdad de ese mismo STL con el proyecto neutro
(`_solido.recibo_real`): la cadena se_imprime(STL) → medir(STL, impresion). Sin Bambu Studio (ni `--appimage` ni
BAMBU_APPIMAGE) deja el STL y dice el recibo en `no_generados`. El recibo no sale igual en cada pasada.

Uso: python test_parts/solido_malla_laminado.py --salida DIR [--appimage RUTA]"""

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
    "nombre": "solido_malla_laminado",
    "que_prueba": "Una pieza en STL con el recibo del laminado de verdad de ese mismo STL.",
    "cotas": {"caja_mm": [30.0, 20.0, 10.0], "agujero_d_mm": 6.0,
              "volumen_mm3": round(S.volumen_caja_agujero(), 6)},
    "caso": "malla-stl-con-laminado",
}

def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    app = S.bambu(appimage)
    stl = S.stl_caja_agujero()
    ficheros = {S.PIEZA_STL: stl}
    if app is not None:
        ficheros[S.IMPRESION] = S.recibo_real(S.PIEZA_STL, stl, app)
    return S.dejar(carpeta, ficheros)


def no_generados(appimage: Path | None = None) -> dict:
    return S.sin_bambu((S.IMPRESION,), appimage)


if __name__ == "__main__":
    sys.exit(_malla.principal("solido_malla_laminado", generar, FICHA, argumentos=(S.APPIMAGE,),
                              no_generados=no_generados))
