#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-sana): la rodilla sana de aguanta (`_aguanta.SANA`: sin frente_1 ni frente_2, muslo de 22 mm,
sin rebaje, discos de Ø18; tibia tumbada y maciza) con sus impresiones de verdad (Bambu Studio, proyecto neutro; la tibia
con `sparse_infill_density` = 100 %), sus medidas y sus cargas de `simula`. Sin Bambu Studio deja el conjunto, los STEP y la
ficha, y lo demás va en `not_generated`.

Uso: python test_parts/aguanta_rodilla_sana.py --output DIR [--appimage PATH]"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _aguanta as PA
    from . import _malla
    from . import _rodilla as R
    from . import _solido as S
else:
    import _aguanta as PA
    import _malla
    import _rodilla as R
    import _solido as S

FICHA = {
    "name": "aguanta_rodilla_sana",
    "what_it_tests": "The sound knee holds by calculation: to review, because the material is not verified.",
    "upper_bounds": dict(R.cotas(PA.SANA), barra_ancho_mm=12.0, disco_d_mm=18.0, tibia="lying down and solid"),
    "case": "rodilla-sana",
}
# sin Bambu Studio, las pruebas de workers/ completan la carpeta con estos ajustes sintéticos (PA.sin_bambu)
AJUSTES_SIN_BAMBU = {R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}}


def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    return PA.generar(carpeta, lambda: PA.ficheros(PA.SANA, c=PA.conjunto_sano(), modo="slicing", appimage=appimage,
                                                   colocaciones={"tibia": PA.TUMBADA},
                                                   cambios={R.TIBIA: PA.CAMBIOS_MACIZA}))


def no_generados(appimage: Path | None = None) -> dict:
    return PA.no_generados(appimage)

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_sana", generar, FICHA, argumentos=(S.APPIMAGE,), no_generados=no_generados))
