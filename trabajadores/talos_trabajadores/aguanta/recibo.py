"""Las partes del recibo de «aguanta» que no son el veredicto: herramientas, umbrales con su origen y alcance."""

from __future__ import annotations

import importlib.metadata as md

from ..medir.recibo import herramientas as _herramientas
from ..puerta.comun import _num
from . import concentracion as CO
from . import materiales as MA

NO_CUBRE = [
    "las propiedades del material son de la ficha del fabricante (probetas suyas, no de este proceso ni de esta "
    "impresora): hasta romper probetas impresas así, nada pasa de «a mirar» (D-048)",
    "el apriete de los tornillos: precarga, par de apriete y aflojamiento por fluencia del plástico",
    "la cabeza del tornillo atravesando la placa, lo que pasa debajo de ella (el contacto) y los insertos: la sección junto "
    "a un tornillo se mira desde el borde de su cabeza",
    "una pieza de varias ramas se calcula como una sección compuesta que se mantiene plana (las ramas unidas por "
    "material en algún sitio del tramo); una rama que no une puntos de carga (un cabo, una aleta) no se cuenta",
    "por dónde va cada carga: se sigue su camino por dentro del material hasta la sujeción y se corta de través; la parte de "
    "la pieza por la que no va el camino de ninguna carga declarada no se mira, y si un trozo del camino no se puede cortar "
    "de través, la zona queda sin calcular (zonas_sin_calcular)",
    "los dos lados de un hueco que no es redondo flexan cada uno por su cuenta: se acota como un marco de dos lados, sin "
    "la torsión que pasa por ellos, y solo si al cortar la pieza se ven separados",
    "una sección oblicua al material: hasta 15° entre el tramo y la línea de los centros de cada rama se calcula con "
    "la sección recta al tramo (error admitido ≈ 7 %); más, con la perpendicular al material",
    "el reparto real entre las interfaces de un corte (plato y rueda loca) y entre los tornillos: cada interfaz se "
    "calcula como si llevara ella sola todo el corte (salvo el momento a lo largo del eje de la junta, que va entero por "
    "la salida en todos los casos, también el par de bloqueo de otra junta camino de la base: la rueda loca gira libre; "
    "si los ejes no son paralelos, solo la componente a lo largo del eje de la junta) y los tornillos como sólido rígido",
    "en `bloqueo_<junta>`, la reacción del tope (el conjunto no lo declara): el par añadido pasa entero por los cortes "
    "del camino y constante por todas las secciones de sus piezas, cuando de verdad baja hasta cero en el tope. Se supone que "
    "se traba la carga más lejana de la junta; si con otra de las declaradas no llega al mínimo, es una zona sin calcular; lo "
    "que se traba donde el conjunto no declara ninguna carga no se mira",
    "lo que cambia la sección en menos de 0,2 mm sin una esquina viva: las estaciones van entre cada dos cotas de los "
    "vértices de la malla a lo largo del tramo, a 0,2 mm como poco, y a los dos lados de cada esquina viva",
    "la concentración de tensiones se aplica a la tracción y a la flexión, con fórmulas de pieza plana y sacando el perfil "
    "de la malla; en un agujero cuentan también el cortante y la torsión, el borde que tenga cerca y los agujeros de al lado. "
    "En un escalón, una ranura o una esquina viva de una placa, lo que va de capa a capa a media hondura junto a la esquina "
    "(la flexión a lo fino, el cortante y la torsión) se mira aparte con una ley sacada de un cálculo propio por elementos "
    "finitos de placas en L, hombros y ranuras de 1,75 a 10 veces más anchas que gruesas (D-202). En una esquina viva se mira "
    "desde cada una de sus dos tiras, con las secciones de través a ella; si no tiene ninguna, la esquina es una zona sin "
    "calcular (D-292). Si la tira sigue al otro lado de lo ancho, en la esquina gira solo lo que lo ancho lleva "
    "retorciéndose (D-294). En el plano de la placa, el "
    "cortante y la torsión junto a un cambio de forma se toman sin concentrar. Un resalte en el grueso (un cubo, un saliente), "
    "o una tira más fina que gruesa, no lleva esa fila. Salvo entre agujeros, dos cambios de forma cercanos no se suman",
    "el cortante de una tira ancha cargada de frente se toma 1,5·V/A en toda ella: en sus cantos, a media hondura, es de 2,3 a "
    "4,6 veces eso con 4 a 10 veces más ancha que gruesa (Saint-Venant); cerca de la carga, donde la flexión aún no manda, "
    "puede quedarse corto",
    "una carga declarada se toma como un punto, que entra por lo que tiene más cerca del material (en el centro de un agujero, "
    "por todo su borde): lo que aprieta allí, no se mira",
    "una esquina viva: en el papel su tensión no tiene límite; se da la que hay a media pared de ella (1 mm como poco), "
    "y un redondeo pequeño se mira en el redondeo mismo, donde sale más: redondear una esquina puede bajar el coeficiente, "
    "y quitarle el redondeo a una pieza no la arregla",
    "lo que aguanta junto a una entalla el plástico impreso (capas, dirección de las líneas): se compara la tensión local "
    "con el admisible de la ficha, sin probetas con agujeros ni escalones rotas con este proceso",
    "el cortante en pared delgada se toma 3·V/A (aproximado) y la torsión de una cáscara abierta o con agujeros con "
    "la piel más fina como grueso",
    "el pandeo, la flecha, la fatiga, los golpes y las caídas; la fluencia más allá del factor de carga",
    "la temperatura: el servo trabaja hasta 70 °C y el PLA se ablanda hacia los 57 °C",
    "los componentes comprados por dentro (el servo, sus engranajes, su carcasa) y la rosca en ellos",
    "la pieza que sale impresa: se calcula la del CAD con la cáscara uniforme de los ajustes de impresión (paredes, "
    "tapas), sin el relleno ni las uniones entre líneas",
]


def herramientas() -> list:
    out = _herramientas()
    for nombre in ("shapely",):
        try:
            out.append({"nombre": nombre, "version": md.version(nombre)})
        except md.PackageNotFoundError:
            pass
    return out


def umbrales(pet, ctx) -> dict:
    from . import operacion as O
    coef = ({"valor": pet.coeficiente_min, "unidad": "×", "origen": "peticion",
             "detalle_origen": "coeficiente_min de la petición: admisible ya rebajado / solicitación"}
            if pet.coeficiente_min is not None else
            {"valor": O.COEFICIENTE_MIN, "unidad": "×", "origen": "propuesta",
             "detalle_origen": "propuesta: 1 sobre el admisible ya rebajado por el factor de carga"})
    paso = ({"valor": pet.paso_seccion_mm, "unidad": "mm", "origen": "peticion",
             "detalle_origen": "paso_seccion_mm de la petición: distancia entre estaciones"}
            if pet.paso_seccion_mm is not None else
            {"valor": O.PASO_SECCION_MM, "unidad": "mm", "origen": "decision_herramienta",
             "detalle_origen": "distancia entre estaciones de serie"})
    return {
        "coeficiente_min": coef,
        "paso_seccion_mm": paso,
        "factor_carga_breve": {"valor": MA.FACTOR_CARGA["breve"], "unidad": "×", "origen": "propuesta",
                               "detalle_origen": "Ticona, Designing With Plastic, tabla 7.01: extremo bajo de "
                                                 "«intermitente, fallo no crítico» (25–50 %)"},
        "factor_carga_mantenida": {"valor": MA.FACTOR_CARGA["mantenida"], "unidad": "×", "origen": "propuesta",
                                   "detalle_origen": "Ticona, Designing With Plastic, tabla 7.01: extremo bajo de "
                                                     "«continua, fallo no crítico» (10–25 %)"},
        "z_sobre_xy_max": {"valor": MA.Z_SOBRE_XY_MAX, "unidad": "×", "origen": "propuesta",
                           "detalle_origen": "Z* = min(Z, 0,5·XY): las fichas dan Z/XY entre 0,33 y 0,90 según "
                                             "filamento y máquina; sin probeta propia, 0,5 como mucho"},
        "rm_tornillo_mpa": {"valor": MA.RM_ACERO_MPA, "unidad": "MPa", "origen": "propuesta",
                            "detalle_origen": "SUPUESTO: clase 4.8 (el conjunto no declara la clase del tornillo)"},
        "re_tornillo_mpa": {"valor": MA.RE_ACERO_MPA, "unidad": "MPa", "origen": "fuente",
                            "detalle_origen": "límite elástico de la clase 4.8 supuesta = 0,8 × Rm (ISO 898-1: el «8» "
                                              "de la designación): el tornillo se mira contra él, tracción Re·As y "
                                              "cizalla 0,6·Re·As"},
        "cizalla_sobre_rm": {"valor": MA.CIZALLA_SOBRE_RM, "unidad": "×", "origen": "propuesta",
                             "detalle_origen": "NASA RP-1228, Fastener Design Manual (1990), p. 21: cizalla última del "
                                               "acero al carbono = 0,6 × tracción última; aquí, 0,6 × Re (propuesta)"},
        "admisible_oblicuo": {"valor": "Tsai-Hill", "unidad": "", "origen": "propuesta",
                              "detalle_origen": "1/adm² = c⁴/X² + s⁴/Z² + s²c²·(1/S² − 1/X²) con X = XY, Z = Z*, "
                                                "S = Z*/√3, s = nz, c² = 1 − nz²; × factor de carga"},
        "criterio_seccion": {"valor": "σ–τ", "unidad": "", "origen": "propuesta",
                             "detalle_origen": "coeficiente = 1/√((σ/adm_σ)² + (τ/adm_τ)²), adm_σ el oblicuo a lo largo "
                                               "del tramo y adm_τ = Z*·factor/√3 siempre (el cortante contra la unión "
                                               "entre capas, del lado seguro)"},
        "cortante_cascara": {"valor": 3.0, "unidad": "× V/A", "origen": "propuesta",
                             "detalle_origen": "en cáscara τ = 3·V/A (pared delgada, aproximado); maciza 1,5·V/A"},
        "borde_regla": {"valor": 1.5, "unidad": "× d", "origen": "fuente",
                        "detalle_origen": "NASA RP-1228 p. 21: distancia al borde nunca menor que 1,5·D desde el centro "
                                          "del agujero; por debajo, no aguanta por regla"},
        "borde_a_mirar": {"valor": 3.0, "unidad": "× d", "origen": "propuesta",
                          "detalle_origen": "en impreso el agujero cerca del borde rompe antes: por debajo de 3·d, a "
                                            "mirar"},
        "equilibrio": {"valor": O.EQUILIBRIO, "unidad": "relativa", "origen": "decision_herramienta",
                       "detalle_origen": "|ΣF| y |ΣM| de las cargas de una pieza frente a la mayor fuerza o momento: "
                                         "por encima, la pieza no se comprueba en ese caso"},
        "cotejo_mm": {"valor": O.COTEJO_MM, "unidad": "mm", "origen": "decision_herramienta",
                      "detalle_origen": "el centro de las uniones de cada corte con la cinemática propia frente al "
                                        "punto_mm del fichero de cargas"},
        "area_min_seccion_mm2": {"valor": O.AREA_MIN_MM2, "unidad": "mm²", "origen": "decision_herramienta",
                                 "detalle_origen": "una estación con menos sección maciza que una línea de extrusión "
                                                   "(0,4 × 0,2 mm) no es una sección que falla: el tramo se sale del "
                                                   "material; no se calcula y queda a mirar "
                                                   "(`tramo_fuera_del_material`)"},
        "concentracion": {"valor": "fórmulas de placa", "unidad": "", "origen": "fuente",
                          "detalle_origen": "agujero y escalón con radio: Pilkey, Formulas for Stress, Strain, and Structural "
                                            "Matrices (2005), 0 ≤ d/W ≤ 1 y 0,1 ≤ h/r ≤ 20; campo del agujero: Kirsch (1898); "
                                            "entalla: Noda, Takase y Monda (1996), error ≤ 7 %. Contrastadas con un cálculo "
                                            "plano: de −6 % a +26 %; agujero con cortante, de −12 % a +41 %; ranura viva, "
                                            "hasta +55 % (D-170)"},
        "concentracion_hueco": {"valor": "elipse equivalente", "unidad": "", "origen": "fuente",
                                "detalle_origen": "hueco alargado, descentrado y ojo con pasador: Pilkey (2005), 0,5 ≤ a/b ≤ 10; "
                                                  "fuera de ahí, zona sin calcular. Contra un cálculo plano: alargado, de −3 % a "
                                                  "+6 %; ventana de esquinas redondas, de −2 % a +22 %; junto al borde, de 0 a "
                                                  "+35 %; con otro agujero al lado, de −1 % a +28 % (D-196)"},
        "distancia_esquina_viva_mm": {"valor": CO.VIVA_MIN_MM, "unidad": "mm", "origen": "propuesta",
                                      "detalle_origen": "la tensión junto a una esquina viva se da a media pared de ella, "
                                                        "esto como poco (D-151, D-171): la de una entalla de radio 8 veces "
                                                        "esa distancia (Creager y Paris, 1967)"},
        "separa_estaciones_mm": {"valor": O.SEPARA_MM, "unidad": "mm", "origen": "decision_herramienta",
                                 "detalle_origen": "entre dos estaciones de una curva, esto como poco: media línea impresa "
                                                   "(0,4 mm). Con 0,05 los coeficientes cambian un 0,3 % como mucho"},
        "agrupa_mm": {"valor": O.AGRUPA_MM, "unidad": "mm", "origen": "decision_herramienta",
                      "detalle_origen": "dos caras de una estación a menos de esto, unidas por material a menos de "
                                        "esto del plano, son una sola rama (las separa un agujero)"},
    }


def alcance(medido: dict | None) -> dict:
    if medido is None:
        return {"medido_sobre": "nada: la petición se paró antes de calcular (el conjunto, lo que nombra, sus medidas, "
                                "las cargas, los materiales o las impresiones)",
                "no_cubre": ["el conjunto entero: no se llegó a calcular", *NO_CUBRE]}
    return {"medido_sobre": f"{medido['casos']} casos del fichero de cargas, {medido['cortes']} cortes con fuerzas, "
                            f"{medido['tornillos']} tornillos y {medido['piezas']} piezas impresas con "
                            f"{medido['estaciones']} estaciones por caso en total (fórmulas de unión y de viga sobre "
                            "el sólido del CAD, con la concentración de sus agujeros, escalones y esquinas, y la cáscara "
                            "de los ajustes de impresión)",
            "no_cubre": list(NO_CUBRE) + list(medido.get("no_cubre", []))}


__all__ = ["herramientas", "umbrales", "alcance", "NO_CUBRE", "_num"]
