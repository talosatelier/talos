#!/usr/bin/env python3
"""Probeta de encaja (rodilla-choca-al-girar): un tope en el muslo, x = −10 a −9, y = −4 a −1,4, z = 6 a 9, dentro del plano
del brazo delantero. El canto x = −6 de la barra (que gira hacia −X con ángulos positivos) toca la esquina (−9; −1,4)
cuando −9 · cos θ − 1,4 · sen θ = −6: θ = 57,6°; con el paso de serie de la rodilla
(1,2°: el arco de la punta de la tibia ≤ 1 mm; hasta C3-A era 5°), choca a 58,8° y está libre hasta 57,6°.

Uso: python test_parts/conjunto_rodilla_choca_al_girar.py --output DIR"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
else:
    import _malla
    import _rodilla as R

RODILLA = R.replace(R.SERIE, tope=(-10.0, -4.0, 6.0, -9.0, -1.4, 9.0))

FICHA = {
    "name": "conjunto_rodilla_choca_al_girar",
    "what_it_tests": "No collision as assembled; at 58.8° the tibia hits a stop on the thigh, within the declared limits.",
    "upper_bounds": {**R.cotas(RODILLA), "tope_mm": list(RODILLA.tope), "angulo_contacto_grados": 57.6, "choca_a_grados": 58.8, "free_to_deg": 57.6},
    "case": "rodilla-choca-al-girar",
}


def generar(carpeta: Path) -> list[Path]:
    return R.generar(carpeta, lambda: R.ficheros(RODILLA))


if __name__ == "__main__":
    sys.exit(_malla.principal("conjunto_rodilla_choca_al_girar", generar, FICHA))
