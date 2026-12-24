#!/usr/bin/env python3
"""Auxiliar: proyecto 3MF cortado a medias (`truncado.3mf`): la primera mitad de los bytes de `--origin` (un proyecto,
p. ej. el neutro) o, sin él, de un 3MF mínimo hecho aquí (zip sin comprimir con fecha fija: mismos bytes cada vez). Sin
el final del zip falta su directorio central: no se abre.

Uso: python test_parts/proyecto_truncado.py --output DIR [--origin PROYECTO.3mf]"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla
else:
    import _auxiliares
    import _malla

FRACCION = 0.5
FECHA_ZIP = (1980, 1, 1, 0, 0, 0)

FICHA = {
    "name": "proyecto_truncado",
    "what_it_tests": "A 3MF project cut in half: it cannot be read.",
    "upper_bounds": {"fraccion_que_queda": FRACCION},
    "case": "proyecto-truncado",
}


def _minimo() -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for nombre, texto in (("3D/3dmodel.model",
                               '<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter"/>\n'),
                              ("Metadata/project_settings.config", json.dumps({"printable_height": "250"}, indent=4)),
                              ("Metadata/model_settings.config", "<config/>\n")):
            zi = zipfile.ZipInfo(nombre, date_time=FECHA_ZIP)
            z.writestr(zi, texto)
    return b.getvalue()


def generar(carpeta: Path, origen: Path | None = None) -> list[Path]:
    if origen is None:
        datos = _minimo()
    else:
        try:
            datos = Path(origen).read_bytes()
        except OSError as e:
            raise _malla.ErrorProbeta(f"cannot read the source project {Path(origen).name}: {e.strerror or e}") from e
    return [_auxiliares.escribir(carpeta, "truncado.3mf", datos[:int(len(datos) * FRACCION)])]


if __name__ == "__main__":
    sys.exit(_malla.principal("proyecto_truncado", generar, FICHA, argumentos=(
        ("--origin", Path, None, "3MF project to cut (by default, a minimal one made here)"),)))
