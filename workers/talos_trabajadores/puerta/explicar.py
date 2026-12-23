"""«explicar»: la puerta contada sin mirar nada (qué mira cada comprobación, las reglas con su valor y origen, los
códigos de salida y qué es cada campo). Cada tema, menos de TOPE (8000) caracteres; las reglas salen de
gcode_fino.proceso, no de un texto fijo."""

from __future__ import annotations

from ..gcode_fino import proceso as PR
from .comun import CADUCA_SI, ORDEN, ORDEN_ANALISIS, TOPE, _num
from .niveles import _cab, _completas

TEMAS = ("comprobaciones", "reglas", "codigos", "campos")
EXPLICA_COMPROBACIONES = (
    f"Qué mira cada comprobación (análisis crudo, {ORDEN_ANALISIS}) y con qué método; el nivel lo pone la puerta "
    f"({ORDEN} explicar reglas):",
    "paredes   — zonas de la sección del CAD más finas que zona_pared; eje medio por Voronoi y transversales: cuenta los "
    "perímetros completos (ancho ≥ min_bead_width; el relleno de hueco no cuenta salvo relleno_cuenta) que cruzan cada "
    "una. Hallazgo si hay menos de pared_min_lineas. Falla con < nivel_pared_perimetros_min, salvo rasgo más fino que "
    "resolucion_cordon_rasgo_grosor en ≤ resolucion_cordon_rasgo_capas capas, o astilla cubierta (astilla_cubierta: "
    "rasgo con grosor del CAD < tolerancia_detalle en todos sus hallazgos, cobertura del propio rasgo "
    "(cobertura_rasgo) ≥ astilla_cobertura_min y falta_grosor_mm < tolerancia_detalle en todos; sin dato, falla; "
    "DESACTIVADA en 2.5.0: no baja nada, una astilla se acepta a mano con motivo).",
    "huecos    — cierre morfológico de la sección (radio hueco_min/2) menos la sección: hueco fino = trozo con dos "
    "paredes del CAD enfrentadas. Ancho = mediana de la distancia entre los puntos de las dos paredes que están más de "
    "frente (borde muestreado cada 0,003–0,03 mm; en el recibo, redondeado a 0,001 mm). Soldado = mm de línea media "
    "tapados por cordones (alargado) o parte del círculo inscrito tapada (compacto). 2.5.0: ancho mínimo = 2 × "
    "distancia al CAD a lo largo de la línea media (sin redondear; compacto: la mediana entre paredes) y largo del tramo más "
    "estrecho que hueco_min_imprimible. Falla (abierto o soldado) si el ancho mínimo < hueco_min_imprimible en un "
    "tramo ≥ largo_hueco_ruido del análisis (o la mediana ya < hueco_min_imprimible), o si está soldado; abierto: "
    "a_mirar. Hallazgo de hueco abierto sin ancho mínimo: rc 2 (vuelve a mirar).",
    "detalle   — banda del contorno del CAD, encogida lo que el laminador quita a propósito (cad_encogido_mm), sin "
    "plástico de la pieza: trozo más ancho que detalle_min y a más de tolerancia_detalle del plástico. Falla salvo "
    "esquina viva (área ≤ resolucion_cordon_esquina) o trozo de una capa bajo resolucion_cordon_detalle(_area).",
    "detalle_z — CAD a 0,005 mm del suelo o del techo de la capa que no cae en el plano medio de esa capa ni de la "
    "vecina y no tiene plástico (aleta más fina que la capa). Mismo nivel que detalle.",
    "sobra     — plástico de la pieza fuera del CAD (todas las partes; fuera de los huecos finos) más ancho que "
    "detalle_min y a más de tolerancia_sobra: capa corrida, agujero que se cierra o encoge. Siempre falla.",
    "anchos    — tramos con «; LINE_WIDTH:» menor que ancho_linea_min × boquilla, por capa y tipo de línea. Siempre "
    "a_mirar.",
    "cobertura (paredes y detalle) — en la capa del hallazgo, ventana cuadrada de semilado cobertura_ventana: qué "
    "fracción del CAD de la parte cubren los cordones de pieza con su ancho, y lo que queda sin cubrir junto al punto "
    "(área y grosor = diámetro del mayor círculo inscrito). Es un dato. cobertura_rasgo (paredes «rasgo»): lo mismo "
    "sobre el propio rasgo (el CAD de la ventana más fino que tolerancia_detalle, junto al punto): la que mandaría en "
    "astilla_cubierta (desactivada en 2.5.0).",
    "Hallazgos de un mismo rasgo (misma parte, ≤ 2 mm en planta, hasta rasgo_salto_capas_max capas sin hallazgo entre "
    "medias) forman un grupo G-…; grupos iguales (comprobación, nivel, forma, medida, tramo de capas) una familia F-…. "
    "Una zona Z-… es un sitio de la pieza: grupos de cualquier comprobación y nivel con hallazgos a ≤ zona_distancia en "
    f"planta y a ≤ 1 + rasgo_salto_capas_max capas ({ORDEN} consultar RECIBO --que zonas).")
EXPLICA_CODIGOS = (
    "mirar y resumen:",
    "  rc 0 = se miró todo y no queda ningún «falla» ni regla relajada sin aceptar. Con hallazgos a_mirar la 1.ª línea "
    "dice «PASA CON n A MIRAR [rc 0]» (sin ellos: «PASA [rc 0]»). a_mirar no bloquea, pero «listo para imprimir» "
    f"exige además que alguien los haya leído ({ORDEN} consultar RECIBO --nivel a_mirar --que familias).",
    "  rc 1 = queda algún «falla» sin aceptar (en la cabecera: familias / grupos / hallazgos = suma de «cuentan» de las "
    "filas falla), una regla relajada sin aceptar, un grupo nuevo en una familia aceptada o un grupo aceptado que ha "
    "empeorado.",
    "  rc 2 = no se pudo evaluar: análisis no evaluable (3MF roto, STL que no casa…), capa o comprobación sin mirar, "
    "proceso.json o aceptados rotos, error de disco.",
    "  Mirado solo en parte (--solo-stl o --capas; la 1.ª línea dice PARCIAL): rc 1 si en lo mirado ya hay alguna "
    "falla, rc 2 si no hay ninguna; nunca rc 0. Las aceptaciones no se evalúan («no evaluable (análisis parcial)», no "
    "cuentan) y el fichero de aceptados no se toca.",
    "consultar, aceptar, aceptados, explicar: rc 0 = hecho; rc 2 = error (una línea con el motivo).",
    f"{ORDEN_ANALISIS} (el análisis crudo, no la puerta): rc 0 = sin hallazgos, rc 1 = hay hallazgos "
    "(aunque todos sean a_mirar), rc 2 = no evaluable.")
EXPLICA_CAMPOS = (
    "veredicto_crudo (tabla en --json): veredicto de la comprobación en el análisis crudo, antes de aplicar niveles: "
    "«falla» = hay algún hallazgo aunque todos sean a_mirar; «pasa» = ninguno; «no_evaluado». No decide la puerta.",
    "hallazgos / aceptados / cuentan / caducados (tabla): en hallazgos; cuentan = hallazgos − aceptados vigentes; la "
    "suma de «cuentan» de las filas falla es el número de hallazgos de la cabecera. grupos_aceptados y "
    "grupos_caducados (--json): lo mismo en grupos.",
    f"nivel, regla_nivel: falla | a_mirar y la regla que lo decidió ({ORDEN} explicar reglas).",
    "paredes — perimetros: perímetros completos medidos; umbral_falla: falla con menos perímetros completos que esto "
    "(regla nivel_pared_perimetros_min); umbral_aviso: hallazgo (a_mirar o falla) con menos cordones que esto (regla "
    "pared_min_lineas). La regla de cada umbral va una vez por salida en «umbrales_paredes».",
    "huecos — ancho_mm: ancho del hueco en el CAD; hueco_min_mm: hueco_min (por debajo es hueco fino); "
    "hueco_min_imprimible_mm: por debajo, falla aunque el G-code lo deje abierto; soldado_mm: mm de línea media tapados "
    "por plástico; largo_mm: largo de la línea media; ancho_min_mm: el ancho mínimo a lo largo de la línea media "
    "(en el recibo crudo ancho_hueco_min_mm, sin redondear, y largo_bajo_imprimible_mm: largo de línea media más "
    "estrecho que hueco_min_imprimible), el que decide si no se imprime. En el recibo crudo (gcode_fino.json) el "
    "hallazgo sigue con umbral = hueco_min y medido = soldado_mm.",
    "cad_encogido_mm (detalle): mm que se encoge el contorno del CAD antes de buscar trozos sin plástico, como hace el "
    "laminador: pata de elefante en sus capas + compensación xy que encoge; el trozo se mide contra ese CAD encogido.",
    "xy: posición en el marco del CAD de la parte (el del STL dado con --stl; si la parte se mira contra su malla del "
    "3MF, ese marco es la cama y xy = xy_cama). xy_cama: la misma posición en la cama, en coordenadas del G-code.",
    "parte «A@B» (pieza): el STL A casa con varias partes iguales del 3MF y esta es la copia B; xy va en el marco de A, "
    "así que el mismo rasgo de dos copias sale en el mismo xy y en distinto xy_cama.",
    "rutas (recibo, resumen, aceptados): relativas a la carpeta base (--base, por defecto la carpeta actual) si caen "
    "dentro; si no, solo el nombre del fichero. Ninguna ruta del equipo. Un recibo de otra versión no se lee: se "
    "vuelve a mirar.",
    "huella (geometría, proceso, ajustes): sha256 de las mallas en la cama sin su esquina mínima (girar cambia, "
    "trasladar no), de las reglas efectivas y de los ajustes del laminado. Una aceptación guarda las tres y los valores "
    "de las reglas; " + CADUCA_SI + ".",
    "cobertura, falta_mm2, falta_grosor_mm (hallazgo de paredes o detalle): fracción del CAD de la ventana "
    "(cobertura_ventana) que cubren los cordones; área y grosor de lo que queda sin cubrir junto al hallazgo. "
    "cobertura_min, cobertura_mediana, falta_grosor_max_mm: lo mismo en un grupo o una familia. null + "
    "cobertura_motivo si no se midió: nunca se rellena. cobertura_rasgo (hallazgo de paredes "
    "«rasgo») y cobertura_rasgo_min (grupo): fracción del propio rasgo fino (CAD de la ventana menos su apertura de "
    "radio tolerancia_detalle/2) bajo cordones de pieza de la misma parte; null si no hay CAD más fino junto al punto.",
    "zona (grupo, hallazgo) y la zona: caja_cama y caja_cad (x, y, z mín y máx en mm, en la cama y en el marco del CAD "
    "de la parte; z = de la cara de abajo de la primera capa a la de arriba de la última), tamano_mm (largo × ancho del "
    "menor rectángulo girado que contiene los hallazgos en planta, alto), capas, partes, comprobaciones, familias, "
    "grupos, hallazgos por nivel, cobertura_min, falla_sin_aceptar y repeticion (islas: hallazgos a < "
    "zona_isla_distancia en planta; filas; paso si es regular, ±10 %).",
    "firma.dura_capas: en cuántas capas sale el grupo («1», «2–5», «más de 5»); no es el número de capa.",
    "z_corte, z_cad (hallazgo): altura del plano de corte (media capa) en la cama y en el marco del CAD.",
    "id: G-xx-… grupo (un rasgo en su sitio y sus capas), F-xx-… familia, Z-… zona, regla:NOMBRE regla relajada.")


def _explicar_reglas(res: dict | None) -> str:
    """Una línea por regla, generada de PR.generar() y PR.EXIGENCIA (con un recibo, el valor de ese recibo)."""
    defecto = PR.generar({})
    ahora = {r["regla"]: r for r in (_completas(res, _cab(res)) if res is not None else [])}
    exig = {"mayor": "mayor", "menor": "menor", "nivel": "falla > a_mirar", "si": "False (True relaja)"}
    cab = ("Reglas de proceso.json (generadas de gcode_fino.proceso). Valor = " + ("el del recibo" if res is not None else
           "por defecto") + "; más exigente: «mayor» = un valor mayor exige más, «menor» = uno menor, falla > "
           "a_mirar; «—» = la lee del 3MF y manda el 3MF (no se cambia); «no decide» = se cambia en proceso.json "
           "pero solo agrupa zonas, no cambia ningún nivel ni el rc (sí la huella de proceso). Relajar una regla da rc "
           "1 hasta «aceptar "
           "regla:NOMBRE». Origen completo en el proceso.json junto al recibo.")
    for corte in (160, 120, 90, 60, 30):
        L = [cab]
        for r in defecto:
            n = r["regla"]
            e = ahora.get(n, r)
            v = e.get("sobrescrita_mm") if e.get("sobrescrita_mm") is not None else e["valor"]
            u = "mm" if e.get("sobrescrita_mm") is not None else r["unidad"]
            dv = "del 3MF" if n in PR.DEL_3MF and r["valor"] is None else _num(r["valor"])
            vv, u = ("del 3MF", "") if v is None else (_num(v), u)
            o = e["origen"] if res is not None or n not in PR.DEL_3MF else \
                f"3MF: «{PR.DEL_3MF[n][0]}» de la cabecera del G-code ({PR.DEL_3MF[n][1]})"
            o = o if len(o) <= corte else o[:corte] + "…"
            L.append(f"{n} = {vv}{' ' + u if u else ''} (por defecto {dv}; más exigente: "
                     f"{exig.get(PR.EXIGENCIA.get(n), '—') if n in PR.EXIGENCIA or n in PR.DEL_3MF else 'no decide'}"
                     f"; {e.get('estado', r['estado'])}) — {o}")
        s = "\n".join(L) + "\n"
        if len(s) < TOPE - 200:
            return s
    return s[:TOPE - 200] + "\n… (recortado)\n"


def explicar(tema: str | None, res: dict | None = None) -> str:
    """El texto de un tema (TEMAS) o, sin tema, la lista de temas. Con `res`, las reglas con los valores de ese
    recibo."""
    if tema is None:
        return (f"{ORDEN} explicar TEMA, con TEMA uno de: comprobaciones (qué mira cada una y con qué método), reglas "
                "(nombre, valor, unidad, por defecto, origen y exigencia, generadas de gcode_fino.proceso), codigos (rc "
                "de cada orden), campos (qué es cada campo de las vistas: veredicto_crudo, cuentan, umbral_falla, "
                "ancho_mm, cad_encogido_mm, xy y xy_cama, A@B, rutas…).\n")
    if tema == "reglas":
        return _explicar_reglas(res)
    return "\n".join({"comprobaciones": EXPLICA_COMPROBACIONES, "codigos": EXPLICA_CODIGOS,
                      "campos": EXPLICA_CAMPOS}[tema]) + "\n"
