"""Mutaciones de un 3MF laminado real para las pruebas del análisis: se cambia Metadata/plate_N.gcode y se rehace su
.md5 (para que lo que falle sea la comprobación, no la integridad). Coordenadas de entrada en el marco del STL (CAD);
`desplaza` = STL → cama (si es None se saca del análisis con la pieza `ref`, que entonces hace falta); de la cama al
G-code se resta el extruder_offset de su cabecera, como hace Bambu Studio."""
from __future__ import annotations

import hashlib
import math
import re
import zipfile
from pathlib import Path

from .lectura import cabecera, desplazamiento_extrusor


def cambiar_gcode(base: Path, destino: Path, cambio) -> Path:
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(base) as z, zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as o:
        nombres = z.namelist()
        ng = next(n for n in nombres if re.match(r"Metadata/plate_\d+\.gcode$", n))
        g = cambio(z.read(ng).decode())
        for n in nombres:
            if n == ng:
                o.writestr(n, g.encode())
            elif n == ng + ".md5":
                o.writestr(n, hashlib.md5(g.encode()).hexdigest().upper())
            else:
                o.writestr(n, z.read(n))
    return destino


def _desplaza_base(base: Path, ref: Path | None):
    from .analisis import analizar
    if ref is None:
        raise ValueError("hace falta `desplaza` (STL → cama) o `ref` (un STL de la pieza) para pasar del marco del STL "
                         "a la cama")
    r = analizar(base, [ref], solo_colocar=True)
    d = r["entradas"]["stl"][0].get("desplazamiento_a_cama")
    if d is None:
        raise ValueError(f"no se pudo colocar {Path(ref).name} en {Path(base).name}: {r['mensaje']}")
    return d


def _a_gcode(g: str, x: float, y: float) -> tuple:
    """Punto de la cama → G-code (cama − extruder_offset de la cabecera; 0 si no lo trae)."""
    d = desplazamiento_extrusor(cabecera(g)) or (0.0, 0.0)
    return x - d[0], y - d[1]


def _recorre(g: str):
    """(índice de línea, línea, capa, x, y, nx, ny, e) por línea; capa cuenta los «; CHANGE_LAYER» (1 = primera)."""
    x = y = 0.0
    capa = 0
    for i, ln in enumerate(g.split("\n")):
        if ln.startswith("; CHANGE_LAYER"):
            capa += 1
        nx, ny, e = x, y, 0.0
        if ln[:3] in ("G0 ", "G1 ", "G2 ", "G3 "):
            for t in ln.split(";", 1)[0].split()[1:]:
                try:
                    v = float(t[1:])
                except ValueError:
                    continue
                if t[0] == "X":
                    nx = v
                elif t[0] == "Y":
                    ny = v
                elif t[0] == "E":
                    e = v
        yield i, ln, capa, x, y, nx, ny, e
        x, y = nx, ny


def _dist_segmento(px, py, x0, y0, x1, y1) -> float:
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / L2))
    return math.hypot(px - (x0 + u * dx), py - (y0 + u * dy))


def borrar_circulo(base: Path, destino: Path, centro, radio: float, capas, desplaza=None, ref=None) -> Path:
    """Quita la extrusión (la palabra E) de los movimientos G1 que pasan a menos de `radio` del centro en `capas`."""
    d = desplaza if desplaza is not None else _desplaza_base(base, ref)
    capas = set(capas)

    def cambio(g):
        cx, cy = _a_gcode(g, centro[0] + d[0], centro[1] + d[1])
        lineas = g.split("\n")
        for i, ln, capa, x, y, nx, ny, e in _recorre(g):
            if capa in capas and e > 0 and ln.startswith("G1 ") and _dist_segmento(cx, cy, x, y, nx, ny) < radio:
                lineas[i] = re.sub(r"\s+E[-\d.]+", "", ln.split(";", 1)[0]) + " ; mutacion: E quitada"
        return "\n".join(lineas)
    return cambiar_gcode(base, destino, cambio)


def soldar(base: Path, destino: Path, capa: int, desde, hasta, ancho: float = 0.45, desplaza=None,
           ref=None) -> Path:
    """Añade al final de `capa` un cordón de `ancho` de `desde` a `hasta` (marco del STL) y vuelve a donde estaba, con
    el tipo y el ancho de antes."""
    d = desplaza if desplaza is not None else _desplaza_base(base, ref)

    def cambio(g):
        x0, y0 = _a_gcode(g, desde[0] + d[0], desde[1] + d[1])
        x1, y1 = _a_gcode(g, hasta[0] + d[0], hasta[1] + d[1])
        lineas = g.split("\n")
        tipo, w = None, None
        donde = None
        for i, ln, c, x, y, nx, ny, e in _recorre(g):
            if ln.startswith("; FEATURE:"):
                tipo = ln
            elif ln.startswith("; LINE_WIDTH:"):
                w = ln
            if c == capa + 1 and ln.startswith("; CHANGE_LAYER"):
                donde = (i, x, y, tipo, w)
                break
        i, x, y, tipo, w = donde
        largo = math.hypot(x1 - x0, y1 - y0)
        e = largo * ancho * 0.17 / (math.pi * 1.75 ** 2 / 4)
        nuevo = [f"G1 X{x0:.3f} Y{y0:.3f} F30000 ; mutacion: soldadura a mano", "; FEATURE: Outer wall",
                 f"; LINE_WIDTH: {ancho}", f"G1 X{x1:.3f} Y{y1:.3f} E{e:.5f} F1200", f"G1 X{x:.3f} Y{y:.3f} F30000"]
        nuevo += [t for t in (tipo, w) if t]
        return "\n".join(lineas[:i] + nuevo + lineas[i:])
    return cambiar_gcode(base, destino, cambio)


def bajar_ancho(base: Path, destino: Path, capa: int, nuevo: float) -> Path:
    """Pone `; LINE_WIDTH: nuevo` en todas las etiquetas de ancho de `capa`."""
    def cambio(g):
        lineas = g.split("\n")
        for i, ln, c, *_ in _recorre(g):
            if c == capa and ln.startswith("; LINE_WIDTH:"):
                lineas[i] = f"; LINE_WIDTH: {nuevo}"
        return "\n".join(lineas)
    return cambiar_gcode(base, destino, cambio)
