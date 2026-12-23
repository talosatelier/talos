"""Leer y escribir el proyecto 3MF de Bambu Studio: sus ajustes, los que pone su objeto o su placa, los cambios
`clave=valor`, y la copia con las piezas STL metidas como partes de su único objeto, en el sitio de ese objeto."""

from __future__ import annotations

import html
import json
import re
import shutil
import zipfile
import zlib
from pathlib import Path

from .ajustes import numeros
from .errores import AjusteDesconocido, CambioInvalido, FormatoNoAdmitido, PiezaNoApoya, PiezaNoCabe, \
    ProyectoInvalido, ProyectoNoAdmitido

AJUSTES = "Metadata/project_settings.config"
MODEL_SETTINGS = "Metadata/model_settings.config"
MODELO = "3D/3dmodel.model"
PERFIL_CAPAS = "Metadata/layer_heights_profile.txt"
_ERRORES_ZIP = (zipfile.BadZipFile, zlib.error, EOFError, OSError)
_META = re.compile(r'<metadata key="([^"]+)" value="([^"]*)"\s*/>')
_CABECERA_OBJETO = r"<object [^>]*>(.*?)(?=<part |</object>)"      # metadatos del objeto, antes de sus partes
_PLACA = r"<plate>(.*?)</plate>"
TOL_CAMA = 0.01          # mm: holgura numérica al comparar la caja de las piezas con la cama
# y con z = 0 (que apoyen). Medido el 29-11-2026: las probetas de hoy tienen el z mínimo en 0,0 exacto; un STL girado y
# trasladado y guardado en float32 (trimesh), en |z| < 1e-30; el redondeo de float32 a 256 mm es de 3e-5 mm (300 veces
# menos); Bambu Studio 02.08.02.61 lamina el cubo de 20 × 20 × 4 con el z mínimo en ±0,005, ±0,01 y ±0,02 igual que en
# 0 (20 capas, 1,53 g): esa holgura no cambia lo que se imprime.
TOL_TRANSFORMACION = 1e-6  # parte lineal de una transformación del proyecto frente a la identidad. Medido el
# 29-11-2026: Bambu Studio 02.08.02.61 escribe la identidad con ceros y unos exactos («1 0 0 0 1 0 0 0 1 …» en el
# <item> y los <component> del neutro y de sus 3MF laminados; «1 0 0 x 0 1 0 y 0 0 1 z 0 0 0 1» en `matrix`); una
# escala de 1 ± 1e-6 mueve un punto a 256 mm de la cama 0,26 µm (40 veces menos que TOL_CAMA).
TOPE_VALOR_CAMBIO = 1000   # caracteres de cada valor de `cambios` (una lista, con sus valores unidos por «,»)
TOPE_LISTA_CAMBIO = 64     # valores de una lista de `cambios`. Con 1,1 MB de texto el recibo no cabía en 1 MiB y con
# una lista de 50 000 Bambu Studio 02.08.02.61 moría con SIGSEGV (revisión del 29-11-2026). En el proyecto neutro la
# lista más larga tiene 16 valores (flush_volumes_matrix) y solo pasan de 1000 caracteres los G-code de la impresora
# (machine_start_gcode 20 669, change_filament_gcode 5509, machine_end_gcode 2140): esos no se cambian enteros.
# Claves de la impresora del proyecto que `cambios` de se_imprime no admite (aplicar_cambios con `fijas`): cambian la
# máquina para la que se lamina, y el análisis saca de ellas la cama y umbrales (boquilla, desplazamiento del extrusor).
# Medido el 29-11-2026: Bambu Studio 02.08.02.61 acepta nozzle_diameter 0.2 en la X1C de 0,4 y lamina para 0,2. De lo
# que el análisis lee de la cabecera, son de la impresora (perfiles de serie de máquina X1C y H2D) printer_model,
# printer_settings_id, printer_variant, nozzle_diameter y extruder_offset: ninguna más.
CLAVES_DE_MAQUINA = frozenset({
    "nozzle_diameter", "printable_area", "printable_height", "extruder_offset", "bed_exclude_area",
    "extruder_printable_area", "extruder_printable_height", "printer_model", "printer_variant", "printer_settings_id",
    "nozzle_type", "nozzle_volume_type"})


def ajustes_proyecto(proyecto: Path) -> dict:
    """project_settings.config del 3MF de proyecto: {clave: texto o lista de textos}."""
    proyecto = Path(proyecto)
    if not proyecto.is_file():
        raise ProyectoInvalido(f"the project {proyecto.name} does not exist")
    try:
        with zipfile.ZipFile(proyecto) as z:
            if AJUSTES not in z.namelist():
                raise ProyectoInvalido(f"{proyecto.name} is not a Bambu Studio project: {AJUSTES} is missing")
            cfg = json.loads(z.read(AJUSTES))
    except _ERRORES_ZIP as e:
        raise ProyectoInvalido(f"{proyecto.name} is damaged or truncated: it does not open as a 3MF ({e})") from e
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ProyectoInvalido(f"{proyecto.name}: {AJUSTES} is not JSON ({e})") from e
    if not isinstance(cfg, dict):
        raise ProyectoInvalido(f"{proyecto.name}: {AJUSTES} is not a dictionary of settings")
    return cfg


def ajustes_objeto_proyecto(proyecto: Path, cfg: dict | None = None) -> dict:
    """Ajustes que el objeto del proyecto (<object> de Metadata/model_settings.config) y su placa (<plate>) ponen por
    encima de los globales de project_settings.config (en Bambu Studio: clic derecho en el objeto → añadir ajuste).
    {"objeto": {clave: valor}, "placa": {clave: valor}} con las claves que también son ajustes globales (esas anulan
    al global para la pieza); "objeto_otros": los demás metadatos del objeto salvo el nombre (p. ej. `extruder`).
    ProyectoNoAdmitido si el proyecto tiene más de un objeto o de un <item>: la pieza se mete en EL objeto."""
    proyecto = Path(proyecto)
    cfg = cfg if cfg is not None else ajustes_proyecto(proyecto)
    try:
        with zipfile.ZipFile(proyecto) as z:
            modelo = z.read(MODELO).decode(errors="replace")
            ms = z.read(MODEL_SETTINGS).decode(errors="replace") if MODEL_SETTINGS in z.namelist() else ""
    except KeyError as e:
        raise ProyectoInvalido(f"{proyecto.name} is not a Bambu Studio project: {e} is missing") from e
    except _ERRORES_ZIP as e:
        raise ProyectoInvalido(f"{proyecto.name} is damaged or truncated: it does not open as a 3MF ({e})") from e
    items, objetos = len(re.findall(r"<item\b", modelo)), len(re.findall(r"<object id=", ms))
    if items > 1 or objetos > 1:
        raise ProyectoNoAdmitido(f"{proyecto.name} has {items} <item> and {objetos} objects on the plate: not "
                                 "supported yet (the part is put into the only object of the project)")
    out = {"objeto": {}, "placa": {}, "objeto_otros": {}}
    m = re.search(_CABECERA_OBJETO, ms, re.S)
    for k, v in _META.findall(m.group(1) if m else ""):
        if k != "name":
            out["objeto" if k in cfg else "objeto_otros"][k] = html.unescape(v)
    m = re.search(_PLACA, ms, re.S)
    for k, v in _META.findall(re.sub(r"<model_instance>.*?</model_instance>", "", m.group(1), flags=re.S) if m else ""):
        if k in cfg:
            out["placa"][k] = html.unescape(v)
    return out


def cambiar_sobre_objeto(ms: str, cambios: dict | None) -> str:
    """model_settings.config con los `cambios` aplicados también donde el objeto o la placa anulan esa clave: si el
    objeto dice enable_support = 0, cambiar solo el global no cambia nada."""
    for patron in (_CABECERA_OBJETO, _PLACA):
        m = re.search(patron, ms, re.S)
        if not m:
            continue
        a, b = m.span(1)
        trozo = ms[a:b]
        for k, v in (cambios or {}).items():
            nuevo = html.escape(",".join(map(str, v)) if isinstance(v, list) else str(v), quote=True)
            trozo = re.sub(r'(<metadata key="' + re.escape(k) + r'" value=")[^"]*("\s*/>)',
                           lambda x: x.group(1) + nuevo + x.group(2), trozo)
        ms = ms[:a] + trozo + ms[b:]
    return ms


def _numero_o_si_no(v) -> bool:
    """¿Cada parte de `v` (un texto «a,b,…» o una lista) es un número o «true»/«false»?"""
    partes = v if isinstance(v, list) else str(v).split(",")
    return all(numeros(x) is not None or (isinstance(x, str) and x.strip() in ("true", "false")) for x in partes)


def aplicar_cambios(cfg: dict, cambios: dict | None, fijas=()) -> tuple:
    """(ajustes con los cambios, {clave: {"proyecto", "nuevo"}}). En una clave de lista, un texto «a,b,…» con tantos
    valores como la lista, o uno solo, que vale para todas sus posiciones (las variantes de boquilla). Una clave cuyo
    valor en el proyecto es un número (o lista de números, o porcentaje; también 0 o 1) no admite un valor que no es
    número ni «true»/«false»: CambioInvalido antes de lanzar Bambu Studio (con «abc» revienta, también en
    print_flow_ratio, que vale 1). Un valor de más de TOPE_VALOR_CAMBIO caracteres o una lista de más de
    TOPE_LISTA_CAMBIO: CambioInvalido. `fijas`: claves que no se cambian (CLAVES_DE_MAQUINA): CambioInvalido."""
    cambios = cambios or {}
    faltan = [k for k in cambios if k not in cfg]
    if faltan:
        raise AjusteDesconocido("key that is not in the project: " + ", ".join(faltan)
                                + " (Bambu Studio would ignore it and the slicing would not be the one requested)")
    for k, v in cambios.items():
        texto = ",".join(map(str, v)) if isinstance(v, list) else str(v)
        if isinstance(v, list) and len(v) > TOPE_LISTA_CAMBIO:
            raise CambioInvalido(f"{k}: a list of {len(v)} values (at most {TOPE_LISTA_CAMBIO})")
        if len(texto) > TOPE_VALOR_CAMBIO:
            raise CambioInvalido(f"{k}: a value of {len(texto)} characters (at most {TOPE_VALOR_CAMBIO})")
        if k in fijas:
            raise CambioInvalido(f"{k} is a setting of the project's printer: it cannot be changed from the request")
    nuevo, detalle = dict(cfg), {}
    for k, v in cambios.items():
        antes = cfg[k]
        if numeros(antes) is not None and not _numero_o_si_no(v):
            raise CambioInvalido(f"{k}: “{v}” is not a number and in the project it is {antes}")
        if isinstance(antes, list) and not isinstance(v, list):
            partes = str(v).split(",")
            if len(partes) == 1:
                partes = partes * len(antes)
            elif len(partes) != len(antes):
                raise CambioInvalido(f"{k}: {len(partes)} values for a list of {len(antes)} in the project")
            v = partes
        nuevo[k] = v
        detalle[k] = {"proyecto": antes, "nuevo": v}
    return nuevo, detalle


# ------------------------------------------------------------------------------------------------------------------
# Colocación de las piezas
# ------------------------------------------------------------------------------------------------------------------
def leer_malla(stl: Path) -> tuple:
    """(vértices, caras) del STL. FormatoNoAdmitido si no es un STL que se pueda leer como una malla."""
    import numpy as np
    import trimesh

    stl = Path(stl)
    if stl.suffix.lower() != ".stl":
        raise FormatoNoAdmitido(f"the part {stl.name} is not an STL")
    try:
        m = trimesh.load(str(stl), file_type="stl", force="mesh", process=True)
        v, f = np.asarray(m.vertices, float), np.asarray(m.faces, int)
    except Exception as e:                       # trimesh no tiene una excepción propia para un STL roto
        raise FormatoNoAdmitido(f"the part {stl.name} cannot be read as an STL ({type(e).__name__}: {e})") from e
    if len(v) == 0 or len(f) == 0:
        raise FormatoNoAdmitido(f"the part {stl.name} has no triangles")
    return v, f


def _transformacion(texto: str, n: int, donde: str, nombre: str) -> "np.ndarray":
    """Matriz 4 × 4 de una transformación del proyecto: n = 12 números (3MF: la parte lineal por columnas y la
    traslación) o 16 (`matrix` de model_settings.config, por filas). ProyectoInvalido si no son n números finitos."""
    import numpy as np

    try:
        v = np.array([float(x) for x in texto.split()])
    except ValueError:
        v = None
    if v is None or len(v) != n or not np.isfinite(v).all():
        raise ProyectoInvalido(f"{nombre}: the transform of {donde} cannot be understood (“{texto[:120]}”: {n} "
                               "numbers are needed)")
    if n == 16:
        return v.reshape(4, 4)
    a = np.eye(4)
    a[:3, :3], a[:3, 3] = v[:9].reshape(3, 3).T, v[9:]
    return a


def _solo_traslacion(a: "np.ndarray", texto: str, donde: str, nombre: str):
    """ProyectoNoAdmitido si la transformación `a` no es una traslación pura (± TOL_TRANSFORMACION): las piezas se
    meten donde está el objeto del proyecto solo trasladadas, así que un objeto escalado, girado o en espejo no
    se imprimiría como ellas."""
    import numpy as np

    lineal = a[:3, :3]
    if np.abs(lineal - np.eye(3)).max() <= TOL_TRANSFORMACION and \
            np.abs(a[3] - [0, 0, 0, 1]).max() <= TOL_TRANSFORMACION:
        return
    u, s, vt = np.linalg.svd(lineal)
    que = ["scaled"] if np.abs(s - 1).max() > TOL_TRANSFORMACION else []
    if np.linalg.det(lineal) < 0:
        que.append("mirrored")
    elif np.abs(u @ vt - np.eye(3)).max() > TOL_TRANSFORMACION:
        que.append("rotated")
    raise ProyectoNoAdmitido(f"{nombre}: the object of the project is {' and '.join(que) or 'deformed'} ({donde}: "
                             f"“{texto[:120]}”); not supported (the parts are put where its object is, only moved: "
                             "in Bambu Studio, leave the object without rotating, scaling or flipping it)")


def _transformaciones(z: zipfile.ZipFile, nombre: str):
    """Toda transformación del proyecto que dice dónde y cómo queda su objeto tiene que ser una traslación pura
    (_solo_traslacion): el transform de cada <item> y <component> de los modelos 3D/*.model y la `matrix` de cada
    objeto y parte de model_settings.config. La de <assemble> (vista de montaje) no: no se lamina y la copia con las
    piezas la quita."""
    for n in z.namelist():
        if n.startswith("3D/") and n.endswith(".model"):
            texto = z.read(n).decode(errors="replace")
            for etiqueta, atributos in re.findall(r"<(item|component)\b([^>]*)>", texto):
                t = re.search(r'\btransform="([^"]*)"', atributos)
                if t:
                    donde = f"the <{etiqueta}> of {n}"
                    _solo_traslacion(_transformacion(t.group(1), 12, donde, nombre), t.group(1), donde, nombre)
    if MODEL_SETTINGS in z.namelist():
        ms = re.sub(r"<assemble>.*?</assemble>", "", z.read(MODEL_SETTINGS).decode(errors="replace"), flags=re.S)
        for t in re.findall(r'<metadata key="matrix" value="([^"]*)"', ms):
            donde = f"a matrix of {MODEL_SETTINGS}"
            _solo_traslacion(_transformacion(t, 16, donde, nombre), t, donde, nombre)


def _colocacion(z: zipfile.ZipFile, nombre: str) -> tuple:
    """(texto de 3dmodel.model, traslación del <item>, ruta del fichero del objeto, {objectid: traslación}).
    ProyectoNoAdmitido si alguna transformación del proyecto no es una traslación pura (_transformaciones)."""
    try:
        m = z.read(MODELO).decode()
        item_t = re.search(r'<item [^>]*transform="([^"]+)"', m).group(1)
        ruta_obj = re.search(r'p:path="([^"]+)"', m).group(1)
        comps_t = re.findall(r'<component [^>]*objectid="(\d+)"[^>]*transform="([^"]+)"', m)
    except (AttributeError, KeyError) as e:
        raise ProyectoNoAdmitido(f"{nombre}: the object is not made of components with their placement (<item> and "
                                 "<component> with transform): not supported yet") from e
    _transformaciones(z, nombre)
    item = _transformacion(item_t, 12, f"the <item> of {MODELO}", nombre)[:3, 3]
    comps = {k: _transformacion(t, 12, f"a <component> of {MODELO}", nombre)[:3, 3] for k, t in comps_t}
    return m, item, ruta_obj, comps


def minimo_objeto_proyecto(plantilla: Path) -> "np.ndarray":
    """Mínimo (x, y, z) de las mallas del objeto del proyecto en su cama (solo numpy: no hace falta trimesh)."""
    import numpy as np

    plantilla = Path(plantilla)
    with zipfile.ZipFile(plantilla) as z:
        _m, item, ruta_obj, comps = _colocacion(z, plantilla.name)
        try:
            o = z.read(ruta_obj.lstrip("/")).decode()
        except KeyError as e:
            raise ProyectoInvalido(f"{plantilla.name}: {ruta_obj}, the mesh of its object, is missing") from e
    mins = []
    for ob in re.split(r"<object ", o)[1:]:
        oid = re.match(r'id="(\d+)"', ob).group(1)
        vs = np.array([[float(a) for a in v] for v in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', ob)])
        if oid not in comps or len(vs) == 0:
            raise ProyectoInvalido(f"{plantilla.name}: the mesh {oid} of {ruta_obj} has no component or no vertices")
        mins.append((vs + comps[oid] + item).min(axis=0))
    if not mins:
        raise ProyectoInvalido(f"{plantilla.name}: {ruta_obj} has no mesh")
    return np.min(mins, axis=0)


def desplazamiento_plantilla(plantilla: Path, stls: list) -> "np.ndarray":
    """Dónde está el objeto del proyecto en su cama: mínimo (x, y) de las mallas del proyecto menos el de las piezas
    (el mínimo de todas)."""
    import numpy as np

    v = np.vstack([leer_malla(s)[0] for s in stls])
    return np.r_[minimo_objeto_proyecto(plantilla)[:2] - v.min(axis=0)[:2], 0.0]


def volumen_util(maquina: dict) -> dict:
    """Volumen de impresión de la máquina leído de los ajustes: área de cama, área por extrusor, alturas."""
    def poligono(txt):
        pts = [tuple(float(c) for c in q.split("x")) for q in (txt.split(",") if isinstance(txt, str) else txt)]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        return [min(xs), max(xs), min(ys), max(ys)]
    area = poligono(maquina["printable_area"])
    por_ext = [poligono(a) for a in maquina.get("extruder_printable_area", [])]
    alto = float(maquina["printable_height"])
    alto_ext = [float(a) for a in maquina.get("extruder_printable_height", [])]
    excluida = maquina.get("bed_exclude_area", [])
    return {"cama_xy": area, "extrusores_xy": por_ext, "alto": alto, "alto_extrusores": alto_ext,
            "excluida": excluida}


def caja_en_cama(cfg: dict, piezas: list, desplaza) -> list:
    """Caja [[x0, y0, z0], [x1, y1, z1]] de las piezas (`[(nombre, stl)]`) en la cama + `desplaza`; PiezaNoCabe si se
    sale de printable_area o pasa de printable_height del proyecto (el volumen de toda la cama: el área de cada
    extrusor no se mira aquí); PiezaNoApoya si el punto más bajo del conjunto no está en z = 0 (± TOL_CAMA): no se
    recoloca."""
    import numpy as np

    v = np.vstack([leer_malla(s)[0] for _, s in piezas]) + np.asarray(desplaza, float)
    lo, hi = v.min(axis=0), v.max(axis=0)
    try:
        vol = volumen_util(cfg)
    except (KeyError, ValueError, TypeError, IndexError) as e:
        raise ProyectoInvalido(f"the project does not have a readable bed (printable_area, printable_height): {e}") from e
    cx0, cx1, cy0, cy1 = vol["cama_xy"]
    fuera = []
    if lo[0] < cx0 - TOL_CAMA or hi[0] > cx1 + TOL_CAMA:
        fuera.append(f"x {lo[0]:.1f}…{hi[0]:.1f} mm (bed {cx0:g}…{cx1:g})")
    if lo[1] < cy0 - TOL_CAMA or hi[1] > cy1 + TOL_CAMA:
        fuera.append(f"y {lo[1]:.1f}…{hi[1]:.1f} mm (bed {cy0:g}…{cy1:g})")
    if hi[2] > vol["alto"] + TOL_CAMA:
        fuera.append(f"height {hi[2]:.1f} mm (maximum {vol['alto']:g})")
    if fuera:
        raise PiezaNoCabe(", ".join(n for n, _ in piezas) + " does not fit on the bed of the project placed where its "
                          "object is (it is not moved): " + "; ".join(fuera))
    if abs(lo[2]) > TOL_CAMA:
        z = f"{lo[2]:.2f}".replace("-", "−")
        raise PiezaNoApoya(", ".join(n for n, _ in piezas) + " does not rest on the bed of the project placed where its "
                           f"object is (it is not moved): the lowest point is at z = {z} mm and the bed at z = 0 ("
                           + ("sunk: only what is above would be sliced" if lo[2] < 0 else "floating") + ")")
    return [lo.round(4).tolist(), hi.round(4).tolist()]


# ------------------------------------------------------------------------------------------------------------------
# Escribir la entrada de Bambu Studio
# ------------------------------------------------------------------------------------------------------------------
def proyecto_con_piezas(plantilla: Path, piezas: list, destino: Path, desplaza, cambios: dict | None = None,
                        sin_perfil_capas: bool = False) -> Path:
    """Copia del proyecto (sus ajustes de proceso, impresora, filamento y placa) con su único objeto cambiado por
    `piezas` = [(nombre, stl)] como partes, cada una en su sitio de la placa + `desplaza`. `cambios` = claves de
    project_settings.config que se cambian (aplicar_cambios); `sin_perfil_capas` quita su perfil de altura de capa
    variable."""
    import numpy as np

    plantilla = Path(plantilla)
    with zipfile.ZipFile(plantilla) as z:
        m, item, ruta_obj, _comps = _colocacion(z, plantilla.name)
        if MODEL_SETTINGS not in z.namelist():
            raise ProyectoNoAdmitido(f"{plantilla.name}: {MODEL_SETTINGS}, where the pieces of the object go, is "
                                     "missing")
        objs, comps, prts = [], [], []
        for k, (nombre, stl) in enumerate(piezas, 1):
            v, f = leer_malla(stl)
            v = v + np.asarray(desplaza, float) - item
            c = (v.min(axis=0) + v.max(axis=0)) / 2
            loc = v - c
            vt = "".join(f'<vertex x="{a:.6f}" y="{b:.6f}" z="{d:.6f}"/>' for a, b, d in loc)
            tr = "".join(f'<triangle v1="{a}" v2="{b}" v3="{d}"/>' for a, b, d in f)
            objs.append(f'<object id="{k}" type="model"><mesh><vertices>{vt}</vertices><triangles>{tr}</triangles>'
                        f'</mesh></object>')
            t = f"1 0 0 0 1 0 0 0 1 {c[0]:.6f} {c[1]:.6f} {c[2]:.6f}"
            comps.append(f'<component p:path="{ruta_obj}" objectid="{k}" transform="{t}"/>')
            prts.append(f'<part id="{k}" subtype="normal_part">'
                        f'<metadata key="name" value="{html.escape(str(nombre), quote=True)}"/>'
                        f'<metadata key="matrix" value="1 0 0 {c[0]:.6f} 0 1 0 {c[1]:.6f} 0 0 1 {c[2]:.6f} 0 0 0 1"/>'
                        f'<mesh_stat face_count="{len(f)}" edges_fixed="0" degenerate_facets="0" facets_removed="0" '
                        f'facets_reversed="0" backwards_edges="0"/></part>')
        try:
            cab = re.match(r"(.*?<resources>)", z.read(ruta_obj.lstrip("/")).decode(), re.S).group(1)
        except (KeyError, AttributeError) as e:
            raise ProyectoInvalido(f"{plantilla.name}: {ruta_obj}, the mesh of its object, cannot be read") from e
        obj_xml = cab + "".join(objs) + "</resources><build/></model>"
        m2 = re.sub(r"<components>.*?</components>", "<components>" + "".join(comps) + "</components>", m, flags=re.S)
        ms = z.read(MODEL_SETTINGS).decode()
        ms = re.sub(r'(<object id="[^"]+">.*?)<part .*</part>(\s*</object>)',
                    lambda mm: mm.group(1) + "".join(prts) + mm.group(2), ms, count=1, flags=re.S)
        ms = re.sub(r'<metadata face_count="\d+"/>',
                    f'<metadata face_count="{sum(o.count("<triangle ") for o in objs)}"/>', ms)
        ms = re.sub(r"<assemble>.*?</assemble>", "", ms, flags=re.S)
        ms = cambiar_sobre_objeto(ms, cambios)
        cfg, _ = aplicar_cambios(json.loads(z.read(AJUSTES)), cambios)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as out:
            for n in z.namelist():
                if n == ruta_obj.lstrip("/"):
                    out.writestr(n, obj_xml)
                elif n == MODELO:
                    out.writestr(n, m2)
                elif n == MODEL_SETTINGS:
                    out.writestr(n, ms)
                elif n == AJUSTES:
                    out.writestr(n, json.dumps(cfg, indent=4))
                elif n.endswith((".gcode", ".md5")) or (sin_perfil_capas and n == PERFIL_CAPAS):
                    continue
                else:
                    out.writestr(n, z.read(n))
    return destino


def copia_proyecto(proyecto: Path, destino: Path, cfg: dict | None, sin_perfil_capas: bool,
                   cambios: dict | None = None) -> Path:
    """El proyecto sin su G-code viejo (.gcode, .md5), con `cfg` como project_settings.config si no es None y los
    `cambios` también en las claves que anulan su objeto o su placa (model_settings.config); el resto, byte a byte."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(proyecto) as z, zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as out:
        for n in z.namelist():
            if n.endswith((".gcode", ".md5")) or (sin_perfil_capas and n == PERFIL_CAPAS):
                continue
            if n == AJUSTES and cfg is not None:
                out.writestr(n, json.dumps(cfg, indent=4))
            elif n == MODEL_SETTINGS and cambios:
                out.writestr(n, cambiar_sobre_objeto(z.read(n).decode(), cambios))
            else:
                with z.open(n) as a, out.open(n, "w") as b:
                    shutil.copyfileobj(a, b, 1 << 20)
    return destino
