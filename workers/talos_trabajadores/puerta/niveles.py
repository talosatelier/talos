"""Niveles de la puerta: qué hallazgo (o grupo de hallazgos de un mismo rasgo) es «falla» y cuál «a_mirar», con la
regla que lo decide; la cobertura de los cordones alrededor de cada hallazgo; y las vistas con un campo por magnitud
y el texto de la medida. Las reglas y sus valores salen de gcode_fino.proceso (proceso.json)."""

from __future__ import annotations

import statistics

from ..gcode_fino import proceso as PR
from .comun import ORDEN, _fmt, _redondea

CRITERIO_LINEA = f"Niveles: propuesta de Claude, sin confirmar por Ale (detalle: {ORDEN} explicar reglas)"
CAMPOS_VISTA = ("umbral_falla", "umbral_aviso", "ancho_mm", "hueco_min_mm", "hueco_min_imprimible_mm", "soldado_mm",
                "largo_mm", "cobertura_min", "cobertura_mediana", "falta_grosor_max_mm", "cobertura_motivo",
                "cobertura_rasgo_min", "ancho_min_mm", "zona")
CAMPOS_PEORES = CAMPOS_VISTA[:7] + ("cobertura_min", "zona")       # el motivo sin cobertura, una vez por resumen
CON_COBERTURA = ("paredes", "detalle")
SIN_COBERTURA = f"recibo anterior a 2.4.0, sin cobertura: vuelve a mirar con {ORDEN} mirar"
SIN_ANCHO_MIN = "recibo anterior a 2.5.0: falta el ancho mínimo de los huecos; vuelve a mirar"
REGLAS_PUERTA = ("astilla_cobertura_min", "cobertura_ventana", "zona_distancia", "zona_isla_distancia")
ASTILLA_ACTIVA = False            # regla astilla_cubierta DESACTIVADA (puerta 2.5.0, ronda 6): medida la cobertura del
#                                   propio rasgo, en una pieza real grande el labio de una ranura cubierto daba 0 como
#                                   las aletas que no se imprimen: no hay umbral que los separe
CRITERIO_ORIGEN = "propuesta de Claude 27-11-2026, sin confirmar por Ale"
CRITERIO_TEXTO = (
    "falla: hueco del CAD soldado (o en parte) o con un tramo más estrecho que hueco_min_imprimible (ancho mínimo a lo largo de la línea media; abierto o soldado); detalle o detalle_z sin extruir de área > resolucion_cordon_esquina, "
    "salvo rasgo en una sola capa más estrecho que resolucion_cordon_detalle y de área < "
    "resolucion_cordon_detalle_area; plástico de sobra; pared o rasgo con menos de nivel_pared_perimetros_min "
    "perímetros, salvo rasgo más fino que resolucion_cordon_rasgo_grosor y en no más de resolucion_cordon_rasgo_capas "
    "capas, o astilla (rasgo con grosor del CAD < tolerancia_detalle en todos sus hallazgos, cobertura ≥ "
    "astilla_cobertura_min y lo que falta más fino que tolerancia_detalle: astilla_cubierta, desactivada en 2.5.0). Las capas se cuentan sobre el rasgo (misma zona en planta), con hasta rasgo_salto_capas_max capas sin "
    "hallazgo entre medias. a_mirar: el resto (pared de 2 perímetros con o sin relleno de hueco, que sigue sin contar "
    "como línea; hueco abierto no más estrecho que hueco_min_imprimible; línea fina; esquina viva que el radio del cordón no llena; trozo de una capa bajo la "
    "resolución). Degradar a a_mirar no borra: todo sigue en el recibo.")
UMBRALES_PAREDES = {"umbral_falla": "nivel_pared_perimetros_min", "umbral_aviso": "pared_min_lineas"}


def _cab(res: dict) -> dict:
    return {k: v for k, v in (res.get("ajustes_leidos") or {}).items() if isinstance(v, str)}


def _completas(res: dict, cab: dict) -> list:
    """Reglas del recibo; las que le falten, con su valor generado del 3MF."""
    reglas = (res.get("proceso") or {}).get("reglas") or []
    hay = {r["regla"] for r in reglas}
    return list(reglas) + [r for r in PR.generar(cab) if r["regla"] not in hay]


def _umbrales(res: dict, reglas: list, cab: dict) -> dict:
    """Umbrales de niveles en mm (PR.umbrales_mm) + hueco_tramo_min: el largo_hueco_ruido del recibo (None si no lo
    trae)."""
    U = PR.umbrales_mm(reglas, cab)
    U["hueco_tramo_min"] = ((res.get("umbrales") or {}).get("largo_hueco_ruido") or {}).get("valor")
    return U


def _de_la_puerta(n: str) -> bool:
    return n.startswith(("nivel_", "resolucion_", "rasgo_")) or n in REGLAS_PUERTA


# ==================================================================================================================
# Niveles
# ==================================================================================================================
def _bajo_resolucion(h: dict, U: dict) -> bool:
    """Trozo sin extruir más pequeño que un cordón: más estrecho que resolucion_cordon_detalle Y de menos área que
    resolucion_cordon_detalle_area (ancho de línea × alto de capa)."""
    d = h.get("detalle") or {}
    lim, area = U["resolucion_cordon_detalle"], U["resolucion_cordon_detalle_area"]
    return (lim is not None and area is not None and d.get("ancho_trozo_mm") is not None
            and d["ancho_trozo_mm"] < lim and d.get("area_mm2", float("inf")) < area)


def _esquina(h: dict, U: dict) -> bool:
    """Trozo sin extruir no mayor que lo que el radio del cordón deja sin llenar en una esquina viva
    (resolucion_cordon_esquina × (1 − π/4) × (ancho/2)²): inherente al proceso, a_mirar en cualquier nº de capas."""
    lim, a = U.get("resolucion_cordon_esquina"), (h.get("detalle") or {}).get("area_mm2")
    return lim is not None and a is not None and a <= lim


def _n_capas(g: dict) -> int:
    """Capas en las que sale el rasgo (distintas; con huecos de capas entre medias, no capa_fin − capa_ini + 1)."""
    return len({h["capa"] for h in g["hs"]})


def _tramo_capas(n: int) -> str:
    return "1" if n <= 1 else "2–5" if n <= 5 else "más de 5"


def _particion(regla: str, h: dict, U: dict, R: dict) -> tuple:
    d = h.get("detalle") or {}
    if regla == "paredes":
        return d.get("forma"), d.get("perimetros_completos", 0) >= R["nivel_pared_perimetros_min"]
    if regla in ("detalle", "detalle_z"):
        return (_esquina(h, U),)
    if regla == "huecos" and _no_imprimible(h, U):
        return ("no_imprimible",)      # los demás huecos quedan con la clave () de antes: mismos ids que en 2.2.0
    return ()


def _no_imprimible(h: dict, U: dict) -> bool:
    """Hueco no imprimible (estricto, sin redondear): su ancho mínimo a lo largo de la línea media
    (ancho_hueco_min_mm) < hueco_min_imprimible en un tramo (largo_bajo_imprimible_mm) de al menos hueco_tramo_min
    (= largo_hueco_ruido del análisis: el largo con el que ya separa ruido de hueco), o la mediana (ancho_hueco_mm) ya
    < hueco_min_imprimible. Hallazgo sin ancho mínimo: solo la mediana (y evaluar() da rc 2)."""
    d = h.get("detalle") or {}
    lim, a, amin = U.get("hueco_min_imprimible"), d.get("ancho_hueco_mm"), d.get("ancho_hueco_min_mm")
    largo, tramo = d.get("largo_bajo_imprimible_mm"), U.get("hueco_tramo_min")
    if lim is not None and a is not None and a < lim:
        return True
    return (lim is not None and amin is not None and amin < lim and largo is not None and tramo is not None
            and largo >= tramo)


def _peor(regla: str, hs: list) -> dict:
    if regla in ("huecos", "detalle", "detalle_z", "sobra"):
        return max(hs, key=lambda h: (h["medido"] if h["medido"] is not None else float("inf")))
    return min(hs, key=lambda h: h["medido"])


def _nivel_grupo(regla: str, g: dict, U: dict, R: dict) -> tuple:
    hs = g["hs"]
    d0 = hs[0]["detalle"] or {}
    if regla == "paredes":
        if d0.get("perimetros_completos", 0) >= R["nivel_pared_perimetros_min"]:
            return "a_mirar", "nivel_pared_perimetros_min"
        capas = _n_capas(g)
        gros = max(h["detalle"]["grosor_cad_mm"] for h in hs)
        if (d0.get("forma") == "rasgo" and U["resolucion_cordon_rasgo_grosor"] is not None
                and gros < U["resolucion_cordon_rasgo_grosor"] and capas <= R["resolucion_cordon_rasgo_capas"]):
            return "a_mirar", "resolucion_cordon_rasgo"
        if d0.get("forma") == "rasgo" and _astilla_cubierta(hs, R):
            return "a_mirar", "astilla_cubierta"
        return "falla", "nivel_pared_perimetros_min"
    if regla == "huecos":
        por_estado = "nivel_hueco_abierto" if d0.get("estado") == "abierto" else "nivel_hueco_soldado"
        if all(_no_imprimible(h, U) for h in hs):
            # no imprimible: su nivel; si se ha relajado a a_mirar, un soldado sigue siendo nivel_hueco_soldado
            if R["nivel_hueco_no_imprimible"] == "falla" or R[por_estado] != "falla":
                return R["nivel_hueco_no_imprimible"], "nivel_hueco_no_imprimible"
        return R[por_estado], por_estado
    if regla in ("detalle", "detalle_z"):
        if all(_esquina(h, U) for h in hs):
            return "a_mirar", "resolucion_cordon_esquina"
        if _n_capas(g) == 1 and all(_bajo_resolucion(h, U) for h in hs):
            return "a_mirar", "resolucion_cordon_detalle"
        return R[f"nivel_{regla}"], f"nivel_{regla}"
    return R[f"nivel_{regla}"], f"nivel_{regla}"


# ==================================================================================================================
# Cobertura
# ==================================================================================================================
def _cob(h: dict) -> tuple:
    """(cubierta, falta_mm2, falta_grosor_mm, motivo si no hay dato) de un hallazgo de paredes o detalle."""
    c = h.get("cobertura")
    if not isinstance(c, dict):
        return None, None, None, SIN_COBERTURA
    if c.get("cubierta") is None:
        return None, None, None, f"no se pudo medir: {c.get('motivo') or 'sin motivo'}"
    return c["cubierta"], c.get("falta_mm2"), c.get("falta_grosor_mm"), None


def _vista_cob(h: dict) -> dict:
    cu, fa, fg, mo = _cob(h)
    return {"cobertura": cu, "falta_mm2": fa, "falta_grosor_mm": fg, **({"cobertura_motivo": mo} if mo else {})}


def _cob_agregada(hs: list) -> dict:
    """Mínimo y mediana de la cobertura de unos hallazgos y el mayor grosor sin cubrir; los que no tienen dato no se
    rellenan: se cuentan en cobertura_motivo."""
    v = [_cob(h) for h in hs]
    cu = [x[0] for x in v if x[0] is not None]
    fg = [x[2] for x in v if x[2] is not None]
    cr = [x for x in (_cob_rasgo(h) for h in hs) if x is not None]
    out = {"cobertura_min": min(cu) if cu else None,
           **({"cobertura_rasgo_min": min(cr) if cr else None}
              if any((h.get("detalle") or {}).get("forma") == "rasgo" for h in hs) else {}),
           "cobertura_mediana": round(float(statistics.median(cu)), 4) if cu else None,
           "falta_grosor_max_mm": max(fg) if fg else None}
    if len(cu) < len(v):
        mot = sorted({x[3] for x in v if x[0] is None})
        out["cobertura_motivo"] = (mot[0] if not cu and len(mot) == 1 else
                                   (f"{len(v) - len(cu)} de {len(v)} hallazgos sin cobertura: " + "; ".join(mot))[:200])
    return out


def _cob_rasgo(h: dict):
    """Cobertura del propio rasgo (cobertura_rasgo.cubierta) o None si no hay dato."""
    c = h.get("cobertura_rasgo")
    return c.get("cubierta") if isinstance(c, dict) else None


def _astilla_cubierta(hs: list, R: dict) -> bool:
    """Astilla bajo tolerancia y cubierta: en TODOS los hallazgos grosor del CAD < tolerancia_detalle, cobertura DEL
    RASGO (cobertura_rasgo) ≥ astilla_cobertura_min y lo que falta junto al punto más fino que tolerancia_detalle
    (falta_grosor_mm de la ventana). Un hallazgo sin cobertura del rasgo → no (nunca se relaja sin dato). La forma
    «rasgo» la exige quien llama (_nivel_grupo). Con ASTILLA_ACTIVA = False no baja nada."""
    tol, lim = R.get("tolerancia_detalle"), R.get("astilla_cobertura_min")
    if tol is None or lim is None or not ASTILLA_ACTIVA:
        return False
    for h in hs:
        cr, fg = _cob_rasgo(h), _cob(h)[2]
        if (cr is None or cr < lim or fg is None or not fg < tol
                or not ((h.get("detalle") or {}).get("grosor_cad_mm", float("inf")) < tol)):
            return False
    return True


# ==================================================================================================================
# Vistas y texto de la medida
# ==================================================================================================================
def _vista(regla: str, h: dict, U: dict, R: dict, cob: bool = True) -> dict:
    """Campos con nombre (una magnitud cada uno) de un hallazgo de paredes o huecos para las vistas de la puerta; el
    par umbral/medido del recibo crudo se queda en el recibo. Los umbrales de paredes van como número y su regla, una
    vez por salida, en «umbrales_paredes» (UMBRALES_PAREDES): así caben 25 filas en 8000 caracteres."""
    d = h.get("detalle") or {}
    if regla == "paredes":
        return {"umbral_falla": R["nivel_pared_perimetros_min"], "umbral_aviso": h["umbral"],
                **(_vista_cob(h) if cob else {}),
                **({"cobertura_rasgo": _cob_rasgo(h)} if cob and d.get("forma") == "rasgo" else {})}
    if regla == "detalle":
        return _vista_cob(h) if cob else {}
    if regla == "huecos":
        return {"ancho_mm": d.get("ancho_hueco_mm"), "ancho_min_mm": _redondea(d.get("ancho_hueco_min_mm"), 0.001),
                "hueco_min_mm": h["umbral"],
                "hueco_min_imprimible_mm": U.get("hueco_min_imprimible"), "soldado_mm": h["medido"],
                "largo_mm": d.get("largo_linea_media_mm")}
    return {}


def _texto_medida(regla: str, h: dict, U: dict, R: dict, g: dict, rn: str | None = None) -> str:
    d = h["detalle"] or {}
    if regla == "paredes":
        v = _vista(regla, h, U, R)
        n, nmin, lin = d.get("perimetros_completos", h["medido"]), v["umbral_falla"], v["umbral_aviso"]
        per = f"{n} perímetro{'' if n == 1 else 's'}"
        if n >= nmin:
            q = (f"{per}: cumple el mínimo (falla con < {nmin}) pero no la regla de {lin} líneas "
                 f"(pared_min_lineas {lin})")
        elif rn == "resolucion_cordon_rasgo":
            q = (f"{per}: por debajo del mínimo (falla con < {nmin}), pero rasgo más fino que "
                 f"{_fmt(U['resolucion_cordon_rasgo_grosor'])} mm (resolucion_cordon_rasgo_grosor) en "
                 f"{_n_capas(g)} capa{'' if _n_capas(g) == 1 else 's'}: a_mirar")
        elif rn == "astilla_cubierta":
            q = (f"{per}: por debajo del mínimo (falla con < {nmin}), pero astilla más fina que tolerancia_detalle "
                 f"{_fmt(R['tolerancia_detalle'])} mm, cubierta ≥ {_fmt(R['astilla_cobertura_min'])} y lo que falta "
                 "más fino que esa tolerancia en todas sus capas (astilla_cubierta): a_mirar")
        else:
            q = f"{per}: por debajo del mínimo (falla con < {nmin})"
        return (f"{q}, grosor CAD {_fmt(d.get('grosor_cad_mm'))} mm, eje {_fmt(d.get('largo_mm'))} mm, "
                f"{d.get('forma')}{_texto_cob(h)}")
    if regla == "huecos":
        v = _vista(regla, h, U, R)
        lim = (f" < hueco_min_imprimible {_fmt(v['hueco_min_imprimible_mm'])} mm (no se imprime abierto)"
               if _no_imprimible(h, U) else f" (hueco_min {_fmt(v['hueco_min_mm'])})")
        mn = (f", mínimo {_fmt(v['ancho_min_mm'])} mm en {_fmt(d.get('largo_bajo_imprimible_mm'))} mm"
              if v.get("ancho_min_mm") is not None else "")
        return (f"{d.get('estado')}: ancho del CAD {_fmt(v['ancho_mm'])} mm{mn}{lim}; soldado "
                f"{_fmt(v['soldado_mm'])} de {_fmt(v['largo_mm'])} mm")
    if regla in ("detalle", "detalle_z"):
        return (f"trozo de {_fmt(d.get('ancho_trozo_mm'))} mm y {_fmt(d.get('area_mm2'))} mm² (resolución < "
                f"{_fmt(U['resolucion_cordon_detalle'])} mm y < {_fmt(U['resolucion_cordon_detalle_area'])} mm²), a "
                f"{_fmt(h['medido'])} mm del plástico (tol. {_fmt(h['umbral'])})"
                f"{_texto_cob(h) if regla == 'detalle' else ''}")
    if regla == "sobra":
        return (f"plástico a {_fmt(h['medido'])} mm fuera del CAD (tol. {_fmt(h['umbral'])}), trozo de "
                f"{_fmt(d.get('ancho_trozo_mm'))} mm")
    return f"{h['tipo_de_linea']} de {_fmt(h['medido'])} mm (mín. {_fmt(h['umbral'])}), {d.get('n_tramos')} tramos"


def _texto_cob(h: dict) -> str:
    cu, _, fg, _ = _cob(h)
    rasgo = (f"; rasgo cubierto {_fmt(_cob_rasgo(h))} (cobertura_rasgo, la que manda en astilla_cubierta)"
             if h.get("regla") == "paredes" and (h.get("detalle") or {}).get("forma") == "rasgo" else "")
    return "" if cu is None else f"{rasgo}; ventana cubre {_fmt(cu)}, falta {_fmt(fg)} mm"
