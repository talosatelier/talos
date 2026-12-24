"""Lo común de las pruebas de la puerta.

- Recibo crudo sintético: el de verdad que da `gcode_fino.analizar` sobre un cubo sintético (3MF y G-code escritos en
  la prueba con `gcode_fino._comun`, sin hallazgos), con hallazgos sembrados que tienen la forma de los de verdad (la
  comprueban `test_recibo_sintetico` contra el análisis de 3MF sintéticos y `test_bambu_real` contra laminados).
- La orden en el mismo proceso (salida capturada) y como proceso aparte.
- El laminado de verdad de las probetas: `gcode_fino._comun.ConLaminado` (solo con BAMBU_APPIMAGE)."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from gcode_fino import _comun as GC

from talos_trabajadores import puerta as PU
from talos_trabajadores.gcode_fino import analizar
from talos_trabajadores.puerta import orden as OR

RAIZ = GC.RAIZ
requiere_corte = GC.requiere_corte
requiere_bambu = GC.requiere_bambu
HORA = datetime(2026, 11, 28, 12, 0, tzinfo=ZoneInfo("Europe/Madrid"))


def reloj():
    return HORA


# ------------------------------------------------------------------------------------------------------------------
# 3MF sintéticos y su recibo crudo de verdad
# ------------------------------------------------------------------------------------------------------------------
CAPAS = 12
DESPLAZA = (100.0, 100.0)


def cubo_3mf(carpeta: Path, capas: int = CAPAS, lineas_capa=None, cabecera: dict | None = None,
             nombre: str = "cubo", ajustes_objeto: dict | None = None, ajustes_parte: dict | None = None,
             **kw) -> tuple:
    """Cubo de 10 × 10 × (0,2 · capas) en (100…110, 100…110) de la cama con su perímetro y su relleno macizo en cada
    capa (o `lineas_capa(n)`), y su STL en el marco de la pieza; `ajustes_objeto` y `ajustes_parte`: lo que el objeto o
    su parte ponen por encima de la cabecera en model_settings.config. → (3MF, STL)."""
    alto = 0.2 * capas
    lineas = [lineas_capa(n) if lineas_capa else
              GC.loop(100, 100, 110, 110) + GC.macizo(100, 100, 110, 110, GC.tipo_macizo(n, capas))
              for n in range(1, capas + 1)]
    f = GC.tmf(carpeta / f"{nombre}.3mf", [{"parts": [(nombre, GC.caja(100, 100, 110, 110, alto))],
                                            "settings": ajustes_objeto, "ajustes_parte": ajustes_parte}],
               GC.gcode(lineas, cabecera, **kw))
    return f, GC.stl(carpeta / f"{nombre}.stl", GC.caja(0, 0, 10, 10, alto))


def bloques_3mf(carpeta: Path, hueco: float, capas: int = 3, soldar_capas=(), nombre: str = "bloques",
                desplaza_malla: float = 0.0, parte: str = "bloques") -> tuple:
    """Dos bloques de 10 × 5 con un hueco recto de `hueco` mm entre ellos (100…110 y 110+hueco…120+hueco), una sola
    parte (`parte`), con su perímetro en cada capa; en `soldar_capas`, un cordón de 0,45 que cruza el hueco. `desplaza_malla`:
    sube ese tanto un vértice de la malla del 3MF (otra geometría, mismo G-code). → (3MF, STL)."""
    alto = 0.2 * capas
    malla = GC._malla.unir(GC.caja(100, 100, 110, 105, alto), GC.caja(110 + hueco, 100, 120 + hueco, 105, alto))
    if desplaza_malla:
        v, f = malla
        v = v.copy()
        v[0, 2] += desplaza_malla
        malla = (v, f)
    x = 110 + hueco / 2
    sold = ["; FEATURE: Outer wall", "; LINE_WIDTH: 0.45", f"G1 X{x:.3f} Y100.300 F30000", f"G1 X{x:.3f} Y104.700 E0.1"]
    lineas = [GC.loop(100, 100, 110, 105) + GC.loop(110 + hueco, 100, 120 + hueco, 105) +
              GC.macizo(100, 100, 110, 105, GC.tipo_macizo(n, capas)) +
              GC.macizo(110 + hueco, 100, 120 + hueco, 105, GC.tipo_macizo(n, capas)) +
              (sold if n in soldar_capas else []) for n in range(1, capas + 1)]
    f = GC.tmf(carpeta / f"{nombre}.3mf", [{"parts": [(parte, malla)]}], GC.gcode(lineas))
    s = GC.stl(carpeta / f"{nombre}.stl", GC._malla.unir(GC.caja(0, 0, 10, 5, alto),
                                                       GC.caja(10 + hueco, 0, 20 + hueco, 5, alto)))
    return f, s


_BASE: dict = {}


def recibo_base() -> dict:
    """Recibo crudo de verdad (gcode_fino.analizar) de un cubo sintético de CAPAS capas sin hallazgos, rutas relativas
    a su carpeta (que se borra). Una vez por proceso; cada llamada da una copia."""
    if "r" not in _BASE:
        with tempfile.TemporaryDirectory(prefix="puerta_base_") as d:
            f, s = cubo_3mf(Path(d))
            r = analizar(f, [s], base=Path(d))
        assert r["code"] == 0, r["message"]
        _BASE["r"] = r
    return copy.deepcopy(_BASE["r"])


# ------------------------------------------------------------------------------------------------------------------
# Hallazgos sembrados con la forma de los de gcode_fino (capa._recibo y cada comprobación)
# ------------------------------------------------------------------------------------------------------------------
def _h(regla, capa, x, y, umbral, medido, unidad, tipo, detalle, pieza="cubo") -> dict:
    return {"rule": regla, "threshold": umbral, "measured": medido, "unit": unidad, "layer": capa,
            "z": round(0.2 * capa, 4), "z_section": round(0.2 * capa - 0.1, 4), "z_cad": round(0.2 * capa - 0.1, 4),
            "xy": [round(x, 3), round(y, 3)], "bed_xy_point": [round(x + DESPLAZA[0], 3), round(y + DESPLAZA[1], 3)],
            "part": pieza, "part_3mf": pieza, "line_type": tipo, "detail": detalle}


def _caja(x, y, m=0.2):
    return [round(x + DESPLAZA[0] - m, 2), round(y + DESPLAZA[1] - m, 2), round(x + DESPLAZA[0] + m, 2),
            round(y + DESPLAZA[1] + m, 2)]


def _cobertura(cubierta, falta_grosor) -> dict:
    return {"window_mm": 1.0, "band_mm": 0.42, "cad_mm2": 1.68, "covered": cubierta,
            "missing_mm2": round(1.68 * (1 - cubierta), 4), "missing_thickness_mm": falta_grosor}


def pared(capa, x, y, perimetros=2, forma="wall", grosor=1.0, largo=5.0, cubierta=1.0, falta_grosor=0.0,
          rasgo=None, pieza="cubo") -> dict:
    """Hallazgo de paredes: `perimetros` cordones completos en la transversal (umbral 3 = wall_min_lines)."""
    h = _h("walls", capa, x, y, 3, perimetros, "beads", ["Outer wall"] if perimetros else [],
           {"shape": forma, "cad_thickness_mm": grosor, "length_mm": largo, "complete_perimeters": perimetros,
            "infills": 0, "widths_mm": [0.45] * perimetros, "types_across": ["Outer wall"] * perimetros,
            "min_beads": perimetros, "max_beads": perimetros, "median_all_beads": perimetros,
            "median_width_sum_mm": round(0.45 * perimetros, 3), "min_bead_width_mm": 0.34,
            "infill_counts": False}, pieza)
    if cubierta is not None:
        h["coverage"] = _cobertura(cubierta, falta_grosor)
    if forma == "feature":
        h["feature_coverage"] = {"thin_of_mm": 0.1, "window_mm": 1.0, "feature_mm2": 0.02,
                                "covered": cubierta if rasgo is None else rasgo}
    return h


def hueco(capa, x, y, ancho=0.38, ancho_min=None, largo_bajo=0.0, estado="open", soldado=0.0, largo=4.5,
          forma="elongated (centerline)", pieza="cubo", piezas=None) -> dict:
    """Hallazgo de huecos (umbral 0,4 = min_gap; medido = mm de línea media soldados)."""
    amin = ancho if ancho_min is None else ancho_min
    return _h("gaps", capa, x, y, 0.4, soldado, "mm of fused centerline", None,
              {"status": estado, "gap_width_mm": ancho, "min_gap_width_mm": amin,
               "length_below_printable_mm": largo_bajo, "max_width_mm": ancho, "inscribed_circle_width_mm": ancho,
               "below_slicer_closing": False, "centerline_length_mm": largo,
               "area_mm2": round(ancho * largo, 4), "shape": forma, "parts": piezas or [pieza]}, pieza)


def detalle(capa, x, y, ancho_trozo=0.5, area=0.3, medido=0.6, cubierta=0.5, falta_grosor=0.4, pieza="cubo") -> dict:
    """Hallazgo de detalle: trozo del contorno del CAD sin plástico (medido = mm al plástico más cercano)."""
    h = _h("detail", capa, x, y, 0.1, medido, "mm from the CAD to the nearest plastic", "Outer wall",
           {"area_mm2": area, "piece_width_mm": ancho_trozo, "nothing_extruded_nearby": False,
            "applied_tolerance_mm": 0.1, "bed_box": _caja(x, y), "shrunk_cad_mm": 0.0}, pieza)
    if cubierta is not None:
        h["coverage"] = _cobertura(cubierta, falta_grosor)
    return h


def detalle_z(capa, x, y, ancho_trozo=0.5, area=0.3, medido=0.6, corte="top", pieza="cubo") -> dict:
    zc = round(0.2 * capa - 0.005, 4) if corte == "top" else round(0.2 * capa - 0.195, 4)
    return _h("detail_z", capa, x, y, 0.1, medido, "mm from the CAD to the nearest plastic", "Outer wall",
              {"area_mm2": area, "piece_width_mm": ancho_trozo, "nothing_extruded_nearby": False,
               "applied_tolerance_mm": 0.1, "bed_box": _caja(x, y), "cut": corte, "z_section": zc,
               "neighbour_mid_plane": round(0.2 * capa + (0.1 if corte == "top" else -0.3), 4)}, pieza)


def sobra(capa, x, y, medido=0.5, ancho_trozo=0.4, area=0.5, pieza="cubo") -> dict:
    return _h("excess", capa, x, y, 0.1, medido, "mm of plastic outside the CAD", "Inner wall",
              {"area_mm2": area, "piece_width_mm": ancho_trozo, "applied_tolerance_mm": 0.1,
               "bed_box": _caja(x, y)}, pieza)


def ancho(capa, x, y, medido=0.06, tipo="Gap infill", pieza="cubo") -> dict:
    return _h("widths", capa, x, y, 0.2, medido, "mm of line width", tipo,
              {"n_segments": 3, "length_mm": 1.2, "bed_box": _caja(x, y, 1.0)}, pieza)


def recibo(*hs, completo: bool = True) -> dict:
    """recibo_base() con los hallazgos `hs` en sus comprobaciones (veredicto y código como los pone el análisis)."""
    r = recibo_base()
    for regla, c in r["checks"].items():
        c["findings"] = [copy.deepcopy(h) for h in hs if h["rule"] == regla]
        c["n_findings"] = len(c["findings"])
        c["verdict"] = "fails" if c["findings"] else "passes"
    r["code"] = 1 if hs else 0
    r["complete"] = completo
    if not completo:
        r["layers"]["inspected"] = [1, 2, 3]
    return r


def puerta(*hs, aceptados=(), completo: bool = True) -> dict:
    """El recibo con niveles, grupos, familias, zonas y veredicto (sin aceptados, o los dados)."""
    return PU.evaluar(PU.enriquecer(recibo(*hs, completo=completo)), list(aceptados), reloj=reloj)


def niveles(r: dict, regla: str) -> set:
    return {(h["level"], h["level_rule"]) for h in r["checks"][regla]["findings"]}


def ids(r: dict) -> dict:
    return {"groups": sorted(g["id"] for c in r["checks"].values() for g in c.get("groups", [])),
            "families": sorted(f["id"] for c in r["checks"].values() for f in c.get("families", [])),
            "zones": sorted(z["id"] for z in r.get("zones") or []),
            "findings": [(h["group"], h["family"], h["zone"], h["level"]) for c in r["checks"].values()
                          for h in c["findings"]]}


def claves(x, prefijo="") -> set:
    """Caminos de todas las claves de un dict anidado (las listas de dicts, por su primer elemento)."""
    out = set()
    if isinstance(x, dict):
        for k, v in x.items():
            out.add(prefijo + k)
            out |= claves(v, prefijo + k + ".")
    elif isinstance(x, list) and x and isinstance(x[0], dict):
        out |= claves(x[0], prefijo + "[]")
    return out


def rutas_absolutas(obj, prefijos: tuple) -> list:
    return GC.rutas_absolutas(obj, prefijos)


# ------------------------------------------------------------------------------------------------------------------
# La orden
# ------------------------------------------------------------------------------------------------------------------
def orden(*args) -> tuple:
    """La orden en este proceso: (código, salida estándar)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        rc = OR.main([str(a) for a in args])
    return rc, buf.getvalue()


def proceso(*args, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """La orden como proceso aparte: python -m talos_trabajadores.puerta …"""
    env = {**os.environ, "PYTHONPATH": str(RAIZ / "workers") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    return subprocess.run([sys.executable, "-m", "talos_trabajadores.puerta", *map(str, args)], capture_output=True,
                          text=True, cwd=str(cwd or RAIZ), env=env, timeout=600)


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="puerta_")
        self.t = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def guardado(self, r: dict, nombre: str = "rec") -> Path:
        """Guarda el recibo en t/nombre/ (rutas relativas a t) y devuelve la ruta de fine_gcode.json."""
        return PU.guardar(r, self.t / nombre, base=self.t, reloj=reloj)

    def mirar(self, tmf, *extra, salida="s", aceptados="a.json", json_=True) -> tuple:
        """La orden mirar con base t, salida t/output y aceptados t/aceptados. → (código, salida, JSON o None)."""
        rc, out = orden("inspect", "--3mf", tmf, "--output", self.t / salida, "--accepted", self.t / aceptados,
                        "--base", self.t, *(["--json"] if json_ else []), *extra)
        return rc, out, (json.loads(out) if json_ else None)

    def aceptar(self, ident, rec, motivo="sabido", aceptados="a.json") -> tuple:
        return orden("accept", ident, "--receipt", rec, "--accepted", self.t / aceptados, "--reason", motivo,
                     "--base", self.t)

    def resumen(self, rec, *extra, aceptados: str | None = "a.json") -> tuple:
        rc, out = orden("summary", rec, *(["--accepted", self.t / aceptados] if aceptados else []), "--base", self.t,
                        "--json", *extra)
        return rc, json.loads(out)
