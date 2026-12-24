#!/usr/bin/env python3
"""Auxiliar: proyecto neutro con dos filamentos iguales (`dos_filamentos.3mf`): el de `proyecto_neutro` (mismos
perfiles de serie) con el filamento cargado dos veces (`--filaments 2`). Lo escribe Bambu Studio (`--appimage` o
BAMBU_APPIMAGE); mismos bytes cada vez con el mismo Bambu Studio. Con más de un filamento, la diferencia de
`filament_prime_volume` (proyecto 30, cabecera 45) queda sin causa conocida.

Uso: python test_parts/proyecto_dos_filamentos.py --output DIR [--appimage PATH]"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla, proyecto_neutro
else:
    import _auxiliares
    import _malla
    import proyecto_neutro

FILAMENTOS = 2

FICHA = {
    "name": "proyecto_dos_filamentos",
    "what_it_tests": "The neutral project with two filaments: what can only be explained with one is left without a "
                  "cause.",
    "upper_bounds": {"filaments": FILAMENTOS},
    "case": "dos-filamentos-purga-sin-causa",
}


def generar(carpeta: Path, appimage: Path | None = None) -> list[Path]:
    carpeta = _malla.carpeta_de_salida(carpeta)
    with tempfile.TemporaryDirectory(prefix="dos_filamentos_") as d:
        try:
            proyecto_neutro.generar(appimage, Path(d) / "dos_filamentos.3mf", trabajo=str(Path(d) / "trabajo"),
                                    filamentos=FILAMENTOS)
        except (proyecto_neutro.ErrorNeutro, OSError) as e:
            raise _malla.ErrorProbeta(f"the two-filament project was not generated: {e}") from e
        datos = (Path(d) / "dos_filamentos.3mf").read_bytes()
    return [_auxiliares.escribir(carpeta, "dos_filamentos.3mf", datos)]


if __name__ == "__main__":
    sys.exit(_malla.principal("proyecto_dos_filamentos", generar, FICHA, argumentos=(
        ("--appimage", Path, None, "Bambu Studio (if not given, the BAMBU_APPIMAGE variable)"),)))
