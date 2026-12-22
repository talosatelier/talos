"""proceso.json de gcode_fino: las reglas con nombre (solo FDM, solo las que usa este programa) de donde salen los
umbrales del análisis y los de niveles de la puerta.

Cada regla: {proceso: "fdm", regla, parametro, valor, unidad, referencia, origen, estado (medido | fuente | propuesta
| sin_verificar)}. Tres clases:
- del 3MF (estado «fuente»): se leen de la cabecera del G-code; mandan siempre (lo laminado es lo laminado): si un
  proceso.json editado dice otra cosa, aviso y se usa el valor del 3MF;
- del análisis (umbrales de las comprobaciones): se pueden editar; las opciones de la orden (--hueco-min …) los
  sobrescriben y eso queda en «sobrescritas»;
- de niveles (puerta): qué es «falla» y qué «a_mirar»; los de resolución van en unidades del proceso (anchos de
  línea, altos de capa)."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .lectura import _mm
from .umbrales import CORDON_MIN_SERIE

FORMATO = "gcode_fino.proceso 1"
NIVELES = ("falla", "a_mirar")
PROPUESTA = "propuesta de Claude 27-11-2026, sin confirmar por Ale"
PROPUESTA_R4 = "propuesta de Claude 28-11-2026, sin confirmar por Ale"
PROPUESTA_R5B = PROPUESTA_R4
ALE ="regla de Ale 24-11-2026: todo detalle < 3 anchos de línea y todo hueco < 0,4 mm"
IMPRIMIBLE = ("regla de Ale 24-11-2026 (huecos < 0,3 mm no se imprimen como en el CAD); nivel propuesto por Claude "
              "28-11-2026, sin confirmar por Ale")


class ProcesoRoto(Exception):
    pass


# del 3MF: regla → (clave de la cabecera, parámetro)
DEL_3MF = {
    "ancho_linea": ("line_width", "ancho de línea"),
    "ancho_pared_exterior": ("outer_wall_line_width", "ancho de la pared exterior"),
    "ancho_cordon_min": ("min_bead_width", "ancho mínimo de cordón completo"),
    "boquilla": ("nozzle_diameter", "diámetro de boquilla"),
    "alto_capa": ("layer_height", "alto de capa"),
    "resolucion": ("resolution", "resolución del contorno"),
    "pata_elefante": ("elefant_foot_compensation", "compensación de pata de elefante"),
    "compensacion_contorno": ("xy_contour_compensation", "compensación xy del contorno"),
    "compensacion_agujero": ("xy_hole_compensation", "compensación xy de agujeros"),
    "cierre_laminador": ("slice_closing_radius", "radio de cierre al cortar"),
}
# del análisis: regla → (clave de umbrales/op de gcode_fino, opción de la orden)
DEL_ANALISIS = {
    "pared_min_lineas": ("umbral_lineas", "--umbral-lineas"),
    "hueco_min": ("hueco_min", "--hueco-min"),
    "detalle_min": ("detalle_min", "--detalle-min"),
    "tolerancia_detalle": ("tolerancia_detalle", "--tolerancia-detalle"),
    "largo_pared_min": ("largo_pared_min", "--largo-pared-min"),
    "zona_pared": ("zona_pared", "--zona-pared"),
    "ancho_linea_min": ("ancho_min", "--ancho-min"),
    "relleno_cuenta": ("relleno_cuenta", "--relleno-cuenta"),
}
CATEGORICAS = ("nivel_hueco_soldado", "nivel_hueco_abierto", "nivel_hueco_no_imprimible", "nivel_detalle",
               "nivel_detalle_z", "nivel_sobra", "nivel_anchos")
# hacia dónde es más exigente cada regla que se puede cambiar: «mayor» = un valor mayor es más exigente; «menor» =
# un valor menor lo es; «nivel» = falla es más exigente que a_mirar; «si» = True es MENOS exigente (relleno_cuenta)
EXIGENCIA = {"pared_min_lineas": "mayor", "hueco_min": "mayor", "detalle_min": "menor", "tolerancia_detalle": "menor",
             "largo_pared_min": "menor", "zona_pared": "mayor", "ancho_linea_min": "mayor", "relleno_cuenta": "si",
             "nivel_pared_perimetros_min": "mayor", "resolucion_cordon_detalle": "menor",
             "resolucion_cordon_detalle_area": "menor", "resolucion_cordon_esquina": "menor",
             "resolucion_cordon_rasgo_grosor": "menor", "resolucion_cordon_rasgo_capas": "menor",
             "rasgo_salto_capas_max": "mayor", "hueco_min_imprimible": "mayor", "astilla_cobertura_min": "mayor",
             "cobertura_ventana": "menor", **{c: "nivel" for c in CATEGORICAS}}
FRACCIONES = ("astilla_cobertura_min",)


def _r(regla, parametro, valor, unidad, referencia, origen, estado) -> dict:
    return {"proceso": "fdm", "regla": regla, "parametro": parametro, "valor": valor, "unidad": unidad,
            "referencia": referencia, "origen": origen, "estado": estado}


def generar(cab: dict) -> list:
    """Reglas por defecto a partir de la cabecera del G-code del 3MF (los mismos valores que gcode_fino 2.0.0)."""
    boq = _mm(cab, "nozzle_diameter", None)
    out = []
    for regla, (clave, param) in DEL_3MF.items():
        if clave == "layer_height":
            try:
                v = float(cab.get(clave))
            except (TypeError, ValueError):
                v = None
        else:
            v = _mm(cab, clave, boq)
        txt = cab.get(clave)
        out.append(_r(regla, param, v, "mm", None,
                      f"3MF: {clave}" + (f" = «{txt}»" if txt not in (None, "") else " (no está en la cabecera)"),
                      "fuente"))
    out += [
        _r("pared_min_lineas", "cordones por pared", 3, "cordones", None,
           f"{ALE} (paredes: perímetros completos que cruzan cada transversal)", "fuente"),
        _r("hueco_min", "hueco fino del CAD", 0.4, "mm", None, ALE, "fuente"),
        _r("detalle_min", "ancho mínimo del trozo sin extruir (apertura)", 0.1, "mm", None,
           "decisión de gcode_fino (ronda 1)", "propuesta"),
        _r("tolerancia_detalle", "distancia CAD–plástico a partir de la que falta", 0.1, "mm", None,
           "decisión de gcode_fino (ronda 1)", "propuesta"),
        _r("largo_pared_min", "tramo de pared mínimo para avisar", 1.0, "mm", None,
           "decisión de gcode_fino (ronda 1)", "propuesta"),
        _r("zona_pared", "grosor por debajo del que la sección se mira como pared", 2, "× pared_min_lineas × "
           "ancho de línea", "line_width", "decisión de gcode_fino (ronda 1): 2 × 3 × 0,42 = 2,52 mm", "propuesta"),
        _r("ancho_linea_min", "ancho de línea mínimo", 0.5, "× diámetro de boquilla", "nozzle_diameter",
           "decisión de gcode_fino (ronda 1): media boquilla", "propuesta"),
        _r("relleno_cuenta", "un relleno de hueco (Gap infill) cuenta como cordón", False, "sí/no", None,
           "pendiente de Ale (R2.7); por defecto lo conservador: no cuenta", "propuesta"),
        # niveles de la puerta
        _r("nivel_pared_perimetros_min", "perímetros completos por debajo de los que la pared es falla", 2,
           "perímetros", None, PROPUESTA + " (encargo: falla = pared con menos de 2 perímetros)", "propuesta"),
        _r("resolucion_cordon_detalle", "trozo sin extruir (detalle, detalle_z) más estrecho que esto: a_mirar", 0.5,
           "anchos de línea", "outer_wall_line_width",
           PROPUESTA + "; medido el 26–28-11-2026 en una pieza real grande (casi todos sus trozos sin extruir, muescas y puntas, quedan "
           "por debajo); pendiente de recalibrar con probetas", "propuesta"),
        _r("resolucion_cordon_detalle_area", "y de área menor que esto (si no, es una tira larga: capa corrida)", 1,
           "anchos de línea × altos de capa", "outer_wall_line_width × layer_height",
           PROPUESTA + "; medido el 26–28-11-2026 en una pieza real grande (los trozos estrechos quedan por debajo); la capa corrida 0,15 de "
           "la prueba G deja tiras de 0,088 × 1,01 mm²; pendiente de recalibrar con probetas", "propuesta"),
        _r("resolucion_cordon_rasgo_grosor", "rasgo con menos perímetros de los pedidos y más fino que esto: no "
           "caben dos cordones completos", 2, "anchos de cordón mínimo", "min_bead_width",
           PROPUESTA + "; medido el 26–28-11-2026 en una pieza real grande; pendiente de recalibrar con probetas", "propuesta"),
        _r("resolucion_cordon_rasgo_capas", "y que no sale en más capas seguidas que esto: a_mirar", 1,
           "altos de capa", "layer_height",
           PROPUESTA + "; medido el 26–28-11-2026 en una pieza real grande: los rasgos de punta están solos en su capa; pendiente de recalibrar con probetas",
           "propuesta"),
        _r("resolucion_cordon_esquina", "trozo sin extruir (detalle, detalle_z) de área ≤ esto: lo que el radio del "
           "cordón deja sin llenar en una esquina viva (a_mirar en cualquier nº de capas)", 1.5,
           "× (1 − π/4) × (ancho de línea / 2)²", "outer_wall_line_width",
           PROPUESTA_R4 + " (R3-6): pérdida de una esquina recta con el radio del cordón, k = 1,5; por encima y en "
           "2 o más capas es un rasgo del CAD que no se imprime (regla de Ale 24-11: biseles, puntas y huecos < 0,3 mm "
           "no se imprimen como en el CAD) → nivel_detalle", "propuesta"),
        _r("rasgo_salto_capas_max", "capas sin hallazgo que puede haber entre dos de un mismo rasgo (misma zona en "
           "planta) para contarlo como uno", 2, "capas", None,
           PROPUESTA_R4 + " (R3-14): un rasgo que sale en capas alternas sigue siendo el mismo rasgo", "propuesta"),
        _r("cobertura_ventana", "semilado de la ventana cuadrada (lado 2 × esto) alrededor de cada hallazgo de paredes "
           "y detalle en la que se mide qué parte del CAD cubren los cordones", 1.0, "mm", None,
           PROPUESTA_R5B + " (ronda 5b): medido el 26–28-11-2026 en una pieza real grande; pendiente de recalibrar con probetas", "propuesta"),
        _r("astilla_cobertura_min", "grupo de paredes «rasgo» con grosor del CAD < tolerancia_detalle en todos sus "
           "hallazgos, cobertura del propio rasgo (cobertura_rasgo, 2.5.0) mínima ≥ esto y lo que falta "
           "(falta_grosor_mm) < tolerancia_detalle: astilla que el cordón ya cubre → a_mirar (astilla_cubierta). "
           "DESACTIVADA en 2.5.0 (puerta.ASTILLA_ACTIVA = False): en una pieza real grande la cobertura del rasgo "
           "salía 0 tanto en las astillas cubiertas como en las aletas sin imprimir; no baja nada", 0.98,
           "fracción", None,
           PROPUESTA_R5B + " (ronda 5b; el encargo proponía 0,95): medido el 26–28-11-2026 en una pieza real grande, con la banda de contorno; "
           "pendiente de recalibrar con probetas", "propuesta"),
        _r("zona_distancia", "distancia en planta entre hallazgos de dos grupos (de cualquier comprobación) con capas a "
           "≤ 1 + rasgo_salto_capas_max para juntarlos en una zona", 2.0, "mm", None,
           PROPUESTA_R5B + " (ronda 5b): la misma zona en planta que ya usa la agrupación (gcode_fino.agrupar, 2 mm)",
           "propuesta"),
        _r("zona_isla_distancia", "dentro de una zona, hallazgos (de todas las capas, vistos en planta) a menos de esto "
           "forman una isla; las islas dicen si el rasgo se repite (n.º, filas, paso)", 1, "anchos de línea",
           "line_width", PROPUESTA_R5B + " (ronda 5b): dos rasgos a menos de un cordón no se imprimen por separado",
           "propuesta"),
        _r("nivel_hueco_soldado", "hueco fino del CAD soldado o soldado en parte", "falla", "nivel", None,
           PROPUESTA, "propuesta"),
        _r("nivel_hueco_abierto", "hueco fino del CAD abierto", "a_mirar", "nivel", None, PROPUESTA, "propuesta"),
        _r("hueco_min_imprimible", "ancho del CAD por debajo del que un hueco fino no se imprime abierto, aunque el "
           "G-code lo deje abierto (2.5.0: ancho mínimo a lo largo de la línea media < esto en un tramo ≥ "
           "largo_hueco_ruido, o la mediana ancho_hueco_mm < esto; estricto, sin redondear; no puede superar "
           "hueco_min)", 0.3, "mm", None, IMPRIMIBLE, "propuesta"),
        _r("nivel_hueco_no_imprimible", "hueco fino del CAD más estrecho que hueco_min_imprimible, soldado o abierto",
           "falla", "nivel", None, IMPRIMIBLE, "propuesta"),
        _r("nivel_detalle", "detalle del CAD sin extruir (por encima de la resolución)", "falla", "nivel", None,
           PROPUESTA, "propuesta"),
        _r("nivel_detalle_z", "detalle en Z sin extruir (por encima de la resolución)", "falla", "nivel", None,
           PROPUESTA, "propuesta"),
        _r("nivel_sobra", "plástico fuera del CAD", "falla", "nivel", None, PROPUESTA, "propuesta"),
        _r("nivel_anchos", "línea más fina que ancho_linea_min", "a_mirar", "nivel", None, PROPUESTA, "propuesta"),
    ]
    return out


def _tipo_ok(regla: str, v) -> bool:
    if regla in CATEGORICAS:
        return v in NIVELES
    if regla == "relleno_cuenta":
        return isinstance(v, bool)
    if regla in DEL_3MF:
        return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))
    if regla == "rasgo_salto_capas_max":
        return isinstance(v, int) and not isinstance(v, bool) and v >= 0
    if regla in FRACCIONES:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 1
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def cargar(ruta: Path, mostrar: str | None = None) -> list:
    """Reglas de un proceso.json, validadas. `mostrar`: cómo se nombra el fichero en los mensajes (sin rutas del
    equipo); si falta, la ruta tal cual."""
    ruta = Path(ruta)
    nombre_r = str(ruta) if mostrar is None else mostrar
    try:
        d = json.loads(ruta.read_text())
    except (OSError, ValueError) as e:
        # de un OSError solo su texto: el suyo entero lleva la ruta del equipo
        que = e.strerror if isinstance(e, OSError) and e.strerror else e
        raise ProcesoRoto(f"proceso.json {nombre_r} no se lee ({type(e).__name__}: {que})") from e
    if not isinstance(d, dict) or not isinstance(d.get("reglas"), list):
        raise ProcesoRoto(f"proceso.json {nombre_r}: se espera {{\"reglas\": [...]}}")
    gen = {r["regla"]: r for r in generar({})}
    conocidas = set(DEL_3MF) | set(DEL_ANALISIS) | set(gen)
    vistas = set()
    for r in d["reglas"]:
        if not isinstance(r, dict) or "regla" not in r or "valor" not in r:
            raise ProcesoRoto(f"proceso.json {nombre_r}: cada regla necesita «regla» y «valor» ({r!r:.80})")
        nombre = f"{r['regla']!s:.60}"
        if r["regla"] not in conocidas:
            raise ProcesoRoto(f"proceso.json {nombre_r}: regla desconocida «{nombre}»")
        if r["regla"] in vistas:
            raise ProcesoRoto(f"proceso.json {nombre_r}: regla «{nombre}» repetida")
        vistas.add(r["regla"])
        if r.get("proceso", "fdm") != "fdm":
            raise ProcesoRoto(f"proceso.json {nombre_r}: «{nombre}» es de proceso «{r.get('proceso')!s:.30}»; solo fdm")
        if not _tipo_ok(r["regla"], r["valor"]):
            raise ProcesoRoto(f"proceso.json {nombre_r}: valor no válido en «{nombre}»: {r['valor']!r:.80}")
        if "unidad" in r and r["unidad"] != gen[r["regla"]]["unidad"]:
            raise ProcesoRoto(f"proceso.json {nombre_r}: «{nombre}» con unidad «{r['unidad']!s:.40}»; se espera "
                              f"«{gen[r['regla']]['unidad']}» (no se convierten unidades)")
    return d["reglas"]


def cambiadas(reglas: list, cab: dict, sobrescritas: list | None = None) -> list:
    """Reglas efectivas que difieren POR VALOR de las que saldrían del 3MF sin tocar (el texto de «origen» no cuenta).
    → [{regla, defecto, usado, unidad, fuente («opción» | «proceso.json»), sentido («relajada» | «más exigente»)}]; los
    de factor (zona_pared, ancho_linea_min) se comparan en mm."""
    base = generar(cab)
    gen = {r["regla"]: r for r in base}
    efe = {r["regla"]: r for r in reglas}
    mm_gen = opciones_de(base, cab)
    opc = {s["regla"] for s in sobrescritas or []}
    out = []
    for nombre, sentido in EXIGENCIA.items():
        if nombre not in efe or nombre not in gen:
            continue
        g, e = gen[nombre], efe[nombre]
        unidad = g["unidad"]
        if e.get("sobrescrita_mm") is not None:
            d, u, unidad = mm_gen[DEL_ANALISIS[nombre][0]], e["sobrescrita_mm"], "mm"
        else:
            d, u = g["valor"], e["valor"]
        if d == u:
            continue
        if sentido == "nivel":
            relaja = d == "falla" and u == "a_mirar"
        elif sentido == "si":
            relaja = bool(u) and not d
        elif d is None or u is None:
            relaja = True
        else:
            relaja = u < d if sentido == "mayor" else u > d
        out.append({"regla": nombre, "defecto": d, "usado": u, "unidad": unidad,
                    "fuente": "opción" if nombre in opc or e.get("sobrescrita_mm") is not None else "proceso.json",
                    "sentido": "relajada" if relaja else "más exigente"})
    return out


def guardar(ruta: Path, reglas: list, extra: dict | None = None):
    """Escritura atómica (temporal + rename)."""
    import os
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(ruta.name + ".tmp")
    with open(tmp, "w") as f:
        f.write(json.dumps({"formato": FORMATO, **(extra or {}), "reglas": reglas}, indent=1, ensure_ascii=False))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ruta)


def valor(reglas: list, nombre: str):
    for r in reglas:
        if r["regla"] == nombre:
            return r["valor"]
    raise KeyError(nombre)


def efectivas(cab: dict, ruta: Path | None, op: dict | None, relleno_cuenta: bool = False,
              mostrar: str | None = None) -> tuple:
    """(reglas efectivas, info). Base = generar(cab); si hay proceso.json, sus valores (los del 3MF mandan); luego
    las opciones de la orden. info = {fuente, sobrescritas, avisos}. `mostrar`: cómo se nombra el proceso.json en
    «fuente» y en los mensajes (sin rutas del equipo); si falta, la ruta tal cual."""
    base = generar(cab)
    info = {"fuente": "generado del 3MF (cabecera del G-code) con los valores por defecto", "sobrescritas": [],
            "avisos": []}
    if ruta is not None:
        nombre_r = str(ruta) if mostrar is None else mostrar
        user = {r["regla"]: r for r in cargar(ruta, nombre_r)}
        info["fuente"] = f"proceso.json {nombre_r}"
        for r in base:
            u = user.get(r["regla"])
            if u is None:
                if r["regla"] in DEL_3MF:
                    continue
                raise ProcesoRoto(f"proceso.json {nombre_r}: falta la regla «{r['regla']}» (ver las reglas de "
                                  "serie: proceso.generar)")
            if r["regla"] in DEL_3MF:
                if u["valor"] != r["valor"]:
                    info["avisos"].append(f"proceso.json dice {r['regla']} = {u['valor']!r} y el 3MF {r['valor']!r}: "
                                          "manda el 3MF")
                continue
            if u["valor"] != r["valor"]:
                gen = (r["valor"], r["origen"])
                r["valor"] = u["valor"]
                r["origen"] = u.get("origen") if u.get("origen") not in (None, "", gen[1]) else \
                    f"editado en {Path(ruta).name}: antes {gen[0]!r} ({gen[1]})"
                r["estado"] = u.get("estado") if u.get("estado") in ("medido", "fuente", "propuesta",
                                                                      "sin_verificar") and u.get("origen") not in (
                    None, "", gen[1]) else "sin_verificar"
    op = dict(op or {})
    if relleno_cuenta:
        op["relleno_cuenta"] = True
    for r in base:
        if r["regla"] not in DEL_ANALISIS:
            continue
        clave, opcion = DEL_ANALISIS[r["regla"]]
        v = op.get(clave)
        if v is None or (clave == "relleno_cuenta" and not v):
            continue
        actual = opciones_de(base, cab, {}).get(clave) if r["unidad"].startswith("×") else r["valor"]
        if v != actual:
            info["sobrescritas"].append({"regla": r["regla"], "opcion": opcion, "valor_proceso": actual,
                                         "valor_orden": v})
            r["origen"] = f"{opcion} {v} (sobrescribe «{r['regla']}» = {actual!r} de proceso; {r['origen']})"
            r["sobrescrita_mm" if r["unidad"].startswith("×") else "valor"] = v
    imp, hmin = valor(base, "hueco_min_imprimible"), valor(base, "hueco_min")
    if imp > hmin:
        raise ProcesoRoto(f"hueco_min_imprimible ({imp:g}) no puede superar hueco_min ({hmin:g}): los huecos de "
                          f"{hmin:g} o más no se buscan")
    return base, info


def opciones_de(reglas: list, cab: dict, op_extra: dict | None = None) -> dict:
    """Valores para gcode_fino.umbrales() a partir de las reglas (mm; los de factor ya multiplicados)."""
    R = {r["regla"]: r for r in reglas}
    boq = _mm(cab, "nozzle_diameter", None)
    ancho = _mm(cab, "line_width", boq)
    op = {k: R[n]["valor"] for n, (k, _) in DEL_ANALISIS.items() if not R[n]["unidad"].startswith("×")}
    nl = op["umbral_lineas"]
    z, a = R["zona_pared"], R["ancho_linea_min"]
    op["zona_pared"] = z.get("sobrescrita_mm") or (round(z["valor"] * nl * ancho, 4) if ancho else None)
    op["ancho_min"] = a.get("sobrescrita_mm") or (round(a["valor"] * boq, 4) if boq else None)
    op.update(op_extra or {})
    return op


def anotar_umbrales(u: dict, reglas: list):
    """El origen de cada umbral del análisis dice de qué regla de proceso sale (o qué opción la sobrescribió)."""
    R = {r["regla"]: r for r in reglas}
    for n, (k, _) in DEL_ANALISIS.items():
        if k in u:
            u[k]["origen"] = f"proceso «{n}» ({R[n]['estado']}): {R[n]['origen']}"
            u[k]["regla_proceso"] = n


def umbrales_mm(reglas: list, cab: dict) -> dict:
    """Umbrales de niveles en mm (para el resumen y el recibo)."""
    R = {r["regla"]: r["valor"] for r in reglas}
    boq = _mm(cab, "nozzle_diameter", None)
    w = _mm(cab, "outer_wall_line_width", boq) or _mm(cab, "line_width", boq)
    cmin = _mm(cab, "min_bead_width", boq)
    if cmin and boq:        # tope de la herramienta: un min_bead_width mayor que el de serie no baja más rasgos a a_mirar
        cmin = min(cmin, round(CORDON_MIN_SERIE * boq, 6))
    lw = _mm(cab, "line_width", boq)
    try:
        h = float(cab.get("layer_height"))
    except (TypeError, ValueError):
        h = None
    return {"resolucion_cordon_detalle": round(R["resolucion_cordon_detalle"] * w, 4) if w else None,
            "resolucion_cordon_detalle_area": round(R["resolucion_cordon_detalle_area"] * w * h, 4) if w and h
            else None,
            "resolucion_cordon_rasgo_grosor": round(R["resolucion_cordon_rasgo_grosor"] * cmin, 4) if cmin else None,
            "resolucion_cordon_esquina": round(R["resolucion_cordon_esquina"] * (1 - math.pi / 4) * (w / 2) ** 2, 5)
            if w else None,
            "resolucion_cordon_rasgo_capas": R["resolucion_cordon_rasgo_capas"],
            "rasgo_salto_capas_max": R["rasgo_salto_capas_max"],
            "hueco_min_imprimible": R["hueco_min_imprimible"],
            "resolucion_cordon_rasgo_capas_mm": round(R["resolucion_cordon_rasgo_capas"] * h, 4) if h else None,
            "nivel_pared_perimetros_min": R["nivel_pared_perimetros_min"],
            "astilla_cobertura_min": R["astilla_cobertura_min"], "cobertura_ventana": R["cobertura_ventana"],
            "zona_distancia": R["zona_distancia"],
            "zona_isla_distancia": round(R["zona_isla_distancia"] * lw, 4) if lw else None}
