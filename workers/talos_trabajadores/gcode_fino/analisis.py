"""El análisis entero: lectura, colocación de las piezas, umbrales, las seis comprobaciones capa a capa (en uno o
varios procesos) y el recibo."""

from __future__ import annotations

import os
import time
import traceback
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Polygon

from .. import __version__
from . import huella as HU
from . import proceso as PR
from . import tapas as TA
from .anchos import comprobar_anchos
from .capa import _E, _capa_tramos, _seccion_z
from .detalle import _con_cobertura, comprobar_detalle, comprobar_detalle_z
from .geometria import _solo_area, seccion
from .huecos import comprobar_huecos
from .lectura import NoEvaluable, ajustes_de_la_pieza, altos_por_capa, anotar_objetos, cabecera, capas_de_pieza, desplazamiento_extrusor, leer_capas, \
    leer_laminado, objetos_placa, sha256, tipos_con_extrusion, tramos as leer_tramos, validar_etiquetas
from .mallas import colocar, mallas_3mf, partes_en_el_aire, pieza_de_malla
from .metodo import ANGULO_CUNA, ANGULO_ENFRENTADO, ANGULO_OPUESTO, AREA_MIN, COBERTURA_CERCA, DEDUP_CRUCE, EPS_Z, \
    PASO_BORDE, REGLAS, SEP_OBJ, TOL_MALLA, TOL_VOLUMEN, VERSION_ORIGEN
from .paredes import comprobar_paredes
from .sobra import comprobar_sobra
from .umbrales import CLAVES_LEIDAS, misma_boquilla, umbrales

PAQUETE = Path(__file__).resolve().parent


# ==================================================================================================================
# Rutas del recibo (ninguna del equipo, D-020)
# ==================================================================================================================
def ruta_para_recibo(ruta, base: Path | None) -> str:
    """Relativa a `base` si cae dentro; si no (o sin base), solo el nombre del fichero."""
    ruta = Path(ruta)
    if base is not None:
        try:
            return Path(os.path.abspath(ruta)).relative_to(Path(os.path.abspath(base))).as_posix()
        except ValueError:
            pass
    return ruta.name


def _traza(e: BaseException, limit: int | None = None) -> str:
    """Traza de `e` con solo el nombre de cada fichero (la ruta entera es del equipo)."""
    te = traceback.TracebackException.from_exception(e, limit=limit)
    vistas, pila = set(), [te]
    while pila:
        t = pila.pop()
        if t is None or id(t) in vistas:
            continue
        vistas.add(id(t))
        for fs in t.stack:
            fs.filename = Path(fs.filename).name
        pila += [t.__cause__, t.__context__]
    return "".join(te.format())


def _sin_rutas(texto: str, cambios: list) -> str:
    """Cambia en `texto` las rutas del equipo conocidas (las de las entradas y la del paquete) por las del recibo."""
    for larga, corta in cambios:
        if larga:
            texto = texto.replace(larga, corta)
    return texto


# ==================================================================================================================
# Una capa (puede correr en un proceso hijo)
# ==================================================================================================================
def _una_capa(n: int) -> dict:
    capa = _E["layers"][n]
    _E["n_current"] = n
    res = {"n": n, "findings": {r: [] for r in REGLAS}, "seg": {r: 0.0 for r in REGLAS}, "errors": {},
           "cuts": {}, "extrusion": {}}
    _E["discards"] = {"gaps": 0, "walls": 0}
    _E["gap_discards"] = []
    t0 = time.time()
    piezas_capa = []
    for p in _E["parts"]:
        if not (p["zmin"] < capa["zmid"] < p["zmax"]):
            continue
        S = _seccion_z(p, capa["zmid"])
        if not S.is_empty:
            piezas_capa.append((p, S))
    S_all = _solo_area(shapely.union_all([S for _, S in piezas_capa])) if piezas_capa else Polygon()
    t_sec = time.time() - t0
    T, tipo, lin, arbol = _capa_tramos(n)
    for p, S in piezas_capa:
        if capa.get("without_gcode"):
            res["sections_without_gcode"] = {**res.get("sections_without_gcode", {}), p["name"]: 1}
            continue
        res["cuts"][p["name"]] = 1
        res["extrusion"][p["name"]] = int(len(arbol.query(S, predicate="intersects"))) if arbol is not None else 0
    for r in REGLAS:
        if r in _E["not_evaluated"]:
            continue
        t1 = time.time()
        try:
            if r == "walls":
                for p, S in piezas_capa:
                    res["findings"][r] += _con_cobertura(comprobar_paredes(capa, p, S), p, S)
            elif r == "detail":
                for p, S in piezas_capa:
                    res["findings"][r] += _con_cobertura(comprobar_detalle(capa, p, S), p, S)
            elif r == "gaps" and piezas_capa:
                res["findings"][r] += comprobar_huecos(capa, piezas_capa, S_all)
            elif r == "detail_z":
                for p, S in piezas_capa:
                    res["findings"][r] += comprobar_detalle_z(capa, p, S)
            elif r == "excess":
                otras = [_seccion_z(q, capa["zmid"]) for q in _E["others"]]
                S_cad = _solo_area(shapely.union_all([S_all, *otras])) if otras else S_all
                rr = _E["thresholds"]["min_gap"]["value"] / 2
                finos = (S_cad.buffer(rr, quad_segs=16).buffer(-rr, quad_segs=16).difference(S_cad)
                         if not S_cad.is_empty else Polygon())
                res["findings"][r] += comprobar_sobra(capa, piezas_capa, S_cad, finos)
            elif r == "widths":
                res["findings"][r] += comprobar_anchos(capa, piezas_capa, _E["boxes"])
        except Exception as e:  # noqa: BLE001 — una capa que no se pudo mirar se dice, no se calla
            res["errors"][r] = f"{type(e).__name__}: {e} | {_traza(e, limit=3)}"
        res["seg"][r] = time.time() - t1 + t_sec / len(REGLAS)
    res["discards"] = dict(_E["discards"])
    res["gap_discards"] = list(_E["gap_discards"])
    return res


# ==================================================================================================================
# Orquestación
# ==================================================================================================================
def _piezas(mallas: list, stls: list, solo_stl: bool, res: dict) -> tuple:
    """Todas las partes normales del 3MF: las que casan con un STL se miran contra él (un STL que casa con varias
    copias iguales, contra todas); las demás contra su propia malla del 3MF, salvo con solo_stl (entonces quedan sin
    mirar y el resultado es parcial). Devuelve (piezas, nombres de las partes sin mirar)."""
    arboles: dict = {}
    normales = [k for k, mk in enumerate(mallas) if mk["subtype"] == "normal_part" and len(mk["F"])]
    piezas, usadas = [], {}
    for s, e in zip(stls, res["inputs"]["stl"]):
        cs = colocar(Path(s), mallas, arboles, e["path"])
        for c in cs:
            # la parte tal como quedó en el 3MF laminado mide lo mismo que el STL: un STL que casa con la malla de la
            # parte en su marco y una transformación que escala o gira (p. ej. un objeto escalado en el proyecto) no
            # es lo que se imprime (no se fía de que el laminado haya rechazado ese proyecto)
            m3, ms = np.ptp(mallas[c["k"]]["V_cama"], axis=0), np.array(c["stl_size"])
            if np.abs(m3 - ms).max() > TOL_MALLA:
                raise NoEvaluable(f"the piece “{mallas[c['k']]['name']}” measures "
                                  f"{' × '.join(f'{x:.3f}' for x in m3)} mm in the sliced 3MF and the requested STL "
                                  f"{Path(s).name} {' × '.join(f'{x:.3f}' for x in ms)} mm (tolerance {TOL_MALLA}): "
                                  "what was sliced is not the STL (object scaled or rotated in the project?)")
        e.update({"sha256": sha256(Path(s).read_bytes()), "parts_3mf": [mallas[c["k"]]["name"] for c in cs],
                  "matched_by": cs[0]["mesh_3mf"]["matched_by"], "rotation": cs[0]["rotation"],
                  "offset_to_bed": cs[0]["offset_to_bed"], "watertight": cs[0]["watertight"]})
        if len(cs) > 1:
            res["warnings"].append(f"{Path(s).stem}: it matches {len(cs)} identical pieces of the 3MF "
                                 f"({', '.join(e['parts_3mf'])}); all of them are checked")
        for c in cs:
            if c["k"] in usadas:
                res["warnings"].append(f"{Path(s).stem}: the piece “{mallas[c['k']]['name']}” is already checked "
                                     f"with {usadas[c['k']]}; it is not repeated")
                continue
            if len(cs) > 1:
                c["name"] = f"{c['name']}@{mallas[c['k']]['name']}"
            usadas[c["k"]] = Path(s).name
            piezas.append(c)
    sin_mirar = []
    for k in normales:
        if k in usadas:
            continue
        if solo_stl:
            sin_mirar.append(mallas[k]["name"] or f"object{mallas[k]['object']}_part{mallas[k]['component_part']}")
        else:
            piezas.append(pieza_de_malla(mallas[k], k))
    vistos: dict = {}
    for p in piezas:
        n = p["name"]
        vistos[n] = vistos.get(n, 0) + 1
        if vistos[n] > 1:
            p["name"] = f"{n}#{p['mesh_3mf']['object']}/{p['mesh_3mf']['component_part']}"
    for p in piezas:
        p["part_3mf"] = mallas[p["k"]]["name"]
        if not p["watertight"]:
            res["warnings"].append(f"{p['name']}: the mesh is not watertight; the cross sections may lose contours")
        if p["rotation"]:
            res["warnings"].append(f"{p['name']}: the part is rotated on the bed; `xy` is given in the STL's frame")
    res["inputs"]["parts"] = [
        {"name": p["name"], "part_3mf": p["part_3mf"], "object": p["mesh_3mf"]["object"],
         "component_part": p["mesh_3mf"]["component_part"],
         "cad": f"STL {p['path']}" if p["path"] else "mesh from the 3MF, not a separate STL",
         "mesh_3mf": p["mesh_3mf"], "bed_box": p["bed_box"]} for p in piezas] + [
        {"name": n, "cad": "not checked (--only-stl)"} for n in sin_mirar]
    if not piezas:
        raise NoEvaluable("no piece to check" + (" (--only-stl without --stl)" if solo_stl else
                                                       ": the 3MF has no normal pieces with a mesh"))
    return piezas, sin_mirar


def _capas_sin_gcode(cps: list, zmin_cad: float, zmax_cad: float, hay_cad=None) -> tuple:
    """Alturas del CAD que el G-code no cubre. (capas, fuera): `capas` = las que faltarían por encima de la última capa
    y por debajo de la primera, a la altura de la capa vecina del G-code (numeradas seguidas: n_total + 1… y 0, −1…),
    con su plano medio dentro del CAD; y las de un hueco entre dos capas de pieza (las de en medio, quitadas por ser de
    solo soporte, o que el G-code no trae), al alto de la capa de pieza de encima, si el CAD corta su plano medio
    (`hay_cad(z)`; sin él, nunca) y numeradas detrás de las de encima (lado «en_medio», con `hueco` = 1, 2…). Se
    miran como capas en las que no hay ningún cordón. `fuera` = lo que el CAD pasa de la primera o la última capa sin
    llegar a su plano medio (menos de media capa: por debajo de la resolución en z, no se mira)."""
    capas, fuera = [], []
    u = cps[-1]
    k = 1
    while u["z"] + (k - 0.5) * u["h"] < zmax_cad:
        z = round(u["z"] + k * u["h"], 3)
        capas.append({"n": u["n"] + k, "z": z, "h": u["h"], "zmid": z - u["h"] / 2, "without_gcode": "above"})
        k += 1
    if k == 1 and zmax_cad > u["z"] + 1e-3:
        fuera.append({"side": "above", "mm": round(zmax_cad - u["z"], 3), "z_cad": round(zmax_cad, 4),
                      "z_layer": u["z"]})
    p = cps[0]
    suelo = round(p["z"] - p["h"], 3)
    k = 1
    while suelo - (k - 0.5) * p["h"] > zmin_cad:
        z = round(suelo - (k - 1) * p["h"], 3)
        capas.append({"n": p["n"] - k, "z": z, "h": p["h"], "zmid": z - p["h"] / 2, "without_gcode": "below"})
        k += 1
    if k == 1 and zmin_cad < suelo - 1e-3:
        fuera.append({"side": "below", "mm": round(suelo - zmin_cad, 3), "z_cad": round(zmin_cad, 4),
                      "z_layer": suelo})
    n = max([c["n"] for c in cps + capas]) + 1
    hueco = 0
    for a, b in zip(cps, cps[1:]):
        fondo, h = b["z"] - b["h"], b["h"]
        k, nuevo = 1, True
        while a["z"] + (k - 0.5) * h < fondo - 1e-6:
            zm = a["z"] + (k - 0.5) * h
            if hay_cad is not None and hay_cad(zm):
                if nuevo:
                    hueco, nuevo = hueco + 1, False
                z = round(a["z"] + k * h, 3)
                capas.append({"n": n, "z": z, "h": h, "zmid": zm, "without_gcode": "in_between", "gap": hueco})
                n += 1
            k += 1
    return sorted(capas, key=lambda c: c["n"]), fuera


def donde_sin_gcode(lado: str) -> str:
    """Dónde sigue el CAD sin G-code, en palabras: «encima de la última capa del G-code», «debajo de la primera…» o
    «en un hueco entre capas de pieza del G-code»."""
    return {"above": "above the last layer of the G-code", "below": "below the first layer of the G-code"}.get(
        lado, "in a gap between part layers of the G-code")


def analizar(ruta_3mf, stls, umbrales_op: dict | None = None, capas: tuple | None = None, procesos: int = 1,
             solo_colocar: bool = False, solo_stl: bool = False, relleno_cuenta: bool = False,
             proceso: Path | None = None, base: Path | None = None) -> dict:
    """Mira el G-code del 3MF laminado `ruta_3mf` capa a capa contra el CAD (`stls`, y las partes del 3MF sin STL
    contra su propia malla) y devuelve el recibo. `base`: carpeta a la que van relativas las rutas del recibo (las
    que caen fuera, o todas sin `base`, van solo con el nombre del fichero). `code`: 0 sin hallazgos, 1 con
    hallazgos, 2 no evaluable (también si alguna comprobación queda sin mirar)."""
    t0 = time.time()
    stls = list(stls or [])
    mostrar_3mf = ruta_para_recibo(ruta_3mf, base)
    res = {"module": "gcode_fino", "version": __version__, "comes_from": VERSION_ORIGEN, "code": 2, "message": "",
           "complete": False,
           "inputs": {"3mf": {"path": mostrar_3mf}, "stl": [{"path": ruta_para_recibo(s, base)} for s in stls]},
           "checks": {r: {"verdict": "not_evaluated", "n_findings": 0, "layers_inspected": 0, "seconds": 0.0,
                                  "findings": []} for r in REGLAS}, "warnings": [], "parts_not_inspected": []}
    # rutas del equipo que un mensaje o una traza inesperados podrían llevar: las de las entradas, la base y el paquete
    cambios = [(os.path.abspath(ruta), corta) for ruta, corta in
               [(ruta_3mf, mostrar_3mf)] + [(s, e["path"]) for s, e in zip(stls, res["inputs"]["stl"])] +
               ([(proceso, ruta_para_recibo(proceso, base))] if proceso is not None else [])]
    if base is not None:
        cambios.append((os.path.abspath(base) + os.sep, ""))
    cambios.append((str(PAQUETE.parent.parent) + os.sep, ""))
    try:
        if solo_stl and not stls:
            raise NoEvaluable("--only-stl without any --stl")
        lam = leer_laminado(Path(ruta_3mf), mostrar_3mf)
        res["inputs"]["3mf"]["sha256"] = lam["sha256"]
        res["gcode"] = {"name": lam["gcode_name"], "sha256": lam["gcode_sha256"], "bytes": lam["gcode_bytes"],
                        "md5_3mf": lam["md5_3mf"], "md5_matches": lam["md5_matches"]}
        if lam["md5_matches"] is False:
            res["warnings"].append("the .md5 of the 3MF does not match the G-code (edited after slicing?)")
        g = lam["gcode"]
        cab, ajustes_pieza = ajustes_de_la_pieza(cabecera(g), lam["model_settings"])
        if ajustes_pieza["sources"] or ajustes_pieza["doubtful"]:
            # lo que el objeto o la placa del 3MF ponen por encima de la cabecera (los globales): manda en la pieza
            res["part_settings"] = ajustes_pieza
            res["warnings"] += [f"setting {k} left unresolved: {v}" for k, v in ajustes_pieza["doubtful"].items()]
        res["settings_read"] = {k: cab.get(k) for k in CLAVES_LEIDAS}
        res["settings_read"]["slicer"] = cab.get("_laminador")
        misma_boquilla(cab)
        cps = leer_capas(g, cab)
        validar_etiquetas(g, cab, cps)
        n_tot = len(cps)                   # las del G-code; `cps` desde aquí, solo las de la pieza (sin balsa ni soporte)
        cps, no_pieza = capas_de_pieza(cps, tipos_con_extrusion(g), cab, altos_por_capa(g))
        try:
            reglas, info_p = PR.efectivas(cab, proceso, umbrales_op, relleno_cuenta,
                                          None if proceso is None else ruta_para_recibo(proceso, base))
        except PR.ProcesoRoto as e:
            raise NoEvaluable(str(e)) from e
        u, no_ev = umbrales(cab, PR.opciones_de(reglas, cab))
        PR.anotar_umbrales(u, reglas)
        res["warnings"] += [f"threshold {k}: the header gave {v['requested']:g} {v['unit']} and the tool's limit "
                          f"{v['value']:g} is used (the header can make the checks stricter, never looser)"
                          for k, v in u.items() if "requested" in v]
        if desplazamiento_extrusor(cab) is None:
            res["warnings"].append("the header has no extruder_offset: the G-code is compared with the CAD without "
                                 "shifting it (if the slicer shifted it, everything comes out displaced)")
        res["process"] = {**info_p, "rules": reglas}
        res["warnings"] += info_p["warnings"]
        res["thresholds"] = u
        res["method"] = {"edge_step_mm": PASO_BORDE, "opposite_angle_deg": ANGULO_OPUESTO,
                         "crossing_dedup_mm": DEDUP_CRUCE, "facing_angle_deg": ANGULO_ENFRENTADO,
                         "wedge_angle_deg": ANGULO_CUNA,
                         "min_open_tip_mm": "noise_gap_width (2 × resolution)",
                         "min_area_mm2": AREA_MIN, "volume_tol_fraction": TOL_VOLUMEN, "eps_z_mm": EPS_Z,
                         "mesh_tol_mm": TOL_MALLA,
                         "section": "cross section of the STL halfway up each layer (Z_HEIGHT − LAYER_HEIGHT/2)",
                         "coverage": "walls and detail: square window with half side coverage_window centered "
                                      "on bed_xy_point; CAD that counts = contour of the piece's cross section (≤ "
                                      "outline_band from the edge; the infill inside does not count); plastic = "
                                      "beads of the part with their width; missing = patches of the CAD with no "
                                      "plastic less than COBERTURA_CERCA from the point",
                         "feature_coverage": "walls “feature”: the CAD in the window that is thinner than "
                                            "detail_tolerance (cross section minus its opening of radius "
                                            "detail_tolerance/2), patches less than COBERTURA_CERCA from the "
                                            "point; covered = their area under beads of the same piece / their area",
                         "min_gap_width": "gaps: 2 × distance to the CAD along the centerline (ridges of the "
                                            "medial axis between two CAD walls; compact: the median between walls), "
                                            "minimum not rounded; length_below_printable_mm = length of centerline "
                                            "with that width < min_printable_gap",
                         "near_coverage_mm": COBERTURA_CERCA}
        mallas = mallas_3mf(lam)
        objs = objetos_placa(lam, cab)
        piezas, sin_mirar = _piezas(mallas, stls, solo_stl, res)
        res["parts_not_inspected"] = sin_mirar
        res["fingerprint"] = HU.huella([(p["name"], p["mesh"].vertices, p["mesh"].faces) for p in piezas], reglas,
                                  {"header": cab, "model": lam["model_settings"],
                                   "layer_profile": lam["layer_profile"]})
        if solo_colocar:
            res["code"] = 0
            res["message"] = "placement only"
            return res
        if capas:
            a, b = capas
            pedidas = [c for c in cps if a <= c["n"] <= b]
            if not pedidas:
                raise NoEvaluable(f"--layers {a}-{b}: the G-code has {n_tot} layers" +
                                  (f", {len(cps)} of them of the part" if len(cps) < n_tot else ""))
        else:
            pedidas = cps
        t1 = time.time()
        zs_pedidas = {c.get("z_gcode", c["z"]) for c in pedidas}
        g_t, ids = anotar_objetos(g) if len(objs) > 1 else (g, set())
        brutos = leer_tramos(g_t, zs_pedidas)
        del g_t
        tipos_nulos = sum(1 for lst in brutos.values() for t in lst if t[5] is None or t[5].startswith(SEP_OBJ))
        if tipos_nulos:
            raise NoEvaluable(f"{tipos_nulos} segments with extrusion and no “; FEATURE:” before them")
        por_z = {c.get("z_gcode", c["z"]): c["n"] for c in cps}
        dx, dy = u["extruder_offset"]["value"]      # G-code = cama − extruder_offset → a la cama
        tramos = {}
        for z, lst in brutos.items():
            arr = np.array([t[:5] for t in lst], float).reshape(-1, 5)
            arr[:, [0, 2]] += dx
            arr[:, [1, 3]] += dy
            if ids:
                par = [t[5].split(SEP_OBJ, 1) for t in lst]
                tramos[por_z[z]] = (arr, np.array([q[0] for q in par], object),
                                    np.array([q[1] if len(q) > 1 else "" for q in par], object))
            else:
                tramos[por_z[z]] = (arr, np.array([t[5] for t in lst], object), None)
        del brutos
        distingue = len(ids) > 1
        res["gcode"]["objects_told_apart"] = distingue
        res["gcode"]["plate_objects"] = objs
        res["gcode"]["beads_per_part"] = (
            "detail, detail_z and walls only use the beads of each part's object (“; start printing object, "
            "unique label id”); the pieces of one same object are not told apart" if distingue else
            "the G-code does not tell objects apart (a single object on the plate): detail, detail_z and walls "
            "use the part beads of all the pieces")
        for p in piezas:
            p["label"] = objs.get(str(p["mesh_3mf"]["object"]), {}).get("label") if distingue else None
        res["gcode_reading_seconds"] = round(time.time() - t1, 2)
        del g, lam
        for p in piezas:
            b_ = p["mesh"].bounds
            p["zmin"], p["zmax"] = float(b_[0, 2]), float(b_[1, 2])
            p["T_inv"] = np.linalg.inv(p["T"])
        # una parte a la que no corta ninguna capa del G-code no se imprime, mire lo que mire lo demás (no se fía de que
        # el laminado las haya puesto todas en la cama)
        sueltas = [p for p in piezas if not any(p["zmin"] < c["zmid"] < p["zmax"] for c in cps)]
        if sueltas:
            raise NoEvaluable("; ".join(
                f"{p['name']}: no layer of the G-code cuts this piece (z {p['zmin']:.3f}…{p['zmax']:.3f}; the "
                f"layers of the G-code go from z {cps[0]['z'] - cps[0]['h']:.3f} to {cps[-1]['z']:.3f}): it is not "
                "printed"
                for p in sueltas))
        sin_gcode, fuera = _capas_sin_gcode(cps, min(p["zmin"] for p in piezas), max(p["zmax"] for p in piezas),
                                            lambda z: any(p["zmin"] < z < p["zmax"] and
                                                          seccion(p["mesh"], z).area > AREA_MIN for p in piezas))
        sin_gcode_fuera_de_capas = []          # las que `capas` deja fuera: no se miran, y se dice
        if capas:
            sin_gcode_fuera_de_capas = [c for c in sin_gcode if not capas[0] <= c["n"] <= capas[1]]
            sin_gcode = [c for c in sin_gcode if capas[0] <= c["n"] <= capas[1]]
        _E.clear()
        otras = [pieza_de_malla(mk, k) for k, mk in enumerate(mallas)
                 if mk["subtype"] == "normal_part" and len(mk["F"]) and k not in {p["k"] for p in piezas}]
        for p in piezas + otras:
            b_ = p["mesh"].bounds
            p["zmin"], p["zmax"] = float(b_[0, 2]), float(b_[1, 2])
        # partes enteras en el aire: con soporte se imprimen sobre él sin que el laminador avise (C7-R hallazgo 10)
        res["parts_in_the_air"] = partes_en_el_aire(piezas + otras)
        orden_capas = sorted(cps + sin_gcode, key=lambda c: c["n"])
        for i, c in enumerate(orden_capas):            # vecinas de pieza (las que no son de la pieza no cuentan)
            c["neighbour_below"] = orden_capas[i - 1]["n"] if i else None
            c["neighbour_above"] = orden_capas[i + 1]["n"] if i + 1 < len(orden_capas) else None
        _E.update(layers={c["n"]: c for c in orden_capas}, segments=tramos, parts=piezas, thresholds=u,
                  not_evaluated=no_ev,
                  others=otras, coverage_window=PR.valor(reglas, "coverage_window"),
                  min_printable_gap=PR.valor(reglas, "min_printable_gap"),
                  boxes=[(float(p["mesh"].bounds[0, 0]), float(p["mesh"].bounds[0, 1]),
                          float(p["mesh"].bounds[1, 0]), float(p["mesh"].bounds[1, 1])) for p in piezas],
                  cache_capa={})
        ns = [c["n"] for c in pedidas]
        ns_todas = sorted(ns + [c["n"] for c in sin_gcode])        # con las capas sin G-code (sin ningún cordón)
        t2 = time.time()
        if procesos > 1 and len(ns_todas) > 1:
            import multiprocessing as mp
            from concurrent.futures import ProcessPoolExecutor
            with ProcessPoolExecutor(max_workers=procesos, mp_context=mp.get_context("fork")) as ex:
                resultados = list(ex.map(_una_capa, ns_todas, chunksize=max(1, len(ns_todas) // (procesos * 8))))
        else:
            resultados = [_una_capa(n) for n in ns_todas]
        res["layers_seconds"] = round(time.time() - t2, 2)
        t3 = time.time()
        if capas:
            res["skins"] = {"checked": False, "partial": True,
                            "reason": "with `layers` only a portion of the part is checked"}
        else:
            try:
                res["skins"] = TA.mirar(cps, cab)
            except Exception as e:  # noqa: BLE001 — no mirado se dice, no se calla
                res["skins"] = {"checked": False, "reason": f"{type(e).__name__}: {_sin_rutas(str(e), cambios)}"}
        res["skins"]["seconds"] = round(time.time() - t3, 2)
        res["processes"] = procesos
        for p, e in zip(piezas, res["inputs"]["parts"]):
            e["layers_with_section"] = sum(r["cuts"].get(p["name"], 0) for r in resultados)
            e["segments_inside"] = sum(r["extrusion"].get(p["name"], 0) for r in resultados)
            if sin_gcode:
                e["layers_with_section_without_gcode"] = sum(r.get("sections_without_gcode", {}).get(p["name"], 0)
                                                     for r in resultados)
            if e["layers_with_section"] and not e["segments_inside"]:
                raise NoEvaluable(f"no bead of the G-code falls inside {p['name']} in {e['layers_with_section']} "
                                  "layers with a cross section: the part does not match the G-code")
        errores = {}
        for rg in REGLAS:
            c = res["checks"][rg]
            if rg in no_ev:
                c["reason"] = no_ev[rg]
                continue
            c["findings"] = [h for r in resultados for h in r["findings"][rg]]
            c["n_findings"] = len(c["findings"])
            c["layers_inspected"] = len(ns_todas)
            c["seconds"] = round(sum(r["seg"][rg] for r in resultados), 2)
            if rg in ("gaps", "walls"):
                c["discarded_as_noise"] = sum(r["discards"][rg] for r in resultados)
            if rg == "gaps":
                dh = [x for r in resultados for x in r["gap_discards"]]
                c["discarded_max_width_mm"] = max((x[0] for x in dh), default=None)
                c["discarded_max_length_mm"] = max((x[1] for x in dh), default=None)
            err = {r["n"]: _sin_rutas(r["errors"][rg], cambios) for r in resultados if rg in r["errors"]}
            if err:
                errores[rg] = err
                c["layers_with_error"] = {k: v.split(" | ")[0] for k, v in err.items()}
                c["verdict"] = "fails" if c["findings"] else "not_evaluated"
                c["reason"] = f"{len(err)} layers could not be checked"
            else:
                c["verdict"] = "fails" if c["findings"] else "passes"
        if errores:
            res["error_details"] = errores
        res["layers"] = {"total": n_tot, "inspected": ns if len(ns) < len(cps) else f"1-{n_tot}",
                        "z_first": cps[0]["z"], "z_last": cps[-1]["z"]}
        if len(ns) < len(cps):
            res["layers"]["inspected"] = ns
        if no_pieza["raft"] or no_pieza["support_only"]:
            # capas del G-code que no son de la pieza: no se comparan con el CAD; z_first, z_last y la z de cada
            # hallazgo van en el sistema del CAD (el G-code las lleva subidas part_floor_gcode_mm)
            res["layers"]["not_part"] = no_pieza
            res["warnings"].append(
                f"{len(no_pieza['raft'])} raft layers and {len(no_pieza['support_only'])} support-only layers are "
                "not compared with the CAD" + (f"; the part starts at z {no_pieza['part_floor_gcode_mm']:g} of the G-code"
                                         if no_pieza["part_floor_gcode_mm"] else ""))
        res["complete"] = len(ns) == len(cps) and not sin_mirar
        tramos_sin = {}                        # (lado, hueco): capas seguidas sin G-code
        for c in sin_gcode + sin_gcode_fuera_de_capas:
            tramos_sin.setdefault((c["without_gcode"], c.get("gap", 0)), []).append(c)
        for (lado, _h), cs in sorted(tramos_sin.items(), key=lambda kv: kv[1][0]["n"] if kv[0][0] != "in_between"
                                     else 1e9 + kv[1][0]["n"]):
            dentro = [c for c in cs if c in sin_gcode]
            if dentro:
                d = {"side": lado, "layers": [dentro[0]["n"], dentro[-1]["n"]],
                     "z": [round(dentro[0]["z"] - dentro[0]["h"], 3), dentro[-1]["z"]]}
                res["layers"].setdefault("without_gcode", []).append(d)
                z_ = (f"{cps[-1]['z']:.3f}" if lado == "above" else f"{cps[0]['z'] - cps[0]['h']:.3f}"
                      if lado == "below" else f"{d['z'][0]:.3f}–{d['z'][1]:.3f}")
                res["warnings"].append(
                    f"the CAD goes on {donde_sin_gcode(lado)} (z {z_}): the missing layers "
                    f"{d['layers'][0]}–{d['layers'][1]} are checked as layers with no beads")
            cs = [c for c in cs if c not in sin_gcode]
            for i, c in enumerate(cs):         # tramos seguidos (`capas` puede dejar fuera las de los dos extremos)
                if i == 0 or c["n"] != cs[i - 1]["n"] + 1:
                    res["layers"].setdefault("without_gcode_outside_layers", []).append(
                        {"side": lado, "layers": [c["n"], c["n"]], "z": [round(c["z"] - c["h"], 3), c["z"]]})
                tramo = res["layers"]["without_gcode_outside_layers"][-1]
                tramo["layers"][1], tramo["z"][1] = c["n"], c["z"]
        if fuera:
            res["layers"]["outside_below_resolution"] = fuera
            res["warnings"] += [f"the CAD goes {f['mm']} mm {'above' if f['side'] == 'above' else 'below'} the "
                              f"nearest layer of the G-code (z {f['z_layer']}): less than half a layer, below the "
                              "resolution in z: it is not checked" for f in fuera]
        ver = [res["checks"][r]["verdict"] for r in REGLAS]
        n_h = sum(res["checks"][r]["n_findings"] for r in REGLAS)
        if "not_evaluated" in ver:
            res["code"] = 2          # una regla sin mirar: nunca 0 ni 1 (aunque otras hallen algo)
        elif n_h:
            res["code"] = 1
        else:
            res["code"] = 0
        res["message"] = _mensaje(res)
    except NoEvaluable as e:
        res["code"] = 2
        res["message"] = _sin_rutas(f"Not evaluable: {e}.", cambios)
    except Exception as e:  # noqa: BLE001 — fallo nuestro: no evaluable, con el detalle
        res["code"] = 2
        res["message"] = _sin_rutas(f"Not evaluable: unexpected error ({type(e).__name__}: {e}).", cambios)
        res["trace"] = _sin_rutas(_traza(e), cambios)
    res["total_seconds"] = round(time.time() - t0, 2)
    return res


def _mensaje(res: dict) -> str:
    partes = []
    for r in REGLAS:
        c = res["checks"][r]
        partes.append(f"{r} {c['verdict']} ({c['n_findings']})")
    pre = {0: "No findings", 1: "There are findings", 2: "Not evaluable"}[res["code"]]
    sin = [r for r in REGLAS if res["checks"][r]["verdict"] == "not_evaluated"]
    if sin:
        n_h = sum(res["checks"][r]["n_findings"] for r in REGLAS)
        pre += (": " + ", ".join(f"{r} not checked ({res['checks'][r].get('reason', '')})" for r in sin) +
                (f"; also {n_h} findings in the others" if n_h else "") + ". Details")
    parcial = ""
    m = res["layers"]["inspected"]
    if isinstance(m, list):
        parcial += f" — PARTIAL: layers {m[0]}–{m[-1]} of {res['layers']['total']}"
    if res.get("parts_not_inspected"):
        parcial += " — PARTIAL: pieces not checked: " + ", ".join(res["parts_not_inspected"])
    for s in res["layers"].get("without_gcode", []):
        parcial += (f" — CAD {donde_sin_gcode(s['side'])}: layers {s['layers'][0]}–{s['layers'][1]} with no G-code (z "
                    f"{s['z'][0]}–{s['z'][1]}), checked with no beads")
    return f"{pre}: " + ", ".join(partes) + parcial + "."
