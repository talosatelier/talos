"""`exportado.json` (`talos-exportado/1`): qué es lo exportado, de dónde sale, qué se supone y qué no cubre. Sin fecha ni rutas
del equipo: los mismos datos dan los mismos bytes. Lleva la huella de cada fichero de la carpeta (`ficheros`) y la suya
(`huella`, la de su texto sin ella), para saber si alguien ha tocado algo antes de sustituirla."""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
from pathlib import Path

from ..comun.peticion import sha256
from ..simula import modelo as MO
from ..simula.recibo import herramientas
from . import choques, juez, paso, proyecto, robot
from .mallas import ANGULO_RAD, TOLERANCIA_MM

FORMATO = "talos-exportado/1"
NOMBRE = "exportado.json"
QUE_ES = ("Una demostración: el conjunto con sus formas para abrirlo en un simulador. No es una prueba de TALOS: no lleva "
          "veredicto, y lo que se vea en el simulador no dice que la pieza valga.")
DEL_GIRO = ("El giro dado a todo lo del conjunto, alrededor de su origen, para que su gravedad vaya hacia -Z (mano derecha, como "
            "el de una `colocacion`). Para volver al sistema del conjunto, el mismo con los grados cambiados de signo.")
SIN_GIRO = "El del conjunto, sin girar: su gravedad ya va hacia -Z."
PASO = ("El paso de tiempo de `robot.xml`, que se integra con RK4. Con los dos, la simulación no se descontrola ni gana energía ella "
        "sola, tampoco cuando el servo da todo su par: en cinco robots soltados desde hasta 40° de la consigna, no pasó en más de un "
        "4 % de la que tenían (medido el 22-12-2026; con el integrador de serie de MuJoCo, la de uno se multiplicó por seis). No es "
        "amortiguación: la oscilación no se frena sola. RK4 cuesta unas cuatro veces más por paso. En otro programa hay "
        "que poner el paso a mano, y el integrador puede ser otro.")
AL_GIRAR = ("Pares que se meten uno en otro al girar una junta por sus límites, con las demás a cero: uno por cada tramo de ángulos "
            "seguidos. Con `excluido: false`, en MuJoCo se empujan; con `excluido: true`, no, y se atraviesan. Dos cuerpos que une "
            "una junta no se miran: MuJoCo no los choca, salvo con la base. Puede ser un choque de verdad o la envolvente, que "
            "rellena un hueco: «Encaja» lo mide con las piezas de verdad.")
SUPUESTOS = [
    f"la ganancia de cada actuador: da su par de bloqueo a {MO.KP_GRADOS:g}° de error. La del servo de verdad depende de su ajuste y "
    "puede ser mucho más blanda: la de fábrica del Dynamixel XL330, unas diez veces, según su modelo publicado (BAM, de Rhoban)",
    "lo que supone «Se sostiene» de cada masa, su centro y su inercia (en `datos.masas` de su recibo)",
    "la base, fija al mundo",
    "los tornillos se ven con la cabeza supuesta de «Encaja»; una avellanada no se dibuja",
    f"cada carga se ve como una bolita de {robot.CARGA_R_MM:g} mm, `carga.<id>`: es un peso en un punto, sin forma",
]
NO_CUBRE = [
    "amortiguación: no lleva, porque ningún motor de este robot trae en su ficha cómo se mueve (`actuador.dinamica`); la del Dynamixel "
    "XL330 que viene con TALOS sí, de una medida publicada (BAM, de Rhoban). Sin amortiguación el motor oscila alrededor de la consigna "
    "(en una rodilla tumbada, 0,84° de pico a pico, igual en MuJoCo que en Newton, medido el 22-12-2026). Quien simule tiene que poner "
    "la suya, con `damping` en cada `<joint>`, en una copia de esta carpeta",
    "la inercia del rotor y los engranajes de cada servo (`armature`), que va a cero: la ficha del motor no la trae (del XL330 hay "
    "la misma medida publicada), y en un servo con mucha reducción puede pesar más que el eslabón que mueve (sin medir)",
    "rozamiento, holgura y elasticidad de juntas, reductoras y piezas",
    "el choque de verdad de las piezas: MuJoCo usa la envolvente convexa de cada una, que rellena huecos y agujeros "
    "(`piezas[].envolvente_entre_solido` dice cuánto)",
    "los pares de `excluidos` no se empujan nunca, tampoco si al girar chocan de verdad (`al_girar` dice cuáles y cuánto)",
    "lo que se toca con varias juntas giradas a la vez, o entre dos ángulos del barrido (`al_girar.paso_grados`)",
    "tornillos y cargas: se ven y no chocan",
    "una base que no esté fija (un robot que ande o caiga) y el suelo: no los lleva",
    "cables, y las `zonas` libres de las fichas",
    "otros programas: este fichero solo se ha cargado con la versión de MuJoCo de `herramientas`. Medido el 22-12-2026: Newton 1.0.0 "
    "revienta en CPU al buscar choques (`model.collide()`) si dos mallas pueden chocar, e Isaac Sim 5.1 deja la base suelta, sujeta "
    "por una junta aparte. Eso y lo que hay que ajustar allí, en trabajadores/README.md, «Export»",
]


def componer(o, conjunto: str, sin_cargas: bool, r, mallas: dict, medidas: dict, excluidos: list, al_girar: list,
             avisos: list) -> dict:
    """`o`: proyecto.Origen; `r`: robot.Robot; `medidas`: pieza → (mm³ del sólido, mm³ de su envolvente)."""
    cargas = [m for m in o.masas if m.tipo == "carga"]
    gruesas = [f"{m.pieza}: la malla va a {m.tolerancia_mm:g} mm y no a {TOLERANCIA_MM:g}, para que MuJoCo la lea"
               for m in mallas.values() if m.tolerancia_mm != TOLERANCIA_MM]
    corto = [f"el paso de tiempo es de {r.paso_s:g} s, {1 / r.paso_s:.0f} pasos por cada segundo: simularlo va despacio. Lo que mueve "
             "algún servo es muy ligero para su par"] if r.paso_s < paso.CORTO_S else []
    falla = [f"«Se sostiene» da «falla»: {o.recibo['mensaje']}"] if o.recibo["veredicto"] == "falla" else []
    donde = {f.malla: cu.nombre for cu in r.cuerpos.values() for f in cu.formas if f.malla is not None}
    return {
        "formato": FORMATO, "que_es": QUE_ES, "fichero": "robot.xml",
        "conjunto": {"id": conjunto, "ruta": o.ruta, "sha256": o.sha256, "nombre": o.L.c["nombre"]},
        "simula": {"ruta": o.ruta_recibo, "sha256": o.huella_recibo, **{k: o.recibo[k] for k in proyecto.TEXTOS},
                   "mjcf_sha256": o.recibo["datos"]["mjcf"]["sha256"]},
        "sistema": {"giro": r.giro, "que_es": DEL_GIRO if r.giro else SIN_GIRO},
        "paso": {"s": r.paso_s, "que_es": PASO},
        "masa_total_g": round(sum(cu.inercia[0] for cu in r.cuerpos.values()) * 1000, 6),
        "cargas": {"dentro": not sin_cargas, "masa_g": round(sum(m.masa_g for m in cargas), 6),
                   "texto": _de_las_cargas(cargas, sin_cargas),
                   "lista": [{"id": m.id, "cuerpo": m.cuerpo, "masa_g": m.masa_g} for m in cargas]},
        "piezas": [{"id": p, "cuerpo": donde[p], "malla": f"mallas/{p}.stl", "triangulos": m.triangulos,
                    "tolerancia_mm": m.tolerancia_mm, "angulo_rad": m.angulo_rad, "volumen_mm3": round(medidas[p][0], 3),
                    "envolvente_entre_solido": round(medidas[p][1] / medidas[p][0], 3)} for p, m in mallas.items()],
        "excluidos": excluidos,
        "al_girar": {"paso_grados": choques.PASO_GRADOS, "que_es": AL_GIRAR, "se_tocan": al_girar},
        "avisos": [*falla, *gruesas, *corto, *(f"MuJoCo avisa: {a}" for a in avisos)],
        "comprobado": [
            "leído del disco con MuJoCo y comparado con el modelo de «Se sostiene», girado: cuerpos, masas, centros, "
            f"inercias, juntas, actuadores, gravedad, opciones y el par que pide cada junta en {juez.POSTURAS} posturas",
            "cada pieza, contra su STEP leído y colocado otra vez, que es el que se pesó: que la malla cierre; la caja, el volumen y "
            f"{juez.MUESTRA} de sus vértices, a su tolerancia; y que sea la que da OCCT con esa tolerancia y ese ángulo",
            "cada caja y cada cilindro, contra los de su ficha o su unión: las esquinas o los bordes, en su superficie, y el volumen",
            "los pares que no se empujan son los de `excluidos`, y con las juntas a cero no se empuja nada"],
        "malla_de_serie": {"tolerancia_mm": TOLERANCIA_MM, "angulo_rad": ANGULO_RAD},
        "herramientas": herramientas(), "supuestos": SUPUESTOS, "no_cubre": NO_CUBRE}


def _de_las_cargas(cargas: list, sin_cargas: bool) -> str:
    if not cargas:
        return "El conjunto no tiene cargas."
    gramos = ", ".join(f"{m.id} ({m.masa_g:g} g)" for m in cargas)
    if sin_cargas:
        return f"Fuera: {gramos}. Pesa eso menos que en «Se sostiene»."
    return f"Dentro, como en «Se sostiene»: {gramos}. No son parte de lo que se fabrica: sin ellas, con --sin-cargas."


# ---- lo que cambia en el USD ---------------------------------------------------------------------------------------
PASO_USD = ("El paso de tiempo con que simularlo. El USD no lleva ni el paso ni el integrador: hay que ponerlos a mano, y el paso "
            "está elegido para RK4. Con los dos, en MuJoCo, el MJCF del mismo robot no se descontrola ni gana energía él solo (en "
            "cinco robots soltados desde hasta 40° de la consigna, no pasó en más de un 4 % de la que tenían). En Newton 1.0.0, "
            "`SolverMuJoCo(model, integrator=\"rk4\")`: con el de serie (`implicitfast`) y este mismo paso, una pata de tres "
            "servos soltada sin contactos gana energía ella sola, en 8 s hasta 21 veces la que tenía; y ese mismo modelo, "
            "integrado por MuJoCo, acaba por reventar. Con RK4 no pasó en más de un 3 %. PhysX (el de Isaac Sim, y el de Isaac "
            "Lab si no se le pone Newton) es otro: ahí la energía está sin medir. Medido el 22-12-2026.")
# las líneas de NO_CUBRE que en el USD se dicen de otra manera, por cómo empiezan
NO_CUBRE_USD = {
    "amortiguación:":
        "amortiguación: no lleva, porque ningún motor de este robot trae en su ficha cómo se mueve (`actuador.dinamica`); la del "
        "Dynamixel XL330 que viene con TALOS sí, de una medida publicada (BAM, de Rhoban). Sin amortiguación el motor oscila alrededor de "
        "la consigna; con PhysX (Isaac Sim 5.1 e Isaac Lab 0.47.2) esa oscilación se apaga poco a poco, y en MuJoCo y en Newton no "
        "(medido el 22-12-2026). Quien simule tiene que poner la suya en la junta, con lo que tenga su simulador, y no en el "
        "`damping` del motor: ahí cuenta dentro del par máximo, y con el motor a tope no frena nada (medido en MuJoCo el 23-12-2026)",
    "el choque de verdad de las piezas:":
        "el choque de verdad de las piezas: cada una choca por su envolvente convexa, que rellena huecos y agujeros "
        "(`piezas[].envolvente_entre_solido` dice cuánto). Los simuladores la simplifican: a una de 172 vértices, Newton 1.0.0 le "
        "dejó 64 y le faltaban 1,5 mm; Isaac Sim 5.1, 28",
    "los pares de `excluidos`":
        "los pares de `excluidos` no se empujan nunca, tampoco si al girar chocan de verdad (`al_girar` dice cuáles y cuánto). "
        "Van dos veces: de cuerpo a cuerpo y de cada forma que choca de uno a cada una del otro, que es lo único que lee Newton "
        "1.0.0. Visto allí el 22-12-2026 con un robot de 15 servos: con las juntas a cero no se toca nada. En Isaac Sim e Isaac "
        "Lab, los filtros de forma a forma y los pares que no une una junta están sin probar",
    "otros programas:":
        "los simuladores: este fichero solo se ha leído con la versión de usd-core de `herramientas`. Uno como él se probó en "
        "Newton 1.0.0, Isaac Sim 5.1 e Isaac Lab 0.47.2: lo que hay que saber de cada uno, en trabajadores/README.md, «Export». "
        "Para MuJoCo, el MJCF, no este",
}


def en_usd(x: dict, rutas: dict, usd_core: str) -> dict:
    """Lo de `componer`, dicho para `robot.usdc`. `rutas`: pieza → su malla dentro del USD; `usd_core`: la versión."""
    def sus_formas(pares: list) -> list:
        """Con el nombre que tienen en el USD: allí las que chocan van en `choque/`, y no lo llevan detrás."""
        return [{**p, "formas": [f.removesuffix(robot.CHOQUE) for f in p["formas"]]} for p in pares]
    return {**x, "fichero": "robot.usdc", "paso": {**x["paso"], "que_es": PASO_USD},
            "piezas": [{**p, "malla": rutas[p["id"]]} for p in x["piezas"]],
            "excluidos": sus_formas(x["excluidos"]),
            "al_girar": {**x["al_girar"], "se_tocan": sus_formas(x["al_girar"]["se_tocan"])},
            "comprobado": [
                "el mismo robot, escrito en MJCF, con MuJoCo contra el modelo de «Se sostiene», girado: cuerpos, masas, centros, "
                f"inercias, juntas, actuadores, gravedad y el par que pide cada junta en {juez.POSTURAS} posturas; y cada malla, "
                "que sea la que da OCCT con su tolerancia y su ángulo",
                "el USD, leído del disco con usd-core, contra ese robot: unidades, cuerpos, inercias, juntas (por sus dos lados), "
                "motores, formas, pares que no chocan (de cuerpo a cuerpo y de forma a forma) y gravedad; que no lleve nada más, "
                "y que todo lo escrito se lea: nada apagado, sin definir ni en otro fichero",
                "cada malla del USD contra su STEP leído y colocado otra vez, que es el que se pesó: que cierre; la caja, el "
                f"volumen y {juez.MUESTRA} de sus vértices, a su tolerancia; y todos, contra los que da OCCT con esa tolerancia y "
                "ese ángulo",
                "cada caja y cada cilindro del USD contra el sólido de su ficha o de su tornillo ya colocado: sus esquinas o sus "
                "bordes en la superficie, y el volumen",
                "con las juntas a cero no se empuja nada, en MuJoCo"],
            "herramientas": [*x["herramientas"], {"nombre": "usd-core", "version": usd_core}],
            "no_cubre": [next((t for como, t in NO_CUBRE_USD.items() if n.startswith(como)), n) for n in x["no_cubre"]]}


# ---- y con la base suelta -------------------------------------------------------------------------------------------
# lo que cambia de cada lista, por cómo empieza la línea
SUELTA = {
    "la base, fija al mundo":
        "la base, suelta: nada sujeta el robot. Se cae si nada lo mueve, y si el simulador no pone un suelo, cae sin parar",
    "una base que no esté fija":
        "el suelo: no lo lleva, ni el rozamiento de los pies con él. Los pone quien simula. Sin decirlo, cada simulador pone el suyo",
    "el choque de verdad de las piezas:":
        "el choque de verdad de las piezas: cada una choca por su envolvente convexa, que rellena huecos y agujeros "
        "(`piezas[].envolvente_entre_solido` dice cuánto), y de ella, solo por 64 vértices como mucho, que son los que se queda Newton: "
        "por fuera le falta lo que dice `piezas[].envolvente_corta_mm`",
    "los simuladores:":
        "los simuladores: este fichero solo se ha leído con la versión de usd-core de `herramientas`. Uno como él, con la base suelta, se "
        "probó el 23-12-2026 en Newton 1.6.1 y 1.9.0 y en Isaac Lab 3.0.0 (con Newton), en el procesador; en Isaac Sim, no. Lo que hay "
        "que saber, en trabajadores/README.md, «Export». Para MuJoCo, el MJCF, no este",
}
SUELTA_USD = [
    "con la base suelta: que no la sujeta ninguna junta; que el árbol cuelga de ella y cada junta, también la que va del revés, gira en el "
    "mismo sentido y con los mismos límites que en el conjunto; que el origen de cada cuerpo está en su junta, y el de la base, en su "
    "centro de masas; y que lo que choca de cada malla son vértices suyos, 64 como mucho, y cuánto le falta",
    "el paso de tiempo, también con la base suelta, en MuJoCo"]
PASO_SUELTO = (" Con la base suelta, ese paso ya cuenta con que ella también se mueve. Y al caer importan los contactos: RK4, con los del "
               "propio `SolverMuJoCo`, que son los de serie. Con los de Newton (`use_mujoco_contacts=False`) y RK4, un robot de 15 servos sin "
               "amortiguación, soltado de 20 mm, rebotó más de 80 mm y acabó con más del doble de energía; con ellos y `implicitfast`, no, pero "
               "ahí los motores necesitan amortiguación. Medido el 23-12-2026 en Newton 1.6.1.")
# measured in MuJoCo, with the USD read back: the four-servo biped and the three-body chain of the tests
SUELTO_SIN_AMORTIGUAR = (" Lo de que no gana energía es con la base fija. Suelta, un robot con algún motor sin amortiguación sí puede ganarla él "
                         "solo, también con RK4 y su paso: uno de cuatro servos, soltado de 20 mm con las juntas a 10° de la consigna, pasó de "
                         "134 a 691 mJ en 3 s; con dos de los cuatro amortiguados, de 106 a 147. Con ellas a 2° o menos, el primero no ganó. "
                         "Hay que ponerle la amortiguación que le falta. Medido el 23-12-2026 en MuJoCo.")
SUELTO_AMORTIGUADO = (" Con la base suelta, tampoco: dos robots con esos números, de cuatro servos y de dos, no ganaron nada flotando, sin "
                      "gravedad ni contactos, desde hasta 40° de la consigna, ni a 10 ms. Al caer al suelo desde 20 mm, el choque sí da algo: "
                      "con RK4, un 0,3 % como mucho de lo que cuesta subirlos 100 mm; con `implicitfast`, un 1 % a 2 ms y un 5 % a 10 ms. "
                      "Medido el 23-12-2026 en MuJoCo.")
DE_ENTRENAR = ("`entrenable.json`, leído del disco, contra el USD, el conjunto y lo declarado: masa, base, pies, juntas (orden, límites, motor "
               "y postura), que mire hacia +X y que de pie los dos pies estén en el suelo y nada lo atraviese")


def sin_sujetar(x: dict, base: str, prim: str, r, cortas: dict) -> dict:
    """Lo de `en_usd` (ya con_motores), con la base suelta. `r`: el robot ya suelto; `cortas`: pieza → mm que le faltan a lo que choca de ella."""
    def otra(lineas: list) -> list:
        return [next((t for como, t in SUELTA.items() if n.startswith(como)), n) for n in lineas]
    undamped = [cu.junta.dinamica is None for cu in r.cuerpos.values() if cu.junta is not None]
    energy = "" if not undamped else SUELTO_SIN_AMORTIGUAR if any(undamped) else SUELTO_AMORTIGUADO
    return {**x, "base": {"cuerpo": base, "prim": prim, "libre": True, "origen_m": [float(v) for v in r.cuerpos[base].origen]},
            "paso": {**x["paso"], "que_es": x["paso"]["que_es"] + energy + PASO_SUELTO},
            "piezas": [{**p, "envolvente_corta_mm": round(cortas[p["id"]], 4)} for p in x["piezas"]],
            "comprobado": [*x["comprobado"], *SUELTA_USD], "supuestos": otra(x["supuestos"]), "no_cubre": otra(x["no_cubre"])}


def para_entrenar(x: dict, dicho) -> dict:
    """Lo de `sin_sujetar`, con `entrenable.json` al lado. `dicho`: entrenable.Dicho."""
    sistema = {**x["sistema"], "que_es": f"{x['sistema']['que_es']} Mira hacia +X, según «delante» de {dicho.ruta}."}
    return {**x, "sistema": sistema, "entrenable": {"ruta": dicho.ruta, "sha256": dicho.sha256},
            "comprobado": [*x["comprobado"], DE_ENTRENAR]}


def read_back(x: dict) -> dict:
    """`x`, saying what judge_exported.py is going to compare of it. A robot with the base fixed and no motor measured says what it said
    before there was one."""
    looked_at = [t for key, t in (("motores", "`motores`"), ("base", "`base` and `piezas[].envolvente_corta_mm`"),
                                  ("entrenable", "`entrenable` and the `origen` of `entrenable.json`")) if key in x]
    if not looked_at:
        return x
    return {**x, "comprobado": [*x["comprobado"], f"this file, read back from the disk: `paso.s`, {', '.join(looked_at)}, against the datasheets, "
                                                  "the robot and what was measured of it. Nobody reads back the rest: the other numbers and "
                                                  "the sentences"]}


# ---- los motores que traen en su ficha cómo se mueven (`actuador.dinamica`) ------------------------------------------
QUE_MOTORES = ("Los números con que va cada motor que trae en su ficha cómo se mueve, vistos en su eje de salida. Van en la junta y ya "
               "están en el fichero: un simulador con su propio modelo del motor no tiene que sumarlos a los suyos. La "
               "amortiguación es el rozamiento viscoso más el freno eléctrico (kt²/R). `fuentes`: quién los midió y en qué condiciones.")
# Medido el 23-12-2026 con los números del XL330 en todas las juntas
PASO_MEDIDO = ("El paso de tiempo {donde}. Con la inercia y la amortiguación de los motores (`motores`), la simulación no gana energía "
               "ella sola: en cinco robots con los números del XL330, soltados sin contactos desde hasta 40° de la consigna, con ningún "
               "paso hasta 10 ms (medido en MuJoCo el 23-12-2026). {rk4}")
RK4_MEDIDO = {"mjcf": "`robot.xml` se integra con RK4, que cuesta unas cuatro veces más por paso y con esos números no hace "
                      "falta: con `implicitfast` el ángulo se apartó 0,4° como mucho, a 2 ms.",
              "usd": "Con esos números RK4 no hace falta: vale el integrador de serie de Newton (`SolverMuJoCo`). Con PhysX (el "
                     "de Isaac Sim, y el de Isaac Lab si no se le pone Newton) está sin medir."}


def _y(nombres: list) -> str:
    return " y ".join(filter(None, (", ".join(nombres[:-1]), *nombres[-1:])))


def _motores(o, r) -> list:
    """Uno por junta con datos, con lo que se ha puesto y de dónde sale."""
    de = {j["id"]: j["actuador"] for j in o.L.c["juntas"]}
    out = []
    for cu in r.cuerpos.values():
        if cu.junta is None or cu.junta.dinamica is None:
            continue
        j, d, ficha = cu.junta, cu.junta.dinamica, o.L.fichas[de[cu.junta.nombre]]
        bloque = ficha["actuador"]["dinamica"]
        citadas = {x["fuente"] for x in bloque.values() if "fuente" in x}
        out.append({"junta": j.nombre, "componente": de[j.nombre], "ficha": ficha.get("nombre"),
                    "inercia_rotor_kgm2": d.inercia, "rozamiento_seco_nm": d.seco, "amortiguacion_nms_rad": d.amortigua,
                    "ganancia_nm_rad": j.par / math.radians(d.grados), "error_a_par_maximo_grados": d.grados,
                    "estados": sorted({x["estado"] for x in bloque.values() if "estado" in x}),
                    "fuentes": [{k: f[k] for k in ("titulo", "url", "sha256", "nota") if k in f}
                                for f in ficha.get("fuentes", []) if f.get("id") in citadas]})
    return out


def con_motores(x: dict, o, r, formato: str) -> dict:
    """`x` (lo de `componer`, o lo de `en_usd`), dicho para lo que se sabe de los motores de ese robot. Sin ninguno medido, el mismo."""
    motores = _motores(o, r)
    if not motores:
        return x
    sin = [cu.junta.nombre for cu in r.cuerpos.values() if cu.junta is not None and cu.junta.dinamica is None]
    con = _y([m["junta"] for m in motores])
    cambios = {
        "la ganancia de cada actuador": [
            f"la ganancia de {con}: la que trae el servo de fábrica, según su ficha (`motores`). Si en el tuyo la cambias, cámbiala "
            "también aquí", *([f"la ganancia de {_y(sin)}: da su par de bloqueo a {MO.KP_GRADOS:g}° de error, porque su ficha no dice cómo "
                              "se mueve. La de verdad depende de su ajuste y puede ser mucho más blanda"] if sin else [])],
        "amortiguación:": [
            f"amortiguación de {_y(sin)}: no lleva, porque la ficha de su motor no la trae, y oscila alrededor de la consigna. Quien "
            "simule tiene que poner la suya en la junta, y no en el motor: ahí cuenta dentro del par máximo, y con el motor a tope no "
            "frena nada (medido en MuJoCo el 23-12-2026)"] if sin else [],
        "la inercia del rotor": [
            f"la inercia del rotor y los engranajes de {_y(sin)}, que va a cero: la ficha de su motor no la trae"] if sin else [],
        "rozamiento, holgura": [
            "el rozamiento que crece con la carga, la holgura y la elasticidad de juntas, reductoras y piezas"
            + (f"; y en {_y(sin)}, ningún rozamiento" if sin else ""),
            f"si los números de {con} son los de tu servo: TALOS no lo ha comprobado. Quién los midió y en qué condiciones, en "
            "`motores`; dos servos del mismo modelo no son iguales, y con el servo apagado no hay freno eléctrico"]}

    def cambiar(lineas: list) -> list:
        return [n for t in lineas for n in next((c for como, c in cambios.items() if t.startswith(como)), [t])]
    donde = {"mjcf": "de `robot.xml`", "usd": "con que simularlo, que el USD no lleva: hay que ponerlo a mano"}[formato]
    paso_ = x["paso"] if sin else {**x["paso"], "que_es": PASO_MEDIDO.format(donde=donde, rk4=RK4_MEDIDO[formato])}
    y = {**x, "paso": paso_, "supuestos": cambiar(x["supuestos"]), "no_cubre": cambiar(x["no_cubre"]),
         "comprobado": [*x["comprobado"], "la inercia, los rozamientos, la amortiguación y la ganancia de cada motor de `motores`, "
                                          "contra su ficha"]}
    return {k: v for clave, valor in y.items() for k, v in
            (((clave, valor), ("motores", {"que_es": QUE_MOTORES, "lista": motores})) if clave == "paso" else ((clave, valor),))}


# ------------------------------------------------------------------------------------------------------------------
# El fichero, y saber si la carpeta sigue como se dejó
# ------------------------------------------------------------------------------------------------------------------
def guardar(carpeta: Path, x: dict):
    """Escribe `exportado.json`, lo último de la carpeta: `x` y las huellas."""
    x = {**x, "ficheros": _ficheros(carpeta)}
    (carpeta / NOMBRE).write_bytes(_texto({**x, "huella": hashlib.sha256(_texto(x)).hexdigest()}))


def como_se_dejo(carpeta: Path) -> bool:
    """Si en la carpeta está lo que dejó `guardar`, byte a byte, y nada más."""
    try:
        datos = (carpeta / NOMBRE).read_bytes()
        x = json.loads(datos)
        huella = x.pop("huella")
        return (not carpeta.is_symlink() and huella == hashlib.sha256(_texto(x)).hexdigest()
                and datos == _texto({**x, "huella": huella}) and x["ficheros"] == _ficheros(carpeta))
    except (OSError, ValueError, RecursionError, KeyError, TypeError, AttributeError):
        return False


def _texto(x: dict) -> bytes:
    return (json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1) + "\n").encode("utf-8")


def _ficheros(carpeta: Path) -> list:
    """Ruta, bytes y sha256 de lo que hay en la carpeta, menos `exportado.json`. Lo que aquí no se escribe (un enlace, una
    carpeta vacía), solo con su ruta."""
    def no_se_lee(e):
        raise e
    out = []
    for donde, carpetas, nombres in os.walk(carpeta, onerror=no_se_lee):
        rutas = [Path(donde, n) for n in (*nombres, *carpetas)]
        for f in rutas or [Path(donde)]:
            modo, ruta = f.lstat().st_mode, f.relative_to(carpeta).as_posix()
            if stat.S_ISREG(modo) and ruta != NOMBRE:
                huella, n = sha256(f)
                out.append({"ruta": ruta, "bytes": n, "sha256": huella})
            elif not rutas or not (stat.S_ISREG(modo) or stat.S_ISDIR(modo)):
                out.append({"ruta": ruta})
    return sorted(out, key=lambda f: f["ruta"])
