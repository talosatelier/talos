"""Lo común de las pruebas del análisis del G-code: un 3MF laminado sintético hecho aquí (mallas de partes, ajustes del
modelo y un G-code corto escrito a mano con la forma del de Bambu Studio 02.08), los cubos y loops de cordón con los
que se escribe, y el laminado de verdad de las probetas con el proyecto neutro (solo con BAMBU_APPIMAGE)."""

from __future__ import annotations

import hashlib
import importlib
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from probetas import _malla  # noqa: E402


def falta_para_cortar() -> list:
    """Bibliotecas que trimesh necesita para cortar la malla por capas (Path2D.polygons_full) y no están."""
    faltan = []
    for m in ("networkx", "rtree"):
        try:
            importlib.import_module(m)
        except Exception:  # noqa: BLE001 — rtree lanza OSError si no encuentra su biblioteca nativa
            faltan.append(m)
    return faltan


requiere_corte = unittest.skipIf(
    bool(falta_para_cortar()),
    f"faltan {', '.join(falta_para_cortar())}: trimesh los usa para cortar la malla por capas; están en "
    "trabajadores/pyproject.toml, así que el entorno no está al día (trabajadores/probar.sh lo rehace)")


def appimage() -> str | None:
    ruta = os.environ.get("BAMBU_APPIMAGE")
    if ruta and Path(ruta).is_file() and os.access(ruta, os.X_OK):
        return ruta
    return None


requiere_bambu = unittest.skipUnless(appimage(), "falta la variable BAMBU_APPIMAGE con la ruta del AppImage de Bambu "
                                                 "Studio")

# ------------------------------------------------------------------------------------------------------------------
# 3MF laminado sintético
# ------------------------------------------------------------------------------------------------------------------
CABECERA = {
    "nozzle_diameter": "0.4", "layer_height": "0.2", "initial_layer_print_height": "0.2", "line_width": "0.42",
    "outer_wall_line_width": "0.42", "inner_wall_line_width": "0.45", "min_bead_width": "85%", "resolution": "0.012",
    "elefant_foot_compensation": "0", "elefant_foot_compensation_layers": "1", "xy_contour_compensation": "0",
    "xy_hole_compensation": "0", "slice_closing_radius": "0.049", "use_relative_e_distances": "1",
    "wall_loops": "2", "wall_generator": "classic", "extruder_offset": "0x0", "printer_model": "Impresora de prueba",
    "print_settings_id": "proceso de prueba", "filament_settings_id": "filamento de prueba",
}


def caja(x0: float, y0: float, x1: float, y1: float, alto: float, z0: float = 0.0):
    from shapely.geometry import box
    return _malla.extruir(box(x0, y0, x1, y1), alto, z0)


def stl(ruta: Path, malla) -> Path:
    return _malla.escribir_stl(malla, ruta)


def _rect(x0, y0, x1, y1, d):
    return [(x0 + d, y0 + d), (x1 - d, y0 + d), (x1 - d, y1 - d), (x0 + d, y1 - d), (x0 + d, y0 + d)]


def loop(x0: float, y0: float, x1: float, y1: float, ancho: float = 0.42, tipo: str = "Outer wall") -> list:
    """Líneas de G-code de un perímetro rectangular de `ancho` pegado por dentro al contorno (x0, y0)–(x1, y1)."""
    pts = _rect(x0, y0, x1, y1, ancho / 2)
    out = [f"; FEATURE: {tipo}", f"; LINE_WIDTH: {ancho}", f"G1 X{pts[0][0]:.3f} Y{pts[0][1]:.3f} F30000"]
    out += [f"G1 X{x:.3f} Y{y:.3f} E0.05 F3000" for x, y in pts[1:]]
    return out


def macizo(x0: float, y0: float, x1: float, y1: float, tipo: str = "Internal solid infill", ancho: float = 0.42,
           dentro: float = 0.42) -> list:
    """Líneas de G-code de un relleno macizo en zigzag (líneas en x separadas `ancho`) dentro del rectángulo,
    a `dentro` de su borde (por dentro del perímetro de `loop`): como la tapa, el suelo o el relleno macizo de Bambu
    Studio (C7: una pieza sin ellos no es la del CAD)."""
    out = [f"; FEATURE: {tipo}", f"; LINE_WIDTH: {ancho}"]
    y, k = y0 + dentro + ancho / 2, 0
    out.append(f"G1 X{x0 + dentro:.3f} Y{y:.3f} F30000")
    while y <= y1 - dentro - ancho / 2 + 1e-9:
        xa, xb = (x0 + dentro, x1 - dentro) if k % 2 == 0 else (x1 - dentro, x0 + dentro)
        out += [f"G1 X{xa:.3f} Y{y:.3f} E0.02", f"G1 X{xb:.3f} Y{y:.3f} E0.3"]
        y, k = y + ancho, k + 1
    return out


def tipo_macizo(n: int, capas: int) -> str:
    """El tipo de línea del relleno macizo de la capa n de `capas`: suelo, tapa o relleno macizo."""
    return "Bottom surface" if n == 1 else "Top surface" if n == capas else "Internal solid infill"


def gcode(capas: list, cabecera: dict | None = None, alto: float = 0.2, quitar=(), total: int | None = None,
          antes: tuple = ("M83",)) -> str:
    """G-code con la forma del de Bambu Studio: cabecera, bloque de ajustes y por capa «; CHANGE_LAYER», «; Z_HEIGHT:»,
    «; LAYER_HEIGHT:» y sus líneas (`capas`: lista de listas de líneas, una por capa)."""
    cab = {**CABECERA, **(cabecera or {})}
    g = ["; HEADER_BLOCK_START", "; BambuStudio 02.08.02.61", f"; total layer number: {total or len(capas)}",
         "; HEADER_BLOCK_END", "", "; CONFIG_BLOCK_START"]
    g += [f"; {k} = {v}" for k, v in sorted(cab.items()) if k not in quitar]
    g += ["; CONFIG_BLOCK_END", *antes]
    for i, lineas in enumerate(capas):
        g += ["; CHANGE_LAYER", f"; Z_HEIGHT: {(i + 1) * alto:.2f}", f"; LAYER_HEIGHT: {alto}", *lineas]
    return "\n".join(g) + "\n"


def tmf(destino: Path, objetos: list, g: str | None, quitar=(), extra: dict | None = None,
        perfil_capas: str | None = None) -> Path:
    """3MF laminado sintético. `objetos`: [{"partes": [(nombre, malla en la cama)], "etiqueta": identify_id,
    "altura_capa": None o valor del objeto, "ajustes": {clave: valor} del objeto, "ajustes_parte": {clave: valor} de
    cada parte}]. `g`: el G-code (None = sin laminar)."""
    recursos, items, ms, oid = [], [], ["<?xml version=\"1.0\" encoding=\"UTF-8\"?>", "<config>"], 1
    plate = ["  <plate>", '    <metadata key="plater_id" value="1"/>']
    for o in objetos:
        ids = []
        for nombre, (v, f) in o["partes"]:
            recursos.append(f'  <object id="{oid}" type="model"><mesh><vertices>' +
                            "".join(f'<vertex x="{float(x)!r}" y="{float(y)!r}" z="{float(z)!r}"/>' for x, y, z in v) +
                            "</vertices><triangles>" +
                            "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f) +
                            "</triangles></mesh></object>")
            ids.append((oid, nombre))
            oid += 1
        contenedor = oid
        oid += 1
        recursos.append(f'  <object id="{contenedor}" type="model"><components>' +
                        "".join(f'<component objectid="{i}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>' for i, _ in ids) +
                        "</components></object>")
        items.append(f'  <item objectid="{contenedor}" transform="1 0 0 0 1 0 0 0 1 0 0 0" printable="1"/>')
        ms.append(f'  <object id="{contenedor}">')
        ms.append(f'    <metadata key="name" value="objeto{contenedor}"/>')
        if o.get("altura_capa") is not None:
            ms.append(f'    <metadata key="layer_height" value="{o["altura_capa"]}"/>')
        ms += [f'    <metadata key="{k}" value="{v}"/>' for k, v in (o.get("ajustes") or {}).items()]
        for i, nombre in ids:
            ms.append(f'    <part id="{i}" subtype="normal_part"><metadata key="name" value="{nombre}"/>' +
                      "".join(f'<metadata key="{k}" value="{v}"/>' for k, v in (o.get("ajustes_parte") or {}).items())
                      + "</part>")
        ms.append("  </object>")
        plate += ["    <model_instance>", f'      <metadata key="object_id" value="{contenedor}"/>',
                  '      <metadata key="instance_id" value="0"/>',
                  f'      <metadata key="identify_id" value="{o.get("etiqueta", 100 + contenedor)}"/>',
                  "    </model_instance>"]
    ms += plate + ["  </plate>", "</config>"]
    modelo = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
              'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n <resources>\n' +
              "\n".join(recursos) + "\n </resources>\n <build>\n" + "\n".join(items) + "\n </build>\n</model>\n")
    datos = {"3D/3dmodel.model": modelo, "Metadata/model_settings.config": "\n".join(ms) + "\n"}
    if g is not None:
        datos["Metadata/plate_1.gcode"] = g
        datos["Metadata/plate_1.gcode.md5"] = hashlib.md5(g.encode()).hexdigest().upper()
    if perfil_capas is not None:
        datos["Metadata/layer_heights_profile.txt"] = perfil_capas
    datos.update(extra or {})
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in datos.items():
            if n not in quitar:
                z.writestr(n, d)
    return destino


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="gcode_fino_")
        self.t = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def cubo(self, capas: int = 3, lineas_capa=None, cabecera: dict | None = None, nombre: str = "cubo",
             **kw) -> tuple:
        """Cubo de 10 × 10 × (0,2 · capas) en (100…110, 100…110) de la cama, con un perímetro exterior por capa
        (o `lineas_capa(n)`), y su STL en el marco de la pieza (0…10). → (3MF, STL)."""
        alto = 0.2 * capas
        lineas = [lineas_capa(n) if lineas_capa else loop(100, 100, 110, 110) for n in range(1, capas + 1)]
        f = tmf(self.t / f"{nombre}.3mf", [{"partes": [(nombre, caja(100, 100, 110, 110, alto))]}],
                gcode(lineas, cabecera, **kw))
        return f, stl(self.t / f"{nombre}.stl", caja(0, 0, 10, 10, alto))


# ------------------------------------------------------------------------------------------------------------------
# Laminado de verdad
# ------------------------------------------------------------------------------------------------------------------
# Ajustes geométricos de los que dependen las afirmaciones: se fijan al laminar (los perfiles de serie pueden cambiar
# con la versión del programa). extruder_offset queda el de serie (X1C: 0x2): el análisis lo suma al G-code.
FIJOS = {"layer_height": "0.2", "initial_layer_print_height": "0.2", "wall_loops": "2", "line_width": "0.42",
         "outer_wall_line_width": "0.42", "inner_wall_line_width": "0.45", "min_bead_width": "85%",
         "elefant_foot_compensation": "0.15", "wall_generator": "classic", "sparse_infill_density": "15%",
         "enable_support": "0"}
ARACHNE_PIE0 = {"wall_generator": "arachne", "elefant_foot_compensation": "0"}


class ConLaminado(unittest.TestCase):
    """Proyecto neutro y laminados de la clase en una carpeta temporal (cada laminado, una vez por clase)."""

    @classmethod
    def setUpClass(cls):
        from probetas import proyecto_neutro

        cls._tmp = tempfile.TemporaryDirectory(prefix="gcode_fino_real_")
        cls.tmp = Path(cls._tmp.name)
        cls.neutro = cls.tmp / "neutro.3mf"
        cls.info_neutro = proyecto_neutro.generar(appimage(), cls.neutro, trabajo=str(cls.tmp / "trabajo_neutro"))
        cls._laminados = {}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @classmethod
    def laminar(cls, probetas: tuple, cambios: dict | None = None, proyecto: Path | None = None, fijos: bool = True,
                **opciones) -> dict:
        """Lamina las probetas (nombres de probetas/, o (nombre, opciones)) juntas como partes de un objeto, con FIJOS
        (salvo fijos=False) y `cambios`, en `proyecto` (por defecto, el neutro de la clase). → {3mf, stl: [rutas],
        carpeta, resultado del laminado}."""
        from talos_trabajadores.laminado import laminar_proyecto

        proyecto = Path(proyecto or cls.neutro)
        clave = repr((probetas, sorted((cambios or {}).items()), str(proyecto), fijos, sorted(opciones.items())))
        if clave not in cls._laminados:
            d = cls.tmp / f"l{len(cls._laminados)}"
            (d / "stl").mkdir(parents=True)
            stls = []
            for p in probetas:
                nombre, op = (p, {}) if isinstance(p, str) else p
                stls += importlib.import_module(f"probetas.{nombre}").generar(d / "stl", **op)
            r = laminar_proyecto(proyecto, d / "laminado.3mf", d, {**(FIJOS if fijos else {}), **(cambios or {})}, stls,
                                 appimage=appimage(), tiempo_max=300)
            cls._laminados[clave] = {"3mf": d / "laminado.3mf", "stl": stls, "carpeta": d, "laminado": r}
        return cls._laminados[clave]


def de(res: dict, regla: str, pieza: str) -> list:
    return [h for h in res["comprobaciones"][regla]["hallazgos"] if h["pieza"] == pieza]


def capas_con(res: dict, regla: str, pieza: str) -> set:
    return {h["capa"] for h in de(res, regla, pieza)}


def rutas_absolutas(obj, prefijos: tuple) -> list:
    """Textos del recibo que llevan alguno de los prefijos (rutas del equipo)."""
    out = []
    if isinstance(obj, dict):
        for v in obj.values():
            out += rutas_absolutas(v, prefijos)
    elif isinstance(obj, list):
        for v in obj:
            out += rutas_absolutas(v, prefijos)
    elif isinstance(obj, str) and any(p in obj for p in prefijos):
        out.append(obj)
    return out
