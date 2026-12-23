"""Las partes del recibo de «encaja» que no son el veredicto: umbrales con su origen del enumerado del esquema y
alcance. Las herramientas son las de `medir` (el paquete, Python y las bibliotecas de OCCT): las mismas que intervienen
aquí; con una pieza en STL, además scipy y manifold3d (BIBLIOTECAS_MALLA), y el alcance y los umbrales dicen lo que
añade el motor de malla. Un conjunto de solo STEP da lo mismo que antes."""

from __future__ import annotations

from ..medir.recibo import BIBLIOTECAS, herramientas
from ..puerta.comun import _num

# Volumen común por encima del cual dos cuerpos chocan. Caras que se tocan dan 0 exacto en OCCT, y un tornillo en su
# agujero del mismo diámetro también (medido el 29-11-2026 con OCP 7.8.1); 0,01 mm³ es un cubo de 0,22 mm de lado,
# por debajo de lo que imprime una FDM.
TOLERANCIA_CHOQUE = 0.01           # mm³
# Por encima de esto y hasta TOLERANCIA_CHOQUE, dos cuerpos no chocan pero se tocan con algo más que caras: un roce
# (una punta que se clava, un apriete de micras) que queda a mirar. Por debajo, el ruido de OCCT con caras en contacto.
TOLERANCIA_ROCE = 1e-6             # mm³
DESVIO_MAX = 0.1                   # mm: el punto y la punta del tornillo, a la recta de su fijación
PASO_GRADOS = 5.0                  # el mayor paso de serie del barrido
PASO_MIN = 0.5                     # el menor paso de serie del barrido
# Lo más que recorre entre dos ángulos mirados el punto de lo que gira más alejado del eje: el paso de serie es el mayor
# (en décimas de grado, entre PASO_MIN y PASO_GRADOS) que lo cumple; un paso pedido o el mínimo que lo pasan → a mirar.
ARCO_MAX = 1.0                     # mm
TRAMO_MONTAJE = 0.5                # mm entre dos posiciones del recorrido de un paso
CERCA = 0.2                        # mm: dos cuerpos de grupos distintos más cerca, sin holgura declarada → a mirar
CABEZA_D = 2.0                     # × d: diámetro de la cabeza del tornillo (supuesto)
CABEZA_H = 0.8                     # × d: alto de la cabeza alomada, o sin decir (supuesto)
CABEZA_H_CILINDRICA = 1.0          # × d: alto de la cabeza cilíndrica (supuesto; una DIN 912 M2 mide 2 mm)
# Las cabezas que se leen de `tornillo.cabeza`: (Ø, alto) × d; la avellanada no se modela (None): queda a mirar
CABEZAS = {"cilindrica": (CABEZA_D, CABEZA_H_CILINDRICA), "alomada": (CABEZA_D, CABEZA_H), "avellanada": None}
# La cabeza tiene que apoyar en la primera pieza que atraviesa: su cara de abajo (`posicion_mm`) a no más de esto de
# ella. Una décima de lo que separa dos capas de 0,1 mm a medias: lo que cabe en el redondeo de un STEP, no un hueco.
ASIENTO_MAX = 0.05                 # mm
# Alto de la tuerca supuesta cuando el tornillo rosca en una tuerca: 0,8 × d (del orden de una ISO 4032; sin comprobar)
TUERCA_ALTO = 0.8                  # × d
# Hasta dónde se busca el agujero de una pieza alrededor del eje de un tornillo: 3 × d (un M2, 6 mm)
BUSCA_AGUJERO = 3.0                # × d
# Hueco a lo largo del eje de un tornillo entre lo que une (encargo D1) por encima del cual queda a mirar
# (`union_con_hueco`): por debajo se toma por contacto, es la tolerancia de modelado; un hueco mayor lo cierra el
# tornillo doblando la pieza
HUECO_UNION_MAX = 0.05             # mm

# Con una pieza en STL (encaja/malla.py)
BIBLIOTECAS_MALLA = {**BIBLIOTECAS, "scipy": "scipy", "manifold3d": "manifold3d"}

NO_CUBRE = [
    "la forma real de los componentes comprados: su envolvente son las cajas y los cilindros de su ficha",
    "las cabezas de los tornillos: son un cilindro supuesto (Ø 2·d, alto 0,8·d la alomada o sin decir, 1·d la "
    "cilíndrica) y el vástago un cilindro liso de Ø nominal, sin rosca",
    "el vástago de un tornillo contra el componente que aprieta o atraviesa: la ficha no dibuja sus agujeros, así que no "
    "se mira si choca con él ni si al final de su paso ha salido de él; se mira la cabeza (montada, al girar y al "
    "montar) y, si la ficha declara el agujero de paso, su diámetro",
    "el vástago de un tornillo contra la pieza impresa donde rosca (la última de `une`, sin tuerca): tiene que meterse "
    "en su material, así que no se mira si choca con ella ni si al final de su paso ha salido de ella; se mira la cabeza "
    "(montada y al montar)",
    "las cabezas avellanadas: no se modelan (ni su asiento cónico ni si se cuelan por el agujero); su tornillo queda a "
    "mirar",
    "las juntas de una en una: cada junta se barre con las demás a cero",
    "obstáculos más finos que el tramo del montaje (0,5 mm): entre dos posiciones miradas de un paso, una lámina más "
    "fina puede quedar sin ver",
    "el montaje solo se prueba con las juntas a 0°: lo que entra con una junta girada no se mira",
    "otros caminos de montaje: solo se prueba el camino recto declarado en cada paso, y lo que se mueve en un mismo "
    "paso no se mira entre sí",
    "encajes sin aire entre piezas de un mismo grupo rígido (una lengüeta en su ranura): montados no se distinguen de "
    "dos caras atornilladas en contacto; solo se ven al sacarlas en el montaje (aire de cada paso)",
    "«libre al final del recorrido» se mira con la caja de lo movido contra la forma de lo que sigue puesto: dentro de "
    "un hueco abierto, sin tocar nada, ya cuenta como fuera",
    "la forma de los agujeros: se mira con rayos alrededor del eje en 16 direcciones; formas raras (ranuras curvas, "
    "agujeros con muescas) pueden medirse mal, y una ranura abierta solo se distingue de un canto si hay material a "
    "los dos lados del eje",
    "la tuerca: ni su sitio ni el hueco para la llave",
    "cables y conectores, salvo las `zonas` que declare la ficha de un componente: fuera de ellas no se mira si un "
    "cable cabe ni por dónde va, y las zonas solo se miran montado y al girar cada junta, no en los pasos del montaje",
    "la tensión que mete cerrar un hueco al apretar: un tornillo que cierra el hueco entre lo que une "
    "(`datos.uniones[].hueco_mm`) dobla la pieza, y eso no se calcula (queda a mirar, `union_con_hueco`)",
    "si aguanta: cuánta rosca hace falta y el agujero guía de un tornillo que rosca en plástico o en un inserto (eso "
    "es de `aguanta`)",
    "nada está impreso ni montado de verdad: todo se mide sobre los STEP y las fichas",
]


def umbrales(paso_pedido: float | None, holguras: list, teselado: tuple | None = None) -> dict:
    """Cada tolerancia con su origen; el paso del barrido, el pedido o el de serie; el mínimo de cada holgura
    declarada, con el origen que le da el conjunto; y con una pieza en STL, `teselado` = (tolerancia, ángulo) con que
    se tesela lo de OCCT que hace pareja con una malla."""
    out = {
        "tolerancia_choque_mm3": {
            "valor": TOLERANCIA_CHOQUE, "unidad": "mm³", "origen": "decision_herramienta",
            "detalle_origen": "volumen común por encima del cual dos cuerpos chocan; caras que se tocan y un tornillo "
                              "en su agujero del mismo diámetro dan 0 en OCCT. 0,01 mm³ es un cubo de 0,22 mm de lado"},
        "tolerancia_roce_mm3": {
            "valor": TOLERANCIA_ROCE, "unidad": "mm³", "origen": "decision_herramienta",
            "detalle_origen": "volumen común por encima del cual, sin llegar a la tolerancia de choque, dos cuerpos "
                              "rozan (una punta que se clava, un apriete de micras): queda a mirar, montado, al girar "
                              "o al montar"},
        "desvio_max_union_mm": {
            "valor": DESVIO_MAX, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "distancia máxima del punto bajo la cabeza y de la punta del tornillo a la recta de su "
                              "fijación (la de la ficha, colocada en el conjunto): la mitad de la holgura radial de un "
                              "M2 en un agujero de Ø2,4"},
        "paso_grados": ({"valor": paso_pedido, "unidad": "°", "origen": "peticion",
                         "detalle_origen": "paso_grados de la petición; se miran además los dos límites y el cero"}
                        if paso_pedido is not None else
                        {"valor": PASO_GRADOS, "unidad": "°", "origen": "decision_herramienta",
                         "detalle_origen": "el mayor paso de serie: cada junta usa el mayor, en décimas de grado entre "
                                           f"{PASO_MIN:g}° y {PASO_GRADOS:g}°, que deja el arco de la punta por debajo "
                                           "de arco_max_mm (el suyo en datos.barrido[].paso_grados); se miran además "
                                           "los dos límites y el cero"}),
        "arco_max_mm": {
            "valor": ARCO_MAX, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "lo más que recorre entre dos ángulos mirados el punto de lo que gira más alejado del eje "
                              "(cota superior: la esquina más lejana de la caja de lo que gira); por encima, a mirar"},
        "tramo_montaje_mm": {
            "valor": TRAMO_MONTAJE, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "distancia entre dos posiciones al sacar lo que mueve cada paso; se mira además el final "
                              "del recorrido"},
        "cerca_sin_holgura_mm": {
            "valor": CERCA, "unidad": "mm", "origen": "propuesta",
            "detalle_origen": "dos cuerpos que se mueven uno respecto al otro (de grupos rígidos distintos) a menos de "
                              "esto sin holgura declarada quedan a mirar"},
        "cabeza_tornillo_diametro": {
            "valor": CABEZA_D, "unidad": "× d", "origen": "propuesta",
            "detalle_origen": "SUPUESTO: diámetro de la cabeza = 2 × el nominal (del orden de una cabeza alomada; sin "
                              "comprobar con la norma de cada cabeza)"},
        "asiento_max_mm": {
            "valor": ASIENTO_MAX, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "la cara de abajo de la cabeza de un tornillo (su posicion_mm) a más de esto de la primera "
                              "pieza que atraviesa: la cabeza no apoya y el tornillo no sujeta"},
        "hueco_union_max_mm": {
            "valor": HUECO_UNION_MAX, "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "hueco que cierra un tornillo al apretar: lo que une, recortado por el cilindro del "
                              "radio de la cabeza alrededor de su eje y ordenado por la geometría desde la cabeza (no "
                              "por el orden de `une`); entre cada dos seguidos, la distancia mínima, y el hueco es la "
                              "suma. Por debajo se toma por contacto, es la tolerancia de modelado; un hueco mayor lo "
                              "cierra el tornillo doblando la pieza y queda a mirar. Si algo de `une` no tiene material "
                              "en ese cilindro, el hueco no se mide y queda a mirar (`hueco_sin_medir`)"},
        "busca_agujero": {
            "valor": BUSCA_AGUJERO, "unidad": "× d", "origen": "decision_herramienta",
            "detalle_origen": "el agujero de una pieza por el que pasa el eje de un tornillo se busca hasta esta "
                              "distancia del eje; más lejos, el tornillo no pasa por la pieza"},
        "tuerca_alto": {
            "valor": TUERCA_ALTO, "unidad": "× d", "origen": "propuesta",
            "detalle_origen": "SUPUESTO: alto de la tuerca de un tornillo que rosca en tuerca = 0,8 × el nominal (del "
                              "orden de una ISO 4032; sin comprobar). El tornillo cabe si su largo llega al grueso que "
                              "atraviesa más esto"},
        "cabeza_tornillo_alto": {
            "valor": CABEZA_H, "unidad": "× d", "origen": "propuesta",
            "detalle_origen": "SUPUESTO: alto de la cabeza alomada o sin decir = 0,8 × el nominal (sin comprobar con "
                              "la norma de cada cabeza)"},
        "cabeza_cilindrica_alto": {
            "valor": CABEZA_H_CILINDRICA, "unidad": "× d", "origen": "propuesta",
            "detalle_origen": "SUPUESTO: alto de la cabeza cilíndrica = 1 × el nominal (del orden de una DIN 912; sin "
                              "comprobar)"},
    }
    if teselado is not None:
        out["tolerancia_teselado_mm"] = {
            "valor": teselado[0], "unidad": "mm", "origen": "decision_herramienta",
            "detalle_origen": "la de serie de medir: desvío máximo de la malla con que se mide lo de OCCT (otras piezas "
                              "en STEP, envolventes de las fichas, tornillos, zonas) que hace pareja con una pieza en "
                              "STL; lo medido en ese par puede apartarse del exacto hasta esto"}
        out["angular_teselado_rad"] = {
            "valor": teselado[1], "unidad": "rad", "origen": "decision_herramienta",
            "detalle_origen": "el de serie de medir: ángulo máximo entre dos triángulos seguidos de esa malla"}
    for h in holguras:
        out[f"holgura_{h['nombre']}_mm"] = {"valor": h["minimo_mm"], "unidad": "mm", "origen": h["origen"],
                                            "detalle_origen": h.get("detalle_origen", "la holgura del conjunto")}
    return out


NO_CUBRE_MALLA = [
    "que una pieza en STL no se corte a sí misma por menos de 0,001 mm: se mira que sea cerrada, orientada, de un "
    "cuerpo, con los huecos enteros dentro y sin cruces entre sus triángulos, pero un cruce cuya curva mide menos de "
    "0,001 mm se tolera (el redondeo del STL a float32) y no se compara un triángulo con los que comparten una arista "
    "con él (solo se tocarían plegados sobre él, lo que no cambia el volumen ni el centro), ni con los que comparten "
    "un vértice cuyos triángulos, vistos desde su normal, dan una vuelta sin pisarse (solo comparten el vértice), ni "
    "con los de su mismo plano que miran al mismo lado",
    "la pieza que representa cada malla STL: se mide el poliedro tal cual (sus facetas son la pieza); el error de "
    "cuerda de quien la exportó no se conoce y las medidas son las de la malla, no las de la pieza de la que salió",
    "lo de OCCT que hace pareja con una pieza en STL (otras piezas en STEP, las envolventes de las fichas, los "
    "tornillos y las zonas) se mide sobre su malla teselada con la tolerancia de umbrales.tolerancia_teselado_mm (las "
    "caras planas salen exactas): una distancia en ese par lleva ± esa tolerancia y un volumen común, unas cotas; lo "
    "que con eso no se puede decidir queda a mirar (holgura_sin_decidir, volumen_sin_decidir, asiento_sin_decidir) y "
    "un roce (menos de 0,01 mm³ en común) que el teselado no deja ver no se anota. Que el teselado de OCCT no se "
    "aparte más que esa tolerancia está medido en cilindros, conos, esferas, toros y una cara B-spline de prueba, no "
    "en cada orden; los pares de solo STEP se miden con OCCT, exactos",
    "los agujeros de una pieza en STL: el centro y el diámetro salen de ajustar una circunferencia a cada contorno del "
    "corte por el plano del tornillo; un contorno que no es una circunferencia (una ranura, un agujero de menos de 12 "
    "lados) no cuenta como agujero: si el tornillo lo pisa, el recibo dice que la abertura no es redonda "
    "(abertura_no_redonda), sin su desvío; y el material alrededor del eje se mira con un cilindro de 256 lados que "
    "envuelve al de su radio",
]


def alcance(medido: dict | None, en_malla: int = 0, parado: tuple | None = None, muestreados=()) -> dict:
    """medido = {piezas, componentes, tornillos} si se llegó a medir; None si la petición se paró antes. `en_malla`:
    cuántas de las piezas llegaron en STL (con alguna, el alcance dice lo del motor de malla). `parado` = (paso,
    cuerpos) si el motor de malla no pudo medir y la orden se paró en ese paso (malla_no_evaluable). `muestreados`: lo
    teselado cuyo desvío se midió por muestreo (datos.motor_de_malla.desvio_por_muestreo)."""
    corte = [] if parado is None else [
        f"{parado[0]} y todo lo que va detrás: el motor de malla no pudo medir {parado[1]} y la orden se paró ahí; lo "
        "que está en `datos` es lo medido antes"]
    if muestreados:
        cuerpos = " y ".join(dict.fromkeys(x["cuerpo"] for x in muestreados))
        peor = str(max(x["desvio_medido_mm"] for x in muestreados)).replace(".", ",")
        corte.append(f"que la malla teselada de {cuerpos} no se aparte de su forma más que la tolerancia: OCCT no lo "
                     "da (su medida, Deflection, no baja al refinar) y se ha medido por muestreo, no cota (puntos de "
                     f"la malla proyectados sobre sus caras curvas, hasta {peor} mm, y se acepta hasta la mitad "
                     "de la tolerancia: datos.motor_de_malla.desvio_por_muestreo); un punto no mirado puede apartarse "
                     "más")
    if medido is None:
        return {"medido_sobre": "nada: la petición se paró antes de medir (el conjunto, lo que nombra o sus fichas)",
                "no_cubre": [*corte, "el conjunto entero: no se llegó a medir",
                             "lo que pasa entre dos ángulos del barrido", *NO_CUBRE]}
    arco = medido.get("arco_max_mm")
    entre = ("lo que pasa entre dos ángulos del barrido: se miran ángulos sueltos y entre dos ángulos mirados la punta "
             f"de lo que gira recorre como mucho {_num(arco)} mm (el tope de serie es {_num(ARCO_MAX)} mm, "
             "datos.barrido[].arco_max_mm): un obstáculo más fino que eso puede quedar sin ver"
             if arco is not None else
             "lo que pasa entre dos ángulos del barrido (no hay juntas que barrer en este conjunto; el tope de serie del "
             f"arco entre dos ángulos mirados es {_num(ARCO_MAX)} mm)")
    if en_malla:
        en_step = medido["piezas"] - en_malla
        return {"medido_sobre": f"{en_malla} piezas en malla STL (el poliedro tal cual, con manifold3d), los sólidos "
                                f"exactos de {en_step} piezas (STEP leído con OCCT), la envolvente de "
                                f"{medido['componentes']} componentes construida desde su ficha y {medido['tornillos']} "
                                "tornillos dibujados desde su designación, en posición montada, en el barrido de cada "
                                "junta y a lo largo de cada paso de montaje; cada par en el que hay una malla, sobre "
                                "mallas (datos.motor_de_malla)",
                "no_cubre": [*corte, entre, *NO_CUBRE_MALLA,
                             *(x.replace("sobre los STEP y las fichas", "sobre los STEP, las mallas STL y las fichas")
                               for x in NO_CUBRE)]}
    return {"medido_sobre": f"los sólidos exactos de {medido['piezas']} piezas (STEP leído con OCCT), la envolvente de "
                            f"{medido['componentes']} componentes construida desde su ficha y {medido['tornillos']} "
                            "tornillos dibujados desde su designación, en posición montada, en el barrido de cada "
                            "junta y a lo largo de cada paso de montaje",
            "no_cubre": [entre, *NO_CUBRE]}


__all__ = ["BIBLIOTECAS_MALLA", "herramientas", "umbrales", "alcance"]
