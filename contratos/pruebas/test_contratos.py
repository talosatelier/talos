"""Pruebas de los contratos de TALOS (contratos/).

Valen para cualquier orden de contratos/ordenes/ y cualquier tabla de contratos/casos/: los ficheros se descubren,
no se nombran. Por defecto miran la carpeta contratos/ del repo; con TALOS_CONTRATOS=<carpeta> miran otra (así se
hace la prueba de mutación sobre una copia). Las fichas de componentes, lo mismo: fichas/ del repo o TALOS_FICHAS.

    python3 -m pip install -r contratos/pruebas/requisitos.txt
    python3 -m unittest discover -s contratos/pruebas -v
"""

import copy
import json
import math
import os
import re
import sys
import unittest
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ImportError as error:
    raise ImportError(
        "Falta la biblioteca jsonschema: las pruebas de contratos/ no se saltan sin ella. "
        "Instálala con: python3 -m pip install -r contratos/pruebas/requisitos.txt"
    ) from error

RAIZ = Path(__file__).resolve().parents[2]
ARQUITECTURA = RAIZ / "docs" / "arquitectura.md"
CONTRATOS = Path(os.environ.get("TALOS_CONTRATOS") or RAIZ / "contratos").resolve()
FICHAS = Path(os.environ.get("TALOS_FICHAS") or RAIZ / "fichas").resolve()
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
VEREDICTOS_SIN_RESPUESTA = ("rechazado", "no_evaluable")
CLAVES_DE_CASO = ("id", "que_prueba", "probeta", "peticion", "espera")
REFERENCIAS_ENTRE_CASOS = ("id_distinto_de",)
# Un error sin trabajo sale con 3 (D-022; contratos/README.md, «Formato de una tabla de casos»).
SALIDA_ERROR = 3
CLAVES_DE_UN_CASO_DE_ERROR = {"error", "salida"}


def setUpModule():
    if not CONTRATOS.is_dir():
        raise RuntimeError(f"No existe la carpeta de contratos {CONTRATOS} (TALOS_CONTRATOS o contratos/ del repo)")


def leer_json(ruta):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AssertionError(f"{ruta}: no se puede leer como JSON: {error}") from error


def esquema_recibo():
    return leer_json(CONTRATOS / "recibo.schema.json")


def esquema_orden():
    return leer_json(CONTRATOS / "orden.schema.json")


def ordenes():
    """{nombre del fichero sin extensión: declaración} de contratos/ordenes/."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted((CONTRATOS / "ordenes").glob("*.json"))}


def tablas():
    """{nombre del fichero sin extensión: tabla} de contratos/casos/."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted((CONTRATOS / "casos").glob("*.json"))}


def declaracion_por_nombre():
    return {declaracion.get("nombre"): declaracion for declaracion in ordenes().values()}


def codigos_del_nucleo():
    """Los códigos de contratos/nucleo/codigos.json (los de error y los de los recibos del núcleo)."""
    return leer_json(CONTRATOS / "nucleo" / "codigos.json")["codigos"]


def lugares_con_x_papel(valor, donde):
    """Dónde aparece la clave `x-papel` (o `x-recibo-de`, que va con ella) dentro de `valor` (rutas tipo
    «entrada/$defs/f»)."""
    lugares = []
    if isinstance(valor, dict):
        for clave, hijo in valor.items():
            if clave in ("x-papel", "x-recibo-de"):
                lugares.append(donde)
            else:
                lugares.extend(lugares_con_x_papel(hijo, f"{donde}/{clave}"))
    elif isinstance(valor, list):
        for i, hijo in enumerate(valor):
            lugares.extend(lugares_con_x_papel(hijo, f"{donde}/{i}"))
    return lugares


def incumplimientos_d032(entrada):
    """Por qué la `entrada` de una declaración no cumple D-032 (lista vacía = cumple): objeto cerrado, y `x-papel` solo
    en `properties.<campo>` de tipo ruta (`string`) o lista de rutas (`array` de `string`), sin `$ref`."""
    if not isinstance(entrada, dict) or entrada.get("type") != "object":
        return ["entrada no es un objeto (type object)"]
    motivos = []
    if entrada.get("additionalProperties") is not False:
        motivos.append("additionalProperties no es false")
    if "patternProperties" in entrada:
        motivos.append("patternProperties en entrada (abre nombres no declarados)")
    propiedades = entrada.get("properties")
    propiedades = propiedades if isinstance(propiedades, dict) else {}
    for campo, esquema in propiedades.items():
        if not isinstance(esquema, dict):
            continue
        dentro = lugares_con_x_papel({k: v for k, v in esquema.items() if k not in ("x-papel", "x-recibo-de")},
                                     f"entrada/properties/{campo}")
        if dentro:
            motivos.append(f"x-papel dentro de un campo: {', '.join(dentro)}")
        if "x-papel" not in esquema:
            if "x-recibo-de" in esquema:
                motivos.append(f"x-recibo-de en «{campo}», que no tiene x-papel")
            continue
        items = esquema.get("items")
        ruta = esquema.get("type") == "string" or (
            esquema.get("type") == "array" and isinstance(items, dict) and items.get("type") == "string")
        if not ruta:
            motivos.append(f"x-papel en «{campo}», que no es una ruta (string) ni una lista de rutas (array de string)")
        if "$ref" in esquema:
            motivos.append(f"$ref en «{campo}», que tiene x-papel")
    fuera = lugares_con_x_papel({k: v for k, v in entrada.items() if k != "properties"}, "entrada")
    if fuera:
        motivos.append(f"x-papel fuera de properties.<campo>: {', '.join(fuera)}")
    return motivos


def errores(esquema, dato):
    return sorted(Draft202012Validator(esquema).iter_errors(dato), key=lambda e: list(e.absolute_path))


def describir(error):
    donde = "/".join(str(paso) for paso in error.absolute_path) or "(raíz)"
    return f"{donde}: {error.message} [{error.validator}]"


def salidas_de_arquitectura():
    """Tabla veredicto → código de salida, leída de docs/arquitectura.md §4."""
    texto = ARQUITECTURA.read_text(encoding="utf-8")
    seccion = re.search(r"^## 4\..*?(?=^## 5\.)", texto, re.M | re.S)
    if seccion is None:
        raise AssertionError(f"{ARQUITECTURA}: no encuentro la sección «## 4.»")
    linea = re.search(r"^Command exit code:(.*)$", seccion.group(0), re.M)
    if linea is None:
        raise AssertionError(f"{ARQUITECTURA} §4: no encuentro la línea «Command exit code:»")
    tabla = {}
    for trozo in linea.group(1).split("·"):
        numero = re.match(r"\s*(\d+)\s+(.*)", trozo)
        if numero:
            for veredicto in re.findall(r"`([a-z_]+)`", numero.group(2)):
                tabla[veredicto] = int(numero.group(1))
    return tabla


def promised_receipt(description):
    """The command whose receipt the first sentence of the description says the field is, or None: “receipt(s) of `medir`” or
    “the `medir` receipt(s)” (and the Spanish “recibo(s) de `medir`”)."""
    said = re.search(r"\b(?:recibos? de|receipts? of) `(\w+)`|`(\w+)` receipts?\b", description.split(".")[0], re.IGNORECASE)
    return said and (said.group(1) or said.group(2))


def valor_minimo(esquema, donde):
    """El valor más pequeño que cumple `esquema`; los objetos solo llevan sus `required`."""
    if "const" in esquema:
        return copy.deepcopy(esquema["const"])
    if "enum" in esquema:
        return copy.deepcopy(esquema["enum"][0])
    tipo = esquema.get("type")
    if isinstance(tipo, list):
        tipo = next((t for t in tipo if t != "null"), "null")
    if tipo == "string" and "pattern" not in esquema and "format" not in esquema:
        return "base".ljust(esquema.get("minLength", 0), "x")
    if tipo in ("integer", "number"):
        return esquema.get("minimum", 0)
    if tipo == "boolean":
        return False
    if tipo == "null":
        return None
    if tipo == "array":
        return [valor_minimo(esquema.get("items", {}), f"{donde}[]") for _ in range(esquema.get("minItems", 0))]
    if tipo == "object":
        propiedades = esquema.get("properties", {})
        return {clave: valor_minimo(propiedades.get(clave, {}), f"{donde}.{clave}")
                for clave in esquema.get("required", [])}
    raise AssertionError(f"No sé construir un valor mínimo para {donde}: {esquema}")


def peticion_base(declaracion):
    return valor_minimo(declaracion["entrada"], f"{declaracion.get('nombre')}.entrada")


class EsquemasComunes(unittest.TestCase):
    def test_recibo_y_orden_son_json_schema_2020_12_bien_formados(self):
        for nombre, esquema in (("recibo.schema.json", esquema_recibo()), ("orden.schema.json", esquema_orden())):
            with self.subTest(esquema=nombre):
                self.assertEqual(esquema.get("$schema"), DRAFT_2020_12, f"{nombre} no declara JSON Schema 2020-12")
                Draft202012Validator.check_schema(esquema)

    def test_la_tabla_de_salidas_de_arquitectura_cubre_exactamente_los_veredictos(self):
        tabla = salidas_de_arquitectura()
        del_recibo = set(esquema_recibo()["properties"]["veredicto"]["enum"])
        de_la_orden = set(esquema_orden()["properties"]["codigos"]["items"]["properties"]["veredicto"]["enum"])
        self.assertEqual(set(tabla), del_recibo, "docs/arquitectura.md §4 frente a recibo.schema.json")
        self.assertEqual(set(tabla), de_la_orden, "docs/arquitectura.md §4 frente a orden.schema.json")


class DeclaracionesDeOrden(unittest.TestCase):
    def test_hay_al_menos_una_orden_declarada(self):
        self.assertTrue(ordenes(), f"{CONTRATOS / 'ordenes'} no tiene ninguna declaración")

    def test_cada_orden_cumple_orden_schema(self):
        esquema = esquema_orden()
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                self.assertEqual([], [describir(e) for e in errores(esquema, declaracion)])

    def test_entrada_y_datos_de_cada_orden_son_esquemas_bien_formados(self):
        for fichero, declaracion in ordenes().items():
            for campo in ("entrada", "datos"):
                with self.subTest(orden=fichero, campo=campo):
                    Draft202012Validator.check_schema(declaracion[campo])

    def test_ningun_codigo_se_repite_en_una_orden(self):
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                codigos = [c["codigo"] for c in declaracion["codigos"]]
                repetidos = sorted({c for c in codigos if codigos.count(c) > 1})
                self.assertEqual([], repetidos, "códigos repetidos")

    def test_todo_rechazado_o_no_evaluable_dice_que_si_funcionaria(self):
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                sin_remedio = [c["codigo"] for c in declaracion["codigos"]
                               if c["veredicto"] in VEREDICTOS_SIN_RESPUESTA and not c.get("que_si_funcionaria")]
                self.assertEqual([], sin_remedio, "códigos rechazado/no_evaluable sin que_si_funcionaria")

    def test_el_nombre_del_fichero_es_el_nombre_de_la_orden(self):
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                self.assertEqual(fichero, declaracion.get("nombre"))

    def test_la_entrada_de_cada_orden_es_cerrada_y_x_papel_solo_va_en_campos_de_primer_nivel(self):
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                self.assertEqual([], incumplimientos_d032(declaracion["entrada"]), "D-032")

    def test_todo_campo_que_dice_ser_el_recibo_de_una_orden_lo_lleva_marcado_y_esa_orden_existe(self):
        """El núcleo solo coteja los campos con `x-recibo-de` (D-140): uno que lo dijera solo en su descripción entraría sin
        mirar."""
        nombres = {d["nombre"] for d in ordenes().values()}
        marcados = {}
        for fichero, declaracion in ordenes().items():
            for campo, esquema in declaracion["entrada"]["properties"].items():
                dice = promised_receipt(esquema.get("description", ""))
                with self.subTest(orden=fichero, campo=campo):
                    self.assertEqual(dice, esquema.get("x-recibo-de"))
                if "x-recibo-de" in esquema:
                    self.assertIn(esquema["x-recibo-de"], nombres)
                    marcados[f"{fichero}.{campo}"] = esquema["x-recibo-de"]
        self.assertEqual({"medir.impresion": "se_imprime", "simula.medidas": "medir", "aguanta.medidas": "medir",
                          "aguanta.impresiones": "se_imprime", "aguanta.simulacion": "simula"}, marcados)

    def test_a_field_that_promises_a_receipt_is_caught_in_either_word_order(self):
        for text, command in (("Receipt of `medir` of each part.", "medir"), ("The `medir` receipt of each part.", "medir"),
                              ("The `se_imprime` receipts.", "se_imprime"), ("Recibos de `medir`.", "medir"),
                              ("The loads file. The receipt of `simula` says where.", None), ("Any receipt.", None)):
            with self.subTest(text):
                self.assertEqual(command, promised_receipt(text))

    def test_una_declaracion_mutada_contra_d032_se_rechaza_por_su_motivo(self):
        def con_defs(e):
            e.setdefault("$defs", {})["f"] = {"type": "string"}
        mutantes = {
            "additionalProperties true": (lambda e: e.update(additionalProperties=True), "additionalProperties no es"),
            "sin additionalProperties": (lambda e: e.pop("additionalProperties"), "additionalProperties no es"),
            "x-papel en $defs por $ref": (
                lambda e: (e.setdefault("$defs", {}).update(f={"type": "string", "x-papel": "mutante"}),
                           e["properties"].update(mutante={"$ref": "#/$defs/f"})), "fuera de properties"),
            "x-papel en additionalProperties": (
                lambda e: e.update(additionalProperties={"type": "string", "x-papel": "mutante"}), "fuera de properties"),
            "x-papel en patternProperties": (
                lambda e: e.update(patternProperties={"^m_": {"type": "string", "x-papel": "mutante"}}),
                "fuera de properties"),
            # R4 (revisión de A18): sin x-papel, patternProperties también reabre la entrada.
            "patternProperties sin x-papel": (
                lambda e: e.update(patternProperties={"^esperar_s$": {"type": "number"}}), "patternProperties en entrada"),
            "patternProperties que lo abre todo": (
                lambda e: e.update(patternProperties={".*": {}}), "patternProperties en entrada"),
            "x-papel en un combinador de la entrada": (
                lambda e: e.update(oneOf=[{"properties": {"mutante": {"type": "string", "x-papel": "mutante"}}}]),
                "fuera de properties"),
            "x-papel en items": (
                lambda e: e["properties"].update(mutante={"type": "array",
                                                          "items": {"type": "string", "x-papel": "mutante"}}),
                "dentro de un campo"),
            "x-papel en un campo anidado": (
                lambda e: e["properties"].update(mutante={"type": "object", "properties": {
                    "r": {"type": "string", "x-papel": "mutante"}}}), "dentro de un campo"),
            "x-papel en un entero": (
                lambda e: e["properties"].update(mutante={"type": "integer", "x-papel": "mutante"}), "no es una ruta"),
            "x-papel en un oneOf de campo": (
                lambda e: e["properties"].update(mutante={"oneOf": [{"type": "string"}], "x-papel": "mutante"}),
                "no es una ruta"),
            "x-papel con $ref": (
                lambda e: (con_defs(e), e["properties"].update(
                    mutante={"type": "string", "$ref": "#/$defs/f", "x-papel": "mutante"})), "$ref en «mutante»"),
            "x-recibo-de sin x-papel": (
                lambda e: e["properties"].update(mutante={"type": "string", "x-recibo-de": "medir"}),
                "que no tiene x-papel"),
            "x-recibo-de en items": (
                lambda e: e["properties"].update(mutante={"type": "array", "x-papel": "mutante",
                                                          "items": {"type": "string", "x-recibo-de": "medir"}}),
                "dentro de un campo"),
        }
        esquema = esquema_orden()
        for fichero, declaracion in ordenes().items():
            for nombre, (mutar, motivo) in mutantes.items():
                with self.subTest(orden=fichero, mutante=nombre):
                    mutada = copy.deepcopy(declaracion)
                    mutar(mutada["entrada"])
                    motivos = incumplimientos_d032(mutada["entrada"])
                    self.assertTrue(any(motivo in m for m in motivos), f"esperaba «{motivo}» en {motivos}")
                    if motivo.startswith(("additionalProperties", "patternProperties")):
                        self.assertTrue(errores(esquema, mutada), "orden.schema.json no exige la entrada cerrada")


class ElCortoDeCadaOrden(unittest.TestCase):
    """`corto` (D-098): qué sale del recibo cuando se enseña en corto. Que no esconde nada se mira con recibos de verdad
    (`nucleo/talos-mcp/tests/comun/corto.rs`); aquí, que lo que nombra existe: un nombre mal escrito no hace nada y
    nadie lo vería."""

    def setUp(self):
        trabajadores = RAIZ / "trabajadores" / "talos_trabajadores"
        self.codigo = "\n".join(p.read_text(encoding="utf-8") for p in sorted(trabajadores.rglob("*.py")))

    def literal(self, nombre):
        return f'"{nombre}"' in self.codigo

    def test_cada_orden_dice_que_umbrales_decidieron(self):
        for nombre, orden in declaracion_por_nombre().items():
            with self.subTest(nombre):
                self.assertTrue(orden.get("corto", {}).get("umbrales"))

    def test_lo_que_nombra_umbrales_es_un_codigo_de_la_orden_o_un_texto_de_los_trabajadores(self):
        for nombre, orden in declaracion_por_nombre().items():
            codigos = {c["codigo"] for c in orden["codigos"]}
            for cuando, umbrales in orden["corto"]["umbrales"].items():
                with self.subTest(nombre, cuando=cuando):
                    self.assertTrue(cuando in codigos or self.literal(cuando))
                    # `holgura_*`: los que el trabajador nombra con algo del conjunto, f"holgura_{…}".
                    self.assertEqual([u for u in umbrales if not self.literal(u)
                                      and not (u.endswith("*") and f'f"{u[:-1]}{{' in self.codigo)], [])

    def test_ninguna_ruta_esta_dentro_de_otra(self):
        for nombre, orden in declaracion_por_nombre().items():
            rutas = sorted(orden["corto"].get("al_detalle", []) + list(orden["corto"].get("filas", {})))
            with self.subTest(nombre):
                self.assertEqual([(a, b) for a in rutas for b in rutas if b.startswith(a + ".")], [])
                self.assertEqual(len(rutas), len(set(rutas)))


# Los argumentos opcionales que no mueven la vara (D-120), con su porqué. Los demás van en `corto.vara` de su declaración.
ES_LO_QUE_SE_COMPRUEBA = "es lo que se comprueba, no con qué vara"
SIN_VARA = {
    "se_imprime": {"capas": "mira una parte: el recibo sale con completo false y nunca es «pasa» ni «a mirar»"},
    "medir": {"malla": ES_LO_QUE_SE_COMPRUEBA, "impresion": ES_LO_QUE_SE_COMPRUEBA},
    "encaja": {"fichas": ES_LO_QUE_SE_COMPRUEBA},
    "simula": {"fichas": ES_LO_QUE_SE_COMPRUEBA,
               **{a: "solo se transporta al fichero de cargas" for a in ("temperatura_c", "horas_sosteniendo", "ciclos")}},
    "aguanta": {"fichas": ES_LO_QUE_SE_COMPRUEBA},
}
# Dónde está en el código de la orden cada valor de serie que es un número.
DE_SERIE = {
    ("medir", "tolerancia_malla_mm"): ("medir/recibo.py", "TOLERANCIA_MALLA"),
    ("simula", "margen_minimo"): ("simula/recibo.py", "MARGEN_MINIMO"),
    ("simula", "paso_grados"): ("simula/recibo.py", "PASO_GRADOS"),
    ("aguanta", "coeficiente_min"): ("aguanta/operacion.py", "COEFICIENTE_MIN"),
    ("aguanta", "paso_seccion_mm"): ("aguanta/operacion.py", "PASO_SECCION_MM"),
}


class LaVaraDeCadaOrden(unittest.TestCase):
    """D-120: lo que quien pide cambia de lo de serie, y mueve el veredicto, se tiene que ver en el corto y en `talos
    etapas`. Que se ve, con recibos de verdad, lo mira nucleo/talos-mcp/tests/ (`comun/corto.rs` y las tablas de casos)."""

    def test_cada_argumento_opcional_mueve_la_vara_o_se_dice_por_que_no(self):
        for nombre, orden in declaracion_por_nombre().items():
            entrada = orden["entrada"]
            opcionales = set(entrada["properties"]) - set(entrada["required"])
            vara, sin = set(orden["corto"].get("vara", {})), set(SIN_VARA.get(nombre, {}))
            with self.subTest(nombre):
                self.assertEqual((sorted(vara & sin), sorted(opcionales - vara - sin), sorted(sin - opcionales)),
                                 ([], [], []), "(en los dos sitios, en ninguno, ya no existe)")

    def test_el_valor_de_serie_es_el_del_codigo(self):
        vistos = set()
        for nombre, orden in declaracion_por_nombre().items():
            for argumento, vara in orden["corto"].get("vara", {}).items():
                if isinstance(vara["de_serie"], str):
                    continue
                with self.subTest(nombre, argumento=argumento):
                    fichero, constante = DE_SERIE[nombre, argumento]
                    codigo = (RAIZ / "trabajadores" / "talos_trabajadores" / fichero).read_text(encoding="utf-8")
                    valor = re.search(rf"^{constante}\b[^=\n]*= *([0-9.]+)", codigo, flags=re.M)
                    self.assertTrue(valor, f"{fichero} ya no tiene {constante}")
                    self.assertEqual(float(valor.group(1)), vara["de_serie"])
                    vistos.add((nombre, argumento))
        self.assertEqual(vistos, set(DE_SERIE))

    def test_cada_argumento_que_mueve_la_vara_tiene_un_caso_que_lo_pide_y_llega_a_un_resultado(self):
        pedidos = {}
        for tabla in tablas().values():
            for caso in tabla["casos"]:
                if caso["espera"].get("veredicto") != "rechazado" and "error" not in caso["espera"]:
                    pedidos.setdefault(tabla["orden"], set()).update(caso["peticion"])
        for nombre, orden in declaracion_por_nombre().items():
            with self.subTest(nombre):
                self.assertEqual(sorted(set(orden["corto"].get("vara", {})) - pedidos.get(nombre, set())), [])


class TablasDeCasos(unittest.TestCase):
    def casos(self):
        """(fichero de la tabla, declaración de su orden o None, caso) de todas las tablas."""
        declaraciones = declaracion_por_nombre()
        for fichero, tabla in tablas().items():
            for caso in tabla.get("casos", []):
                yield fichero, declaraciones.get(tabla.get("orden")), caso

    def test_cada_tabla_tiene_la_forma_de_una_tabla_de_casos(self):
        for fichero, tabla in tablas().items():
            with self.subTest(tabla=fichero):
                self.assertEqual(tabla.get("formato"), "talos-casos/1")
                self.assertIsInstance(tabla.get("orden"), str)
                self.assertIsInstance(tabla.get("casos"), list)
                self.assertTrue(tabla["casos"], "tabla sin casos")
                for caso in tabla["casos"]:
                    faltan = [clave for clave in CLAVES_DE_CASO if clave not in caso]
                    self.assertEqual([], faltan, f"caso {caso.get('id')}: faltan claves")
                    self.assertIsInstance(caso["peticion"], dict, f"caso {caso['id']}: peticion")
                    self.assertIsInstance(caso["espera"], dict, f"caso {caso['id']}: espera")

    def test_cada_tabla_se_llama_como_su_orden_y_su_orden_esta_declarada(self):
        declaradas = set(declaracion_por_nombre())
        for fichero, tabla in tablas().items():
            with self.subTest(tabla=fichero):
                self.assertEqual(fichero, tabla.get("orden"))
                self.assertIn(tabla.get("orden"), declaradas, "la tabla es de una orden que no está declarada")

    def test_toda_orden_declarada_tiene_tabla_de_casos(self):
        con_tabla = {tabla.get("orden") for tabla in tablas().values()}
        sin_tabla = sorted(set(declaracion_por_nombre()) - con_tabla)
        self.assertEqual([], sin_tabla, "órdenes sin tabla en contratos/casos/")

    def test_los_ids_de_caso_no_se_repiten(self):
        for fichero, tabla in tablas().items():
            with self.subTest(tabla=fichero):
                ids = [caso.get("id") for caso in tabla.get("casos", [])]
                self.assertEqual([], sorted({i for i in ids if ids.count(i) > 1}), "ids repetidos")

    def test_la_peticion_base_minima_cumple_el_esquema_de_entrada(self):
        for nombre, declaracion in declaracion_por_nombre().items():
            with self.subTest(orden=nombre):
                base = peticion_base(declaracion)
                self.assertEqual([], [describir(e) for e in errores(declaracion["entrada"], base)])

    def test_la_peticion_de_cada_caso_cumple_el_esquema_de_entrada(self):
        for fichero, declaracion, caso in self.casos():
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertIsNotNone(declaracion, "la orden de la tabla no está declarada")
                peticion = {**peticion_base(declaracion), **caso["peticion"]}
                self.assertEqual([], [describir(e) for e in errores(declaracion["entrada"], peticion)])

    def test_cada_codigo_esperado_esta_declarado_con_el_mismo_veredicto(self):
        # Un código de la orden o uno del núcleo con veredicto (un recibo del núcleo, contratos/README.md).
        del_nucleo = {c["codigo"]: c for c in codigos_del_nucleo() if c["veredicto"] != "error"}
        for fichero, declaracion, caso in self.casos():
            espera = caso["espera"]
            if "codigo" not in espera:
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertIsNotNone(declaracion, "la orden de la tabla no está declarada")
                declarados = {c["codigo"]: c for c in declaracion["codigos"]}
                declarado = declarados.get(espera["codigo"]) or del_nucleo.get(espera["codigo"])
                self.assertIsNotNone(declarado, "código no declarado en la orden ni en nucleo/codigos.json")
                self.assertEqual(declarado["veredicto"], espera.get("veredicto"),
                                 f"veredicto esperado frente al declarado para {espera['codigo']}")

    def test_ningun_caso_espera_un_codigo_retirado(self):
        for fichero, declaracion, caso in self.casos():
            if "codigo" not in caso["espera"] or declaracion is None:
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                retirados = {c["codigo"] for c in declaracion["codigos"] if c.get("retirado")}
                self.assertNotIn(caso["espera"]["codigo"], retirados, "el caso espera un código retirado")

    def test_un_caso_de_error_sin_trabajo_lleva_solo_un_error_del_nucleo_y_salida_3(self):
        de_error = {c["codigo"] for c in codigos_del_nucleo() if c["veredicto"] == "error"}
        for fichero, _, caso in self.casos():
            espera = caso["espera"]
            if "error" not in espera:
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertEqual(CLAVES_DE_UN_CASO_DE_ERROR, set(espera),
                                 "un caso de error lleva error y salida, y nada más (ni veredicto ni codigo)")
                self.assertIn(espera["error"], de_error, "error que no está en nucleo/codigos.json con veredicto error")
                self.assertEqual(SALIDA_ERROR, espera["salida"])

    def test_un_caso_con_codigo_dice_veredicto_y_salida(self):
        for fichero, _, caso in self.casos():
            if "codigo" in caso["espera"]:
                with self.subTest(tabla=fichero, caso=caso.get("id")):
                    self.assertIn("veredicto", caso["espera"])
                    self.assertIn("salida", caso["espera"])

    def test_la_salida_esperada_es_la_de_su_veredicto_en_arquitectura(self):
        tabla = salidas_de_arquitectura()
        for fichero, _, caso in self.casos():
            espera = caso["espera"]
            if "error" in espera or ("veredicto" not in espera and "salida" not in espera):
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertIn(espera.get("veredicto"), tabla, "veredicto fuera de la lista cerrada")
                self.assertEqual(tabla[espera["veredicto"]], espera.get("salida"),
                                 f"salida esperada para {espera['veredicto']} según docs/arquitectura.md §4")

    def test_un_caso_incompleto_nunca_espera_pasa(self):
        for fichero, _, caso in self.casos():
            if caso["espera"].get("completo") is False:
                with self.subTest(tabla=fichero, caso=caso.get("id")):
                    self.assertNotEqual("pasa", caso["espera"].get("veredicto"))

    def test_lo_que_un_caso_retoca_es_un_recibo_de_su_peticion_y_se_espera_que_no_entre(self):
        for fichero, declaracion, caso in self.casos():
            if "retoca" not in caso:
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertTrue(caso["retoca"])
                self.assertIn(caso["espera"].get("error"), ("recibo_retocado", "recibo_sin_trabajo"))
                for ruta, cambios in caso["retoca"].items():
                    self.assertTrue(cambios and isinstance(cambios, dict), ruta)

    def test_las_referencias_entre_casos_apuntan_a_ids_que_existen(self):
        for fichero, tabla in tablas().items():
            ids = {caso.get("id") for caso in tabla.get("casos", [])}
            for caso in tabla.get("casos", []):
                for clave in REFERENCIAS_ENTRE_CASOS:
                    if clave in caso["espera"]:
                        with self.subTest(tabla=fichero, caso=caso.get("id"), referencia=clave):
                            self.assertIn(caso["espera"][clave], ids)

    def test_informe_de_codigos_sin_caso(self):
        # No falla: lista los códigos no retirados que ningún caso espera.
        usados = {}
        for tabla in tablas().values():
            usados.setdefault(tabla.get("orden"), set()).update(
                caso["espera"]["codigo"] for caso in tabla.get("casos", []) if "codigo" in caso.get("espera", {}))
        for nombre, declaracion in declaracion_por_nombre().items():
            vivos = [c["codigo"] for c in declaracion["codigos"] if not c.get("retirado")]
            sin_caso = [c for c in vivos if c not in usados.get(nombre, set())]
            print(f"\n[informe] {nombre}: {len(sin_caso)} de {len(vivos)} códigos sin caso: "
                  f"{', '.join(sin_caso) or '(ninguno)'}", file=sys.stderr)


def recibo_de_ejemplo():
    """Un recibo de «¿se imprime?» con la forma real de los campos (puerta de G-code 2.5.0)."""
    return {
        "formato": "talos-recibo/1",
        "orden": "se_imprime",
        "version_orden": "0.2.0",
        "id_trabajo": "3f9c0a7d5b21e8c4",
        "veredicto": "falla",
        "codigo": "fallas_en_gcode",
        "mensaje": "It does not print as it is: 29 zones with failures. The worst: gap of 0.20 mm in layer 41.",
        "completo": True,
        "entradas": [
            {"papel": "pieza", "ruta": "piezas/hueco_0_20.stl", "sha256": "0" * 64, "bytes": 68484},
            {"papel": "proyecto", "ruta": "proyectos/neutro.3mf", "sha256": "1" * 64, "bytes": 412337},
            {"papel": "reglas", "ruta": "reglas/de_serie.json", "sha256": "a" * 64, "bytes": 913},
            {"papel": "aceptados", "ruta": "aceptados/uno.json", "sha256": "f" * 64, "bytes": 3},
        ],
        "herramientas": [
            {"nombre": "gcode_fino", "version": "2.5.0"},
            {"nombre": "BambuStudio", "version": "02.08.02.61"},
        ],
        "umbrales": {
            "hueco_min": {"valor": 0.3, "unidad": "mm", "origen": "regla_de_ale",
                          "detalle_origen": "house rule 24-11-2026", "regla": "hueco_min"},
            "ancho_linea": {"valor": 0.45, "unidad": "mm", "origen": "cabecera_gcode",
                            "detalle_origen": "header line_width"},
            "tol": {"valor": 0.1, "unidad": "mm", "origen": "derivado", "detalle_origen": "2 × header resolution"},
        },
        "alcance": {"medido_sobre": "G-code", "no_cubre": ["the printed part", "the adhesion to the bed"]},
        "contexto": {"generado": "2026-11-28T20:30:00+01:00", "segundos": 188.0, "procesos": 4,
                     "equipo": "portatil", "carpeta_base": "/ejemplo/base", "ruta_detalle": "/ejemplo/base/trabajo"},
        "datos": {"laminado": {"tiempo_s": 9457.0, "gramos": 56.73}, "puerta": {"n_zonas_falla": 29}},
    }


class SobreDelRecibo(unittest.TestCase):
    def assertSeRechazaPor(self, recibo, validador, ruta, palabra=None, en_regla=()):
        """Rechazado, y todos los errores son el esperado: mismo validador, mismo sitio, la palabra en el mensaje y,
        si se pide, el error sale de esa parte del esquema (`allOf`, `then`…)."""
        encontrados = errores(esquema_recibo(), recibo)
        self.assertTrue(encontrados, "el recibo se acepta y debería rechazarse")
        ajenos = [describir(e) for e in encontrados
                  if not (e.validator == validador and list(e.absolute_path) == ruta
                          and (palabra is None or palabra in e.message)
                          and all(paso in e.schema_path for paso in en_regla))]
        self.assertEqual([], ajenos, f"se rechaza por otro motivo que {validador} en {ruta or '(raíz)'}")

    def test_un_recibo_con_la_forma_real_valida(self):
        self.assertEqual([], [describir(e) for e in errores(esquema_recibo(), recibo_de_ejemplo())])

    def test_el_recibo_de_ejemplo_cumple_la_declaracion_de_su_orden(self):
        recibo = recibo_de_ejemplo()
        declaracion = declaracion_por_nombre().get(recibo["orden"])
        self.assertIsNotNone(declaracion, f"el recibo de ejemplo es de {recibo['orden']}, que no está declarada")
        declarados = {c["codigo"]: c["veredicto"] for c in declaracion["codigos"]}
        self.assertEqual(declarados.get(recibo["codigo"]), recibo["veredicto"])
        self.assertEqual([], [describir(e) for e in errores(declaracion["datos"], recibo["datos"])])

    def test_rechazado_y_no_evaluable_con_que_si_funcionaria_validan(self):
        for veredicto in VEREDICTOS_SIN_RESPUESTA:
            with self.subTest(veredicto=veredicto):
                recibo = recibo_de_ejemplo()
                recibo["veredicto"] = veredicto
                recibo["que_si_funcionaria"] = "Run it again without `capas` to check the whole part."
                self.assertEqual([], [describir(e) for e in errores(esquema_recibo(), recibo)])

    def test_una_falla_con_analisis_parcial_valida(self):
        recibo = recibo_de_ejemplo()
        recibo["completo"] = False
        self.assertEqual([], [describir(e) for e in errores(esquema_recibo(), recibo)])

    def test_un_veredicto_inventado_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["veredicto"] = "conforme"
        self.assertSeRechazaPor(recibo, "enum", ["veredicto"], "conforme")

    def test_rechazado_o_no_evaluable_sin_que_si_funcionaria_se_rechaza(self):
        for veredicto in VEREDICTOS_SIN_RESPUESTA:
            with self.subTest(veredicto=veredicto):
                recibo = recibo_de_ejemplo()
                recibo["veredicto"] = veredicto
                self.assertSeRechazaPor(recibo, "required", [], "que_si_funcionaria")

    def test_pasa_con_analisis_parcial_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["veredicto"] = "pasa"
        recibo["completo"] = False
        self.assertSeRechazaPor(recibo, "enum", ["veredicto"], "pasa", en_regla=("allOf", "then"))

    def test_un_campo_de_primer_nivel_sin_declarar_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["conforme"] = True
        self.assertSeRechazaPor(recibo, "additionalProperties", [], "conforme")

    def test_un_recibo_sin_herramientas_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        del recibo["herramientas"]
        self.assertSeRechazaPor(recibo, "required", [], "herramientas")
        recibo["herramientas"] = []
        self.assertSeRechazaPor(recibo, "minItems", ["herramientas"])

    def test_un_origen_de_umbral_fuera_de_la_lista_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["umbrales"]["tol"]["origen"] = "lo puso el agente"
        self.assertSeRechazaPor(recibo, "enum", ["umbrales", "tol", "origen"], "lo puso el agente")

    def test_una_huella_que_no_es_de_64_hex_se_rechaza(self):
        for huella in ("0" * 63, "A" * 64, "g" * 64, "0" * 65):
            with self.subTest(huella=huella):
                recibo = recibo_de_ejemplo()
                recibo["entradas"][0]["sha256"] = huella
                self.assertSeRechazaPor(recibo, "pattern", ["entradas", 0, "sha256"])

    def test_una_ruta_absoluta_en_entradas_se_rechaza(self):
        for ruta in ("/ejemplo/base/piezas/hueco_0_20.stl", "C:\\piezas\\hueco_0_20.stl", "c:/piezas/hueco.stl",
                     "\\\\servidor\\carpeta\\p.stl", "\\p.stl", "../fuera/p.stl", "piezas/../../p.stl",
                     "piezas/..", "~/p.stl", "file:///x/p.stl", ""):
            with self.subTest(ruta=ruta):
                recibo = recibo_de_ejemplo()
                recibo["entradas"][0]["ruta"] = ruta
                self.assertSeRechazaPor(recibo, "pattern", ["entradas", 0, "ruta"])

    def test_ruta_detalle_fuera_de_contexto_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["ruta_detalle"] = recibo["contexto"].pop("ruta_detalle")
        self.assertSeRechazaPor(recibo, "additionalProperties", [], "ruta_detalle")


def esquema_conjunto():
    return leer_json(CONTRATOS / "conjunto.schema.json")


def conjuntos_de_ejemplo():
    """{nombre del fichero sin extensión: conjunto} de contratos/ejemplos/conjunto_*.json."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted((CONTRATOS / "ejemplos").glob("conjunto_*.json"))}


def resolver_ref(esquema, nodo):
    """Sigue los `$ref` locales (`#/$defs/...`) de `nodo` dentro de `esquema`."""
    while isinstance(nodo, dict) and "$ref" in nodo:
        ref = nodo["$ref"]
        if not ref.startswith("#/$defs/"):
            raise AssertionError(f"$ref no local: {ref}")
        nodo = esquema["$defs"][ref[len("#/$defs/"):]]
    return nodo


def ids_de(conjunto, clave):
    return [elemento["id"] for elemento in conjunto.get(clave, [])]



# ------------------------------------------------------------------------------------------------------------------
# El fichero de cargas (talos-cargas/1): lo escribe simula y lo leerá aguanta
# ------------------------------------------------------------------------------------------------------------------
def esquema_cargas():
    return leer_json(CONTRATOS / "cargas.schema.json")


def cargas_de_ejemplo():
    """{nombre del fichero sin extensión: fichero de cargas} de contratos/ejemplos/cargas_*.json."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted((CONTRATOS / "ejemplos").glob("cargas_*.json"))}


class ContratoDeLasCargas(unittest.TestCase):
    def test_el_esquema_de_las_cargas_es_json_schema_2020_12_bien_formado(self):
        esquema = esquema_cargas()
        self.assertEqual(esquema.get("$schema"), DRAFT_2020_12)
        Draft202012Validator.check_schema(esquema)

    def test_cada_ejemplo_cumple_el_esquema(self):
        ejemplos = cargas_de_ejemplo()
        self.assertTrue(ejemplos, f"{CONTRATOS / 'ejemplos'} no tiene ningún cargas_*.json")
        for fichero, cargas in ejemplos.items():
            with self.subTest(ejemplo=fichero):
                self.assertEqual([], [describir(e) for e in errores(esquema_cargas(), cargas)])

    def test_en_cada_ejemplo_el_corte_de_la_salida_lleva_el_par_de_su_junta_en_la_peor_postura(self):
        for fichero, cargas in cargas_de_ejemplo().items():
            juntas = {j["id"]: j for j in cargas["juntas"]}
            for caso in cargas["casos"]:
                if caso["tipo"] != "mantenida":
                    continue
                j = juntas[caso["junta"]]
                par = next(p["par_nm"] for p in j["par_por_angulo"] if p["angulo_grados"] == caso["postura"][j["id"]])
                self.assertAlmostEqual(abs(par), j["par_max_nm"], delta=1e-9)
                [corte] = [c for c in caso["cortes"] if c["junta"] == j["id"]]
                with self.subTest(ejemplo=fichero, caso=caso["id"]):
                    self.assertAlmostEqual(corte["momento_eje_nm"], par, delta=1e-6)

    def test_un_fichero_de_cargas_mutado_se_rechaza(self):
        base = next(iter(cargas_de_ejemplo().values()))

        def mutado(f):
            x = copy.deepcopy(base)
            f(x)
            return x
        casos = {
            "fuerza de dos componentes": lambda x: x["casos"][0]["cortes"][0].update(fuerza_n=[0, 1]),
            "tipo de caso inventado": lambda x: x["casos"][0].update(tipo="eterna"),
            "uso sin sin_declarar": lambda x: x["uso"].pop("sin_declarar"),
            "campo sin declarar": lambda x: x.update(extra=1),
            "otro formato": lambda x: x.update(formato="talos-cargas/2"),
            "huella corta": lambda x: x["conjunto"].update(sha256="abc"),
            "parte inventada": lambda x: x["casos"][0]["cortes"][0]["interfaces"][0].update(parte="eje"),
        }
        for nombre, f in casos.items():
            with self.subTest(mutacion=nombre):
                self.assertTrue(errores(esquema_cargas(), mutado(f)), f"se acepta: {nombre}")


class ContratoDelConjunto(unittest.TestCase):
    def assertSeRechazaEn(self, conjunto, validador, ruta, palabra=None):
        """Rechazado, y todos los errores son el esperado: mismo validador, en la ruta mutada y, si se pide, la palabra
        en el mensaje."""
        encontrados = errores(esquema_conjunto(), conjunto)
        self.assertTrue(encontrados, "el conjunto se acepta y debería rechazarse")
        ajenos = [describir(e) for e in encontrados
                  if not (e.validator == validador and list(e.absolute_path) == ruta
                          and (palabra is None or palabra in e.message))]
        self.assertEqual([], ajenos, f"se rechaza por otro motivo que {validador} en {ruta or '(raíz)'}")

    def test_el_esquema_del_conjunto_es_json_schema_2020_12_bien_formado(self):
        esquema = esquema_conjunto()
        self.assertEqual(esquema.get("$schema"), DRAFT_2020_12, "conjunto.schema.json no declara JSON Schema 2020-12")
        Draft202012Validator.check_schema(esquema)

    def test_cada_conjunto_de_ejemplo_cumple_el_esquema(self):
        ejemplos = conjuntos_de_ejemplo()
        self.assertTrue(ejemplos, f"{CONTRATOS / 'ejemplos'} no tiene ningún conjunto_*.json")
        esquema = esquema_conjunto()
        for fichero, conjunto in ejemplos.items():
            with self.subTest(ejemplo=fichero):
                self.assertEqual([], [describir(e) for e in errores(esquema, conjunto)])

    def test_un_conjunto_mutado_se_rechaza_en_la_ruta_mutada(self):
        def sin(clave):
            return lambda c: c.pop(clave)

        def poner(ruta, valor):
            def mutar(c):
                nodo = c
                for paso in ruta[:-1]:
                    nodo = nodo[paso]
                nodo[ruta[-1]] = valor
            return mutar

        mutantes = {
            "ruta absoluta en un sólido": (
                poner(["piezas", 0, "solido"], "/ejemplo/base/piezas/muslo.step"), "pattern", ["piezas", 0, "solido"],
                None),
            "ruta con .. en un sólido": (
                poner(["piezas", 1, "solido"], "piezas/../../tibia.step"), "pattern", ["piezas", 1, "solido"], None),
            "campo sin declarar en una pieza": (
                poner(["piezas", 0, "masa_g"], 40), "additionalProperties", ["piezas", 0], "masa_g"),
            "limites_grados con un solo número": (
                poner(["juntas", 0, "limites_grados"], [90]), "minItems", ["juntas", 0, "limites_grados"], None),
            "unión que no es tornillo": (
                poner(["uniones", 0, "tipo"], "clip"), "enum", ["uniones", 0, "tipo"], "clip"),
            "posicion_mm con dos números": (
                poner(["piezas", 0, "colocacion", "posicion_mm"], [0, 0]), "minItems",
                ["piezas", 0, "colocacion", "posicion_mm"], None),
            "formato distinto": (
                poner(["formato"], "talos-conjunto/2"), "const", ["formato"], None),
            "identificador con mayúsculas": (
                poner(["piezas", 0, "id"], "Muslo"), "pattern", ["piezas", 0, "id"], "Muslo"),
            "une con un solo cuerpo": (
                poner(["uniones", 0, "une"], ["muslo"]), "minItems", ["uniones", 0, "une"], None),
            "recorrido_mm igual a 0": (
                poner(["montaje", 0, "recorrido_mm"], 0), "exclusiveMinimum", ["montaje", 0, "recorrido_mm"], None),
            "minimo_mm negativo": (
                poner(["holguras", 0, "minimo_mm"], -0.1), "minimum", ["holguras", 0, "minimo_mm"], None),
            "origen de holgura fuera de la lista": (
                poner(["holguras", 0, "origen"], "lo puso el agente"), "enum", ["holguras", 0, "origen"],
                "lo puso el agente"),
            "masa_g igual a 0 en una carga": (
                poner(["cargas", 0, "masa_g"], 0), "exclusiveMinimum", ["cargas", 0, "masa_g"], None),
            "sin piezas": (sin("piezas"), "required", [], "piezas"),
            "campo de primer nivel sin declarar": (
                poner(["conforme"], True), "additionalProperties", [], "conforme"),
        }
        rodilla = leer_json(CONTRATOS / "ejemplos" / "conjunto_rodilla.json")
        for nombre, (mutar, validador, ruta, palabra) in mutantes.items():
            with self.subTest(mutante=nombre):
                mutado = copy.deepcopy(rodilla)
                mutar(mutado)
                self.assertSeRechazaEn(mutado, validador, ruta, palabra)

    def test_en_cada_ejemplo_los_ids_de_piezas_y_componentes_no_se_repiten(self):
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            with self.subTest(ejemplo=fichero):
                cuerpos = ids_de(conjunto, "piezas") + ids_de(conjunto, "componentes")
                self.assertEqual([], sorted({i for i in cuerpos if cuerpos.count(i) > 1}), "cuerpos repetidos")

    def test_en_cada_ejemplo_todo_cuerpo_nombrado_existe(self):
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            cuerpos = set(ids_de(conjunto, "piezas") + ids_de(conjunto, "componentes"))
            componentes = set(ids_de(conjunto, "componentes"))
            nombrados = [("base", conjunto["base"])] if "base" in conjunto else []
            for i, union in enumerate(conjunto.get("uniones", [])):
                nombrados += [(f"uniones[{i}].une", cuerpo) for cuerpo in union["une"]]
            for i, junta in enumerate(conjunto.get("juntas", [])):
                nombrados += [(f"juntas[{i}].{clave}", junta[clave]) for clave in ("padre", "hijo", "actuador")
                              if clave in junta]
            for i, holgura in enumerate(conjunto.get("holguras", [])):
                nombrados += [(f"holguras[{i}].entre", cuerpo) for cuerpo in holgura["entre"]]
            for i, carga in enumerate(conjunto.get("cargas", [])):
                nombrados.append((f"cargas[{i}].en", carga["en"]))
            with self.subTest(ejemplo=fichero):
                self.assertTrue(nombrados, "el ejemplo no nombra ningún cuerpo")
                self.assertEqual([], [f"{donde}={id_}" for donde, id_ in nombrados if id_ not in cuerpos],
                                 "ids que no son pieza ni componente")
                actuadores = [junta["actuador"] for junta in conjunto.get("juntas", []) if "actuador" in junta]
                self.assertEqual([], [a for a in actuadores if a not in componentes], "actuadores que no son componente")

    def test_en_cada_ejemplo_el_montaje_mueve_cuerpos_o_uniones_y_los_pone_todos(self):
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            with self.subTest(ejemplo=fichero):
                cuerpos = ids_de(conjunto, "piezas") + ids_de(conjunto, "componentes")
                uniones = ids_de(conjunto, "uniones")
                movidos = [id_ for paso in conjunto.get("montaje", []) for id_ in paso["mueve"]]
                self.assertEqual([], [m for m in movidos if m not in set(cuerpos) | set(uniones)],
                                 "el montaje mueve algo que no es cuerpo ni unión")
                sin_paso = [id_ for id_ in cuerpos + uniones if id_ not in movidos and id_ != conjunto.get("base")]
                self.assertEqual([], sin_paso, "cuerpos o uniones que no entran en ningún paso de montaje")

    def test_las_rutas_del_conjunto_usan_el_patron_de_las_entradas_de_la_peticion(self):
        conjunto = esquema_conjunto()
        peticion = leer_json(CONTRATOS / "nucleo" / "peticion.schema.json")
        de_la_peticion = peticion["properties"]["entradas"]["items"]["properties"]["ruta"]["pattern"]
        for definicion, campo in (("pieza", "solido"), ("componente", "ficha")):
            with self.subTest(campo=f"{definicion}.{campo}"):
                ruta = resolver_ref(conjunto, conjunto["$defs"][definicion]["properties"][campo])
                self.assertEqual(de_la_peticion, ruta.get("pattern"))


# Lo que se admite entre la ficha y sus propias cuentas (posiciones sobre una superficie, caja, ejes), en mm.
TOL_MM = 0.01
# Cuánto se avanza por el eje de una fijación, en mm, para mirar a qué lado de la superficie queda.
PASO_EJE_MM = 0.1


def esquema_ficha():
    return leer_json(CONTRATOS / "ficha.schema.json")


def fichas():
    """{nombre del fichero sin extensión: ficha} de fichas/*.json (o de TALOS_FICHAS)."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted(FICHAS.glob("*.json"))}


def ficha_nombrada(ruta):
    """La ficha que nombra un conjunto (ruta relativa a la raíz del repo); las de fichas/ se leen de FICHAS."""
    camino = RAIZ / ruta
    try:
        return leer_json(FICHAS / camino.relative_to(RAIZ / "fichas"))
    except ValueError:
        return leer_json(camino)


def hojas(error):
    """Los errores que explican un `oneOf`/`anyOf`: los de las ramas que son del dato, no las de otro `tipo` de forma
    (`const` en `tipo`) ni las de otro tipo JSON (`type` en el propio dato). Si ninguna rama es del dato, el error
    mismo."""
    if error.validator not in ("oneOf", "anyOf") or not error.context:
        return [error]
    ramas = {}
    for e in error.context:
        ramas.setdefault(e.relative_schema_path[0], []).append(e)
    del_dato = [rama for rama in ramas.values()
                if not any((e.validator == "const" and list(e.relative_path) == ["tipo"])
                           or (e.validator == "type" and not e.relative_path) for e in rama)]
    return [h for rama in del_dato for e in rama for h in hojas(e)] or [error]


def resta(a, b):
    return [x - y for x, y in zip(a, b)]


def suma(a, b):
    return [x + y for x, y in zip(a, b)]


def por(a, k):
    return [x * k for x in a]


def escalar(a, b):
    return sum(x * y for x, y in zip(a, b))


def cruz(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def norma(a):
    return math.sqrt(escalar(a, a))


def unitario(a):
    return por(a, 1 / norma(a))


def girar(v, eje, grados):
    """`v` girado `grados` alrededor de `eje` por el origen (Rodrigues, mano derecha)."""
    k, t = unitario(eje), math.radians(grados)
    return suma(suma(por(v, math.cos(t)), por(cruz(k, v), math.sin(t))), por(k, escalar(k, v) * (1 - math.cos(t))))


def girar_con(v, colocacion, sentido=1):
    giro = colocacion.get("giro")
    return girar(v, giro["eje"], sentido * giro["grados"]) if giro else list(v)


def al_conjunto(p, colocacion):
    """Un punto del cuerpo en el sistema del conjunto: primero el giro alrededor del origen del cuerpo, después el
    traslado (conjunto.schema.json, `colocacion`)."""
    return suma(girar_con(p, colocacion), colocacion["posicion_mm"])


def al_cuerpo(p, colocacion):
    """Un punto del conjunto en el sistema del cuerpo colocado con `colocacion`."""
    return girar_con(resta(p, colocacion["posicion_mm"]), colocacion, -1)


def caja_de_forma(forma):
    """(mínimo, máximo) de la caja alineada con los ejes que envuelve la forma."""
    if forma["tipo"] == "caja":
        return list(forma["min"]), list(forma["max"])
    a = unitario(forma["eje"])
    bases = (forma["centro"], suma(forma["centro"], por(a, forma["largo"])))
    sale = [forma["radio"] * math.sqrt(max(0.0, 1 - c * c)) for c in a]
    return ([min(b[i] for b in bases) - sale[i] for i in range(3)],
            [max(b[i] for b in bases) + sale[i] for i in range(3)])


def caja_de_formas(formas):
    cajas = [caja_de_forma(forma) for forma in formas]
    return [min(c[0][i] for c in cajas) for i in range(3)], [max(c[1][i] for c in cajas) for i in range(3)]


def en_el_cilindro(p, forma):
    """(t, r): cuánto avanza `p` por el eje del cilindro desde `centro` y a qué distancia queda del eje."""
    a = unitario(forma["eje"])
    d = resta(p, forma["centro"])
    t = escalar(d, a)
    return t, norma(resta(d, por(a, t)))


def distancia_a_la_superficie(p, forma):
    """Distancia de `p` a la superficie de la forma, esté dentro o fuera."""
    if forma["tipo"] == "caja":
        lo, hi = forma["min"], forma["max"]
        if all(l <= x <= h for x, l, h in zip(p, lo, hi)):
            return min(min(x - l, h - x) for x, l, h in zip(p, lo, hi))
        return norma([max(l - x, 0, x - h) for x, l, h in zip(p, lo, hi)])
    t, r = en_el_cilindro(p, forma)
    largo, radio = forma["largo"], forma["radio"]
    if 0 <= t <= largo and r <= radio:
        return min(t, largo - t, radio - r)
    return math.hypot(max(r - radio, 0), max(-t, 0, t - largo))


def dentro_de(p, forma):
    """`p` está dentro de la forma, no en su superficie."""
    if forma["tipo"] == "caja":
        return all(l < x < h for x, l, h in zip(p, forma["min"], forma["max"]))
    t, r = en_el_cilindro(p, forma)
    return 0 < t < forma["largo"] and r < forma["radio"]


def centro_de_forma(forma):
    if forma["tipo"] == "caja":
        return por(suma(forma["min"], forma["max"]), 0.5)
    return suma(forma["centro"], por(unitario(forma["eje"]), forma["largo"] / 2))


def distancia_a_la_recta(p, punto, direccion):
    return norma(cruz(resta(p, punto), unitario(direccion)))


def formas_de(ficha, *partes):
    return [forma for forma in ficha["formas"] if forma["parte"] in partes]


def citas(valor, donde=""):
    """(dónde, estado, fuente) de cada objeto con `fuente` dentro de `valor` (datos y formas)."""
    encontradas = []
    if isinstance(valor, dict):
        if isinstance(valor.get("fuente"), str):
            encontradas.append((donde or "(raíz)", valor.get("estado"), valor["fuente"]))
        for clave, hijo in valor.items():
            encontradas.extend(citas(hijo, f"{donde}/{clave}"))
    elif isinstance(valor, list):
        for i, hijo in enumerate(valor):
            encontradas.extend(citas(hijo, f"{donde}/{i}"))
    return encontradas


def repetidos(valores):
    return sorted({v for v in valores if valores.count(v) > 1})


class ContratoDeLaFicha(unittest.TestCase):
    def assertSeRechazaEn(self, ficha, validador, ruta, palabra=None):
        """Rechazada, y todos los errores (los de dentro de un `oneOf`/`anyOf`, por su rama) son el esperado: mismo
        validador, en la ruta mutada y, si se pide, la palabra en el mensaje."""
        encontrados = [hoja for error in errores(esquema_ficha(), ficha) for hoja in hojas(error)]
        self.assertTrue(encontrados, "la ficha se acepta y debería rechazarse")
        ajenos = [describir(e) for e in encontrados
                  if not (e.validator == validador and list(e.absolute_path) == ruta
                          and (palabra is None or palabra in e.message))]
        self.assertEqual([], ajenos, f"se rechaza por otro motivo que {validador} en {ruta or '(raíz)'}")

    def test_el_esquema_de_la_ficha_es_json_schema_2020_12_bien_formado(self):
        esquema = esquema_ficha()
        self.assertEqual(esquema.get("$schema"), DRAFT_2020_12, "ficha.schema.json no declara JSON Schema 2020-12")
        Draft202012Validator.check_schema(esquema)

    def test_hay_al_menos_una_ficha_y_cada_una_cumple_el_esquema(self):
        todas = fichas()
        self.assertTrue(todas, f"{FICHAS} no tiene ninguna ficha *.json")
        esquema = esquema_ficha()
        for fichero, ficha in todas.items():
            with self.subTest(ficha=fichero):
                self.assertEqual([], [describir(e) for e in errores(esquema, ficha)])

    def test_una_ficha_mutada_se_rechaza_en_el_campo_mutado(self):
        def ir(ficha, ruta):
            nodo = ficha
            for paso in ruta:
                nodo = nodo[paso]
            return nodo

        def poner(ruta, valor):
            return lambda f: ir(f, ruta[:-1]).__setitem__(ruta[-1], valor)

        def quitar(ruta):
            return lambda f: ir(f, ruta[:-1]).pop(ruta[-1], None)

        def y(*mutaciones):
            return lambda f: [m(f) for m in mutaciones]

        # Un dato de cada clase: número, punto y texto.
        datos = {"masa_g": ["masa_g"], "posicion_mm": ["fijaciones", 0, "posicion_mm"],
                 "material_carcasa": ["material_carcasa"]}
        mutantes = {}
        for nombre, ruta in datos.items():
            mutantes.update({
                f"{nombre} fuente sin fuente": (quitar(ruta + ["fuente"]), "required", ruta, "fuente"),
                f"{nombre} fuente con valor null": (poner(ruta + ["valor"], None), "not", ruta + ["valor"], None),
                **{f"{nombre} {estado} con valor": (poner(ruta + ["estado"], estado), "type", ruta + ["valor"], None)
                   for estado in ("sin_leer", "no_publicado")},
                **{f"{nombre} {estado} sin nota": (y(poner(ruta + ["estado"], estado), quitar(ruta + ["nota"])),
                                                   "required", ruta, "nota") for estado in ("medido", "supuesto")},
                f"{nombre} estado inventado": (poner(ruta + ["estado"], "leido_en_un_foro"), "enum", ruta + ["estado"],
                                               "leido_en_un_foro"),
            })
        for url in ("http://emanual.robotis.com/docs/en/dxl/x/xl330-m288/", "emanual.robotis.com", "ftp://x", ""):
            mutantes[f"url {url!r}"] = (poner(["fuentes", 0, "url"], url), "pattern", ["fuentes", 0, "url"], None)
        for leida in ("ayer", "28-11-2026", "2026-11-28T10:00", "2026/11/28", "2026-13-45", "2026-02-30"):
            mutantes[f"leida {leida!r}"] = (poner(["fuentes", 0, "leida"], leida), "pattern", ["fuentes", 0, "leida"],
                                            None)
        for huella in ("0" * 63, "A" * 64, "g" * 64, "0" * 65):
            mutantes[f"sha256 {huella[:3]}…×{len(huella)}"] = (poner(["fuentes", 0, "sha256"], huella), "pattern",
                                                              ["fuentes", 0, "sha256"], None)
        mutantes.update({
            "tipo actuador sin actuador": (quitar(["actuador"]), "required", [], "actuador"),
            "sin formas": (quitar(["formas"]), "required", [], "formas"),
            "formas vacía": (poner(["formas"], []), "minItems", ["formas"], None),
            "caja con radio": (poner(["formas", 0, "radio"], 8), "additionalProperties", ["formas", 0], "radio"),
            "cilindro sin largo": (quitar(["formas", 1, "largo"]), "required", ["formas", 1], "largo"),
            "radio 0": (poner(["formas", 1, "radio"], 0), "exclusiveMinimum", ["formas", 1, "radio"], None),
            "parte inventada": (poner(["formas", 0, "parte"], "tapa"), "enum", ["formas", 0, "parte"], "tapa"),
            "fijación con en inventado": (poner(["fijaciones", 0, "en"], "tapa"), "enum", ["fijaciones", 0, "en"],
                                          "tapa"),
            "rosca con tipo inventado": (poner(["fijaciones", 0, "rosca", "tipo"], "remache"), "enum",
                                         ["fijaciones", 0, "rosca", "tipo"], "remache"),
            "posición con dos números": (poner(["fijaciones", 0, "posicion_mm", "valor"], [8, 7.5]), "minItems",
                                         ["fijaciones", 0, "posicion_mm", "valor"], None),
            "par_bloqueo vacío": (poner(["actuador", "par_bloqueo"], []), "minItems", ["actuador", "par_bloqueo"],
                                  None),
            "tensión 0 en el par de bloqueo": (poner(["actuador", "par_bloqueo", 0, "tension_v"], 0),
                                               "exclusiveMinimum", ["actuador", "par_bloqueo", 0, "tension_v"], None),
            "tensión 0 en la velocidad sin carga": (
                poner(["actuador", "velocidad_sin_carga", 0, "tension_v"], 0), "exclusiveMinimum",
                ["actuador", "velocidad_sin_carga", 0, "tension_v"], None),
            "dinamica a medias": (quitar(["actuador", "dinamica", "kt_nm_a"]), "required", ["actuador", "dinamica"],
                                  "kt_nm_a"),
            "dinamica sin un valor": (y(poner(["actuador", "dinamica", "kt_nm_a", "valor"], None),
                                        poner(["actuador", "dinamica", "kt_nm_a", "estado"], "no_publicado")), "type",
                                      ["actuador", "dinamica", "kt_nm_a", "valor"], None),
            "dinamica con un rozamiento negativo": (
                poner(["actuador", "dinamica", "rozamiento_seco_nm", "valor"], -0.01), "exclusiveMinimum",
                ["actuador", "dinamica", "rozamiento_seco_nm", "valor"], None),
            "dinamica con un campo sin declarar": (poner(["actuador", "dinamica", "damping"], 1), "additionalProperties",
                                                   ["actuador", "dinamica"], "damping"),
            "campo de primer nivel sin declarar": (poner(["conforme"], True), "additionalProperties", [], "conforme"),
        })
        xl330 = leer_json(FICHAS / "xl330-m288-t.json")
        self.assertEqual([], [describir(e) for e in errores(esquema_ficha(), xl330)], "la ficha de partida no vale")
        for nombre, (mutar, validador, ruta, palabra) in mutantes.items():
            with self.subTest(mutante=nombre):
                mutada = copy.deepcopy(xl330)
                mutar(mutada)
                self.assertNotEqual(xl330, mutada, "la mutación no cambió nada")
                self.assertSeRechazaEn(mutada, validador, ruta, palabra)

    def test_en_cada_ficha_los_ids_de_fuentes_y_de_fijaciones_no_se_repiten(self):
        for fichero, ficha in fichas().items():
            for clave in ("fuentes", "fijaciones"):
                with self.subTest(ficha=fichero, lista=clave):
                    self.assertEqual([], repetidos(ids_de(ficha, clave)), "ids repetidos")

    def test_en_cada_ficha_toda_fuente_citada_esta_en_fuentes(self):
        for fichero, ficha in fichas().items():
            with self.subTest(ficha=fichero):
                listadas = set(ids_de(ficha, "fuentes"))
                todas = citas({clave: valor for clave, valor in ficha.items() if clave != "fuentes"})
                self.assertTrue(todas, "la ficha no cita ninguna fuente")
                self.assertEqual([], [f"{donde}: {fuente}" for donde, _, fuente in todas if fuente not in listadas])

    def test_ningun_dato_en_estado_fuente_cita_una_fuente_sin_leer(self):
        for fichero, ficha in fichas().items():
            with self.subTest(ficha=fichero):
                sin_leer = {f["id"] for f in ficha["fuentes"] if f.get("leida") is None}
                todas = citas({clave: valor for clave, valor in ficha.items() if clave != "fuentes"})
                self.assertEqual([], [f"{donde}: {fuente}" for donde, estado, fuente in todas
                                      if estado == "fuente" and fuente in sin_leer])

    def test_toda_fuente_de_la_que_sale_un_dato_lleva_su_huella(self):
        # D-365: `fuente` admite lo que mide y publica un tercero, y entonces la huella es lo que dice qué se leyó
        for fichero, ficha in fichas().items():
            with self.subTest(ficha=fichero):
                sin_huella = {f["id"] for f in ficha["fuentes"] if "sha256" not in f}
                todas = citas({clave: valor for clave, valor in ficha.items() if clave != "fuentes"})
                self.assertEqual([], [f"{donde}: {fuente}" for donde, estado, fuente in todas
                                      if estado == "fuente" and fuente in sin_huella])

    def test_la_dinamica_es_optativa(self):
        ficha = leer_json(FICHAS / "xl330-m288-t.json")
        del ficha["actuador"]["dinamica"]
        self.assertEqual([], [describir(e) for e in errores(esquema_ficha(), ficha)])

    def test_las_formas_del_cuerpo_y_la_salida_miden_la_caja_de_la_ficha(self):
        for fichero, ficha in fichas().items():
            with self.subTest(ficha=fichero):
                formas = formas_de(ficha, "cuerpo", "salida")
                self.assertTrue(formas, "sin formas de cuerpo ni de salida")
                minimo, maximo = caja_de_formas(formas)
                for i, eje in enumerate("xyz"):
                    dicho = ficha["caja_mm"][eje]["valor"]
                    if dicho is not None:
                        self.assertAlmostEqual(maximo[i] - minimo[i], dicho, delta=TOL_MM,
                                               msg=f"caja_mm.{eje} frente a las formas ({minimo[i]} a {maximo[i]})")

    def test_cada_fijacion_esta_sobre_la_superficie_de_una_forma_de_su_parte(self):
        for fichero, ficha in fichas().items():
            for fijacion in ficha["fijaciones"]:
                p = fijacion["posicion_mm"]["valor"]
                if p is None:
                    continue
                with self.subTest(ficha=fichero, fijacion=fijacion["id"]):
                    formas = formas_de(ficha, fijacion["en"])
                    self.assertTrue(formas, f"la ficha no tiene formas de «{fijacion['en']}»")
                    distancia = min(distancia_a_la_superficie(p, forma) for forma in formas)
                    self.assertLess(distancia, TOL_MM, f"{p} queda a {distancia:.4g} mm de las formas de "
                                                       f"«{fijacion['en']}»")

    def test_el_eje_de_cada_fijacion_es_unitario_y_entra_en_el_componente(self):
        for fichero, ficha in fichas().items():
            for fijacion in ficha["fijaciones"]:
                p, eje = fijacion["posicion_mm"]["valor"], fijacion["eje"]
                with self.subTest(ficha=fichero, fijacion=fijacion["id"]):
                    self.assertAlmostEqual(norma(eje), 1.0, delta=1e-9, msg=f"eje {eje} no unitario")
                    if p is None:
                        continue
                    delante, detras = suma(p, por(eje, PASO_EJE_MM)), resta(p, por(eje, PASO_EJE_MM))
                    self.assertTrue(any(dentro_de(delante, f) for f in formas_de(ficha, fijacion["en"])),
                                    f"a {PASO_EJE_MM} mm por el eje, {delante} no está dentro de «{fijacion['en']}»")
                    self.assertFalse(any(dentro_de(detras, f) for f in ficha["formas"]),
                                     f"a {PASO_EJE_MM} mm contra el eje, {detras} sigue dentro del componente")

    def test_el_eje_del_actuador_pasa_por_el_centro_de_las_formas_de_salida(self):
        for fichero, ficha in fichas().items():
            if "actuador" not in ficha:
                continue
            with self.subTest(ficha=fichero):
                eje = ficha["actuador"]["eje"]
                punto = eje["punto_mm"]["valor"]
                self.assertIsNotNone(punto, "el actuador no dice por dónde pasa su eje")
                salida = formas_de(ficha, "salida")
                self.assertTrue(salida, "un actuador sin formas de salida")
                for forma in salida:
                    centro = centro_de_forma(forma)
                    self.assertLess(distancia_a_la_recta(centro, punto, eje["direccion"]), TOL_MM,
                                    f"el eje no pasa por el centro {centro} de una forma de salida")

    def uniones_con_fijacion(self):
        """(ejemplo, unión, componente o None) de cada unión con `fijacion` de los conjunto_*.json: el componente es
        el último de `une` (de la cabeza a la rosca), donde rosca el tornillo."""
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            componentes = {c["id"]: c for c in conjunto.get("componentes", [])}
            for union in conjunto.get("uniones", []):
                if "fijacion" in union:
                    yield fichero, union, componentes.get(union["une"][-1])

    def test_la_fijacion_de_cada_union_esta_en_la_ficha_de_su_componente(self):
        vistas = 0
        for fichero, union, componente in self.uniones_con_fijacion():
            with self.subTest(ejemplo=fichero, union=union["id"]):
                vistas += 1
                self.assertIsNotNone(componente, f"la unión rosca en «{union['une'][-1]}», que no es un componente")
                self.assertIn(union["fijacion"], ids_de(ficha_nombrada(componente["ficha"]), "fijaciones"))
        self.assertTrue(vistas, "ningún conjunto de ejemplo tiene una unión con fijación")

    def test_cada_union_queda_en_la_recta_de_su_fijacion_por_fuera_y_con_su_eje(self):
        for fichero, union, componente in self.uniones_con_fijacion():
            with self.subTest(ejemplo=fichero, union=union["id"]):
                self.assertIsNotNone(componente)
                fijaciones = {f["id"]: f for f in ficha_nombrada(componente["ficha"])["fijaciones"]}
                fijacion = fijaciones[union["fijacion"]]
                f, eje = fijacion["posicion_mm"]["valor"], unitario(fijacion["eje"])
                self.assertIsNotNone(f, "la fijación no tiene posición")
                cabeza = al_cuerpo(union["posicion_mm"], componente["colocacion"])
                self.assertLess(distancia_a_la_recta(cabeza, f, eje), TOL_MM,
                                f"bajo la cabeza, {cabeza} en el componente, fuera de la recta de {f} por {eje}")
                self.assertLess(escalar(resta(cabeza, f), eje), -TOL_MM,
                                f"bajo la cabeza, {cabeza}, no queda por fuera de la fijación {f}")
                entra = unitario(girar_con(union["eje"], componente["colocacion"], -1))
                self.assertLess(norma(resta(entra, eje)), TOL_MM, f"eje de la unión {entra} frente a {eje}")

    def test_el_eje_de_cada_junta_con_actuador_es_el_de_su_ficha(self):
        vistas = 0
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            componentes = {c["id"]: c for c in conjunto.get("componentes", [])}
            for junta in conjunto.get("juntas", []):
                if "actuador" not in junta:
                    continue
                with self.subTest(ejemplo=fichero, junta=junta["id"]):
                    vistas += 1
                    componente = componentes[junta["actuador"]]
                    eje = ficha_nombrada(componente["ficha"])["actuador"]["eje"]
                    self.assertIsNotNone(eje["punto_mm"]["valor"], "el actuador no dice por dónde pasa su eje")
                    punto = al_conjunto(eje["punto_mm"]["valor"], componente["colocacion"])
                    direccion = unitario(girar_con(eje["direccion"], componente["colocacion"]))
                    self.assertLess(norma(resta(direccion, unitario(junta["eje"]["direccion"]))), TOL_MM,
                                    f"dirección de la junta frente a la del actuador ({direccion})")
                    self.assertLess(distancia_a_la_recta(punto, junta["eje"]["punto_mm"], junta["eje"]["direccion"]),
                                    TOL_MM, f"el eje del actuador pasa por {punto}, fuera del eje de la junta")
        self.assertTrue(vistas, "ningún conjunto de ejemplo tiene una junta con actuador")


if __name__ == "__main__":
    unittest.main()
