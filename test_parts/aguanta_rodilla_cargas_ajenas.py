#!/usr/bin/env python3
"""Probeta de aguanta (rodilla-cargas-ajenas): la rodilla sana con el fichero de cargas de otro conjunto: el mismo con el pie de 200 g
(simula corrido sobre él), así su huella de conjunto no es la del que llega.

Uso: python test_parts/aguanta_rodilla_cargas_ajenas.py --salida DIR"""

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
    "nombre": "aguanta_rodilla_cargas_ajenas",
    "que_prueba": "The loads file belongs to another assembly (another fingerprint).",
    "cotas": dict(R.cotas(PA.SANA), pie_de_las_cargas_g=200),
    "caso": "rodilla-cargas-ajenas",
}


def _ficheros() -> tuple:
    """Las cargas y el recibo de simula, de verdad los dos y de la misma simulación, pero con otro pie."""
    hechos, no = PA.ficheros(PA.SANA, c=PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA},
                             ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}})
    otro = PA.conjunto_sano()
    otro["cargas"][0]["masa_g"] = 200
    return {**hechos, **PA.simulacion({**hechos, R.CONJUNTO: R.texto_json(otro)})}, no


def generar(carpeta: Path) -> list[Path]:
    return PA.generar(carpeta, _ficheros)

if __name__ == "__main__":
    sys.exit(_malla.principal("aguanta_rodilla_cargas_ajenas", generar, FICHA))
