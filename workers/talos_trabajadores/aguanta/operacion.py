"""La operación «aguanta»: lo que recibe el trabajador (`talos-job/1`) → su recibo (`talos-receipt/1` sin
`job_id`, `contexto` ni `entradas`, que pone el núcleo). Deja en `output/sections.json` cada estación calculada
de cada pieza en cada caso, y en `output/rows.json`, enteras, las listas del recibo, que de cada unión solo lleva la peor
fila; en el recibo van con su ruta relativa a `context.detail_path` y su huella.

Paran, por este orden (los rechazos no concurren):
1. Forma de la petición: PeticionMal, sin recibo. Sin cadquery, trimesh o shapely: SinDependencia, sin recibo.
2. El conjunto, sus fichas, sus sólidos y sus medidas, por el camino de `simulate` (simula.operacion._leer, sus mismos
   códigos; la tensión, la del fichero de cargas).
3. El recibo de simula: que sea de simula y publicara un fichero de cargas → invalid_simulate_receipt. Que sea el que
   publicó el núcleo lo mira el núcleo antes de lanzar (D-140).
   El fichero de cargas: que valide contra `talos-loads/1` y nombre juntas, cuerpos y uniones del conjunto →
   invalid_loads; su huella de conjunto → loads_of_another_assembly; la cinemática propia (cinematica.py) pone el
   centro de las uniones de cada corte en su `point_mm` (≤ COTEJO_MM) → si no, invalid_loads; y su huella, la
   que publicó ese recibo de simula → si no, loads_of_another_simulation (D-142).
4. La tabla de materiales → invalid_materials. Los recibos de impresión (de se_imprime, con la huella de su STEP en
   `entradas`, uno por sólido de pieza) → invalid_print_receipt; una pieza sin el suyo → part_without_print_receipt; su
   material fuera de la tabla → unknown_material.
Después, por caso: las uniones (uniones.py) y las secciones de cada pieza impresa (secciones.py), con lo que sube la
tensión junto a sus cambios de forma (junto.py y concentracion.py, encargo C12). El menor coeficiente manda: <
coeficiente_min → connection_does_not_hold o section_does_not_hold; si no, con una zona que puede mandar y no se sabe calcular
(datos.zonas_sin_calcular) → zone_not_calculated, sin coeficiente; si no, con algo en datos.a_mirar (un material sin
contrastar ya lo es) → holds_unverified; si no, aguanta."""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..comun.peticion import SALIDA
from ..comun.trabajador import TOPE_RECIBO
from ..encaja import conjunto as K
from ..encaja import operacion as E
from ..encaja import recibo as ER
from ..puerta.comun import _fmt as _num
from ..simula import operacion as SO
from . import apoyo as AY
from . import camino as CM
from . import cinematica as CI
from . import cobertura as CB
from . import concentracion as CO
from . import detras as DT
from . import esquema
from . import geometria as GA
from . import junto as JU
from . import marco as MC
from . import materiales as MA
from . import peticion, recibo
from . import ramales as RA
from . import secciones as SE
from . import uniones as UN
from .codigos import CODIGOS, PRECEDENCIA, Parada, mensaje

ETAPAS = 7
SECCIONES = "sections.json"
FILAS = "rows.json"
LISTAS = ("connections", "sections", "cases", "to_review", "zones_not_calculated")        # las del recibo que crecen con el conjunto
COTEJO_MM = 0.001                  # el centro de las uniones de un corte frente a su point_mm
EQUILIBRIO = 0.02                  # |ΣF| (|ΣM|) frente a la mayor fuerza (momento) de la pieza
AGRUPA_MM = 4.0                    # caras a menos de esto y unidas a menos de esto del plano: una rama (un agujero)
PASO_UNION_MM = 0.5                # paso de los planos con que se mira si dos caras se unen cerca de la estación
COEFICIENTE_MIN = 1.0
PASO_SECCION_MM = 1.0
COTA_DISTINTA_MM = 1e-6            # dos cotas de vértices más cerca que esto son la misma
SEPARA_MM = 0.2                    # entre las estaciones de una curva, esto como poco (media línea impresa, que mide 0,4)
MAX_ESTACIONES = 3000              # estaciones nuevas (donde cambia la sección) por pieza como mucho
RADIO_BORDE_D = 4.0                # vértices a menos de esto × d del eje cuentan para las alturas del borde
BORDE_EXTREMO_MM = 0.01            # las dos caras del tramo del tornillo, metidas esto
MAX_ALTURAS_BORDE = 200
TORSION_RAMAS_A_MIRAR = 0.10       # la τ del par de fuerzas de la torsión (×√3) frente a σ_eq de la rama
PAR_ENTERO_GRADOS = 45.0          # hasta esta inclinación, lo que va a la carga más lejana lleva el par de bloqueo entero
PAR_NADA_GRADOS = 60.0            # y desde esta, solo el de la fuerza que lo hace en su punta
THETA_MAX_GRADOS = 15.0            # más oblicua que esto, se corta de través (1/cos² 15° ≈ 7 % de error)
ESTACION_MM = 1.5                  # dos estaciones seguidas, con holgura
JUNTO_MM = 0.02                    # las estaciones a los dos lados de una esquina viva
VENTANA_THETA_MM = 3.0
PAR_THETA_MM = 1.0
PASO_THETA_MM = 0.25               # las estaciones con que se mira hacia dónde va el material, a esto como poco
EN_LA_RAMA_MM = 1.0                # una carga a esto o menos de la sección de una rama entra por ella
OJO_MM, OJO_PASO_MM = 30.0, 0.25   # hasta dónde se busca que se cierre un ojo, y cada cuánto
PALANCA_MIN_MM = 5.0               # una carga más cerca que esto del eje de la junta no frena su par con una fuerza
DESCARTE_A_MIRAR = 0.20            # rama sin camino con más de esto del área de su estación: a mirar
# Una estación con menos sección maciza que esto no es una sección que falla: el tramo se sale del material (una línea de
# extrusión de 0,4 × 0,2 mm, lo menos que se imprime; por debajo no hay pieza que lleve la carga). Encargo D5b, H14.
AREA_MIN_MM2 = 0.08
DECIMALES = 6
ESQUEMA_CARGAS = "loads.schema.json"
# The text of the row of a part that only carries its own weight. `_por_pieza` compares it to tell these parts apart.
SOLO_SU_PESO = ("a single load point and its cut only carries the weight of the part (with its screws and loads) in every case: "
                "there is no stretch to check")


class SinDependencia(RuntimeError):
    """cadquery (OCP), trimesh o shapely no están instalados: fallo de instalación, sin recibo."""


def _dependencias():
    try:
        import shapely  # noqa: F401
        import trimesh  # noqa: F401

        from ..comun import solido
        from ..encaja import geometria
    except ImportError as e:
        raise SinDependencia(f"{e.name or e} is missing: it is in workers/pyproject.toml and workers/probar.sh "
                             "sets up the environment") from e
    return solido, geometria


def _r(x):
    if x is None:
        return None
    return round(float(x), DECIMALES) + 0.0


def _rv(v) -> list:
    return [_r(x) for x in v]


@dataclass
class Pieza:
    id: str
    material: MA.Material | None = None
    ajustes: dict | None = None        # los de la impresión que se usan; None → sin comprobar (print_receipt_without_settings)
    normal: np.ndarray | None = None   # la normal a las capas en el conjunto (+Z del sólido girado)
    impresion: str | None = None       # ruta del recibo
    extra_faltan: list = field(default_factory=list)   # lo que el recibo no trae resuelto
    no_pasa: tuple | None = None       # (veredicto, código) del recibo de impresión si no es pasa ni a_mirar


@dataclass
class Caso:
    id: str
    tipo: str
    junta: str | None
    postura: dict
    factor: float
    cortes_uniones: list               # los cortes cuyas uniones se miran (del fichero o construidos)
    cortes_secciones: list             # los cortes con que se cargan las piezas (en bloqueo, los de sostener)
    delta: dict | None = None          # bloqueo: {nm, eje (en la postura), piezas, referencia}
    construidos: list = field(default_factory=list)


@dataclass
class Contexto:
    pet: object
    L: object
    em: object                         # el modelo de encaja (perfiles de los tornillos)
    masas: list
    cargas: dict
    materiales: dict
    tabla: dict
    piezas: dict
    g: np.ndarray                      # gravedad (m/s², sistema del conjunto en la postura)
    coef_min: float
    paso: float
    a_mirar: list = field(default_factory=list)
    vistos: set = field(default_factory=set)
    no_cubre: list = field(default_factory=list)     # lo que este conjunto deja sin medir, además de recibo.NO_CUBRE
    zonas: list = field(default_factory=list)        # lo que puede mandar y no se sabe calcular (D-173)
    junto: dict = field(default_factory=dict)        # pieza → junto.Junto: sus cambios de forma, ya medidos

    def sin_calcular(self, pieza: str, desde, hasta, motivo: str, **extra):
        """Una zona de una pieza que puede mandar y no se sabe calcular. Las del mismo motivo en la misma pieza van
        juntas, de la primera a la última."""
        for z in self.zonas:
            if z["part"] == pieza and z["reason"] == motivo:
                if desde is not None and z["from_mm"] is not None:
                    z["from_mm"], z["to_mm"] = min(z["from_mm"], _r(desde)), max(z["to_mm"], _r(hasta))
                if extra.get("upper_bound") is not None and (z["upper_bound"] is None or extra["upper_bound"] < z["upper_bound"]):
                    z["upper_bound"], z["case"] = extra["upper_bound"], extra.get("case")
                return
        self.zonas.append({"part": pieza, "from_mm": _r(desde), "to_mm": _r(hasta), "reason": motivo, "upper_bound": None,
                           "case": None, **extra})

    def no_cubre_mas(self, texto: str):
        if texto not in self.no_cubre:
            self.no_cubre.append(texto)

    def mirar(self, tipo: str, clave, texto: str, **extra):
        if (tipo, clave) in self.vistos:
            return
        self.vistos.add((tipo, clave))
        self.a_mirar.append({"type": tipo, "text": texto, **extra})


def aguanta(trabajo: dict, carpeta_base: Path, salida: Path, *, progreso=None) -> dict:
    """Valida la petición, lee todo, comprueba uniones y secciones caso a caso y devuelve el recibo. PeticionMal,
    SinDependencia y KeyboardInterrupt salen sin recibo."""
    avisa = progreso or (lambda etapa, de, texto: None)
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    avisa(1, ETAPAS, "checking the request")
    pet = peticion.leer(trabajo, Path(carpeta_base))
    S, G = _dependencias()
    datos = {"connections": [], "sections": [], "to_review": [], "min_safety_factor": None, "where": None,
             "calculated_only": None, "zones_not_calculated": [],
             "materials": [], "verified_with_test_part": False, "cases": [], "stations": None,
             "all_rows": None, "sections_by_part": None}
    try:
        avisa(2, ETAPAS, "reading the assembly, the datasheets, the solids and the measurements")
        pet.tension_v = _tension_de_cargas(pet.cargas.camino)
        L = SO._leer(S, G, pet)
        avisa(3, ETAPAS, "reading the loads, the materials and the prints")
        publicada = _huella_de_las_cargas(pet)
        cargas = _cargas(pet, L)
        if pet.cargas.sha256 != publicada:
            raise Parada("loads_of_another_simulation", path=pet.cargas.ruta, simulate_receipt=pet.simulacion.ruta,
                         fingerprint=f"{pet.cargas.sha256[:12]}…", published=f"{publicada[:12]}…")
        mats, tabla = _materiales(pet)
        piezas = _impresiones(pet, L, mats)
    except Parada as p:
        avisa(ETAPAS, ETAPAS, "writing the receipt")
        return _recibo(trabajo, pet, p.codigo, p.valores, datos, None)
    avisa(4, ETAPAS, "masses, geometry and cases")
    formas = {}
    solidos = {K.normal(e.ruta): e for e in pet.solidos}
    for p in L.c["parts"]:
        r = K.normal(p["solid"])
        if r not in formas:
            formas[r] = E._leer_step(S, solidos[r], p["solid"])
    em = E._modelo(G, L.c, L.fichas, formas, L.raices, L.moviles)
    g = np.asarray(cargas["gravity"]["direction"], dtype=float) * float(cargas["gravity"]["m_s2"])
    ctx = Contexto(pet, L, em, SO._masas(L), cargas, mats, tabla, piezas, g,
                   pet.coeficiente_min if pet.coeficiente_min is not None else COEFICIENTE_MIN,
                   pet.paso_seccion_mm if pet.paso_seccion_mm is not None else PASO_SECCION_MM)
    for pid, pz in piezas.items():
        if pz.ajustes is None:
            ctx.mirar("print_receipt_without_settings", pid, f"the print receipt of {pid} does not give "
                      f"{', '.join(pz.extra_faltan)}: its sections are not checked", part=pid)
    casos = _casos(ctx, datos)
    avisa(5, ETAPAS, "connections")
    filas_u, medido_u = _uniones(ctx, G, casos)
    datos["connections"] = filas_u
    avisa(6, ETAPAS, "sections of each part")
    menor_u = _menor(datos)
    with _Estaciones(salida) as estaciones:
        filas_s, _, medido_s, arreglos = _secciones(ctx, casos, estaciones, math.inf if menor_u is None else menor_u[0])
    datos["sections"] = filas_s
    datos["sections_by_part"] = _por_pieza(ctx, filas_s)
    datos["stations"] = estaciones.escrito
    avisa(7, ETAPAS, "writing the receipt")
    usados = {}
    for pz in piezas.values():
        if pz.material is not None:
            usados[pz.material.clave] = pz.material
    for m in usados.values():
        if not m.contrastado:
            ctx.mirar("unverified_material", m.clave, f"the properties of {m.clave} come from the manufacturer's datasheet, "
                      "not verified with test parts printed and broken with this process (D-048)", material=m.clave)
    datos["materials"] = [{"material": m.clave, **m.fila} for m in usados.values()]
    datos["verified_with_test_part"] = bool(usados) and all(m.contrastado for m in usados.values())
    datos["to_review"] = ctx.a_mirar
    codigo, valores = _codigo(ctx, datos, arreglos)
    medido = {"cases": len(casos), "cuts": medido_u["cuts"], "screws": medido_u["screws"],
              "parts": medido_s["parts"], "stations": medido_s["stations"], "does_not_cover": ctx.no_cubre}
    datos["all_rows"] = _escribir(salida, FILAS, _en_json({k: datos[k] for k in LISTAS}))
    datos["connections"] = _la_peor_de_cada(filas_u, "connection")
    return _que_quepa(_recibo(trabajo, pet, codigo, valores, datos, ctx, medido),
                      lambda valores, datos: _recibo(trabajo, pet, "result_too_large", valores, datos, ctx, medido))


# ------------------------------------------------------------------------------------------------------------------
# Leer
# ------------------------------------------------------------------------------------------------------------------
def _tension_de_cargas(camino: Path):
    """La tensión del fichero de cargas si es un número (para leer el conjunto como simula); si no se lee, None."""
    try:
        t = json.loads(Path(camino).read_bytes().decode("utf-8")).get("voltage_v")
    except (UnicodeDecodeError, ValueError, AttributeError):
        return None
    return float(t) if K.numero(t) and t > 0 else None


def _huella_de_las_cargas(pet) -> str:
    """La huella del fichero de cargas que publicó la simulación de `simulacion` (D-142)."""
    def mala(motivo):
        return Parada("invalid_simulate_receipt", path=pet.simulacion.ruta, reason=motivo)
    try:
        r = json.loads(pet.simulacion.camino.read_bytes().decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise mala("it cannot be read as JSON") from None
    if not isinstance(r, dict) or r.get("format") != "talos-receipt/1":
        raise mala("it is not a talos-receipt/1 receipt")
    if r.get("command") != "simulate":
        raise mala(f"it is a receipt of the command “{r.get('command')!s:.40}”, not of simulate")
    cargas = r["data"].get("loads") if isinstance(r.get("data"), dict) else None
    if not isinstance(cargas, dict) or not isinstance(cargas.get("sha256"), str):
        raise mala(f"that simulation wrote no loads file (it gave “{r.get('code')!s:.40}”)")
    return cargas["sha256"]


def _cargas(pet, L) -> dict:
    def mal(motivo):
        return Parada("invalid_loads", reason=motivo)
    try:
        c = json.loads(pet.cargas.camino.read_bytes().decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise mal("it cannot be read as JSON") from None
    errs = esquema.errores(c, esquema.cargar(ESQUEMA_CARGAS))
    if errs:
        raise mal(f"it does not follow talos-loads/1: {'; '.join(errs[:3])}")
    if c["assembly"]["sha256"] != pet.conjunto.sha256:
        raise Parada("loads_of_another_assembly", fingerprint=c["assembly"]["sha256"])
    juntas = {j["id"]: j for j in L.c["joints"]}
    if {j["id"] for j in c["joints"]} != set(juntas):
        raise mal("its joints are not those of the assembly")
    if not any(c["gravity"]["direction"]) or abs(np.linalg.norm(c["gravity"]["direction"]) - 1) > 1e-6:
        raise mal("the direction of gravity is not a unit vector")
    cuerpos = {p["id"] for p in L.c["parts"]} | {k["id"] for k in L.c.get("components", [])}
    uniones = {u["id"]: u for u in L.c.get("connections", [])}
    ids = set()
    for caso in c["cases"]:
        if caso["id"] in ids:
            raise mal(f"case {caso['id']} appears twice")
        ids.add(caso["id"])
        if caso["joint"] not in juntas or set(caso["pose"]) - set(juntas):
            raise mal(f"case {caso['id']} names joints that are not in the assembly")
        P = CI.Postura(L.cuerpos, caso["pose"])
        for k in caso["cuts"]:
            nombre = f"{k['between'][0]}–{k['between'][1]}"
            if set(k["between"]) - cuerpos or (k["on_body"] is not None and k["on_body"] not in k["between"]) or (
                    k["from_body"] is not None and k["from_body"] not in k["between"]):
                raise mal(f"cut {nombre} of case {caso['id']} names bodies that are not in the assembly")
            us = [x for i in k["interfaces"] for x in i["connections"]]
            if any(x not in uniones or set(k["between"]) - set(uniones[x]["joins"]) for x in us):
                raise mal(f"cut {nombre} of case {caso['id']} names connections that do not join it")
            if not k["statically_indeterminate"] and (k["force_n"] is None or k["moment_nm"] is None or k["on_body"] is None):
                raise mal(f"cut {nombre} of case {caso['id']} is not statically indeterminate and has no forces")
            if k["joint"] is not None and (k["joint"] not in juntas or k["axis_moment_nm"] is None):
                raise mal(f"cut {nombre} of case {caso['id']} names joint {k['joint']} without its moment")
            centro = np.mean([P.punto(L.cuerpo(x), uniones[x]["position_mm"]) for x in us], axis=0)
            d = float(np.linalg.norm(centro - np.asarray(k["point_mm"], dtype=float)))
            if d > COTEJO_MM:
                raise mal(f"the point of cut {nombre} of case {caso['id']} is not at the center of its connections with "
                          f"the assembly in its pose ({_num(round(d, 4))} mm away): the file does not match the "
                          "assembly")
    _casos_completos(c, mal)
    return c


PAR_BLOQUEO_TOL = 1e-6             # N·m: el momento a lo largo del eje de la salida en bloqueo frente a stall_torque_nm


def _casos_completos(c: dict, mal):
    """Cada junta con su hold_<joint> (mantenida) y su stall_<joint> (breve), y en el bloqueo el momento a lo
    largo del eje del corte de la salida = ± stall_torque_nm de la junta (encargo C6-A, 3.2). Una junta cuyo actuador
    no tiene uniones no tiene corte de salida: vale (simula y aguanta lo avisan)."""
    por_id = {x["id"]: x for x in c["cases"]}
    for j in c["joints"]:
        for nombre, tipo in ((f"hold_{j['id']}", "sustained"), (f"stall_{j['id']}", "short_term")):
            caso = por_id.get(nombre)
            if caso is None:
                raise mal(f"case {nombre} of joint {j['id']} is missing")
            if caso["type"] != tipo or caso["joint"] != j["id"]:
                raise mal(f"case {nombre} is not “{tipo}” of joint {j['id']}")
        bloqueo = por_id[f"stall_{j['id']}"]
        for k in bloqueo["cuts"]:
            if k["joint"] != j["id"] or k["statically_indeterminate"]:
                continue
            par = float(j["stall_torque_nm"])
            if abs(abs(float(k["axis_moment_nm"])) - par) > PAR_BLOQUEO_TOL:
                raise mal(f"in stall_{j['id']} the cut of the output carries {_num(round(float(k['axis_moment_nm']), 6))} "
                          f"N·m along the axis and the stall torque of the joint is {_num(round(par, 6))} N·m")


def _materiales(pet) -> tuple:
    try:
        return MA.leer(None if pet.materiales is None else pet.materiales.camino.read_bytes())
    except MA.MaterialesMal as e:
        raise Parada("invalid_materials", reason=str(e)) from None


AJUSTES = ("perimeters", "wall_width", "layers_above", "layers_below", "layer_height", "infill_pct")


def _impresiones(pet, L, mats: dict) -> dict:
    """pieza → Pieza (material, ajustes, normal a las capas). Casado por la huella del STEP (la entrada `pieza` del
    recibo de se_imprime), como simula casa las medidas."""
    por_huella: dict = {}
    for e in pet.impresiones:
        def mala(motivo):
            return Parada("invalid_print_receipt", path=e.ruta, reason=motivo)
        try:
            r = json.loads(e.camino.read_bytes().decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise mala("it cannot be read as JSON") from None
        if not isinstance(r, dict) or r.get("format") != "talos-receipt/1":
            raise mala("it is not a talos-receipt/1 receipt")
        if r.get("command") != "prints":
            raise mala(f"it is a receipt of the command “{r.get('command')!s:.40}”, not of prints")
        entradas = r.get("inputs")
        pieza = [x for x in entradas if isinstance(x, dict) and x.get("role") == "part"] \
            if isinstance(entradas, list) else []
        if len(pieza) != 1 or not isinstance(pieza[0].get("sha256"), str):
            raise mala("it does not have the fingerprint of exactly one part in inputs: it is not the receipt the core "
                       "publishes for a STEP")
        h = pieza[0]["sha256"]
        if h in por_huella:
            raise mala(f"there are two print receipts of the same solid ({por_huella[h][1]} and {e.ruta})")
        if not isinstance(r.get("data"), dict):
            raise mala("it has no data")
        por_huella[h] = (r, e.ruta)
    solidos = {K.normal(e.ruta): e for e in pet.solidos}
    de_piezas = {solidos[K.normal(p["solid"])].sha256 for p in L.c["parts"]}
    for h, (r, ruta) in por_huella.items():
        if h not in de_piezas:
            raise Parada("invalid_print_receipt", path=ruta, reason="it is not of any part solid of the assembly")
    out = {}
    for p in L.c["parts"]:
        h = solidos[K.normal(p["solid"])].sha256
        if h not in por_huella:
            raise Parada("part_without_print_receipt", part=p["id"])
    for p in L.c["parts"]:
        r, ruta = por_huella[solidos[K.normal(p["solid"])].sha256]
        imp = r["data"].get("print_settings")
        imp = imp if isinstance(imp, dict) else {}
        tipo = (imp.get("material") or {}).get("type") if isinstance(imp.get("material"), dict) else None
        if isinstance(tipo, list):
            tipo = tipo[0] if len(set(tipo)) == 1 else None
        if not isinstance(tipo, str) or tipo.strip().lower() not in mats:
            raise Parada("unknown_material", part=p["id"],
                         material=tipo if isinstance(tipo, str) else "(the receipt does not give a single filament type)")
        normal = MA_normal(p["placement"])
        pz = Pieza(p["id"], mats[tipo.strip().lower()], None, normal, ruta)
        anchos = imp.get("line_width_mm") if isinstance(imp.get("line_width_mm"), dict) else {}
        paredes = [anchos.get(k) for k in ("outer_wall", "inner_wall") if K.numero(anchos.get(k))]
        valores = {"perimeters": imp.get("perimeters"), "wall_width": min(paredes) if paredes else None,
                   "layers_above": imp.get("top_solid_layers"), "layers_below": imp.get("bottom_solid_layers"),
                   "layer_height": imp.get("layer_height_mm"), "infill_pct": imp.get("infill_pct")}
        faltan = [k for k, v in valores.items() if not K.numero(v) or v < 0]
        if valores["layer_height"] is not None and K.numero(valores["layer_height"]) and valores["layer_height"] <= 0:
            faltan.append("layer_height")
        if faltan:
            pz.extra_faltan = faltan
        else:
            pz.ajustes = valores
        if r.get("verdict") not in ("passes", "to_review"):
            pz.no_pasa = (r.get("verdict"), r.get("code"))
        out[p["id"]] = pz
    return out


def MA_normal(colocacion: dict) -> np.ndarray:
    """La normal a las capas de una pieza en el conjunto: el +Z de su sólido (orientación de impresión, D-047)
    girado con su colocación."""
    from ..simula import masas as M
    n = M.rotacion(colocacion) @ np.array([0.0, 0.0, 1.0])
    return n / np.linalg.norm(n)


# ------------------------------------------------------------------------------------------------------------------
# Casos
# ------------------------------------------------------------------------------------------------------------------
def _cuerpo_del_corte(L, k: dict) -> str:
    return L.cuerpo(k["interfaces"][0]["connections"][0])


def _casos(ctx: Contexto, datos: dict) -> list:
    L, c = ctx.L, ctx.cargas
    por_id = {x["id"]: x for x in c["cases"]}
    out = []
    for caso in c["cases"]:
        factor = MA.FACTOR_CARGA.get(caso["type"])
        if factor is None:
            ctx.mirar("case_without_factor", caso["id"], f"case {caso['id']} is “{caso['type']}” and holds only has a "
                      "load factor for “short_term” and “sustained”: it is not checked", case=caso["id"])
            continue
        fila = {"id": caso["id"], "type": caso["type"], "load_factor": factor, "pose": caso["pose"],
                "delta_nm": None, "cuts": []}
        for k in caso["cuts"]:
            fila["cuts"].append({"between": k["between"], "built": False, "statically_indeterminate": k["statically_indeterminate"],
                                   "point_mm": k["point_mm"], "force_n": k["force_n"], "moment_nm": k["moment_nm"]})
        x = Caso(caso["id"], caso["type"], caso["joint"], caso["pose"], factor, list(caso["cuts"]),
                 list(caso["cuts"]))
        sostener = por_id.get(f"hold_{caso['joint']}")
        if caso["id"].startswith("stall_") and caso["type"] == "short_term":
            if sostener is None:
                raise_mal = f"case {caso['id']} does not have its hold_{caso['joint']}"
                ctx.mirar("stall_without_hold", caso["id"], raise_mal + ": only its cuts are checked", case=caso["id"])
            else:
                _construir_bloqueo(ctx, x, caso, sostener, fila)
        datos["cases"].append(fila)
        out.append(x)
    return out


def _construir_bloqueo(ctx: Contexto, x: Caso, caso: dict, sostener: dict, fila: dict):
    """El par añadido Δ = momento_eje (bloqueo) − momento_eje (sostener) del corte con la salida: pasa por ese corte
    (como lo da simula), por los cortes de sostener cuyo `hanging` contiene el del corte de la salida (encargo 3.4) y
    por los del cuerpo del actuador (el tope, que el conjunto no declara, cierra el camino entre el hijo y el padre: la
    prueba 11 lo pide en muslo–servo), con el signo que más carga. Las secciones, con las cargas de sostener más Δ."""
    j = caso["joint"]
    salida_b = [k for k in caso["cuts"] if k["joint"] == j and not k["statically_indeterminate"]]
    salida_s = [k for k in sostener["cuts"] if k["joint"] == j and not k["statically_indeterminate"]]
    if not salida_b or not salida_s:
        ctx.mirar("stall_without_output", caso["id"], f"joint {j} has no output cut with forces in "
                  f"{caso['id']} (its actuator has no connections or the cut is statically indeterminate): the stall "
                  "torque is not checked in any part", case=caso["id"], joint=j)
        return
    kb, ks = salida_b[0], salida_s[0]
    delta = float(kb["axis_moment_nm"]) - float(ks["axis_moment_nm"])
    P = CI.Postura(ctx.L.cuerpos, caso["pose"])
    _, e = P.ejes[j]
    actuador = next(jj["actuator"] for jj in ctx.L.c["joints"] if jj["id"] == j)
    construidos = []
    for k in sostener["cuts"]:
        if k["statically_indeterminate"] or k["joint"] == j:
            continue
        contiene = set(ks["hanging"]) <= set(k["hanging"])
        del_actuador = actuador in k["between"] and any(i["component_part"] == "body" for i in k["interfaces"])
        if not (contiene or del_actuador):
            continue
        M = np.asarray(k["moment_nm"], dtype=float)
        signo = 1.0 if abs(float(M @ e) + delta) >= abs(float(M @ e) - delta) else -1.0
        nuevo = {**k, "moment_nm": [float(v) for v in M + signo * delta * e]}
        construidos.append(nuevo)
        fila["cuts"].append({"between": k["between"], "built": True, "statically_indeterminate": False,
                               "point_mm": k["point_mm"], "force_n": k["force_n"],
                               "moment_nm": _rv(nuevo["moment_nm"]), "delta_nm": _r(signo * delta),
                               "by": "`hanging` contains that of the output cut" if contiene else
                                      "body of the actuator (path through the stop)"})
    x.cortes_uniones = list(caso["cuts"]) + construidos
    x.cortes_secciones = list(sostener["cuts"])
    x.construidos = construidos
    camino = set()
    for k in [kb] + construidos:
        camino |= {n for n in (k["on_body"], k["from_body"]) if n in ctx.piezas}
    x.delta = {"nm": abs(delta), "axis": e, "parts": camino, "output": kb}
    fila["delta_nm"] = _r(delta)


# ------------------------------------------------------------------------------------------------------------------
# Uniones
# ------------------------------------------------------------------------------------------------------------------
@dataclass
class GeoUnion:
    t: float | None = None
    e: float | None = None
    abierto: bool = False
    tramo: tuple | None = None
    agarre: float | None = None


def _geo_union(ctx: Contexto, G, cache: dict, uid: str, x: str) -> GeoUnion:
    clave = (uid, x)
    if clave in cache:
        return cache[clave]
    em = ctx.em
    d, largo, p, eje = em.tornillos[uid]
    _, tramo, _ = E._perfil(G, em, uid, x)
    g = GeoUnion(tramo=tramo)
    if tramo is not None:
        a, b = tramo
        g.t = max(0.0, min(b, largo) - max(a, 0.0))
        dentro = E._por_dentro(G, em, uid, x)
        g.abierto = bool(dentro.get("open"))
        if not g.abierto and g.t > 0:
            m = _malla(ctx, x)
            e1, e2 = GA.base(eje)
            z0, z1 = max(a, 0.0), min(b, largo)
            alturas = _alturas_borde(ctx, m, p, eje, d, z0, z1, (uid, x))
            es = [GA.distancia_al_borde(polis) for polis in GA.cortes(m, p, eje, e1, e2, alturas)]
            es = [v for v in es if v is not None]
            g.e = min(es) if es else None
    u = em.uniones[uid]
    if u["screw"]["threads_into"] == "plastic" and "mounting_hole" not in u and u["joins"][-1] == x:
        g.agarre = E._largo_sin_fijacion(G, em, uid).get("grip_mm")
    cache[clave] = g
    return g


def _alturas_borde(ctx: Contexto, m, p, eje, d: float, z0: float, z1: float, clave) -> list:
    """Las alturas (a lo largo del eje desde p) donde se mide la distancia al borde (encargo C6-A, 3.5): el punto
    medio de cada dos cotas consecutivas de los vértices de la malla a menos de RADIO_BORDE_D·d del eje dentro del
    tramo [z0, z1], más z0 + BORDE_EXTREMO_MM y z1 − BORDE_EXTREMO_MM. Más de MAX_ALTURAS_BORDE: repartidas, y a mirar."""
    v = np.asarray(m.vertices, dtype=float) - np.asarray(p, dtype=float)
    eje = np.asarray(eje, dtype=float)
    a = v @ eje
    radial = np.linalg.norm(v - np.outer(a, eje), axis=1)
    cotas = np.unique(np.r_[a[(radial < RADIO_BORDE_D * d) & (a >= z0) & (a <= z1)], z0, z1])
    cotas = cotas[np.r_[True, np.diff(cotas) > COTA_DISTINTA_MM]]
    alturas = [float(x) for x in (cotas[:-1] + cotas[1:]) / 2]
    if z1 - z0 > 2 * BORDE_EXTREMO_MM:
        alturas += [z0 + BORDE_EXTREMO_MM, z1 - BORDE_EXTREMO_MM]
    alturas = sorted(set(alturas)) or [(z0 + z1) / 2]
    if len(alturas) > MAX_ALTURAS_BORDE:
        ctx.mirar("edge_heights_trimmed", clave, f"the edge distance of {clave[0]} in {clave[1]} changes at "
                  f"{len(alturas)} heights and is measured at {MAX_ALTURAS_BORDE} spread among them", connection=clave[0],
                  part=clave[1])
        alturas = [alturas[i] for i in np.unique(np.linspace(0, len(alturas) - 1, MAX_ALTURAS_BORDE).round()
                                                 .astype(int))]
    return alturas


def _malla(ctx: Contexto, pieza: str):
    if not hasattr(ctx, "_mallas"):
        ctx._mallas = {}
    if pieza not in ctx._mallas:
        ctx._mallas[pieza] = GA.malla(ctx.em.cuerpos[pieza].forma)
    return ctx._mallas[pieza]


def _aristas(ctx: Contexto, pieza: str) -> CO.Aristas:
    """Las aristas de la malla de la pieza donde gira hacia dentro."""
    if not hasattr(ctx, "_aristas"):
        ctx._aristas = {}
    if pieza not in ctx._aristas:
        ctx._aristas[pieza] = CO.aristas(_malla(ctx, pieza))
    return ctx._aristas[pieza]


def _uniones(ctx: Contexto, G, casos: list) -> tuple:
    L, em = ctx.L, ctx.em
    filas, cache = [], {}
    ctx._geo = (G, cache)
    cortes_vistos, tornillos = set(), set()
    for caso in casos:
        P = CI.Postura(L.cuerpos, caso.postura)
        for k in caso.cortes_uniones:
            nombre = f"{k['between'][0]}–{k['between'][1]}"
            if k["statically_indeterminate"]:
                for i in k["interfaces"]:
                    for uid in i["connections"]:
                        ctx.mirar("cut_without_forces", (caso.id, nombre), f"cut {nombre} is statically indeterminate in "
                                  f"{caso.id}: simulate does not give its forces and its connections are not checked", case=caso.id,
                                  cut=k["between"])
                continue
            cortes_vistos.add((caso.id, nombre, id(k)))
            cuerpo = _cuerpo_del_corte(L, k)
            F = P.vector_a_cero(cuerpo, k["force_n"])
            M = P.vector_a_cero(cuerpo, k["moment_nm"])
            p0 = P.a_cero(cuerpo, k["point_mm"])
            e_j, m_eje = None, 0.0
            if k["joint"] is not None:
                q, e = P.ejes[k["joint"]]
                e_j = P.vector_a_cero(cuerpo, e)
                # el momento a lo largo del eje de la junta (respecto a su recta) de lo que de verdad pasa por el corte
                # en este caso, también el par de bloqueo de otra junta camino de la base (encargo D5b, H15): va entero
                # por la salida; la rueda loca (el apoyo) gira libre y no lo lleva
                m_eje = float((np.asarray(k["moment_nm"], dtype=float)
                               + np.cross((np.asarray(k["point_mm"], dtype=float) - q) / 1000,
                                          np.asarray(k["force_n"], dtype=float))) @ e)
            varias = len(k["interfaces"]) > 1
            for i in k["interfaces"]:
                Mi = M
                if varias and e_j is not None and i["component_part"] != "output":
                    Mi = M - m_eje * e_j
                us = i["connections"]
                pos = np.array([em.tornillos[x][2] for x in us])
                ejes = np.array([em.tornillos[x][3] for x in us])
                a = ejes.mean(axis=0)
                if np.linalg.norm(a) < 1e-9 or np.min(ejes @ (a / np.linalg.norm(a))) < 0.999:
                    ctx.mirar("different_axes", (nombre, i["component_part"]), f"the screws of {nombre} ({i['component_part']}) are not "
                              "parallel: the load is shared out with their mean axis", cut=k["between"])
                    a = ejes[0] if np.linalg.norm(a) < 1e-9 else a
                radios = [(em.cabezas[x][1] or ER.CABEZA_D * em.tornillos[x][0]) / 2 for x in us]
                rep = UN.reparto(pos, a, F, Mi, p0, r_cabeza=min(radios))
                if rep.sin_brazo:
                    ctx.mirar("connection_without_lever_arm", (nombre, i["component_part"]), f"the screws of {nombre} ({i['component_part']}) cannot "
                              "balance the bending or the torque that reaches them (only one, or in line): the radius "
                              "of the head is taken as the lever arm", cut=k["between"])
                for n_, uid in enumerate(us):
                    tornillos.add(uid)
                    filas += _filas_tornillo(ctx, G, cache, caso, k, i["component_part"], uid, rep.cortante[n_],
                                             rep.axil[n_])
    _traccion_de_las_roscas(ctx, filas)
    return filas, {"cuts": len(cortes_vistos), "screws": len(tornillos)}


def _fila(caso: Caso, k: dict, parte, uid: str, modo: str, f: dict, factor: float | None, **extra) -> dict:
    coef = f.get("safety_factor")
    unidad = next((x.split("_", 1)[1] for x in f if x.startswith("demand_")), None)
    fila = {"connection": uid, "case": caso.id, "cut": k["between"], "interface": parte, "mode": modo,
            "by": f.get("by", "formula"), "unit": unidad,
            "demand": _r(f.get(f"demand_{unidad}")), "allowable": _r(f.get(f"allowable_{unidad}")),
            "safety_factor": _r(coef),
            "safety_factor_on_datasheet": _r(None if coef is None else (coef / factor if factor else coef))}
    for clave, v in {**f, **extra}.items():
        if clave in (f"demand_{unidad}", f"allowable_{unidad}", "safety_factor", "by"):
            continue
        fila[clave] = _r(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
    return fila


def _filas_tornillo(ctx: Contexto, G, cache: dict, caso: Caso, k: dict, parte, uid: str, cortante, axil: float):
    em, L = ctx.em, ctx.L
    u = em.uniones[uid]
    d, largo, p, eje = em.tornillos[uid]
    v = float(np.linalg.norm(cortante))
    filas = []
    geo = {"d_mm": d, "shear_n": v, "axial_n": axil}
    if MA.paso(d) is None:
        ctx.mirar("screw_without_pitch", uid, f"the screw of {uid} is M{_num(d)} and the pitch table of holds goes from "
                  "M2 to M5: neither the screw nor its thread is checked", connection=uid)
    else:
        filas.append(_fila(caso, k, parte, uid, "screw_shear", UN.cizalla_tornillo(v, d), None, **geo))
        filas.append(_fila(caso, k, parte, uid, "screw_tension", UN.traccion_tornillo(axil, d), None, **geo))
    direccion = cortante / v if v > 1e-12 else np.array([1.0, 0, 0])
    for x in u["joins"]:
        if x in L.fichas:
            continue
        pz = ctx.piezas[x]
        gu = _geo_union(ctx, G, cache, uid, x)
        if gu.tramo is None or not gu.t:
            ctx.mirar("screw_without_length", (uid, x), f"the axis of {uid} does not go through material of {x}: neither "
                      "the crushing under the screw nor the edge is checked (fits says whether it clamps)", connection=uid, part=x)
            continue
        adm, nz = MA.admisible(pz.material, direccion, pz.normal, caso.factor)
        extra = {"part": x, "material": pz.material.clave, "nz": nz, "direction": _rv(direccion),
                 "allowable_tension_mpa": adm, **geo}
        filas.append(_fila(caso, k, parte, uid, "bearing", UN.aplastamiento(v, d, gu.t, adm), caso.factor,
                           **extra))
        if gu.abierto:
            ctx.mirar("open_hole", (uid, x), f"{uid} goes through an open slot of {x}: the edge distance "
                      "is not calculated", connection=uid, part=x)
        elif gu.e is None:
            ctx.mirar("edge_not_measured", (uid, x), f"the edge distance of {uid} in {x} could not be measured",
                      connection=uid, part=x)
        else:
            b = UN.borde(gu.e, d, v, gu.t, adm, GA.HOLGURA)
            filas.append(_fila(caso, k, parte, uid, "edge_distance", b, caso.factor if b["by"] == "formula"
                               else None, **extra))
            if b["near"]:
                ctx.mirar("edge_too_close", (uid, x), f"{uid} is {_num(round(gu.e, 3))} mm from the edge of {x}, between "
                          f"1.5·d and 3·d (d = {_num(d)}): in a printed part, a hole near the edge breaks sooner",
                          connection=uid, part=x, distance_mm=_r(gu.e))
        if gu.agarre is not None and MA.paso(d) is not None:
            if gu.agarre <= 0:
                ctx.mirar("thread_without_grip", (uid, x), f"{uid} does not thread into {x}", connection=uid, part=x)
            else:
                filas.append(_fila(caso, k, parte, uid, "pull_out",
                                   UN.arrancamiento(axil, d, gu.agarre, pz.material.z_estrella, caso.factor),
                                   caso.factor, **extra))
    if u["screw"]["threads_into"] == "plastic" and "mounting_hole" in u:
        comp = u["joins"][-1]
        filas.append(_fila(caso, k, parte, uid, "pull_out", {"demand_n": axil, "allowable_n": None,
                                                                  "safety_factor": None}, None,
                           component=comp, **geo))
        ctx.mirar("thread_without_data", uid, f"{uid} threads into {comp} and its datasheet does not give the material of the housing: "
                  "pull-out is not calculated", connection=uid, component=comp)       # la tracción, `_traccion_de_las_roscas`
    return filas


def _traccion_de_las_roscas(ctx: Contexto, filas: list):
    """En cada aviso `thread_without_data`, lo que esa rosca tiene que aguantar: la mayor tracción de todos los casos. Sus filas
    van sin coeficiente, así que de esa unión el recibo suele llevar otra (encargo 5b, M1)."""
    mayor: dict = {}
    for f in filas:
        if f.get("component") and f["demand"] > mayor.get(f["connection"], (0.0, None))[0]:
            mayor[f["connection"]] = f["demand"], f["case"]
    for x in ctx.a_mirar:
        if x["type"] == "thread_without_data":
            x["axial_n"], x["case"] = mayor.get(x["connection"], (0.0, None))
            x["text"] += (f"; in the worst case it has to hold {_num(round(x['axial_n'], 3))} N of tension ({x['case']})"
                           if x["axial_n"] else "; in the calculated cases no tension reaches it")


# ------------------------------------------------------------------------------------------------------------------
# Secciones
# ------------------------------------------------------------------------------------------------------------------
@dataclass
class Tramo:
    pieza: str
    origen: np.ndarray
    u: np.ndarray
    e1: np.ndarray
    e2: np.ndarray
    largo: float
    estaciones: list                   # [(s, [rama: (geometría para calcular, geometría maciza, cáscara?)])]
    vacias: list
    cargas_s: list = field(default_factory=list)      # la s de cada punto de carga
    extremos: tuple = ()                               # los dos puntos de carga del tramo (a, b): {nombre, punto, …}
    puntos: list = field(default_factory=list)         # todos los puntos de carga
    tornillos: dict = field(default_factory=dict)      # tornillo → su s
    entre: list = field(default_factory=list)          # [(desde, hasta)]: lo que ocupan los tornillos de cada corte

    def carga_en(self, s: float) -> bool:
        """¿El extremo del tramo que cae hacia s es una carga declarada?"""
        return not self.extremos[0 if s < 0 else 1]["connections"]


def _puntos_de_carga(ctx: Contexto, pid: str) -> tuple:
    """([(punto, zona, es salida, nombre)], ...) de la pieza con las juntas a cero: el centro de las uniones de cada
    corte en que está (con su zona: hasta dónde llegan sus uniones a lo largo de u más un diámetro) y cada carga
    declarada en ella."""
    L, em = ctx.L, ctx.em
    vistos, out = set(), []
    for caso in ctx.cargas["cases"]:
        for k in caso["cuts"]:
            if pid not in k["between"]:
                continue
            clave = tuple(k["between"])
            if clave in vistos:
                continue
            vistos.add(clave)
            us = [x for i in k["interfaces"] for x in i["connections"]]
            pos = np.array([em.tornillos[x][2] for x in us])
            out.append({"point": pos.mean(axis=0), "connections": us, "output": k["joint"] is not None,
                        "name": f"cut {k['between'][0]}–{k['between'][1]}", "load": None,
                        "interfaces": [(i["component_part"], list(i["connections"])) for i in k["interfaces"]]})
    for c in L.c.get("payloads", []):
        if c["on"] == pid:
            out.append({"point": np.asarray(c["position_mm"], dtype=float), "connections": [], "output": False,
                        "name": f"load {c['id']}", "load": c["id"], "interfaces": []})
    return out


def _tramo(ctx: Contexto, pid: str) -> Tramo | None:
    pts = _puntos_de_carga(ctx, pid)
    distintos = []
    for x in pts:
        if all(np.linalg.norm(x["point"] - y["point"]) > 1e-6 for y in distintos):
            distintos.append(x)
    if len(distintos) < 2:
        return None
    mejor, sujeta = None, any(x["connections"] for x in distintos)
    for i, a in enumerate(distintos):
        for b in distintos[i + 1:]:
            if sujeta and not (a["connections"] or b["connections"]):   # de una carga a otra no: de donde se sujeta, a la más lejana
                continue
            dd = float(np.linalg.norm(a["point"] - b["point"]))
            if mejor is None or dd > mejor[0] + 1e-9:
                mejor = (dd, a, b)
    largo, a, b = mejor
    if b["output"] and not a["output"]:
        a, b = b, a
    u = (b["point"] - a["point"]) / largo
    e1, e2 = GA.base(u)
    tornillos = {y: float((ctx.em.tornillos[y][2] - a["point"]) @ u) for x in pts for y in x["connections"]}
    entre = [(min(tornillos[y] for y in x["connections"]), max(tornillos[y] for y in x["connections"])) for x in pts
             if x["connections"]]
    # Del primer tornillo al último, no solo entre los centros (encargo C12, D-170): junto a ellos la carga entra
    # tornillo a tornillo
    desde = min([0.0] + [x for x, _ in entre])
    hasta = max([largo] + [x for _, x in entre])
    # y si una carga cuelga de un ojo, hasta donde se cierra: los dos lados del ojo trabajan juntos (D-198)
    if not a["connections"]:
        desde = min(desde, -_hasta_que_cierra(_malla(ctx, pid), a["point"], -u))
    if not b["connections"]:
        hasta = max(hasta, largo + _hasta_que_cierra(_malla(ctx, pid), b["point"], u))
    paso = ctx.paso
    todas = [i * paso for i in range(math.ceil(desde / paso - 1e-9), math.floor(hasta / paso + 1e-9) + 1)]
    todas += [x for x in (desde, hasta) if min(abs(x - y) for y in todas) > 1e-6]
    estaciones = sorted({round(x, 9) for x in todas + _estaciones_de_malla(ctx, pid, a["point"], u, desde, hasta)})
    return Tramo(pid, a["point"], u, e1, e2, largo, estaciones, [],
                 [float((x["point"] - a["point"]) @ u) for x in pts], (a, b), pts, tornillos, entre)


def _hasta_que_cierra(malla, p, u) -> float:
    """Si la carga está en el hueco de un ojo, cuánto hay de ella, hacia u, a donde el ojo se cierra (con un poco más de
    material detrás, para ver los dos lados juntos); 0 si no está en un hueco o no se cierra."""
    from shapely.geometry import MultiPolygon, Point
    from shapely.ops import nearest_points
    e1, e2 = GA.base(u)
    o = Point(0.0, 0.0)
    caras = sorted(GA.cortes(malla, p, u, e1, e2, [0.0])[0], key=lambda g: g.distance(o))
    if len(caras) < 2 or caras[0].distance(o) < 1e-3 or MultiPolygon(caras).convex_hull.distance(o) > 1e-3:
        return 0.0                                         # en el material o en el aire, no en un ojo
    # la carga se mira a media hondura del ojo: declarada en una cara de la pieza, con u algo inclinado, se saldría de ella
    x, y = nearest_points(caras[0], caras[1])
    w = np.array([y.x - x.x, y.y - x.y])
    c = np.array(MultiPolygon(caras[:2]).centroid.coords[0])
    c = c - (c @ w) / max(float(w @ w), 1e-12) * w         # sin moverla de un lado del ojo al otro
    p = np.asarray(p, dtype=float) + c[0] * e1 + c[1] * e2
    alturas = [k * OJO_PASO_MM for k in range(int(OJO_MM / OJO_PASO_MM) + 1)]
    dentro = [any(g.distance(o) < 1e-3 for g in caras) for caras in GA.cortes(malla, p, u, e1, e2, alturas)]
    if not any(dentro):
        return 0.0
    k = dentro.index(True)
    return alturas[k] + (OJO_PASO_MM if k + 1 < len(dentro) and dentro[k + 1] else 0.0)


def _separadas(x: np.ndarray) -> np.ndarray:
    """Las de x (ordenadas) que distan SEPARA_MM o más de la anterior que queda."""
    quedan = [x[0]]
    for y in x[1:]:
        if y - quedan[-1] >= SEPARA_MM:
            quedan.append(y)
    return np.array(quedan)


def _estaciones_de_malla(ctx: Contexto, pid: str, origen, u, desde: float, hasta: float) -> list:
    """Donde cambia la sección (encargo C6-A, 3.4): el punto medio de cada dos cotas consecutivas distintas
    (> COTA_DISTINTA_MM) de los vértices de la malla proyectados sobre u, dentro del tramo, cada SEPARA_MM como poco; y
    siempre a los dos lados de cada esquina viva (encargo C12), por cerca que estén. Más de MAX_ESTACIONES: se toman
    MAX_ESTACIONES repartidas y stations_trimmed."""
    v = np.asarray(_malla(ctx, pid).vertices, dtype=float)
    cotas = np.unique(np.clip((v - origen) @ u, desde, hasta))
    if len(cotas) < 2:
        return []
    cotas = cotas[np.r_[True, np.diff(cotas) > COTA_DISTINTA_MM]]
    medios = _separadas((cotas[:-1] + cotas[1:]) / 2)
    ar = _aristas(ctx, pid)
    viva = ~np.isfinite(ar.radio)
    juntas = np.concatenate([(x[viva] - origen) @ u for x in (ar.p0, ar.p1)])
    juntas = np.unique(np.round(np.concatenate([juntas - JUNTO_MM, juntas + JUNTO_MM]), 6))
    medios = np.unique(np.concatenate([medios, juntas[(juntas > desde) & (juntas < hasta)]]))
    if len(medios) > MAX_ESTACIONES:
        ctx.mirar("stations_trimmed", pid, f"{pid} changes section at {len(medios)} places along its stretch "
                  f"and {MAX_ESTACIONES} spread among them are checked: a change between two of them may go unseen",
                  part=pid, upper_bounds=len(medios))
        medios = medios[np.unique(np.linspace(0, len(medios) - 1, MAX_ESTACIONES).round().astype(int))]
    return [float(x) for x in medios]


@dataclass
class RamaGeo:
    maciza: object                     # las caras de la rama juntas
    calculo: object | None             # lo que cuenta (cáscara o maciza); None: área resistente 0
    cascara: bool                      # se calcula con la cáscara
    partes: list = field(default_factory=list)   # [(cara, SE.Cascara)] con relleno < 100 %
    k_torsion: float | None = None     # mm³, de `calculo`
    k_torsion_maciza: float | None = None
    caras: list = field(default_factory=list)    # las caras que la forman, sueltas
    ventana: tuple | None = None       # (desde, hasta) de la ventana o el agujero que las separa, a lo largo de u
    _calc: SE.RamaCalc | None = None
    _calc_maciza: SE.RamaCalc | None = None
    _props_caras: list | None = None
    _casco: object = None

    def casco(self):
        """Lo que ocupa, sin entrantes."""
        if self._casco is None:
            self._casco = self.maciza.convex_hull
        return self._casco

    def centro(self) -> np.ndarray:
        """El centro de su contorno, sin que un agujero lo mueva."""
        c = self.casco().centroid
        return np.array([c.x, c.y])

    def calc(self) -> SE.RamaCalc:
        if self.calculo is self.maciza and not self.cascara and self.k_torsion == self.k_torsion_maciza:
            return self.calc_maciza()
        if self._calc is None:
            self._calc = SE.RamaCalc(self.calculo, SE.CORTANTE_CASCARA if self.cascara else SE.CORTANTE_MAX,
                                     self.k_torsion)
        return self._calc

    def calc_maciza(self) -> SE.RamaCalc:
        if self._calc_maciza is None:
            self._calc_maciza = SE.RamaCalc(self.maciza, SE.CORTANTE_MAX, self.k_torsion_maciza)
        return self._calc_maciza

    def props_caras(self) -> list:
        if self._props_caras is None:
            self._props_caras = [SE.propiedades(x) for x in self.caras]
        return self._props_caras


def _piel(pz: Pieza) -> SE.Piel | None:
    """Los gruesos de piel de la impresión; None con relleno 100 % (la sección es maciza)."""
    a = pz.ajustes
    if a is None or a["infill_pct"] >= 100:
        return None
    return SE.Piel(int(a["perimeters"]) * float(a["wall_width"]), int(a["layers_above"]) * float(a["layer_height"]),
                   int(a["layers_below"]) * float(a["layer_height"]))


def _rama_geo(grupo: list, piel: SE.Piel | None, b) -> RamaGeo:
    from shapely.ops import unary_union
    maciza = unary_union(grupo)
    k_mac = SE.k_torsion_maciza(maciza)
    if piel is None:
        return RamaGeo(maciza, maciza, False, k_torsion=k_mac, k_torsion_maciza=k_mac, caras=list(grupo))
    partes = [(f, SE.cascara(f, piel, b)) for f in grupo]
    if all(c.maciza for _, c in partes):
        return RamaGeo(maciza, maciza, False, partes, k_mac, k_mac, list(grupo))
    cuenta = [c.geometria for _, c in partes if c.geometria is not None]
    calculo = unary_union(cuenta) if cuenta else None
    if calculo is not None and (calculo.is_empty or calculo.area <= 1e-9):
        calculo = None
    k = None if calculo is None else SE.k_torsion_cascara(partes, calculo, piel, b, (maciza, k_mac))
    return RamaGeo(maciza, calculo, True, partes, k, k_mac, list(grupo))


def _geometria_de_estaciones(ctx: Contexto, t: Tramo) -> list:
    """[(s, [RamaGeo]), …]."""
    pz = ctx.piezas[t.pieza]
    m = _malla(ctx, t.pieza)
    alturas = sorted({round(s, 9) for s in t.estaciones})
    # y un poco más allá de los dos extremos: lo que une dos caras puede quedar fuera del tramo
    pasos = [k * PASO_UNION_MM for k in range(1, int(round(AGRUPA_MM / PASO_UNION_MM)) + 1)]
    todas = sorted({round(x, 9) for x in alturas + [alturas[0] - x for x in pasos] + [alturas[-1] + x for x in pasos]})
    planos = dict(zip(todas, GA.cortes(m, t.origen, t.u, t.e1, t.e2, todas)))

    def vecinos(s):                # los planos ya cortados a ± AGRUPA_MM, del más cercano al más lejano
        return [planos[h] for h in sorted((h for h in todas if abs(h - s) <= AGRUPA_MM), key=lambda h: abs(h - s))]
    piel = _piel(pz)
    b = SE.direccion_b(pz.normal, t.u, t.e1, t.e2)
    con = []
    for s in t.estaciones:
        if planos[round(s, 9)]:
            con.append((s, planos[round(s, 9)]))
        elif not any(a < s < b for a, b in t.entre):         # entre dos orejas de una misma unión no va nada por la pieza
            t.vacias.append(s)
    solas = [(s, [RamaGeo(f, f, False) for f in caras]) for s, caras in con]
    lleva = _ramas_que_llevan(solas, t.cargas_s, *_cadenas(solas), _anclas(ctx, t, solas), _entra_en(t)) if \
        any(len(caras) > 1 for _, caras in con) else [[True] * len(caras) for _, caras in con]
    out = []
    for (s, caras), ok in zip(con, lleva):
        grupos = []
        for g in _agrupar(caras, lambda s=s: vecinos(s)):
            # un pico de una pared inclinada que sale por encima de la sección no trabaja con ella (D-197)
            si = [f for f, x in zip(caras, ok) if x and any(f is y for y in g)]
            grupos += [si, *([f] for f in g if not any(f is y for y in si))] if si else [g]
        out.append((s, [_rama_geo(grupo, piel, b) for grupo in grupos]))
    return out


def _dentro(forma, punto, tol: float = 1e-3) -> bool:
    """¿El punto (mm, sistema del conjunto) está dentro del sólido o en su borde?"""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    c = BRepClass3d_SolidClassifier(forma, gp_Pnt(*map(float, punto)), tol)
    return c.State() in (TopAbs_IN, TopAbs_ON)


def _carga_fuera(ctx: Contexto, t: Tramo, geo: list) -> dict | None:
    """Si uno de los extremos del tramo es una carga declarada cuyo punto no está en la pieza y entre la última estación
    con material y ella todas las estaciones están vacías (el tramo se sale de la pieza para llegar a ella), lo que dice
    el «a mirar» `stretch_outside_material`: la viga recta hasta un punto de fuera no es la pieza (la carga entra por
    otra cara), y cerca de donde sale su sección se queda en nada: el coeficiente sería inventado. Si no, None. Una
    carga en el aire entre los brazos de una horquilla no cuenta: sus estaciones tienen material."""
    if not t.vacias or not geo:
        return None
    forma = ctx.em.cuerpos[t.pieza].forma
    con = [s for s, _ in geo]
    a, b = t.extremos
    for x, otro, ultima, vacias in ((b, a, max(con), [v for v in t.vacias if v > max(con)]),
                                   (a, b, min(con), [v for v in t.vacias if v < min(con)])):
        if x["connections"] or not vacias or _dentro(forma, x["point"]):
            continue
        sale = min(vacias) if x is b else max(vacias)
        return {"load": x["name"], "from": otro["name"], "s_mm": _r(sale), "last_with_material_mm": _r(ultima),
                "text": f"the point of {x['name']} is outside {t.pieza}: the straight stretch from {otro['name']} "
                         f"leaves the material between s = {_num(round(min(ultima, sale), 3))} and "
                         f"{_num(round(max(ultima, sale), 3))} mm and its sections are not calculated (the load enters the "
                         "part somewhere else, which the assembly does not say: declare it where it enters)"}
    return None


def _cadenas(geo: list) -> tuple:
    """(suc, pre): por estación y rama, las ramas de la estación siguiente (anterior) con que se solapa."""
    n = len(geo)
    suc = [[[] for _ in ramas] for _, ramas in geo]
    pre = [[[] for _ in ramas] for _, ramas in geo]
    for i in range(n - 1):
        for a, ra in enumerate(geo[i][1]):
            for b, rb in enumerate(geo[i + 1][1]):
                if ra.maciza.intersects(rb.maciza) and ra.maciza.intersection(rb.maciza).area > 1e-9:
                    suc[i][a].append(b)
                    pre[i + 1][b].append(a)
    return suc, pre


def _anclas(ctx: Contexto, t: Tramo, geo: list) -> list:
    """Por estación, {rama: las interfaces que entran en ella por un tornillo} (el eje del tornillo la cruza a menos de
    un diámetro)."""
    from shapely.geometry import LineString
    out: list = [{} for _ in geo]
    de = {x: (tuple(k["between"]), i["component_part"]) for caso in ctx.cargas["cases"] for k in caso["cuts"]
          if t.pieza in k["between"] for i in k["interfaces"] for x in i["connections"]}
    for uid, s_t in t.tornillos.items():
        d, largo, p, eje = ctx.em.tornillos[uid]
        a, b = (np.asarray(p) - t.origen, np.asarray(p) + largo * np.asarray(eje) - t.origen)
        linea = LineString([(a @ t.e1, a @ t.e2), (b @ t.e1, b @ t.e2)])
        for i, (s, ramas) in enumerate(geo):
            if abs(s - s_t) <= d:
                for a, r in enumerate(ramas):
                    if r.maciza.distance(linea) <= d / 2 + 0.3:
                        out[i].setdefault(a, set()).add(de[uid])
    return out


def _entra_en(t: Tramo) -> list:
    """Por punto de carga, (s, su sitio en el plano)."""
    d = [x["point"] - t.origen for x in t.puntos]
    return [(float(v @ t.u), (float(v @ t.e1), float(v @ t.e2))) for v in d]


def _ramas_que_llevan(geo: list, cargas_s: list, suc: list, pre: list, anclas: list | None = None,
                      sitios: list | None = None) -> list:
    """Por estación, si cada rama lleva carga (encargo C6-A, 3.6). Dos ramas de estaciones consecutivas van en la misma
    cadena si sus caras se solapan. Una rama no lleva si su cadena, hacia −u o hacia +u, se acaba sin fundirse con
    otra antes de la primera o la última estación del tramo (un cabo, una aleta). Decisión C6-A: se acaba «llegando»
    también si entre esa estación y la siguiente hay un punto de carga; y si entra en ella un tornillo (`anclas`). Con
    `sitios` (_entra_en), solo si la carga cae en esa rama, o en ninguna: entonces está en el aire entre ellas."""
    from shapely.geometry import Point
    n = len(geo)
    anclas = anclas or [{} for _ in geo]

    def carga_entre(i, j, a):
        lo, hi = sorted((geo[i][0], geo[j][0]))
        if sitios is None:
            return any(lo - 1e-6 <= x <= hi + 1e-6 for x in cargas_s)
        for s, p in sitios:
            if lo - 1e-6 <= s <= hi + 1e-6:
                lejos = [r.maciza.distance(Point(*p)) for r in geo[i][1]]
                if lejos[a] <= EN_LA_RAMA_MM or min(lejos) > EN_LA_RAMA_MM:
                    return True
        return False

    def recorre(orden, atras, delante, paso):
        res = [[False] * len(ramas) for _, ramas in geo]
        for i in orden:
            for a in range(len(geo[i][1])):
                j = i + paso
                if j < 0 or j >= n or a in anclas[i]:
                    res[i][a] = True
                elif not atras[i][a]:
                    res[i][a] = carga_entre(i, j, a)
                elif len(atras[i][a]) > 1 or len(delante[j][atras[i][a][0]]) > 1:
                    res[i][a] = True                   # se funde con otra
                else:
                    res[i][a] = res[j][atras[i][a][0]]
        return res
    hacia_atras = recorre(range(n), pre, suc, -1)
    hacia_delante = recorre(range(n - 1, -1, -1), suc, pre, 1)
    return [[x and y for x, y in zip(a, b)] for a, b in zip(hacia_atras, hacia_delante)]


def _agrupar(caras: list, vecinos: list) -> list:
    """Las caras de una estación en ramas: dos caras van juntas si las separa ≤ AGRUPA_MM en el plano y alguna cara de
    los planos a ± AGRUPA_MM las toca a las dos (las une el material alrededor de un agujero). `vecinos`: esos planos o
    una función que los da."""
    n = len(caras)
    padre = list(range(n))
    planos = None

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if caras[i].distance(caras[j]) > AGRUPA_MM:
                continue
            if planos is None:
                planos = vecinos() if callable(vecinos) else vecinos
            ci, cj = caras[i].buffer(1e-6), caras[j].buffer(1e-6)
            if any(f.intersects(ci) and f.intersects(cj) for plano in planos for f in plano):
                padre[raiz(i)] = raiz(j)
    grupos: dict = {}
    for i in range(n):
        grupos.setdefault(raiz(i), []).append(caras[i])
    return list(grupos.values())


def _cortes_que_pasan(caso: Caso) -> list:
    """Los cortes con lo que de verdad pasa por ellos en el caso: en un bloqueo construido, los del fichero (el de la
    salida, con el par de bloqueo) y los construidos con el Δ (uno por corte); si no, los de las secciones."""
    if caso.delta is None:
        return caso.cortes_secciones
    return list({tuple(k["between"]): k for k in caso.cortes_uniones}.values())


def _cargas_de_pieza(ctx: Contexto, caso: Caso, pid: str, P: CI.Postura, cortes: list | None = None) -> list:
    """Las cargas de la pieza en el caso: lo que le llega por cada corte en que está (de serie, los de las secciones;
    o los `cortes` dados) y el peso de lo que va en su nodo."""
    L = ctx.L
    out = []
    cuerpo = L.cuerpo(pid)
    for k in (caso.cortes_secciones if cortes is None else cortes):
        if k["statically_indeterminate"] or pid not in (k["on_body"], k["from_body"]):
            continue
        signo = 1.0 if k["on_body"] == pid else -1.0
        cu = _cuerpo_del_corte(L, k)
        par, extra = None, {}
        if k["joint"] is not None:
            par = (P.vector_a_cero(cu, P.ejes[k["joint"]][1]), signo * float(k["axis_moment_nm"]))
            sal = [x for i in k["interfaces"] if i["component_part"] == "output" for x in i["connections"]]
            if sal:                    # el par entra por los tornillos de la salida
                extra["near"] = np.mean([ctx.em.tornillos[x][2] for x in sal], axis=0)
                extra["idler"] = len(k["interfaces"]) > 1
        c = SE.Carga(f"cut {k['between'][0]}–{k['between'][1]}", P.a_cero(cu, k["point_mm"]),
                     signo * P.vector_a_cero(cu, k["force_n"]), signo * P.vector_a_cero(cu, k["moment_nm"]),
                     punto_de_tramo=True, par_eje=par, extra=extra)
        c.tornillos = _en_tornillos(ctx, k, c, pid)
        out.append(c)
    g0 = P.vector_a_cero(cuerpo, ctx.g)
    for m in ctx.masas:
        if m.nodo != pid:
            continue
        out.append(SE.Carga(f"weight of {m.id}", np.asarray(m.centro_mm, dtype=float), m.masa_g / 1000 * g0, np.zeros(3),
                            punto_de_tramo=m.tipo == "payload", masa=m.id))
    return out


def _repartir_cargas(t: Tramo, cargas: list):
    """El peso de una carga declarada que entra en la pieza por varias ramas, entre ellas."""
    entra = {x["load"]: x["goes_in"] for x in t.puntos if x["load"] is not None and len(x["goes_in"]) > 1}
    for k in cargas:
        ps = entra.get(k.masa) if k.masa is not None and k.punto_de_tramo else None
        if ps:
            k.tornillos = [SE.EnTornillo(p, f, m) for p, f, m in SE.en_tornillos(ps, k.fuerza, k.momento, k.punto)]


def _salidas_del_par(t: Tramo, e, kw: dict) -> tuple:
    """Lo que el par añadido Δ mete en un corte fuera del tramo: [(por qué no es seguro o None, deltas)], con los deltas en la
    forma de secciones._deltas (encargo C13, D-184). El tope no está declarado: Δ puede salir por cualquier punto de carga
    de la pieza. Por otra unión sale como par, entero. Por una carga declarada, como la fuerza que hace ese par a su
    distancia del eje de la junta; y en la más lejana, mientras el material avanza hacia ella, entero y constante, como en
    el tramo. El eje de la rueda loca empuja lo que haga falta para no moverse (apoyo.py). Que se trabe lo más lejano es lo
    que se supone siempre; lo demás, una duda."""
    if not kw:
        return [(None, [None])]
    eje, nm = kw["delta"]
    dentro = [e.suelto.lado(p) for p, _, _ in kw["screws_delta"]]
    if any(dentro) and not all(dentro):
        return [(None, SE._deltas(kw["delta"], e.suelto.lado, kw["screws_delta"], (1, -1)))]
    dentro, cero = dentro[0], np.zeros(3)
    signo = -1.0 if dentro else 1.0                          # lo que se suelta lleva el par: lo de enfrente, al revés
    out: dict = {}
    for x in t.puntos:
        if set(x["connections"]) & set(kw["connections"]):
            continue
        lejana = any(x is y for y in t.extremos)
        r = x["point"] - kw["near"]
        r = r - float(r @ eje) * eje
        w, fuerza = 1.0, cero
        if not x["connections"] and float(np.linalg.norm(r)) > PALANCA_MIN_MM:
            x0, x1 = (math.cos(math.radians(g)) for g in (PAR_NADA_GRADOS, PAR_ENTERO_GRADOS))
            w = min(1.0, max(0.0, (abs(float(e.propios[0][1][1] @ t.u)) - x0) / (x1 - x0))) if lejana else 0.0
            fuerza = (1 - w) * nm * 1000 / float(r @ r) * np.cross(eje, r)
        ps = x["goes_in"]
        todas = [(p, f, m + w * nm * eje / len(ps)) for p, f, m in SE.en_tornillos(ps, fuerza, cero, x["point"])]
        apoyo = kw.get("idler")
        empuje = None if apoyo is None else apoyo.empuje(todas)
        if empuje is not None:
            todas.append((apoyo.punto, empuje, cero))
        partes = [(p, signo * f, signo * m) for p, f, m in todas if e.suelto.lado(p) != dentro]
        if partes:
            que = "locks" if not lejana else "idler" if apoyo is not None and empuje is None else None
            out.setdefault(que, []).extend([[(p, sg * f, sg * m) for p, f, m in partes] for sg in (1, -1)])
    return [(None, out.pop(None, [None])), *out.items()]


def _salidas_de(t: Tramo, e, kw: dict) -> tuple:
    """_salidas, contando lo que se suelta por la estación: +1 si el par puede salir por una carga de las que se sueltan."""
    otros = [e.suelto.lado(p) for x in t.puntos if not set(x["connections"]) & set(kw["connections"]) for p in x["goes_in"]]
    return tuple(sg for sg in (1, -1) if any(x == (sg > 0) for x in otros)) or (1, -1)


def _apoyo(ctx: Contexto, t: Tramo, arb, cortes: list, sal: list, eje, hechos: dict):
    """La rueda loca del corte por cuyos tornillos `sal` entra el par añadido (apoyo.Apoyo), o None si no tiene."""
    x = next((x for x in t.puntos if set(x["connections"]) & set(sal)), None)
    otros = [] if x is None else [y for y in x["connections"] if y not in sal]
    if not otros or arb is None:
        return None
    clave = (x["name"], tuple(np.round(eje, 6)))
    if clave not in hechos:
        p = np.mean([_en_la_pieza(ctx, y, t.pieza) for y in otros], axis=0)
        c = next((c for c in arb.caminos if c.nombre.startswith(x["name"]) and
                  float(np.linalg.norm(arb.centros[c.carga] - p)) < 1e-6), None)
        hechos[clave] = None if c is None else AY.Apoyo(arb, arb.entero(c), cortes, p, eje)
    return hechos[clave]


def _con_su_peso(cargas: list, pid: str, suelto) -> list:
    """Las cargas con el peso de la pieza repartido: el del trozo que se suelta, en su centro."""
    return [SE.Carga(k.nombre, suelto.centro, suelto.fraccion * k.fuerza, k.momento, masa=pid) if k.masa == pid else k
            for k in cargas]


def _en_la_pieza(ctx: Contexto, uid: str, pid: str) -> np.ndarray:
    """El punto del eje del tornillo a media pared de la pieza: por ahí le entra la fuerza."""
    _, largo, p, eje = ctx.em.tornillos[uid]
    g, cache = ctx._geo
    tramo = _geo_union(ctx, g, cache, uid, pid).tramo
    z = 0.0 if tramo is None else (max(tramo[0], 0.0) + min(tramo[1], largo)) / 2
    return np.asarray(p, dtype=float) + z * np.asarray(eje, dtype=float)


def _en_tornillos(ctx: Contexto, k: dict, c: SE.Carga, pid: str) -> list:
    """La carga de un corte, tornillo a tornillo (encargo C12): la fuerza y el momento, entre todos; el par de la junta,
    solo por los de la salida (la rueda loca gira libre)."""
    us = [x for i in k["interfaces"] for x in i["connections"]]
    pos = [_en_la_pieza(ctx, x, pid) for x in us]
    par = np.zeros(3) if c.par_eje is None else float(c.par_eje[1]) * np.asarray(c.par_eje[0], dtype=float)
    out = {x: SE.EnTornillo(np.asarray(p, dtype=float), f, m)
           for x, (p, f, m) in zip(us, SE.en_tornillos(pos, c.fuerza, c.momento - par, c.punto))}
    salida = [x for i in k["interfaces"] if i["component_part"] == "output" for x in i["connections"]] or us
    if np.linalg.norm(par) > 0:
        for x, (_, f, m) in zip(salida, SE.en_tornillos([out[x].punto for x in salida], np.zeros(3), par, c.punto)):
            out[x].f_par, out[x].m_par = f, m
    return list(out.values())


def _equilibrio(cargas: list, centro) -> bool:
    F, M = SE.resultante(cargas, centro)
    f_max = max((float(np.linalg.norm(k.fuerza)) for k in cargas), default=0.0)
    m_max = max((float(np.linalg.norm(k.momento + np.cross((k.punto - centro) / 1000, k.fuerza))) for k in cargas),
                default=0.0)
    return float(np.linalg.norm(F)) <= EQUILIBRIO * f_max + 1e-12 and \
        float(np.linalg.norm(M)) <= EQUILIBRIO * m_max + 1e-12


def _secciones(ctx: Contexto, casos: list, estaciones_json=None, menor: float | None = None) -> tuple:
    """(filas, estaciones, medido, por pieza sus casos con todo lo calculado). Con `menor` (el coeficiente más bajo de lo ya
    calculado), en vez de lo último, qué arreglaría la pieza que manda si no llega al mínimo ({pieza: `_que_seccion`}), y
    `ctx.junto` se queda vacío: con un robot entero, guardar lo de todas las piezas no cabe en memoria."""
    L = ctx.L
    filas, alternativas = [], {}
    estaciones_json = [] if estaciones_json is None else estaciones_json
    n_estaciones, n_piezas = 0, 0
    for p in L.c["parts"]:
        pid = p["id"]
        pz = ctx.piezas[pid]
        if pz.ajustes is None:
            ctx.sin_calcular(pid, None, None, "its print receipt does not give the settings and it is not known what carries the load")
            filas.append({"part": pid, "case": None, "status": "no_settings", "safety_factor": None})
            continue
        if pz.no_pasa:
            ctx.mirar("print_receipt_does_not_pass", pid, f"the print receipt of {pid} says “{pz.no_pasa[0]}” "
                      f"({pz.no_pasa[1]}): what is calculated is the CAD part, not the one that would come out printed", part=pid)
        t = _tramo(ctx, pid)
        if t is None:
            filas.append(_sin_tramo(ctx, casos, pid))
            continue
        geo = _geometria_de_estaciones(ctx, t)
        fuera = _carga_fuera(ctx, t, geo)
        if fuera is not None:          # encargo D5b, H14: el tramo hasta una carga de fuera de la pieza no se calcula
            ctx.mirar("stretch_outside_material", pid, fuera.pop("text"), part=pid, **fuera)
            ctx.sin_calcular(pid, None, None, "the stretch to one of its loads leaves the part")
            filas.append({"part": pid, "case": None, "status": "outside_the_material", "safety_factor": None})
            continue
        if t.vacias:
            ctx.mirar("path_off_axis", pid, f"{pid} has no material at {len(t.vacias)} of the stations between its "
                      f"load points (the first at {_num(round(t.vacias[0], 3))} mm): it is not a straight stretch "
                      "between its loads and the formula does not see the path", part=pid)
            ctx.sin_calcular(pid, min(t.vacias), max(t.vacias), "there is no material on the straight line between its load "
                                                                "points, so it cannot be seen which way the load goes")
        if not geo:
            ctx.mirar("part_without_stations", pid, f"{pid}: no station between its load points has material; not "
                      "checked", part=pid)
            ctx.sin_calcular(pid, None, None, "no section between its load points has material")
            filas.append({"part": pid, "case": None, "status": "no_stations", "safety_factor": None})
            continue
        props = {}
        ests, pend = _descartar(ctx, t, geo)
        arb = _arbol(ctx, t, ests)
        if arb is not None:
            nuevas = _por_los_caminos(ctx, t, ests, pend, arb, _piel(pz), pz.normal)
            ests = _lo_que_lleva_cada_una(t, ests, arb) + nuevas
        cortes = JU.cortes_de(ests, t)
        CB.de_los_caminos(ctx, t, arb, cortes)
        junto = ctx.junto[pid] = JU.Junto(_malla(ctx, pid), _aristas(ctx, pid), cortes, _tornillos_de(ctx, t),
                                         [x["point"] for x in t.puntos if not x["connections"]])
        huecos = MC.huecos(cortes, _malla(ctx, pid))
        detras = DT.huecos(cortes, _malla(ctx, pid), _aristas(ctx, pid), _tornillos_de(ctx, t), huecos)
        sujecion = {"force": (0.0, None), "moment": (0.0, None), "cases": []}
        apoyos: dict = {}
        mirada = False                 # alguna vez se calculan sus secciones (la base sin sujeción, no)
        sin_material: dict = {}        # s → área maciza de las estaciones con menos de AREA_MIN_MM2
        for caso in casos:
            P = CI.Postura(L.cuerpos, caso.postura)
            cargas = _cargas_de_pieza(ctx, caso, pid, P)
            _repartir_cargas(t, cargas)
            centro = np.asarray(next(m.centro_mm for m in ctx.masas if m.tipo == "part" and m.id == pid))
            if not _equilibrio(cargas, centro) and pid == L.c.get("base"):
                # la base: lo que le llega sale por su sujeción al mundo, que el conjunto no declara (encargo D5b, H5);
                # lo que le llega de verdad en el caso, en bloqueo con el par de bloqueo
                F, M = SE.resultante(_cargas_de_pieza(ctx, caso, pid, P, _cortes_que_pasan(caso)), centro)
                f, m = float(np.linalg.norm(F)), float(np.linalg.norm(M))
                if f > sujecion["force"][0]:
                    sujecion["force"] = (f, caso.id)
                if m > sujecion["moment"][0]:
                    sujecion["moment"] = (m, caso.id)
                sujecion["cases"].append(caso.id)
                filas.append({"part": pid, "case": caso.id, "status": "not_held", "safety_factor": None})
                continue
            if not _equilibrio(cargas, centro):
                ctx.mirar("part_not_in_equilibrium", (pid, caso.id), f"the loads of {pid} in {caso.id} do not balance "
                          "(a statically indeterminate cut?): its sections are not checked in that case", part=pid,
                          case=caso.id)
                ctx.sin_calcular(pid, None, None, "its loads do not balance", case=caso.id)
                filas.append({"part": pid, "case": caso.id, "status": "not_in_equilibrium", "safety_factor": None})
                continue
            mirada = True
            kw, suyo = {}, {}
            if caso.delta is not None and pid in caso.delta["parts"]:
                cu = L.cuerpo(pid)
                eje_d = P.vector_a_cero(cu, caso.delta["axis"])
                kb = caso.delta["output"]
                if pid in (kb["on_body"], kb["from_body"]):
                    sal = [x for i in kb["interfaces"] if i["component_part"] == "output" for x in i["connections"]] or \
                        [x for i in kb["interfaces"] for x in i["connections"]]
                else:
                    k2 = next(k for k in caso.construidos if pid in (k["on_body"], k["from_body"]))
                    sal = [x for i in k2["interfaces"] for x in i["connections"]]
                cerca = np.mean([ctx.em.tornillos[x][2] for x in sal], axis=0)
                pos = [_en_la_pieza(ctx, x, pid) for x in sal]
                suyo = {"idler": _apoyo(ctx, t, arb, cortes, sal, eje_d, apoyos), "near": cerca,
                        "delta": (eje_d, caso.delta["nm"]), "connections": sal,
                        "screws_delta": SE.en_tornillos(pos, np.zeros(3), caso.delta["nm"] * eje_d, cerca)}
                kw = {"cerca_de": cerca, "delta": (eje_d, caso.delta["nm"]), "salidas_delta": _salidas(t, sal),
                      "tornillos_delta": SE.en_tornillos(pos, np.zeros(3), caso.delta["nm"] * eje_d, cerca)}
            eje = kw["delta"][0] if kw else None
            adm_tau = pz.material.cortante_capas * caso.factor
            filas_caso = []
            for e, ks in JU.por_estacion(cortes):
                juntos = [ks] if not e.propios else [[c] for c in ks]
                suyas = cargas if e.suelto is None else _con_su_peso(cargas, pid, e.suelto)
                kw_e = kw if not kw or e.suelto is None else {**kw, "salidas_delta": _salidas_de(t, e, suyo)}
                # más allá de la carga que cierra el tramo (el final de un ojo) ya no pasa el par añadido
                fin = [None] if not -1e-9 <= e.s <= t.largo + 1e-9 and t.carga_en(e.s) else None
                for duda, deltas in _salidas_del_par(t, e, suyo) if e.propios else [(None, fin)]:
                    nuevas = []
                    for g in juntos:
                        adm, nz = MA.admisible(pz.material, g[0].n, pz.normal, caso.factor)
                        hecho: dict = {}

                        def filas_de(ramas, g=g, adm=adm, hecho=hecho):
                            return SE.en_estacion(suyas, t.origen, t.u, e.s, t.e1, t.e2, ramas, eje=eje, plano=g[0].plano,
                                                  delante=g[0].delante, deltas=deltas,
                                                  peso_tau=(adm / adm_tau) ** 2, hecho=hecho, **kw_e) if ramas else []
                        macizas = filas_de([c.rama.calc_maciza() for c in g])
                        con_area = [c for c in g if c.rama.calculo is not None]
                        if len(con_area) == len(g) and all(c.rama.calc() is c.rama.calc_maciza() for c in g):
                            calc = [dict(fm) for fm in macizas]
                        else:
                            calc = filas_de([c.rama.calc() for c in con_area])
                        hechas = dict(zip([id(c) for c in con_area], calc))
                        for c, fm in zip(g, macizas):
                            if id(c) in hechas:
                                f = hechas[id(c)]
                            else:          # todo relleno: no hay piel que lleve la carga (área resistente 0)
                                f = {**fm, "area_mm2": 0.0, "sigma_mpa": None, "tau_mpa": None, "sigma_eq_mpa": None,
                                     "axis_moment_nm": None, "no_area": True}
                            f.update(branch=c.indice, branches=len(g), discarded_branches=e.fuera, allowable=adm, allowable_tau=adm_tau,
                                     nz=nz, shell=c.rama.cascara, cut=c, solid=fm, upper_bound=e.cota, si=duda, stall=bool(kw),
                                     stress_concentration=None)
                            JU.ventana(f, c.rama)
                            JU.ventana(fm, c.rama)
                            f.update(solid_sigma=fm["sigma_mpa"], solid_tau=fm["tau_mpa"])
                            nuevas.append(f)
                    area = sum(f["solid"]["area_mm2"] for f in nuevas)
                    if area < AREA_MIN_MM2:    # el tramo se sale del material: no es una sección que falla (H14)
                        sin_material[e.s] = area
                        continue
                    filas_caso += nuevas
                    JU.dudas(nuevas, e, t, cargas, caso.delta["nm"] if kw else 0.0)
            n_estaciones += len(geo)
            if not filas_caso:
                continue
            if any(f["branches"] > 1 for f in filas_caso) and any(k.par_eje is not None for k in cargas):
                ctx.no_cubre_mas("in a part with several branches (a fork), between the joint and where the arms meet, the torque of the "
                                 "joint is put entirely on the arm of the output (not shared with the idler)")
            for f in filas_caso:
                f["factor"] = SE.coeficiente(f["sigma_mpa"], f["tau_mpa"], f["allowable"], f["allowable_tau"])
            nuevas, zonas = junto.mirar(filas_caso, ctx.coef_min)
            filas_caso += nuevas
            CB.de_los_cambios_de_forma(ctx, pid, caso, zonas)
            torsion = [f for f in filas_caso if f.get("sigma_eq_mpa") and
                       f.get("torsion_branches_mpa", 0.0) > TORSION_RAMAS_A_MIRAR * f["sigma_eq_mpa"]]
            if torsion:
                x = max(torsion, key=lambda f: f["torsion_branches_mpa"] / f["sigma_eq_mpa"])
                ctx.mirar("torsion_in_branches", pid, f"{pid} has several branches and the torsion of the section goes through them "
                          f"as a pair of forces (at {_num(round(x['s_mm'], 3))} mm, {caso.id}: "
                          f"{_num(round(100 * x['torsion_branches_mpa'] / x['sigma_eq_mpa']))}% of σ_eq); the bending that "
                          "this pair causes along each arm is not calculated", part=pid, case=caso.id,
                          s_mm=_r(x["s_mm"]))
                ctx.no_cubre_mas("in a part with several branches (a fork), the bending caused in each arm by the pair of "
                                 "forces that carries the torsion of the section")
            vigas = [f for f in filas_caso if f["stress_concentration"] is None]
            MC.dudas(vigas, huecos)
            DT.dudas(vigas, detras, pz.normal, MA.admisible(pz.material, pz.normal, pz.normal, caso.factor)[0])
            CB.de_las_dudas(ctx, pid, caso, filas_caso)
            vale = [f for f in filas_caso if not ((f["upper_bound"] or f["si"]) and f["factor"] is not None
                                                  and f["factor"] < ctx.coef_min)]
            if not vale:
                filas.append({"part": pid, "case": caso.id, "status": "not_calculated", "safety_factor": None})
                continue
            peor = min(vale, key=lambda f: math.inf if f["factor"] is None else f["factor"])
            props[caso.id] = (caso, filas_caso)
            fila = _fila_seccion(pid, caso, peor, pz, len(geo))
            filas.append(fila)
            for f in filas_caso:
                estaciones_json.append({"part": pid, "case": caso.id, "s_mm": _r(f["s_mm"]), "branch": f["branch"],
                                        "branches": f["branches"], "point_mm": _rv(f["point_mm"]), "u": _rv(f["cut"].n),
                                        "area_mm2": _r(f["area_mm2"]), "n_n": _r(f["n_n"]), "v_n": _r(f["v_n"]),
                                        "m_nm": _r(f["m_nm"]), "t_nm": _r(f["t_nm"]), "axis_moment_nm": _r(f.get("axis_moment_nm")),
                                        "sigma_mpa": _r(f["sigma_mpa"]), "tau_mpa": _r(f["tau_mpa"]),
                                        "sigma_eq_mpa": _r(f["sigma_eq_mpa"]), "safety_factor": _r(f["factor"]),
                                        "shell": f["shell"], "discarded_branches": f["discarded_branches"],
                                        "torsion_branches_mpa": _r(f.get("torsion_branches_mpa")),
                                        "stress_concentration": f["stress_concentration"], "upper_bound": f["upper_bound"]})
        if sin_material:
            s0 = min(sin_material)
            a, b = (x["name"] for x in t.extremos)
            ctx.mirar("stretch_outside_material", pid,
                      f"the point of {b} is outside {pid} or the straight path to it does not go through the part: the stretch "
                      f"from {a} leaves the material at s = {_num(round(s0, 3))} mm (section of "
                      f"{_num(round(sin_material[s0], 4))} mm², less than {_num(AREA_MIN_MM2)} mm², one extrusion "
                      f"line; stations like this: {len(sin_material)}): those stations are not calculated", part=pid,
                      **{"from": a, "until": b},
                      s_mm=_r(s0), area_mm2=_r(sin_material[s0]), stations=len(sin_material))
            ctx.sin_calcular(pid, s0, max(sin_material), "the straight path between its loads leaves the material")
        if sujecion["cases"]:
            (f, cf), (m, cm) = sujecion["force"], sujecion["moment"]
            ctx.mirar("part_not_held_anywhere", pid,
                      f"{pid} is the base of the assembly and the assembly does not declare where it is held to the world: what "
                      f"reaches it through its {len(t.cargas_s)} load points leaves through there (a resultant of "
                      f"{_num(round(f, 3))} N ({cf}) and {_num(round(m, 4))} N·m ({cm}) in the worst case, taken at its center "
                      f"of mass), so its sections are not checked in {', '.join(sujecion['cases'])}", part=pid,
                      force_n=_r(f), force_case=cf, moment_nm=_r(m), moment_case=cm, cases=sujecion["cases"])
            ctx.no_cubre_mas(_no_cubre_base(pid))
        n_piezas += 1 if mirada else 0
        if menor is None:
            alternativas[pid] = props
            continue
        suya = min((f for f in filas if f["part"] == pid and f["safety_factor"] is not None), key=lambda f: f["safety_factor"],
                   default=None)
        if suya is not None and suya["safety_factor"] < menor:                # la primera de menor coeficiente, como en `_menor`
            menor = suya["safety_factor"]
            alternativas = {pid: _que_seccion(ctx, pid, props, ctx.coef_min, suya)} if menor < ctx.coef_min else {}
        del ctx.junto[pid]
    _zonas_en_filas(ctx, filas)
    return filas, estaciones_json, {"parts": n_piezas, "stations": n_estaciones}, alternativas


@dataclass
class Estacion:
    """Una estación lista para calcular: qué ramas llevan y, si el material va torcido respecto a u, sus cortes propios."""
    s: float
    ramas: list
    quedan: list                       # índices de las que llevan
    fuera: list                        # las descartadas: área y punto
    propios: list | None = None        # [(RamaGeo, (punto, n, e1, e2))]: perpendiculares al material (D-172)
    cota: bool = False                 # cada corte propio, con toda la carga (varias ramas torcidas): de más
    derechas: set | None = None        # las ramas cuyos centros van a lo largo del tramo
    suelto: object = None              # ramales.Suelto: lo que se suelta al partir la pieza por aquí (D-183)
    a_lo_largo: float | None = None    # dónde está en su trozo recto, si no es en el tramo
    horquilla: tuple | None = None     # entre brazos sueltos: (s de donde entra la carga, largo de los brazos)


def _angulos(geo: list, suc: list, pre: list) -> list:
    """Por estación y rama, la pendiente (2D, en la base e1, e2) de la línea de los centros de su cadena respecto a u
    (encargo C6-A, 3.7), o None si su tramo sin bifurcaciones mide menos de VENTANA_THETA_MM. Sobre una ventana de
    VENTANA_THETA_MM alrededor de la estación: la mediana, componente a componente, de las pendientes Δcentro/Δs de los
    pares a ≥ PAR_THETA_MM (una entalla corta mueve el centro unas pocas estaciones y no cambia la mediana). El centro es
    el del contorno, y se miran estaciones separadas al menos PASO_THETA_MM: ni un agujero ni las muchas estaciones que
    trae pesan de más."""
    n = len(geo)
    pend_ = [[None] * len(ramas) for _, ramas in geo]
    vistos = set()
    for i in range(n):
        for a in range(len(geo[i][1])):
            if (i, a) in vistos:
                continue
            # el principio del tramo simple que contiene (i, a): hacia atrás mientras el enlace sea uno a uno
            j, b = i, a
            while len(pre[j][b]) == 1 and len(suc[j - 1][pre[j][b][0]]) == 1:
                j, b = j - 1, pre[j][b][0]
            tramo = [(j, b)]
            while len(suc[j][b]) == 1 and len(pre[j + 1][suc[j][b][0]]) == 1:
                j, b = j + 1, suc[j][b][0]
                tramo.append((j, b))
            vistos.update(tramo)
            S = np.array([geo[x][0] for x, _ in tramo])
            if S[-1] - S[0] < VENTANA_THETA_MM - 1e-9:
                continue
            ralas = [0]
            for q in range(1, len(S)):
                if S[q] - S[ralas[-1]] >= PASO_THETA_MM - 1e-9:
                    ralas.append(q)
            R = S[ralas]
            Cc = np.array([geo[tramo[q][0]][1][tramo[q][1]].centro() for q in ralas])
            for k, (x, y) in enumerate(tramo):
                lo = min(max(S[0], S[k] - VENTANA_THETA_MM / 2), S[-1] - VENTANA_THETA_MM)
                sel = np.nonzero((R >= lo - 1e-9) & (R <= lo + VENTANA_THETA_MM + 1e-9))[0]
                pend = [(Cc[q] - Cc[p]) / (R[q] - R[p]) for p in sel for q in sel if R[q] - R[p] >= PAR_THETA_MM]
                if pend:
                    pend_[x][y] = np.median(np.array(pend), axis=0)
    # un tramo simple más corto que la ventana (un cruce, un puente) toma la mayor de las ramas con que se enlaza
    for _ in range(n):
        cambia = False
        for i in range(n):
            for a in range(len(geo[i][1])):
                if pend_[i][a] is not None:
                    continue
                vec = [pend_[i - 1][b] for b in pre[i][a]] + [pend_[i + 1][b] for b in suc[i][a]]
                vec = [x for x in vec if x is not None]
                if vec:
                    pend_[i][a] = max(vec, key=lambda x: float(np.linalg.norm(x)))
                    cambia = True
        if not cambia:
            break
    return pend_


def _grados(pendiente) -> float:
    return 0.0 if pendiente is None else math.degrees(math.atan(float(np.linalg.norm(pendiente))))


def _juntar_ventanas(geo: list, lleva: list, suc: list, anclas: list, piel, b) -> tuple:
    """(geo, lleva) con las ramas que salen de una y vuelven a juntarse en una (los dos lados de un agujero o de una
    ventana) como una sola de varias caras (encargo C12): las dos llevan la sección entre las dos, y el par de la junta
    no va por una sola. No se juntan si por el medio entra una carga por un solo lado: los brazos de una horquilla, cada
    uno con su tornillo. Y apunta en cada rama de varias caras de dónde a dónde va su hueco."""
    n = len(geo)
    juntas: list = [[] for _ in geo]                         # por estación, conjuntos de ramas que van juntas
    for i in range(n - 1):
        for a in range(len(geo[i][1])):
            hijas = [x for x in suc[i][a] if lleva[i + 1][x]]
            if not lleva[i][a] or len(hijas) < 2:
                continue
            caminos, j, paso = [{x} for x in hijas], i + 1, []
            while True:
                paso.append((j, [set(c) for c in caminos]))
                if j + 1 >= n:
                    paso = []
                    break
                sig = [{y for x in c for y in suc[j][x] if lleva[j + 1][y]} for c in caminos]
                if not all(sig):
                    paso = []
                    break
                j, caminos = j + 1, sig
                if all(c == caminos[0] and len(c) == 1 for c in caminos):
                    break
            lados = [set() for _ in hijas]
            for k, cs in paso:
                for lado, c in zip(lados, cs):
                    for x in c:
                        lado |= anclas[k].get(x, set())
            if any(x != lados[0] for x in lados):            # una interfaz que no entra por todos los lados
                continue
            for k, cs in paso:
                juntas[k].append(set().union(*cs))
    geo, lleva = list(geo), list(lleva)
    for k, grupos in enumerate(juntas):
        if not grupos:
            continue
        for x in list(grupos):                               # dos grupos que comparten rama son uno
            for y in grupos:
                if y is not x and x & y:
                    y |= x
                    grupos.remove(x)
                    break
        s, ramas = geo[k]
        resto = [i for i in range(len(ramas)) if not any(i in g for g in grupos)]
        geo[k] = (s, [_rama_geo([f for i in sorted(g) for f in ramas[i].caras], piel, b) for g in grupos]
                  + [ramas[i] for i in resto])
        lleva[k] = [True] * len(grupos) + [lleva[k][i] for i in resto]
    antes: list = []                   # [(rama, su hueco)] de la estación anterior
    for s, ramas in geo:
        ahora = []
        for r in ramas:
            if len(r.caras) < 2:
                continue
            hueco = next((h for q, h in antes if q.maciza.intersects(r.maciza)), None) or [s, s]
            hueco[1] = s
            r.ventana = hueco
            ahora.append((r, hueco))
        antes = ahora
    return geo, lleva


def _entradas(ctx: Contexto, t: Tramo, ests: list, x: dict) -> list:
    """Por dónde entra en la pieza una carga declarada: por su punto. Si está en el aire entre varias ramas (el eje de un
    tobillo entre los dos brazos de una horquilla), por todas las que hay a su altura."""
    s = float((x["point"] - t.origen) @ t.u)
    e = min((e for e in ests if e.quedan), key=lambda e: abs(e.s - s), default=None)
    if e is None or len(e.quedan) < 2 or abs(e.s - s) > ESTACION_MM or \
            _dentro(ctx.em.cuerpos[t.pieza].forma, x["point"]):
        return [x["point"]]
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    q = Point(float((x["point"] - t.origen) @ t.e1), float((x["point"] - t.origen) @ t.e2))
    out = []
    for i in e.quedan:
        c = nearest_points(e.ramas[i].maciza.convex_hull, q)[0]
        out.append(t.origen + s * t.u + c.x * t.e1 + c.y * t.e2)
    return out


def _arbol(ctx: Contexto, t: Tramo, ests: list):
    """El camino de cada carga de la pieza hasta su sujeción, por dentro del material (camino.Arbol; None si la pieza no
    da ni para una rejilla). De un corte con plato y rueda loca sale uno por cada lado, y de una carga en el aire, uno por
    cada rama por la que entra."""
    puntos, de = [], {}
    for x in t.puntos:
        partes = sorted((p for p in x["interfaces"] if p[1]), key=lambda p: p[0] != "output")
        x["goes_in"] = [_en_la_pieza(ctx, y, t.pieza) for y in x["connections"]] or _entradas(ctx, t, ests, x)
        grupos = [(f" ({parte})" if len(partes) > 1 else "", [_en_la_pieza(ctx, y, t.pieza) for y in us])
                  for parte, us in partes] or [("", [p]) for p in x["goes_in"]]
        for cual, ps in grupos:
            de.setdefault(id(x), len(puntos))
            puntos.append((x["name"] + cual, np.mean(ps, axis=0), ps))
    raiz, principal = (de[id(x)] for x in t.extremos)
    arb = CM.de_pieza(_malla(ctx, t.pieza), t.origen, t.u, puntos, raiz, principal)
    return arb


def _lo_que_lleva_cada_una(t: Tramo, ests: list, arb) -> list:
    """Con más de dos puntos de carga, lo que lleva cada sección del tramo no es lo que cae a un lado de su plano, sino lo
    que se suelta al partir la pieza por ella: un brazo puede volver hacia atrás con su carga. Una rama que sola suelta una
    carga y nada de la sujeción la lleva sola, sin repartirla con las demás."""
    if len(t.puntos) < 3:
        return ests
    uniones = [p for x in t.extremos[:1] for p in x["goes_in"]]
    otras = [p for x in t.puntos if x is not t.extremos[0] for p in x["goes_in"]]
    out = []
    for e in ests:
        plano = (t.origen + e.s * t.u, t.u, t.e1, t.e2)
        quedan = []
        todas = RA.sueltas(arb, plano, [f for r in e.ramas for f in r.caras])
        for i in e.quedan:
            if RA.sueltas(arb, plano, [f for j, r in enumerate(e.ramas) if j != i for f in r.caras]) == todas:
                continue                                   # sin cortarla se suelta lo mismo: por ella no pasa nada
            x = RA.partir(arb, plano, e.ramas[i].caras) if len(e.quedan) > 1 else None
            if x is not None and any(x.lado(p) for p in otras) and not any(x.lado(p) for p in uniones):
                out.append(Estacion(e.s, e.ramas, [i], e.fuera, derechas=e.derechas, suelto=x))
            else:
                quedan.append(i)
        if quedan:
            e.suelto = RA.partir(arb, plano, [f for i in quedan for f in e.ramas[i].caras])
            e.quedan = quedan
            out.append(e)
    return out


def _por_los_caminos(ctx: Contexto, t: Tramo, ests: list, pend: list, arb, piel, normal) -> list:
    """Las estaciones nuevas, de través, de lo que no va a lo largo del tramo (encargo C13, D-183): los brazos con carga,
    los codos, los trozos torcidos. Quita de las de siempre las ramas que cambian por ellas."""
    malla, ar = _malla(ctx, t.pieza), _aristas(ctx, t.pieza)
    for e, th in zip(ests, pend):
        e.derechas = {i for i in e.quedan if _grados(th[i]) <= THETA_MAX_GRADOS}
    derechas = [e.derechas for e in ests]
    tramo = RA.Tramo(t, ests, derechas)
    hechos, suyos, otras = [], [], RA.Secciones([])

    def siguiente():
        return 1 + max((x.trozo for x in hechos), default=0)

    def mirar(c):
        xs, qs = RA.trozos_rectos(malla, ar, arb, c, tramo, otras, ctx.paso, siguiente())
        hechos.extend(xs)
        suyos.extend(qs)

    def dentro(puntos, e, r):
        """¿Alguno de los puntos está en la rama r a la altura de la estación e?"""
        import shapely
        if not len(puntos):
            return False
        d = np.asarray(puntos) - t.origen
        d = d[np.abs(d @ t.u - e.s) <= 0.75]
        return bool(len(d)) and float(shapely.distance(r.maciza, shapely.points(d @ t.e1, d @ t.e2)).min()) <= CM.AL_LADO_MM
    for c in arb.caminos:
        mirar(c)
    for e, d in zip(ests, derechas):                         # el otro lado de un hueco torcido: ningún camino va por él
        for i in [i for i in e.quedan if i not in d]:
            r = e.ramas[i]
            if not arb.caminos or dentro(np.concatenate([c.puntos for c in arb.caminos]), e, r):
                continue
            x = r.centro()
            c = arb.por(t.origen + e.s * t.u + x[0] * t.e1 + x[1] * t.e2, arb.caminos[0].carga)
            if c is not None and dentro(c.puntos, e, r):
                arb.caminos.append(c)
                mirar(c)
    solas = []
    if hechos:
        todos = np.concatenate([c.puntos for c in arb.caminos])
        clave = {tuple(q) for q in np.round(suyos, 6)}
        rectos = np.array([q for q in todos if tuple(np.round(q, 6)) not in clave]).reshape(-1, 3)
        for e in ests:
            quedan = [i for i in e.quedan if not (dentro(suyos, e, e.ramas[i]) and not dentro(rectos, e, e.ramas[i]))]
            if quedan and len(quedan) < len(e.quedan):       # un brazo de una horquilla sin el otro: lo que lleva él solo
                solas.append((e, quedan))
                quedan = []
            e.quedan = quedan
    for e, quedan in solas:
        plano = (t.origen + e.s * t.u, t.u, t.e1, t.e2)
        for i in quedan:
            x = RA.partir(arb, plano, e.ramas[i].caras)
            if x is not None and i in e.derechas:
                hechos.append(RA.CorteSuelto(e.ramas[i].caras, plano, x, 0, e.s))
    secciones = RA.Secciones([(t.origen + e.s * t.u, t.u, t.e1, t.e2, e.ramas[i].maciza, i in e.derechas)
                              for e in ests for i in e.quedan])
    for x in hechos:
        secciones.mete(x)
    for c in arb.caminos:
        hechos += RA.codos(malla, arb, c, tramo, secciones, siguiente())
    out, ventanas = [], {}
    for x in hechos:
        n, e1, e2 = x.plano[1:]
        b = SE.direccion_b(normal, n, e1, e2)
        ramas = [_rama_geo([g], piel, b) for g in x.caras] if x.cota else [_rama_geo(x.caras, piel, b)]
        if x.hueco is not None:
            v = (x.a_lo_largo + x.hueco[0], x.a_lo_largo + x.hueco[1])
            ramas[0].ventana = ventanas.setdefault((x.trozo, round(v[0], 1), round(v[1], 1)), v)     # una para todos sus cortes
        out.append(Estacion(float((x.plano[0] - t.origen) @ t.u), ramas, list(range(len(ramas))), [],
                            [(r, x.plano) for r in ramas], x.cota, suelto=x.suelto, a_lo_largo=x.a_lo_largo))
    return out


def _horquillas(t: Tramo, ests: list):
    """Apunta en cada estación de varios brazos por dónde entra la carga entre ellos y lo que miden desde allí hasta
    donde se juntan."""
    i, n = 0, len(ests)
    while i < n:
        if len(ests[i].quedan) < 2:
            i += 1
            continue
        j = i
        while j + 1 < n and len(ests[j + 1].quedan) > 1:
            j += 1
        s0, s1 = ests[i].s, ests[j].s
        dentro = [x for x in t.cargas_s if s0 - ESTACION_MM <= x <= s1 + ESTACION_MM]
        for e in ests[i:j + 1] if dentro else []:
            s_k = min(dentro, key=lambda x: abs(x - e.s))
            largo = (s1 if e.s >= s_k else s0) - s_k
            e.horquilla = (s_k, max(abs(largo), 1e-6))
        i = j + 1


def _descartar(ctx: Contexto, t: Tramo, geo: list) -> tuple:
    """(las estaciones listas para calcular, la pendiente de cada rama en ellas); branch_without_path si lo descartado
    pasa de DESCARTE_A_MIRAR del área de su estación. Lo que no va a lo largo del tramo se corta perpendicular al material
    (D-172), siguiendo el camino de cada carga (D-183)."""
    pz = ctx.piezas[t.pieza]
    piel = _piel(pz)
    b = SE.direccion_b(pz.normal, t.u, t.e1, t.e2)
    suc, pre = _cadenas(geo)
    anclas = _anclas(ctx, t, geo)
    lleva = _ramas_que_llevan(geo, t.cargas_s, suc, pre, anclas, _entra_en(t))
    geo, lleva = _juntar_ventanas(geo, lleva, suc, anclas, piel, b)
    suc, pre = _cadenas(geo)
    pend = _angulos(geo, suc, pre)
    out = []
    for (s, ramas), ok in zip(geo, lleva):
        quedan = [i for i, x in enumerate(ok) if x]
        fuera = [{"branch": i, "area_mm2": _r(ramas[i].maciza.area),
                  "point_mm": _rv(t.origen + s * t.u + ramas[i].maciza.centroid.x * t.e1 +
                                  ramas[i].maciza.centroid.y * t.e2)} for i, x in enumerate(ok) if not x]
        total = sum(r.maciza.area for r in ramas)
        perdido = sum(ramas[i].maciza.area for i, x in enumerate(ok) if not x)
        if total > 0 and perdido > DESCARTE_A_MIRAR * total:
            ctx.mirar("branch_without_path", t.pieza, f"{t.pieza} has material that does not join its load points (a stub or "
                      f"a fin: {_num(round(100 * perdido / total))}% of the area at {_num(round(s, 3))} mm from its first "
                      "load point): it is not counted in its sections; if it carries load another way, that is not seen",
                      part=t.pieza, s_mm=_r(s), fraction=_r(perdido / total))
        out.append(Estacion(s, ramas, quedan, fuera))
    _horquillas(t, out)
    return out, pend


def _sin_tramo(ctx: Contexto, casos: list, pid: str) -> dict:
    """La fila de una pieza con un solo punto de carga (encargo C6-A, 3.1). Si en todos los casos su único corte
    equilibra su propio peso (con lo que cuelga de su nodo: tornillos y cargas) dentro de EQUILIBRIO, solo lleva su
    peso. Si no, lleva más (es la base del conjunto o de ella cuelga lo demás): part_not_held_anywhere, con la fuerza y el
    momento de su corte en el peor caso y el par de bloqueo si pasa por ella."""
    L = ctx.L
    centro = np.asarray(next(m.centro_mm for m in ctx.masas if m.tipo == "part" and m.id == pid), dtype=float)
    peso = sum(m.masa_g for m in ctx.masas if m.nodo == pid) / 1000 * float(np.linalg.norm(ctx.g))
    solo_peso, f_max, m_max, bloqueo = True, (0.0, None), (0.0, None), None
    for caso in casos:
        P = CI.Postura(L.cuerpos, caso.postura)
        # lo que de verdad pasa por su corte en el caso: en bloqueo, con el par de bloqueo (encargo D5b, H4)
        cargas = _cargas_de_pieza(ctx, caso, pid, P, _cortes_que_pasan(caso))
        cortes = [k for k in cargas if k.punto_de_tramo and k.masa is None]
        if not _equilibrio(cargas, centro):
            solo_peso = False
        for k in cortes:
            f, m = float(np.linalg.norm(k.fuerza)), float(np.linalg.norm(k.momento))
            if f > f_max[0]:
                f_max = (f, caso.id)
            if m > m_max[0]:
                m_max = (m, caso.id)
        if caso.delta is not None and pid in caso.delta["parts"]:
            solo_peso = False
            j = next(x for x in ctx.cargas["joints"] if x["id"] == caso.junta)
            if bloqueo is None or caso.delta["nm"] > bloqueo["delta_nm"]:      # el bloqueo que más mete
                bloqueo = {"case": caso.id, "stall_torque_nm": _r(j["stall_torque_nm"]),
                           "delta_nm": _r(caso.delta["nm"])}
    fila = {"part": pid, "case": None, "status": "no_length", "safety_factor": None, "weight_n": _r(peso),
            "force_n": _r(f_max[0]), "moment_nm": _r(m_max[0])}
    if solo_peso:
        fila["text"] = SOLO_SU_PESO
        return fila
    par = "" if bloqueo is None else (f"; in {bloqueo['case']} the stall torque also goes through it: "
                                      f"{_num(round(bloqueo['delta_nm'], 3))} N·m more than when holding (the actuator gives "
                                      f"{_num(round(bloqueo['stall_torque_nm'], 3))} N·m)")
    pasa = (f"{_num(round(f_max[0], 3))} N ({f_max[1]}) and {_num(round(m_max[0], 4))} N·m ({m_max[1]}) through its cut in "
            f"the worst case{par}")
    if pid == L.c.get("base"):
        texto = (f"{pid} is the base of the assembly and has a single load point, through which more than its weight goes "
                 f"({pasa}): the assembly does not declare where it is held to the world and its sections are not checked")
        ctx.no_cubre_mas(_no_cubre_base(pid))
    else:
        texto = (f"{pid} has a single load point and more than its weight goes through it ({pasa}): there is no second point "
                 "where it can be applied (what holds it or stops it, like the stop that jams the joint, is not in the "
                 "assembly) and its sections are not checked")
        ctx.no_cubre_mas("the parts with a single load point through which more than their weight goes (the stall torque "
                         "on its way to the base, or the end part that pushes while jammed): there is no second point "
                         "where it can be applied and their sections are not checked")
    ctx.mirar("part_not_held_anywhere", pid, texto, part=pid, force_n=_r(f_max[0]), force_case=f_max[1],
              moment_nm=_r(m_max[0]), moment_case=m_max[1], **({} if bloqueo is None else bloqueo))
    fila["text"] = texto
    return fila


def _no_cubre_base(pid: str) -> str:
    return (f"the base of the assembly ({pid}): the assembly does not declare where it is held to the world, so it is not "
            "known where what reaches it leaves and its sections are not checked")


def _tornillos_de(ctx: Contexto, t: Tramo) -> list:
    """[(eje del tornillo: punto y dirección, largo, radio de la cabeza)] de los que entran en la pieza."""
    out = []
    for x in t.tornillos:
        d, largo, p, eje = ctx.em.tornillos[x]
        out.append((np.asarray(p, dtype=float), np.asarray(eje, dtype=float), float(largo),
                    (ctx.em.cabezas[x][1] or ER.CABEZA_D * d) / 2))
    return out


def _salidas(t: Tramo, us: list) -> tuple:
    """Hacia qué extremos del tramo puede salir un par que entra por los tornillos `us`: donde hay otro punto de carga."""
    s_e = float(np.mean([t.tornillos[x] for x in us])) if all(x in t.tornillos for x in us) else None
    if s_e is None:
        return (1, -1)
    otros = [float((x["point"] - t.origen) @ t.u) for x in t.puntos if not set(x["connections"]) & set(us)]
    return tuple(sg for sg in (1, -1) if any(sg * (x - s_e) > 1e-6 for x in otros)) or (1, -1)


def _fila_seccion(pid: str, caso: Caso, f: dict, pz: Pieza, n: int) -> dict:
    coef = f["factor"]
    return {"part": pid, "case": caso.id, "status": "calculated", "stations": n, "s_mm": _r(f["s_mm"]),
            "point_mm": _rv(f["point_mm"]), "u": _rv(f["cut"].n), "area_mm2": _r(f["area_mm2"]), "branches": f["branches"],
            "n_n": _r(f["n_n"]), "v_n": _r(f["v_n"]), "m_nm": _r(f["m_nm"]), "t_nm": _r(f["t_nm"]),
            "sigma_mpa": _r(f["sigma_mpa"]), "tau_mpa": _r(f["tau_mpa"]), "sigma_eq_mpa": _r(f["sigma_eq_mpa"]),
            "nz": _r(f["nz"]), "material": pz.material.clave, "allowable_mpa": _r(f["allowable"]),
            "allowable_tau_mpa": _r(f["allowable_tau"]), "safety_factor": _r(coef),
            "safety_factor_on_datasheet": _r(None if coef is None else coef / caso.factor),
            "section": "shell" if f["shell"] else "solid", "discarded_branches": f["discarded_branches"],
            "stress_concentration": f["stress_concentration"], "upper_bound": f["upper_bound"]}


def _zonas_en_filas(ctx: Contexto, filas: list):
    """En cada fila calculada, [desde, hasta] de lo que no se ha sabido calcular de su pieza."""
    for f in filas:
        if f["status"] == "calculated":
            f["zone_not_calculated_mm"] = [[z["from_mm"], z["to_mm"]] for z in ctx.zonas
                                         if z["part"] == f["part"] and z["from_mm"] is not None]


# ------------------------------------------------------------------------------------------------------------------
# Veredicto
# ------------------------------------------------------------------------------------------------------------------
def _menor(datos: dict) -> tuple:
    mejor = None
    for f in datos["connections"]:
        if f["safety_factor"] is not None and (mejor is None or f["safety_factor"] < mejor[0]):
            mejor = (f["safety_factor"], "connection", f)
    for f in datos["sections"]:
        if f.get("safety_factor") is not None and (mejor is None or f["safety_factor"] < mejor[0]):
            mejor = (f["safety_factor"], "section", f)
    return mejor


def _donde(tipo: str, f: dict) -> str:
    if tipo == "connection":
        lugar = f" in {f['part']}" if f.get("part") else ""
        return f"connection {f['connection']} ({f['mode']}{lugar}, {f['case']})"
    return f"{f['part']} at {_num(f['s_mm'])} mm from its first load point ({f['case']})"


def _por_pieza(ctx: Contexto, filas: list) -> dict:
    """De qué piezas se han calculado secciones (alguna fila `calculated`) y, de las demás, por qué no (encargo D5b,
    H16): el mensaje lo dice para que «coeficiente mínimo» no se lea como si se hubiera mirado toda la pieza."""
    motivos = {
        "no_settings": "its print receipt does not give the settings (print_receipt_without_settings)",
        "outside_the_material": "the stretch to a load leaves the part (stretch_outside_material)",
        "no_stations": "no station between its load points has material (part_without_stations)",
        "not_calculated": "all that could be calculated for it is a bound that does not reach the minimum (zones_not_calculated)",
        "not_held": "it is the base and the assembly does not declare where it is held (part_not_held_anywhere)",
        "not_in_equilibrium": "its loads do not balance (part_not_in_equilibrium)"}
    calculadas, sin = [], []
    for p in ctx.L.c["parts"]:
        pid = p["id"]
        suyas = [f for f in filas if f["part"] == pid]
        if any(f["status"] == "calculated" for f in suyas):
            calculadas.append(pid)
            continue
        porque = []
        for f in suyas:
            if f["status"] == "no_length":
                x = ("a single load point and it only carries its weight: there is no stretch" if f["text"] == SOLO_SU_PESO
                     else "it is the base, with a single load point, and the assembly does not declare where it is held "
                          "(part_not_held_anywhere)" if pid == ctx.L.c.get("base")
                     else "a single load point through which more than its weight goes (part_not_held_anywhere)")
            else:
                x = motivos.get(f["status"], f["status"])
            if x not in porque:
                porque.append(x)
        if not porque:
            porque.append("no station is left to calculate: its material cannot be cut straight across or its branches do not "
                          "join its loads (zones_not_calculated)")
        sin.append({"part": pid, "reason": "; ".join(porque)})
    return {"calculated": calculadas, "not_calculated": sin}


def _piezas_en_mensaje(datos: dict) -> str:
    x = datos.get("sections_by_part") or {"calculated": [], "not_calculated": []}
    n = len(x["calculated"]) + len(x["not_calculated"])
    if not x["not_calculated"]:
        return f"sections calculated in every part ({n})"
    return (f"sections calculated in {len(x['calculated'])} of {n} parts; not calculated: "
            f"{', '.join(s['part'] for s in x['not_calculated'])}")


def _zona_en_mensaje(z: dict) -> str:
    """Una zona sin calcular, para el mensaje: la pieza, de dónde a dónde, por qué y hasta dónde puede bajar."""
    if z["from_mm"] is None:
        donde = f"the whole of {z['part']}"
    elif z["to_mm"] - z["from_mm"] < 0.001:
        donde = f"{z['part']} at {_num(round(z['from_mm'], 3))} mm from its first load point"
    else:
        donde = (f"{z['part']} from {_num(round(z['from_mm'], 3))} to {_num(round(z['to_mm'], 3))} mm from its first "
                 "load point")
    cota = f" (it could go down to {_num(round(z['upper_bound'], 3))})" if z.get("upper_bound") is not None else ""
    return f"{donde}: {z['reason']}{cota}"


def _codigo(ctx: Contexto, datos: dict, arreglos: dict) -> tuple:
    """El menor coeficiente manda si no llega al mínimo. Si llega, pero queda una zona que puede mandar y no se sabe
    calcular, no es el de la pieza: zone_not_calculated, sin `coeficiente_min` (D-173). `arreglos`: {pieza: qué la
    arreglaría}, de la que manda."""
    menor = _menor(datos)
    minimo = ctx.coef_min
    piezas = _piezas_en_mensaje(datos)
    zonas = datos["zones_not_calculated"] = [dict(z) for z in ctx.zonas]
    datos["calculated_only"] = None if menor is None else {"safety_factor": menor[0], "where": _donde(*menor[1:])}
    if zonas and (menor is None or menor[0] >= minimo):
        datos["min_safety_factor"], datos["where"] = None, None
        peor = min(zonas, key=lambda z: math.inf if z.get("upper_bound") is None else z["upper_bound"])
        return "zone_not_calculated", {
            "zone": _zona_en_mensaje(peor) + (f"; and {len(zonas) - 1} more in `zones_not_calculated`" if len(zonas) > 1 else ""),
            "safety_factor": "—" if menor is None else _num(round(menor[0], 3)),
            "where": "no calculated row" if menor is None else datos["calculated_only"]["where"],
            "minimum": _num(minimo), "parts": piezas}
    if menor is None:
        datos["min_safety_factor"], datos["where"] = None, None
        a = ctx.a_mirar
        return "holds_unverified", {"safety_factor": "—", "where": "no calculated row",
                                          "minimum": _num(minimo), "n": len(a), "parts": piezas,
                                          "first": a[0]["text"] if a else "nothing calculated"}
    coef, tipo, f = menor
    datos["min_safety_factor"] = coef
    datos["where"] = _donde(tipo, f)
    if coef < minimo:
        if zonas:                                                # falla, y además hay algo que no se sabe (C13, H8)
            peor = min(zonas, key=lambda z: math.inf if z.get("upper_bound") is None else z["upper_bound"])
            piezas += f"; it is also not known whether this zone holds: {_zona_en_mensaje(peor)}" + \
                (f"; nor whether {len(zonas) - 1} more in `zones_not_calculated` do" if len(zonas) > 1 else "")
        if tipo == "connection":
            que = _que_union(ctx, f, minimo)
            return "connection_does_not_hold", {"connection": f["connection"], "mode": f["mode"].replace("_", " ") + (
                f" in {f['part']}" if f.get("part") else ""), "case": f["case"], "safety_factor": _num(round(coef, 3)),
                "minimum": _num(minimo), "what": que, "parts": piezas}
        return "section_does_not_hold", {"part": f["part"], "where": datos["where"],
                                      "safety_factor": _num(round(coef, 3)), "minimum": _num(minimo), "what": arreglos[f["part"]],
                                      "parts": piezas}
    if ctx.a_mirar:
        return "holds_unverified", {"safety_factor": _num(round(coef, 3)), "where": datos["where"],
                                          "minimum": _num(minimo), "n": len(ctx.a_mirar), "parts": piezas,
                                          "first": ctx.a_mirar[0]["text"]}
    return "holds", {"safety_factor": _num(round(coef, 3)), "where": datos["where"], "minimum": _num(minimo),
                       "parts": piezas}


def _arriba(x: float, paso: float = 0.1) -> float:
    return math.ceil(x / paso - 1e-9) * paso


def _que_union(ctx: Contexto, f: dict, minimo: float) -> str:
    """Lo que la arreglaría, con el coeficiente nuevo calculado; si un dato de la fila es 0 (no hay cuenta que
    hacer), sin propuesta en números (encargo D5b, H14: el mensaje nunca cae)."""
    try:
        return _que_union_cuenta(ctx, f, minimo)
    except ZeroDivisionError:
        return f"less load on {f['connection']} (with a value of 0 in its row, what would fix it cannot be worked out)"


def _que_union_cuenta(ctx: Contexto, f: dict, minimo: float) -> str:
    modo, d = f["mode"], f["d_mm"]
    if modo == "bearing":
        t = _arriba(minimo * f["shear_n"] / (d * f["allowable"]))
        coef = f["allowable"] / (f["shear_n"] / (d * t))
        return f"{f['part']} {_num(round(t, 1))} mm thick at {f['connection']} (now {_num(round(f['thickness_mm'], 3))} " \
               f"mm): safety factor {_num(round(coef, 3))}"
    if modo == "edge_distance":
        t = f["thickness_mm"]
        adm = f["allowable_tension_mpa"]
        e = _arriba(max(minimo * 1.5 * d, minimo * f["shear_n"] * math.sqrt(3) / (2 * t * adm)))
        b = UN.borde(e, d, f["shear_n"], t, adm)
        coef = min(b["safety_factor"], e / (1.5 * d))
        return f"the axis of {f['connection']} {_num(round(e, 1))} mm from the edge of {f['part']} (now " \
               f"{_num(round(f['distance_mm'], 3))} mm): safety factor {_num(round(coef, 3))}"
    if modo in ("screw_shear", "screw_tension"):
        carga = f["shear_n"] if modo == "screw_shear" else f["axial_n"]
        for dd in sorted(MA.PASO_METRICO):
            if dd <= d + 1e-9:
                continue
            g = UN.cizalla_tornillo(carga, dd) if modo == "screw_shear" else UN.traccion_tornillo(carga, dd)
            if g["safety_factor"] is not None and g["safety_factor"] >= minimo:
                return f"M{_num(dd)} screws at {f['connection']}: safety factor {_num(round(g['safety_factor'], 3))}"
        return f"more screws, or thicker than M5, at {f['connection']}: no size in the table (up to M5) is enough"
    if modo == "pull_out":
        por_mm = f["allowable"] / f["threaded_length_mm"]
        largo = _arriba(minimo * f["axial_n"] / por_mm)
        return f"{_num(round(largo, 1))} mm of thread in {f['part']} for {f['connection']} (now " \
               f"{_num(round(f['threaded_length_mm'], 3))} mm): safety factor {_num(round(por_mm * largo / f['axial_n'], 3))}"
    return "less load on that connection"


def _factor_de(ctx: Contexto, caso_id: str) -> float:
    caso = next(c for c in ctx.cargas["cases"] if c["id"] == caso_id)
    return MA.FACTOR_CARGA[caso["type"]]


def _que_seccion(ctx: Contexto, pid: str, props: dict, minimo: float, f: dict) -> str:
    """Por este orden, la primera que llega al mínimo en TODAS las estaciones y casos de la pieza: relleno 100 %,
    capas a lo largo del tramo (nz = 0), otro material; si no, cuánto tiene que bajar la tensión. Con el criterio σ–τ
    de la sección (adm_τ = Z*·factor/√3). Con coeficiente 0, nada que dividir (encargo D5b, H14)."""
    if not f["safety_factor"]:
        return f"material in that section of {pid}: with what it has it carries none of the load"
    pz = ctx.piezas[pid]
    junto = ctx.junto.get(pid)
    solas = {c: (caso, [x for x in filas if x["stress_concentration"] is None]) for c, (caso, filas) in props.items()}
    sin_ver = next((z for z in ctx.zonas if z["part"] == pid and z["upper_bound"] is None), None)

    # un cambio que no llega al mínimo no se propone, valga lo que valga: con el primer caso que lo diga, basta. Lo que mide
    # `junto` puede depender de lo ya medido: entonces lo saltado se mira antes de mirar otro
    sueltos = junto is None or junto.sin_memoria()
    saltados: list = []

    def con_el_cambio(cambio, caso, filas):
        otras = [{**x, **cambio(x, caso)} for x in filas]
        for x in otras:
            x["factor"] = SE.coeficiente(x["sigma_mpa"], x["tau_mpa"], x["allowable"], x["allowable_tau"])
        return otras

    def peor(cambio):
        """El menor coeficiente de la pieza si cada sección fuera `cambio(sección, caso)`, con sus cambios de forma y con
        lo que solo se sabe acotar (encargo C13, H8). Si no llega al mínimo, uno que tampoco llega."""
        coefs = [math.inf]
        for caso, filas in solas.values():                 # primero, sin los cambios de forma
            coefs += [x["factor"] for x in con_el_cambio(cambio, caso, filas) if x["factor"] is not None]
            if min(coefs) < minimo:
                saltados.append(cambio)
                return min(coefs)
        while saltados and not sueltos:
            antes = saltados.pop(0)
            for caso, filas in solas.values():
                junto.mirar(con_el_cambio(antes, caso, filas), minimo)
        for caso, filas in solas.values():
            otras = con_el_cambio(cambio, caso, filas)
            nuevas, zonas = junto.mirar(otras, minimo) if junto is not None else ([], [])
            coefs += [0.0] if zonas else []
            coefs += [x["factor"] for x in otras + nuevas if x["factor"] is not None]
            coefs += [c for _, _, c in CB.dudosas(otras + nuevas, minimo)]
            if sueltos and min(coefs) < minimo:
                break
        return min(coefs)

    def con(que, c):
        """Lo que se puede prometer con ese cambio."""
        if sin_ver is None:
            return f"{que}: safety factor {_num(round(c, 3))}"
        return f"{que}, for what is calculated: safety factor {_num(round(c, 3))}; but it is not known for {_zona_en_mensaje(sin_ver)}"

    def entera(x, caso):
        m = x["solid"]
        maciza = {k: m[k] for k in ("fields", "sigma_mpa", "tau_mpa", "sigma_eq_mpa", "area_mm2", "window_mpa") if k in m}
        if x.get("doubt_about") in ("frame", "behind"):              # la cota va con el área
            parte = x["area_mm2"] / m["area_mm2"]
            maciza.update(doubt_mpa=x["doubt_mpa"] * parte, tau_doubt_mpa=x.get("tau_doubt_mpa", 0.0) * parte)
        return maciza
    if any(x["shell"] for _, filas in solas.values() for x in filas):
        c = peor(entera)
        if c >= minimo:
            return con(f"{pid} printed with 100% infill (the whole section recalculated)", c)
    if any(x["nz"] > 1e-9 for _, filas in solas.values() for x in filas):
        c = peor(lambda x, caso: {"allowable": pz.material.traccion(0.0) * caso.factor})
        if c >= minimo:
            return con(f"{pid} printed with the layers along the stretch (lying down: the layer normal perpendicular to "
                       "it)", c)
    for clave, m in ctx.materiales.items():
        if m is pz.material:
            continue
        c = peor(lambda x, caso, m=m: {"allowable": m.traccion(x["nz"]) * caso.factor, "allowable_tau": m.cortante_capas * caso.factor})
        if c >= minimo:
            return con(f"{pid} in {m.clave}", c)
    if f["sigma_eq_mpa"] is None:
        return (f"a skin that carries the load: with these print settings the section of {pid} is all infill (load-bearing "
                "area 0); more perimeters or solid layers, or 100% infill")
    return f"{_num(round(minimo / f['safety_factor'], 3))} times less stress in that section (now σ = " \
           f"{_num(round(f['sigma_mpa'], 3))} MPa and τ = {_num(round(f['tau_mpa'], 3))} MPa{_por_que_sube(f)}): on its " \
           "own, neither 100% infill, nor printing it lying down, nor another material of the table is enough"


def _por_que_sube(f: dict) -> str:
    """De dónde sale la tensión de una fila junto a un cambio de forma, para el mensaje."""
    x = f.get("stress_concentration")
    if not x:
        return ""
    que = {"hole": "the {d} mm hole", "step_change": "the {h} mm step with radius {r} mm",
           "notch": "the {h} mm notch with radius {r} mm",
           "sharp_corner": "the sharp corner, taken at {a} mm"}[x["type"]]
    if x["round"] is False:
        que = "the {d} mm wide opening"
    n = {k: None if v is None else _num(round(v * (2 if k == "d" else 1), 2))
         for k, v in (("d", x["radius_mm"]), ("r", x["radius_mm"]), ("h", x["height_mm"]), ("a", x["a_mm"]))}
    if x.get("between_layers"):          # D-202: lo que la flexión a lo fino lleva de capa a capa junto a la esquina
        return f", from layer to layer at mid-depth next to {que.format(**n)}"
    # sin k, la viga sola casi no tiene tensión en ese punto: la pone el hueco (lo que cuelga de un ojo, un cortante)
    veces = "" if x["k"] is None else f"{_num(round(x['k'], 2))} times that of the beam "
    return f", {veces}because of {que.format(**n)}"


def _la_peor_de_cada(filas: list, campo: str) -> list:
    """De cada `campo` (una unión, una pieza), por el orden en que salen, su fila de menor coeficiente (de iguales, la
    primera, como en `_menor`) y cuántas tiene, en `filas`. En una unión, si alguna tiene algo que aguantar y va sin
    coeficiente, cuántas, en `sin_calcular`: la peor con número no las tapa (encargo 5b, M1)."""
    suyas: dict = {}
    for f in filas:
        suyas.setdefault(f[campo], []).append(f)
    out = []
    for x in suyas.values():
        sin = sum(f["safety_factor"] is None and bool(f.get("demand")) for f in x)
        out.append({**min(x, key=lambda f: math.inf if f["safety_factor"] is None else f["safety_factor"]), "rows": len(x),
                    **({"not_calculated": sin} if sin else {})})
    return out


def _ocupa(rec: dict) -> int:
    """Los bytes del recibo como lo escribe el trabajador (comun/trabajador.py)."""
    return len(json.dumps(rec, ensure_ascii=False, allow_nan=False, indent=1).encode())


def _que_quepa(rec: dict, no_cabe) -> dict:
    """El recibo, si cabe en TOPE_RECIBO. Si no, con la peor sección de cada pieza y los casos sin sus cortes; y si ni así,
    `no_cabe(valores, datos)`, que dice lo que ha salido y dónde está. Todo está ya en `output/rows.json`."""
    if _ocupa(rec) <= TOPE_RECIBO:
        return rec
    d = rec["data"]
    corto = {**rec, "data": {**d, "sections": _la_peor_de_cada(d["sections"], "part"),
                              "cases": [{k: v for k, v in c.items() if k != "cuts"} for c in d["cases"]]}}
    ocupa = _ocupa(corto)
    if ocupa <= TOPE_RECIBO:
        return corto
    return no_cabe({"takes": _num(math.ceil(ocupa / 1024)), "limit": _num(TOPE_RECIBO // 1024),
                    "path": d["all_rows"]["path"], "result": rec["message"]}, {**d, **{k: [] for k in LISTAS}})


def _en_json(x: dict) -> bytes:
    """Un fichero de detalle."""
    return (json.dumps(x, ensure_ascii=False, indent=1, allow_nan=False) + "\n").encode()


class _Estaciones:
    """`sections.json`, escrito fila a fila según salen: con un robot entero son cientos de miles. Los mismos bytes que
    `_en_json({"stations": [las filas]})`."""

    def __init__(self, salida: Path):
        self.destino, self.tmp = salida / SECCIONES, salida / f".{SECCIONES}.tmp"
        self.huella, self.filas, self.escrito = hashlib.sha256(), 0, None

    def _pon(self, texto: str):
        x = texto.encode()
        self.f.write(x)
        self.huella.update(x)

    def append(self, fila: dict):
        self._pon((",\n  " if self.filas else "\n  ") +
                  json.dumps(fila, ensure_ascii=False, indent=1, allow_nan=False).replace("\n", "\n  "))
        self.filas += 1

    def __enter__(self):
        self.f = open(self.tmp, "wb")
        self._pon('{\n "stations": [')
        return self

    def __exit__(self, mal, *_):
        try:
            with self.f:                            # con el disco lleno, también falla al cerrar
                if mal is None:
                    self._pon("\n ]\n}\n" if self.filas else "]\n}\n")
            if mal is None:
                os.replace(self.tmp, self.destino)
                self.escrito = {"path": f"{SALIDA}/{SECCIONES}", "sha256": self.huella.hexdigest()}
        finally:
            self.tmp.unlink(missing_ok=True)


def _escribir(salida: Path, nombre: str, contenido: bytes) -> dict:
    destino = salida / nombre
    tmp = salida / f".{nombre}.tmp"
    try:
        tmp.write_bytes(contenido)
        os.replace(tmp, destino)
    finally:
        tmp.unlink(missing_ok=True)                 # el disco lleno: no queda ocupando
    return {"path": f"{SALIDA}/{nombre}", "sha256": hashlib.sha256(contenido).hexdigest()}


def _recibo(trabajo: dict, pet, codigo: str, valores: dict, datos: dict, ctx: Contexto | None,
            medido: dict | None = None) -> dict:
    veredicto, _, que = CODIGOS[codigo]
    assert codigo in PRECEDENCIA
    return {"format": "talos-receipt/1", "command": trabajo["command"], "command_version": trabajo["command_version"],
            "verdict": veredicto, "code": codigo, "message": mensaje(codigo, valores),
            **({"what_would_work": que} if que else {}),
            "complete": medido is not None and veredicto in ("passes", "to_review", "fails"),
            "tools": recibo.herramientas(),
            "thresholds": recibo.umbrales(pet, ctx),
            "scope": recibo.alcance(medido),
            "data": datos}
