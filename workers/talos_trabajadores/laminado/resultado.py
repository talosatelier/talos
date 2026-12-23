"""Lectura del 3MF laminado: tiempo, gramos y avisos de Metadata/slice_info.config; capas, altura, versión del
laminador y filamento por tipo de línea de Metadata/plate_<n>.gcode."""

from __future__ import annotations

import math
import re
import zipfile
from pathlib import Path


def leer_3mf(ruta: Path) -> dict:
    with zipfile.ZipFile(ruta) as z:
        nombres = z.namelist()
        info = z.read("Metadata/slice_info.config").decode() if "Metadata/slice_info.config" in nombres else ""
        gcode_n = next((n for n in nombres if re.match(r"Metadata/plate_\d+\.gcode$", n)), None)
        gcode = z.read(gcode_n).decode(errors="replace") if gcode_n else ""
    res = {"ok": bool(gcode), "slice_info": info[:20000]}
    res.update(leer_slice_info(info))
    res.update(leer_gcode(gcode))
    return res


def leer_slice_info(info: str) -> dict:
    res = {"avisos_3mf": []}
    m = re.search(r'key="prediction" value="([\d.]+)"', info)
    res["tiempo_s"] = float(m.group(1)) if m else None
    m = re.search(r'key="weight" value="([\d.]+)"', info)
    res["gramos_total"] = float(m.group(1)) if m else None
    m = re.search(r'key="support_used" value="(\w+)"', info)
    res["soporte_usado"] = m.group(1) if m else None
    for w in re.finditer(r"<warning ([^>]*)/>", info):
        atr = dict(re.findall(r'(\w+)="([^"]*)"', w.group(1)))
        res["avisos_3mf"].append(atr)
    fil = re.findall(r"<filament ([^>]*)/>", info)
    res["filamentos"] = [dict(re.findall(r'(\w+)="([^"]*)"', f)) for f in fil]
    return res


SIN_ETIQUETA = "sin etiqueta"      # tipo de la extrusión anterior al primer «; FEATURE:»
# La suma de los gramos por categoría cuadra con el peso de la cabecera si se aparta como mucho 0,01 g (el peso va con
# dos decimales) + 0,1 % del peso. Medido con Bambu Studio 02.08.02.61 en el cubo de 20 (de serie y al 100 %): 0,002 g.
CUADRE_G, CUADRE_REL = 0.01, 0.001


def categoria(tipo: str) -> str:
    """Tipo de línea del G-code (; FEATURE:) → pieza, soporte, borde (brim/falda), torre o custom (el G-code de la
    máquina: purga de arranque, cambio de filamento y final; también lo extruido antes del primer «; FEATURE:»)."""
    t = tipo.lower()
    if t.startswith("support"):
        return "soporte"
    if t in ("brim", "skirt"):
        return "borde"
    if "tower" in t:
        return "torre"
    if t in ("custom", SIN_ETIQUETA):
        return "custom"
    return "pieza"


def _numeros(texto: str):
    """«1.26» → 1.26; «1.26,1.24» → [1.26, 1.24] (un valor por filamento del proyecto); None si alguno no es número."""
    try:
        v = [float(x) for x in texto.strip().split(",")]
    except ValueError:
        return None
    return v[0] if len(v) == 1 else v


def leer_gcode(gcode: str) -> dict:
    """Capas, altura máxima y filamento extruido por tipo de línea (; FEATURE: del G-code de Bambu, mm de filamento).
    Cuenta lo mismo que la longitud de la cabecera (medido con 02.08.02.61): todo movimiento G0–G3 con XY y E > 0,
    también sangrado (la purga de arranque va en G0 y en líneas sangradas); no las recargas tras retraer ni lo que se
    purga sin moverse. Lo extruido antes del primer «; FEATURE:» va al tipo SIN_ETIQUETA (categoría custom).
    Gramos por categoría = mm × gramos por mm: con un filamento, densidad × sección de la cabecera (la cuenta con la que
    Bambu saca el peso, sin su redondeo a 0,01 g); con varios o sin ellas, peso / longitud de la cabecera.
    `gramos_cuadran`: si la suma de las categorías se aparta del peso de la cabecera hasta CUADRE_G + CUADRE_REL."""
    if not gcode:
        return {}
    capas = 0
    tipo = SIN_ETIQUETA
    por_tipo: dict = {}
    z_max = 0.0
    for ln in gcode.splitlines():
        if ln.startswith(";"):
            if ln.startswith("; CHANGE_LAYER"):
                capas += 1
            elif ln.startswith("; FEATURE:"):
                tipo = ln[10:].strip()
            elif ln.startswith("; Z_HEIGHT:"):
                try:
                    z_max = max(z_max, float(ln.split(":")[1]))
                except ValueError:
                    pass
            continue
        ln = ln.lstrip()
        if ln[:3] in ("G0 ", "G1 ", "G2 ", "G3 ") and " E" in ln and (" X" in ln or " Y" in ln):
            m = re.search(r" E(-?[\d.]+)", ln)
            if m:
                e = float(m.group(1))
                if e > 0:
                    por_tipo[tipo] = por_tipo.get(tipo, 0.0) + e
    m = re.search(r"; total layer number: (\d+)", gcode)
    ver = re.search(r"^; BambuStudio ([\d.]+)", gcode[:2000], re.M)
    res = {"capas": int(m.group(1)) if m else capas, "capas_contadas": capas, "z_max_gcode": z_max,
           "version_laminador": ver.group(1) if ver else None,
           "relativa_M83": "M83" in gcode,
           "filamento_mm_por_tipo": {k: round(v, 1) for k, v in sorted(por_tipo.items())}}
    for clave, patron in (("filamento_mm_total", r"; total filament length \[mm\] : ([\d.,]+)"),
                          ("filamento_g_total", r"; total filament weight \[g\] : ([\d.,]+)"),
                          ("tiempo_modelo", r"; model printing time: ([^;\n]+)"),
                          ("tiempo_total", r"; total estimated time: ([^;\n]+)")):
        m = re.search(patron, gcode)
        if m:
            v = m.group(1).strip()
            res[clave] = sum(float(x) for x in v.split(",")) if clave.startswith("filamento") else v
    for clave, nombre in (("filamento_densidad_g_cm3", "filament_density"),
                          ("filamento_diametro_mm", "filament_diameter")):
        m = re.search(rf"^; {nombre}(?::| =) ?([^\n]*)$", gcode, re.M)
        v = _numeros(m.group(1)) if m else None
        if v is not None:
            res[clave] = v
    tot = sum(por_tipo.values())
    cats: dict = {}
    for k, v in por_tipo.items():
        cats[categoria(k)] = cats.get(categoria(k), 0.0) + v
    res["filamento_mm_por_categoria"] = {k: round(v, 1) for k, v in sorted(cats.items())}
    g_total = res.get("filamento_g_total")
    if g_total and tot:
        rho, d = res.get("filamento_densidad_g_cm3"), res.get("filamento_diametro_mm")
        if isinstance(rho, float) and isinstance(d, float) and rho > 0 and d > 0:
            g_mm = rho / 1000 * math.pi * d * d / 4
        else:
            g_mm = g_total / (res.get("filamento_mm_total") or tot)
        res["gramos_por_categoria"] = {k: round(v * g_mm, 2) for k, v in sorted(cats.items())}
        res["gramos_pieza"] = res["gramos_por_categoria"].get("pieza", 0.0)
        res["gramos_soporte"] = res["gramos_por_categoria"].get("soporte", 0.0)
        res["gramos_borde"] = res["gramos_por_categoria"].get("borde", 0.0)
        res["gramos_custom"] = res["gramos_por_categoria"].get("custom", 0.0)
        res["gramos_cuadran"] = abs(tot * g_mm - g_total) <= CUADRE_G + CUADRE_REL * g_total
    return res
