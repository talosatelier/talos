#!/usr/bin/env python3
"""Auxiliar: proyecto 3MF con dos objetos en la placa (`dos_objetos.3mf`): un 3MF mínimo hecho aquí (zip sin comprimir
con fecha fija: mismos bytes cada vez) con dos <item> en 3D/3dmodel.model y dos <object> en
Metadata/model_settings.config. Se abre, pero la orden mete la pieza en el único objeto del proyecto: con dos, no se
admite (antes de lanzar Bambu Studio).

Uso: python test_parts/proyecto_dos_objetos.py --output DIR"""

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

OBJETOS = 2
FECHA_ZIP = (1980, 1, 1, 0, 0, 0)

FICHA = {
    "name": "proyecto_dos_objetos",
    "what_it_tests": "A project that opens but has two objects on the plate: it is not of an accepted type.",
    "upper_bounds": {"objetos": OBJETOS, "items": OBJETOS},
    "case": "proyecto-de-dos-objetos",
}


def _modelo() -> str:
    objetos = "".join(f'  <object id="{i}" type="model"><mesh><vertices/><triangles/></mesh></object>\n'
                      for i in range(1, OBJETOS + 1))
    items = "".join(f'  <item objectid="{i}" transform="1 0 0 0 1 0 0 0 1 {50 * i} 100 0"/>\n'
                    for i in range(1, OBJETOS + 1))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter">\n <resources>\n' + objetos
            + ' </resources>\n <build>\n' + items + ' </build>\n</model>\n')


def _ajustes_objetos() -> str:
    objetos = "".join(f'  <object id="{i}">\n    <metadata key="name" value="objeto_{i}"/>\n  </object>\n'
                      for i in range(1, OBJETOS + 1))
    return '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + objetos + '</config>\n'


def _datos() -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for nombre, texto in (("3D/3dmodel.model", _modelo()),
                              ("Metadata/project_settings.config", json.dumps({"printable_height": "250"}, indent=4)),
                              ("Metadata/model_settings.config", _ajustes_objetos())):
            z.writestr(zipfile.ZipInfo(nombre, date_time=FECHA_ZIP), texto)
    return b.getvalue()


def generar(carpeta: Path) -> list[Path]:
    return [_auxiliares.escribir(carpeta, "dos_objetos.3mf", _datos())]


if __name__ == "__main__":
    sys.exit(_malla.principal("proyecto_dos_objetos", generar, FICHA))
