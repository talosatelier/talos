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
    capa = _E["capas"][n]
    _E["n_actual"] = n
    res = {"n": n, "hallazgos": {r: [] for r in REGLAS}, "seg": {r: 0.0 for r in REGLAS}, "errores": {},
           "cortes": {}, "extrusion": {}}
    _E["descartes"] = {"huecos": 0, "paredes": 0}
    _E["descartes_huecos"] = []
    t0 = time.time()
    piezas_capa = []
    for p in _E["piezas"]:
        if not (p["zmin"] < capa["zmid"] < p["zmax"]):
            continue
        S = _seccion_z(p, capa["zmid"])
        if not S.is_empty:
            piezas_capa.append((p, S))
    S_all = _solo_area(shapely.union_all([S for _, S in piezas_capa])) if piezas_capa else Polygon()
    t_sec = time.time() - t0
    T, tipo, lin, arbol = _capa_tramos(n)
    for p, S in piezas_capa:
        if capa.get("sin_gcode"):
            res["cortes_sin_gcode"] = {**res.get("cortes_sin_gcode", {}), p["nombre"]: 1}
            continue
        res["cortes"][p["nombre"]] = 1
        res["extrusion"][p["nombre"]] = int(len(arbol.query(S, predicate="intersects"))) if arbol is not None else 0
    for r in REGLAS:
        if r in _E["no_evaluadas"]:
            continue
        t1 = time.time()
        try:
            if r == "paredes":
                for p, S in piezas_capa:
                    res["hallazgos"][r] += _con_cobertura(comprobar_paredes(capa, p, S), p, S)
            elif r == "detalle":
                for p, S in piezas_capa:
                    res["hallazgos"][r] += _con_cobertura(comprobar_detalle(capa, p, S), p, S)
            elif r == "huecos" and piezas_capa:
                res["hallazgos"][r] += comprobar_huecos(capa, piezas_capa, S_all)
            elif r == "detalle_z":
                for p, S in piezas_capa:
                    res["hallazgos"][r] += comprobar_detalle_z(capa, p, S)
            elif r == "sobra":
                otras = [_seccion_z(q, capa["zmid"]) for q in _E["otras"]]
                S_cad = _solo_area(shapely.union_all([S_all, *otras])) if otras else S_all
                rr = _E["umbrales"]["hueco_min"]["valor"] / 2
                finos = (S_cad.buffer(rr, quad_segs=16).buffer(-rr, quad_segs=16).difference(S_cad)
                         if not S_cad.is_empty else Polygon())
                res["hallazgos"][r] += comprobar_sobra(capa, piezas_capa, S_cad, finos)
            elif r == "anchos":
                res["hallazgos"][r] += comprobar_anchos(capa, piezas_capa, _E["cajas"])
        except Exception as e:  # noqa: BLE001 — una capa que no se pudo mirar se dice, no se calla
            res["errores"][r] = f"{type(e).__name__}: {e} | {_traza(e, limit=3)}"
        res["seg"][r] = time.time() - t1 + t_sec / len(REGLAS)
    res["descartes"] = dict(_E["descartes"])
    res["descartes_huecos"] = list(_E["descartes_huecos"])
    return res


# ==================================================================================================================
# Orquestación
# ==================================================================================================================
def _piezas(mallas: list, stls: list, solo_stl: bool, res: dict) -> tuple:
    """Todas las partes normales del 3MF: las que casan con un STL se miran contra él (un STL que casa con varias
    copias iguales, contra todas); las demás contra su propia malla del 3MF, salvo con solo_stl (entonces quedan sin
    mirar y el resultado es parcial). Devuelve (piezas, nombres de las partes sin mirar)."""
    arboles: dict = {}
    normales = [k for k, mk in enumerate(mallas) if mk["subtipo"] == "normal_part" and len(mk["F"])]
    piezas, usadas = [], {}
    for s, e in zip(stls, res["entradas"]["stl"]):
        cs = colocar(Path(s), mallas, arboles, e["ruta"])
        for c in cs:
            # la parte tal como quedó en el 3MF laminado mide lo mismo que el STL: un STL que casa con la malla de la
            # parte en su marco y una transformación que escala o gira (p. ej. un objeto escalado en el proyecto) no
            # es lo que se imprime (no se fía de que el laminado haya rechazado ese proyecto)
            m3, ms = np.ptp(mallas[c["k"]]["V_cama"], axis=0), np.array(c["medidas_stl"])
            if np.abs(m3 - ms).max() > TOL_MALLA:
                raise NoEvaluable(f"the piece “{mallas[c['k']]['nombre']}” measures "
                                  f"{' × '.join(f'{x:.3f}' for x in m3)} mm in the sliced 3MF and the requested STL "
                                  f"{Path(s).name} {' × '.join(f'{x:.3f}' for x in ms)} mm (tolerance {TOL_MALLA}): "
                                  "what was sliced is not the STL (object scaled or rotated in the project?)")
        e.update({"sha256": sha256(Path(s).read_bytes()), "partes_3mf": [mallas[c["k"]]["nombre"] for c in cs],
                  "casa_por": cs[0]["malla_3mf"]["casa_por"], "giro": cs[0]["giro"],
                  "desplazamiento_a_cama": cs[0]["desplazamiento_a_cama"], "estanca": cs[0]["estanca"]})
        if len(cs) > 1:
            res["avisos"].append(f"{Path(s).stem}: it matches {len(cs)} identical pieces of the 3MF "
                                 f"({', '.join(e['partes_3mf'])}); all of them are checked")
        for c in cs:
            if c["k"] in usadas:
                res["avisos"].append(f"{Path(s).stem}: the piece “{mallas[c['k']]['nombre']}” is already checked "
                                     f"with {usadas[c['k']]}; it is not repeated")
                continue
            if len(cs) > 1:
                c["nombre"] = f"{c['nombre']}@{mallas[c['k']]['nombre']}"
            usadas[c["k"]] = Path(s).name
            piezas.append(c)
    sin_mirar = []
    for k in normales:
        if k in usadas:
            continue
        if solo_stl:
            sin_mirar.append(mallas[k]["nombre"] or f"objeto{mallas[k]['objeto']}_parte{mallas[k]['parte']}")
        else:
            piezas.append(pieza_de_malla(mallas[k], k))
    vistos: dict = {}
    for p in piezas:
        n = p["nombre"]
        vistos[n] = vistos.get(n, 0) + 1
        if vistos[n] > 1:
            p["nombre"] = f"{n}#{p['malla_3mf']['objeto']}/{p['malla_3mf']['parte']}"
    for p in piezas:
        p["parte_3mf"] = mallas[p["k"]]["nombre"]
        if not p["estanca"]:
            res["avisos"].append(f"{p['nombre']}: the mesh is not watertight; the cross sections may lose contours")
        if p["giro"]:
            res["avisos"].append(f"{p['nombre']}: the part is rotated on the bed; `xy` is given in the STL's frame")
    res["entradas"]["partes"] = [
        {"nombre": p["nombre"], "parte_3mf": p["parte_3mf"], "objeto": p["malla_3mf"]["objeto"],
         "parte": p["malla_3mf"]["parte"],
         "cad": f"STL {p['ruta']}" if p["ruta"] else "mesh from the 3MF, not a separate STL",
         "malla_3mf": p["malla_3mf"], "caja_cama": p["caja_cama"]} for p in piezas] + [
        {"nombre": n, "cad": "not checked (--solo-stl)"} for n in sin_mirar]
    if not piezas:
        raise NoEvaluable("no piece to check" + (" (--solo-stl without --stl)" if solo_stl else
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
        capas.append({"n": u["n"] + k, "z": z, "h": u["h"], "zmid": z - u["h"] / 2, "sin_gcode": "encima"})
        k += 1
    if k == 1 and zmax_cad > u["z"] + 1e-3:
        fuera.append({"lado": "encima", "mm": round(zmax_cad - u["z"], 3), "z_cad": round(zmax_cad, 4),
                      "z_capa": u["z"]})
    p = cps[0]
    suelo = round(p["z"] - p["h"], 3)
    k = 1
    while suelo - (k - 0.5) * p["h"] > zmin_cad:
        z = round(suelo - (k - 1) * p["h"], 3)
        capas.append({"n": p["n"] - k, "z": z, "h": p["h"], "zmid": z - p["h"] / 2, "sin_gcode": "debajo"})
        k += 1
    if k == 1 and zmin_cad < suelo - 1e-3:
        fuera.append({"lado": "debajo", "mm": round(suelo - zmin_cad, 3), "z_cad": round(zmin_cad, 4),
                      "z_capa": suelo})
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
                capas.append({"n": n, "z": z, "h": h, "zmid": zm, "sin_gcode": "en_medio", "hueco": hueco})
                n += 1
            k += 1
    return sorted(capas, key=lambda c: c["n"]), fuera


def donde_sin_gcode(lado: str) -> str:
    """Dónde sigue el CAD sin G-code, en palabras: «encima de la última capa del G-code», «debajo de la primera…» o
    «en un hueco entre capas de pieza del G-code»."""
    return {"encima": "above the last layer of the G-code", "debajo": "below the first layer of the G-code"}.get(
        lado, "in a gap between part layers of the G-code")


def analizar(ruta_3mf, stls, umbrales_op: dict | None = None, capas: tuple | None = None, procesos: int = 1,
             solo_colocar: bool = False, solo_stl: bool = False, relleno_cuenta: bool = False,
             proceso: Path | None = None, base: Path | None = None) -> dict:
    """Mira el G-code del 3MF laminado `ruta_3mf` capa a capa contra el CAD (`stls`, y las partes del 3MF sin STL
    contra su propia malla) y devuelve el recibo. `base`: carpeta a la que van relativas las rutas del recibo (las
    que caen fuera, o todas sin `base`, van solo con el nombre del fichero). `codigo`: 0 sin hallazgos, 1 con
    hallazgos, 2 no evaluable (también si alguna comprobación queda sin mirar)."""
    t0 = time.time()
    stls = list(stls or [])
    mostrar_3mf = ruta_para_recibo(ruta_3mf, base)
    res = {"modulo": "gcode_fino", "version": __version__, "procede_de": VERSION_ORIGEN, "codigo": 2, "mensaje": "",
           "completo": False,
           "entradas": {"3mf": {"ruta": mostrar_3mf}, "stl": [{"ruta": ruta_para_recibo(s, base)} for s in stls]},
           "comprobaciones": {r: {"veredicto": "no_evaluado", "n_hallazgos": 0, "capas_miradas": 0, "segundos": 0.0,
                                  "hallazgos": []} for r in REGLAS}, "avisos": [], "partes_sin_mirar": []}
    # rutas del equipo que un mensaje o una traza inesperados podrían llevar: las de las entradas, la base y el paquete
    cambios = [(os.path.abspath(ruta), corta) for ruta, corta in
               [(ruta_3mf, mostrar_3mf)] + [(s, e["ruta"]) for s, e in zip(stls, res["entradas"]["stl"])] +
               ([(proceso, ruta_para_recibo(proceso, base))] if proceso is not None else [])]
    if base is not None:
        cambios.append((os.path.abspath(base) + os.sep, ""))
    cambios.append((str(PAQUETE.parent.parent) + os.sep, ""))
    try:
        if solo_stl and not stls:
            raise NoEvaluable("--solo-stl without any --stl")
        lam = leer_laminado(Path(ruta_3mf), mostrar_3mf)
        res["entradas"]["3mf"]["sha256"] = lam["sha256"]
        res["gcode"] = {"nombre": lam["gcode_nombre"], "sha256": lam["gcode_sha256"], "bytes": lam["gcode_bytes"],
                        "md5_3mf": lam["md5_3mf"], "md5_coincide": lam["md5_coincide"]}
        if lam["md5_coincide"] is False:
            res["avisos"].append("the .md5 of the 3MF does not match the G-code (edited after slicing?)")
        g = lam["gcode"]
        cab, ajustes_pieza = ajustes_de_la_pieza(cabecera(g), lam["ajustes_modelo"])
        if ajustes_pieza["fuentes"] or ajustes_pieza["dudosas"]:
            # lo que el objeto o la placa del 3MF ponen por encima de la cabecera (los globales): manda en la pieza
            res["ajustes_pieza"] = ajustes_pieza
            res["avisos"] += [f"setting {k} left unresolved: {v}" for k, v in ajustes_pieza["dudosas"].items()]
        res["ajustes_leidos"] = {k: cab.get(k) for k in CLAVES_LEIDAS}
        res["ajustes_leidos"]["laminador"] = cab.get("_laminador")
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
        res["avisos"] += [f"threshold {k}: the header gave {v['pedido']:g} {v['unidad']} and the tool's limit "
                          f"{v['valor']:g} is used (the header can make the checks stricter, never looser)"
                          for k, v in u.items() if "pedido" in v]
        if desplazamiento_extrusor(cab) is None:
            res["avisos"].append("the header has no extruder_offset: the G-code is compared with the CAD without "
                                 "shifting it (if the slicer shifted it, everything comes out displaced)")
        res["proceso"] = {**info_p, "reglas": reglas}
        res["avisos"] += info_p["avisos"]
        res["umbrales"] = u
        res["metodo"] = {"paso_borde_mm": PASO_BORDE, "angulo_opuesto_grados": ANGULO_OPUESTO,
                         "dedup_cruce_mm": DEDUP_CRUCE, "angulo_enfrentado_grados": ANGULO_ENFRENTADO,
                         "angulo_cuna_grados": ANGULO_CUNA,
                         "punta_abierta_min_mm": "ancho_hueco_ruido (2 × resolution)",
                         "area_min_mm2": AREA_MIN, "tol_volumen_fraccion": TOL_VOLUMEN, "eps_z_mm": EPS_Z,
                         "tol_malla_mm": TOL_MALLA,
                         "seccion": "cross section of the STL halfway up each layer (Z_HEIGHT − LAYER_HEIGHT/2)",
                         "cobertura": "paredes and detalle: square window with half side cobertura_ventana centered "
                                      "on xy_cama; CAD that counts = contour of the piece's cross section (≤ "
                                      "banda_contorno from the edge; the infill inside does not count); plastic = "
                                      "beads of the part with their width; missing = patches of the CAD with no "
                                      "plastic less than COBERTURA_CERCA from the point",
                         "cobertura_rasgo": "paredes “rasgo”: the CAD in the window that is thinner than "
                                            "tolerancia_detalle (cross section minus its opening of radius "
                                            "tolerancia_detalle/2), patches less than COBERTURA_CERCA from the "
                                            "point; covered = their area under beads of the same piece / their area",
                         "ancho_hueco_min": "huecos: 2 × distance to the CAD along the centerline (ridges of the "
                                            "medial axis between two CAD walls; compact: the median between walls), "
                                            "minimum not rounded; largo_bajo_imprimible_mm = length of centerline "
                                            "with that width < hueco_min_imprimible",
                         "cobertura_cerca_mm": COBERTURA_CERCA}
        mallas = mallas_3mf(lam)
        objs = objetos_placa(lam, cab)
        piezas, sin_mirar = _piezas(mallas, stls, solo_stl, res)
        res["partes_sin_mirar"] = sin_mirar
        res["huella"] = HU.huella([(p["nombre"], p["malla"].vertices, p["malla"].faces) for p in piezas], reglas,
                                  {"cabecera": cab, "modelo": lam["ajustes_modelo"],
                                   "perfil_capas": lam["perfil_capas"]})
        if solo_colocar:
            res["codigo"] = 0
            res["mensaje"] = "placement only"
            return res
        if capas:
            a, b = capas
            pedidas = [c for c in cps if a <= c["n"] <= b]
            if not pedidas:
                raise NoEvaluable(f"--capas {a}-{b}: the G-code has {n_tot} layers" +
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
        dx, dy = u["desplazamiento_extrusor"]["valor"]      # G-code = cama − extruder_offset → a la cama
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
        res["gcode"]["objetos_distinguidos"] = distingue
        res["gcode"]["objetos_placa"] = objs
        res["gcode"]["cordones_por_pieza"] = (
            "detalle, detalle_z and paredes only use the beads of each part's object (“; start printing object, "
            "unique label id”); the pieces of one same object are not told apart" if distingue else
            "the G-code does not tell objects apart (a single object on the plate): detalle, detalle_z and paredes "
            "use the part beads of all the pieces")
        for p in piezas:
            p["etiqueta"] = objs.get(str(p["malla_3mf"]["objeto"]), {}).get("etiqueta") if distingue else None
        res["segundos_lectura_gcode"] = round(time.time() - t1, 2)
        del g, lam
        for p in piezas:
            b_ = p["malla"].bounds
            p["zmin"], p["zmax"] = float(b_[0, 2]), float(b_[1, 2])
            p["T_inv"] = np.linalg.inv(p["T"])
        # una parte a la que no corta ninguna capa del G-code no se imprime, mire lo que mire lo demás (no se fía de que
        # el laminado las haya puesto todas en la cama)
        sueltas = [p for p in piezas if not any(p["zmin"] < c["zmid"] < p["zmax"] for c in cps)]
        if sueltas:
            raise NoEvaluable("; ".join(
                f"{p['nombre']}: no layer of the G-code cuts this piece (z {p['zmin']:.3f}…{p['zmax']:.3f}; the "
                f"layers of the G-code go from z {cps[0]['z'] - cps[0]['h']:.3f} to {cps[-1]['z']:.3f}): it is not "
                "printed"
                for p in sueltas))
        sin_gcode, fuera = _capas_sin_gcode(cps, min(p["zmin"] for p in piezas), max(p["zmax"] for p in piezas),
                                            lambda z: any(p["zmin"] < z < p["zmax"] and
                                                          seccion(p["malla"], z).area > AREA_MIN for p in piezas))
        sin_gcode_fuera_de_capas = []          # las que `capas` deja fuera: no se miran, y se dice
        if capas:
            sin_gcode_fuera_de_capas = [c for c in sin_gcode if not capas[0] <= c["n"] <= capas[1]]
            sin_gcode = [c for c in sin_gcode if capas[0] <= c["n"] <= capas[1]]
        _E.clear()
        otras = [pieza_de_malla(mk, k) for k, mk in enumerate(mallas)
                 if mk["subtipo"] == "normal_part" and len(mk["F"]) and k not in {p["k"] for p in piezas}]
        for p in piezas + otras:
            b_ = p["malla"].bounds
            p["zmin"], p["zmax"] = float(b_[0, 2]), float(b_[1, 2])
        # partes enteras en el aire: con soporte se imprimen sobre él sin que el laminador avise (C7-R hallazgo 10)
        res["partes_en_el_aire"] = partes_en_el_aire(piezas + otras)
        orden_capas = sorted(cps + sin_gcode, key=lambda c: c["n"])
        for i, c in enumerate(orden_capas):            # vecinas de pieza (las que no son de la pieza no cuentan)
            c["vecina_abajo"] = orden_capas[i - 1]["n"] if i else None
            c["vecina_arriba"] = orden_capas[i + 1]["n"] if i + 1 < len(orden_capas) else None
        _E.update(capas={c["n"]: c for c in orden_capas}, tramos=tramos, piezas=piezas, umbrales=u,
                  no_evaluadas=no_ev,
                  otras=otras, cobertura_ventana=PR.valor(reglas, "cobertura_ventana"),
                  hueco_min_imprimible=PR.valor(reglas, "hueco_min_imprimible"),
                  cajas=[(float(p["malla"].bounds[0, 0]), float(p["malla"].bounds[0, 1]),
                          float(p["malla"].bounds[1, 0]), float(p["malla"].bounds[1, 1])) for p in piezas],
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
        res["segundos_capas"] = round(time.time() - t2, 2)
        t3 = time.time()
        if capas:
            res["tapas"] = {"mirado": False, "parcial": True,
                            "motivo": "with `capas` only a portion of the part is checked"}
        else:
            try:
                res["tapas"] = TA.mirar(cps, cab)
            except Exception as e:  # noqa: BLE001 — no mirado se dice, no se calla
                res["tapas"] = {"mirado": False, "motivo": f"{type(e).__name__}: {_sin_rutas(str(e), cambios)}"}
        res["tapas"]["segundos"] = round(time.time() - t3, 2)
        res["procesos"] = procesos
        for p, e in zip(piezas, res["entradas"]["partes"]):
            e["capas_con_corte"] = sum(r["cortes"].get(p["nombre"], 0) for r in resultados)
            e["tramos_dentro"] = sum(r["extrusion"].get(p["nombre"], 0) for r in resultados)
            if sin_gcode:
                e["capas_sin_gcode_con_corte"] = sum(r.get("cortes_sin_gcode", {}).get(p["nombre"], 0)
                                                     for r in resultados)
            if e["capas_con_corte"] and not e["tramos_dentro"]:
                raise NoEvaluable(f"no bead of the G-code falls inside {p['nombre']} in {e['capas_con_corte']} "
                                  "layers with a cross section: the part does not match the G-code")
        errores = {}
        for rg in REGLAS:
            c = res["comprobaciones"][rg]
            if rg in no_ev:
                c["motivo"] = no_ev[rg]
                continue
            c["hallazgos"] = [h for r in resultados for h in r["hallazgos"][rg]]
            c["n_hallazgos"] = len(c["hallazgos"])
            c["capas_miradas"] = len(ns_todas)
            c["segundos"] = round(sum(r["seg"][rg] for r in resultados), 2)
            if rg in ("huecos", "paredes"):
                c["descartados_por_ruido"] = sum(r["descartes"][rg] for r in resultados)
            if rg == "huecos":
                dh = [x for r in resultados for x in r["descartes_huecos"]]
                c["descartados_ancho_max_mm"] = max((x[0] for x in dh), default=None)
                c["descartados_largo_max_mm"] = max((x[1] for x in dh), default=None)
            err = {r["n"]: _sin_rutas(r["errores"][rg], cambios) for r in resultados if rg in r["errores"]}
            if err:
                errores[rg] = err
                c["capas_con_error"] = {k: v.split(" | ")[0] for k, v in err.items()}
                c["veredicto"] = "falla" if c["hallazgos"] else "no_evaluado"
                c["motivo"] = f"{len(err)} layers could not be checked"
            else:
                c["veredicto"] = "falla" if c["hallazgos"] else "pasa"
        if errores:
            res["errores_detalle"] = errores
        res["capas"] = {"total": n_tot, "miradas": ns if len(ns) < len(cps) else f"1-{n_tot}",
                        "z_primera": cps[0]["z"], "z_ultima": cps[-1]["z"]}
        if len(ns) < len(cps):
            res["capas"]["miradas"] = ns
        if no_pieza["balsa"] or no_pieza["solo_soporte"]:
            # capas del G-code que no son de la pieza: no se comparan con el CAD; z_primera, z_ultima y la z de cada
            # hallazgo van en el sistema del CAD (el G-code las lleva subidas suelo_pieza_gcode_mm)
            res["capas"]["no_pieza"] = no_pieza
            res["avisos"].append(
                f"{len(no_pieza['balsa'])} raft layers and {len(no_pieza['solo_soporte'])} support-only layers are "
                "not compared with the CAD" + (f"; the part starts at z {no_pieza['suelo_pieza_gcode_mm']:g} of the G-code"
                                         if no_pieza["suelo_pieza_gcode_mm"] else ""))
        res["completo"] = len(ns) == len(cps) and not sin_mirar
        tramos_sin = {}                        # (lado, hueco): capas seguidas sin G-code
        for c in sin_gcode + sin_gcode_fuera_de_capas:
            tramos_sin.setdefault((c["sin_gcode"], c.get("hueco", 0)), []).append(c)
        for (lado, _h), cs in sorted(tramos_sin.items(), key=lambda kv: kv[1][0]["n"] if kv[0][0] != "en_medio"
                                     else 1e9 + kv[1][0]["n"]):
            dentro = [c for c in cs if c in sin_gcode]
            if dentro:
                d = {"lado": lado, "capas": [dentro[0]["n"], dentro[-1]["n"]],
                     "z": [round(dentro[0]["z"] - dentro[0]["h"], 3), dentro[-1]["z"]]}
                res["capas"].setdefault("sin_gcode", []).append(d)
                z_ = (f"{cps[-1]['z']:.3f}" if lado == "encima" else f"{cps[0]['z'] - cps[0]['h']:.3f}"
                      if lado == "debajo" else f"{d['z'][0]:.3f}–{d['z'][1]:.3f}")
                res["avisos"].append(
                    f"the CAD goes on {donde_sin_gcode(lado)} (z {z_}): the missing layers "
                    f"{d['capas'][0]}–{d['capas'][1]} are checked as layers with no beads")
            cs = [c for c in cs if c not in sin_gcode]
            for i, c in enumerate(cs):         # tramos seguidos (`capas` puede dejar fuera las de los dos extremos)
                if i == 0 or c["n"] != cs[i - 1]["n"] + 1:
                    res["capas"].setdefault("sin_gcode_fuera_de_capas", []).append(
                        {"lado": lado, "capas": [c["n"], c["n"]], "z": [round(c["z"] - c["h"], 3), c["z"]]})
                tramo = res["capas"]["sin_gcode_fuera_de_capas"][-1]
                tramo["capas"][1], tramo["z"][1] = c["n"], c["z"]
        if fuera:
            res["capas"]["fuera_bajo_resolucion"] = fuera
            res["avisos"] += [f"the CAD goes {f['mm']} mm {'above' if f['lado'] == 'encima' else 'below'} the "
                              f"nearest layer of the G-code (z {f['z_capa']}): less than half a layer, below the "
                              "resolution in z: it is not checked" for f in fuera]
        ver = [res["comprobaciones"][r]["veredicto"] for r in REGLAS]
        n_h = sum(res["comprobaciones"][r]["n_hallazgos"] for r in REGLAS)
        if "no_evaluado" in ver:
            res["codigo"] = 2          # una regla sin mirar: nunca 0 ni 1 (aunque otras hallen algo)
        elif n_h:
            res["codigo"] = 1
        else:
            res["codigo"] = 0
        res["mensaje"] = _mensaje(res)
    except NoEvaluable as e:
        res["codigo"] = 2
        res["mensaje"] = _sin_rutas(f"Not evaluable: {e}.", cambios)
    except Exception as e:  # noqa: BLE001 — fallo nuestro: no evaluable, con el detalle
        res["codigo"] = 2
        res["mensaje"] = _sin_rutas(f"Not evaluable: unexpected error ({type(e).__name__}: {e}).", cambios)
        res["traza"] = _sin_rutas(_traza(e), cambios)
    res["segundos_total"] = round(time.time() - t0, 2)
    return res


def _mensaje(res: dict) -> str:
    partes = []
    for r in REGLAS:
        c = res["comprobaciones"][r]
        partes.append(f"{r} {c['veredicto']} ({c['n_hallazgos']})")
    pre = {0: "No findings", 1: "There are findings", 2: "Not evaluable"}[res["codigo"]]
    sin = [r for r in REGLAS if res["comprobaciones"][r]["veredicto"] == "no_evaluado"]
    if sin:
        n_h = sum(res["comprobaciones"][r]["n_hallazgos"] for r in REGLAS)
        pre += (": " + ", ".join(f"{r} not checked ({res['comprobaciones'][r].get('motivo', '')})" for r in sin) +
                (f"; also {n_h} findings in the others" if n_h else "") + ". Details")
    parcial = ""
    m = res["capas"]["miradas"]
    if isinstance(m, list):
        parcial += f" — PARTIAL: layers {m[0]}–{m[-1]} of {res['capas']['total']}"
    if res.get("partes_sin_mirar"):
        parcial += " — PARTIAL: pieces not checked: " + ", ".join(res["partes_sin_mirar"])
    for s in res["capas"].get("sin_gcode", []):
        parcial += (f" — CAD {donde_sin_gcode(s['lado'])}: layers {s['capas'][0]}–{s['capas'][1]} with no G-code (z "
                    f"{s['z'][0]}–{s['z'][1]}), checked with no beads")
    return f"{pre}: " + ", ".join(partes) + parcial + "."
