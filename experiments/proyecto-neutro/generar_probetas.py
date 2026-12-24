#!/usr/bin/env python3
"""Probetas STL sintéticas para las pruebas de laminado (solo biblioteca estándar, Python 3.10+).

Mismas formas y sitios que las piezas de las pruebas anteriores (gcode-fino-usable/datos_prueba/generar_piezas.py):
  cubo_20    cubo macizo 20 × 20 × 4, esquina en (60, 60, 0)
  pared_1_0  pared 20 × 1,0 × 4, esquina en (90, 75, 0)
  hueco_0_2  dos bloques 10 × 5 × 3 separados 0,2 en x, esquinas en (90, 60, 0) y (100,2, 60, 0)
Están colocadas unas respecto de otras (no se solapan): laminadas juntas como partes de un objeto, cada una queda en
su sitio. STL binario con normales calculadas (Bambu Studio 02.08 rechaza un STL con normales a cero), cabecera de 80
bytes a cero: mismos bytes cada vez.

Uso:  python3 generar_probetas.py --salida DIR [--solo cubo_20 …]
Salida por stdout: JSON {nombre: {"stl", "caja": [[x0, y0, z0], [x1, y1, z1]], "triangulos", "sha256"}}."""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

# índices de vértice: i = x + 2·y + 4·z (0 = mínimo, 1 = máximo); caras hacia fuera
_CARAS = [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4),
          (1, 3, 7), (1, 7, 5), (3, 2, 6), (3, 6, 7), (2, 0, 4), (2, 4, 6)]


def caja(ext, esquina) -> list:
    """Triángulos de una caja de tamaño `ext` con la esquina mínima en `esquina`."""
    (dx, dy, dz), (x0, y0, z0) = ext, esquina
    v = [(x0 + i * dx, y0 + j * dy, z0 + k * dz) for k in (0, 1) for j in (0, 1) for i in (0, 1)]
    return [(v[a], v[b], v[c]) for a, b, c in _CARAS]


PROBETAS = {
    "cubo_20": [caja((20, 20, 4), (60, 60, 0))],
    "pared_1_0": [caja((20, 1.0, 4), (90, 75, 0))],
    "hueco_0_2": [caja((10, 5, 3), (90, 60, 0)), caja((10, 5, 3), (100.2, 60, 0))],
}


def stl_binario(triangulos: list) -> bytes:
    out = [b"\0" * 80, struct.pack("<I", len(triangulos))]
    for a, b, c in triangulos:
        u = [b[i] - a[i] for i in range(3)]
        w = [c[i] - a[i] for i in range(3)]
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        ln = sum(x * x for x in n) ** 0.5
        if ln == 0:
            raise ValueError("degenerate triangle")
        out.append(struct.pack("<3f", *(x / ln for x in n)))
        for p in (a, b, c):
            out.append(struct.pack("<3f", *p))
        out.append(b"\0\0")
    return b"".join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Synthetic STL test parts.")
    p.add_argument("--salida", required=True, type=Path)
    p.add_argument("--solo", nargs="*", choices=sorted(PROBETAS))
    a = p.parse_args(argv)
    a.salida.mkdir(parents=True, exist_ok=True)
    res = {}
    for nombre in a.solo or PROBETAS:
        tris = [t for c in PROBETAS[nombre] for t in c]
        datos = stl_binario(tris)
        ruta = a.salida / f"{nombre}.stl"
        ruta.write_bytes(datos)
        pts = [q for t in tris for q in t]
        lo = [round(min(q[i] for q in pts), 6) for i in range(3)]
        hi = [round(max(q[i] for q in pts), 6) for i in range(3)]
        res[nombre] = {"stl": str(ruta), "caja": [lo, hi], "triangulos": len(tris),
                       "sha256": hashlib.sha256(datos).hexdigest()}
    print(json.dumps(res, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
