#!/usr/bin/env python3
"""Auxiliar: proyecto 3MF con su objeto escalado (`escalado.3mf`): un 3MF mínimo hecho aquí (zip sin comprimir con
fecha fija: mismos bytes cada vez) con la forma del de Bambu Studio 02.08 (un objeto hecho de un componente, su malla
en 3D/Objects, un objeto en Metadata/model_settings.config) y el `transform` de su <item> a escala ESCALA. Se abre,
pero la orden mete las piezas donde está el objeto del proyecto solo trasladadas: un objeto escalado no se admite
(antes de lanzar Bambu Studio).

Uso: python test_parts/proyecto_escalado.py --output DIR"""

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

ESCALA = 2
LADO = 10
FECHA_ZIP = (1980, 1, 1, 0, 0, 0)
_NS = ('xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
       'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"')

FICHA = {
    "name": "proyecto_escalado",
    "what_it_tests": "A project that opens but has its object scaled: it is not of an accepted type.",
    "upper_bounds": {"escala": ESCALA, "items": 1, "objetos": 1},
    "case": "proyecto-escalado",
}


def _modelo() -> str:
    e = ESCALA
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<model unit="millimeter" {_NS}>\n <resources>\n'
            '  <object id="2" type="model">\n   <components>\n'
            '    <component p:path="/3D/Objects/object_1.model" objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n'
            '   </components>\n  </object>\n </resources>\n <build>\n'
            f'  <item objectid="2" transform="{e} 0 0 0 {e} 0 0 0 {e} 100 100 0" printable="1"/>\n'
            ' </build>\n</model>\n')


def _objeto() -> str:
    v = [(0, 0, 0), (0, LADO, 0), (LADO, LADO, 0), (LADO, 0, 0), (0, 0, LADO), (LADO, 0, LADO), (LADO, LADO, LADO),
         (0, LADO, LADO)]
    t = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7), (0, 3, 5), (0, 5, 4), (3, 2, 6), (3, 6, 5), (2, 1, 7), (2, 7, 6),
         (1, 0, 4), (1, 4, 7)]
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" {_NS}>\n'
            ' <resources>\n  <object id="1" type="model">\n   <mesh>\n    <vertices>\n'
            + "".join(f'     <vertex x="{x}" y="{y}" z="{z}"/>\n' for x, y, z in v)
            + "    </vertices>\n    <triangles>\n"
            + "".join(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>\n' for a, b, c in t)
            + "    </triangles>\n   </mesh>\n  </object>\n </resources>\n <build/>\n</model>\n")


def _ajustes_objetos() -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n  <object id="2">\n'
            '    <metadata key="name" value="object"/>\n  </object>\n</config>\n')


def _datos() -> bytes:
    ajustes = {"printable_area": ["0x0", "256x0", "256x256", "0x256"], "printable_height": "250"}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for nombre, texto in (("3D/3dmodel.model", _modelo()),
                              ("3D/Objects/object_1.model", _objeto()),
                              ("Metadata/project_settings.config", json.dumps(ajustes, indent=4)),
                              ("Metadata/model_settings.config", _ajustes_objetos())):
            z.writestr(zipfile.ZipInfo(nombre, date_time=FECHA_ZIP), texto)
    return b.getvalue()


def generar(carpeta: Path) -> list[Path]:
    return [_auxiliares.escribir(carpeta, "escalado.3mf", _datos())]


if __name__ == "__main__":
    sys.exit(_malla.principal("proyecto_escalado", generar, FICHA))
