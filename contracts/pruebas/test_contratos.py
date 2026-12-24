"""Pruebas de los contratos de TALOS (contracts/).

Valen para cualquier orden de contracts/commands/ y cualquier tabla de contracts/cases/: los ficheros se descubren,
no se nombran. Por defecto miran la carpeta contracts/ del repo; con TALOS_CONTRACTS=<carpeta> miran otra (así se
hace la prueba de mutación sobre una copia). Las fichas de componentes, lo mismo: datasheets/ del repo o TALOS_DATASHEETS.

    python3 -m pip install -r contracts/pruebas/requisitos.txt
    python3 -m unittest discover -s contracts/pruebas -v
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
        "Falta la biblioteca jsonschema: las pruebas de contracts/ no se saltan sin ella. "
        "Instálala con: python3 -m pip install -r contracts/pruebas/requisitos.txt"
    ) from error

RAIZ = Path(__file__).resolve().parents[2]
ARQUITECTURA = RAIZ / "docs" / "arquitectura.md"
CONTRATOS = Path(os.environ.get("TALOS_CONTRACTS") or RAIZ / "contracts").resolve()
FICHAS = Path(os.environ.get("TALOS_DATASHEETS") or RAIZ / "datasheets").resolve()
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
VEREDICTOS_SIN_RESPUESTA = ("rejected", "not_evaluable")
CLAVES_DE_CASO = ("id", "what_it_tests", "test_part", "request", "expected")
REFERENCIAS_ENTRE_CASOS = ("id_other_than",)
# Un error sin trabajo sale con 3 (D-022; contracts/README.md, «Formato de una tabla de casos»).
SALIDA_ERROR = 3
CLAVES_DE_UN_CASO_DE_ERROR = {"error", "exit_code"}


def setUpModule():
    if not CONTRATOS.is_dir():
        raise RuntimeError(f"No existe la carpeta de contratos {CONTRATOS} (TALOS_CONTRACTS o contracts/ del repo)")


def leer_json(ruta):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AssertionError(f"{ruta}: no se puede leer como JSON: {error}") from error


def esquema_recibo():
    return leer_json(CONTRATOS / "receipt.schema.json")


def esquema_orden():
    return leer_json(CONTRATOS / "command.schema.json")


def ordenes():
    """{nombre del fichero sin extensión: declaración} de contracts/commands/."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted((CONTRATOS / "commands").glob("*.json"))}


def tablas():
    """{nombre del fichero sin extensión: tabla} de contracts/cases/."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted((CONTRATOS / "cases").glob("*.json"))}


def declaracion_por_nombre():
    return {declaracion.get("name"): declaracion for declaracion in ordenes().values()}


def codigos_del_nucleo():
    """Los códigos de contracts/core/codes.json (los de error y los de los recibos del núcleo)."""
    return leer_json(CONTRATOS / "core" / "codes.json")["codes"]


def lugares_con_x_papel(valor, donde):
    """Dónde aparece la clave `x-role` (o `x-receipt-of`, que va con ella) dentro de `valor` (rutas tipo
    «entrada/$defs/f»)."""
    lugares = []
    if isinstance(valor, dict):
        for clave, hijo in valor.items():
            if clave in ("x-role", "x-receipt-of"):
                lugares.append(donde)
            else:
                lugares.extend(lugares_con_x_papel(hijo, f"{donde}/{clave}"))
    elif isinstance(valor, list):
        for i, hijo in enumerate(valor):
            lugares.extend(lugares_con_x_papel(hijo, f"{donde}/{i}"))
    return lugares


def incumplimientos_d032(entrada):
    """Por qué la `entrada` de una declaración no cumple D-032 (lista vacía = cumple): objeto cerrado, y `x-role` solo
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
        dentro = lugares_con_x_papel({k: v for k, v in esquema.items() if k not in ("x-role", "x-receipt-of")},
                                     f"input/properties/{campo}")
        if dentro:
            motivos.append(f"x-role dentro de un campo: {', '.join(dentro)}")
        if "x-role" not in esquema:
            if "x-receipt-of" in esquema:
                motivos.append(f"x-receipt-of en «{campo}», que no tiene x-role")
            continue
        items = esquema.get("items")
        ruta = esquema.get("type") == "string" or (
            esquema.get("type") == "array" and isinstance(items, dict) and items.get("type") == "string")
        if not ruta:
            motivos.append(f"x-role en «{campo}», que no es una ruta (string) ni una lista de rutas (array de string)")
        if "$ref" in esquema:
            motivos.append(f"$ref en «{campo}», que tiene x-role")
    fuera = lugares_con_x_papel({k: v for k, v in entrada.items() if k != "properties"}, "input")
    if fuera:
        motivos.append(f"x-role fuera de properties.<campo>: {', '.join(fuera)}")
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
    return valor_minimo(declaracion["input"], f"{declaracion.get('name')}.input")


class EsquemasComunes(unittest.TestCase):
    def test_recibo_y_orden_son_json_schema_2020_12_bien_formados(self):
        for nombre, esquema in (("receipt.schema.json", esquema_recibo()), ("command.schema.json", esquema_orden())):
            with self.subTest(esquema=nombre):
                self.assertEqual(esquema.get("$schema"), DRAFT_2020_12, f"{nombre} no declara JSON Schema 2020-12")
                Draft202012Validator.check_schema(esquema)

    def test_la_tabla_de_salidas_de_arquitectura_cubre_exactamente_los_veredictos(self):
        tabla = salidas_de_arquitectura()
        del_recibo = set(esquema_recibo()["properties"]["verdict"]["enum"])
        de_la_orden = set(esquema_orden()["properties"]["codes"]["items"]["properties"]["verdict"]["enum"])
        self.assertEqual(set(tabla), del_recibo, "docs/arquitectura.md §4 frente a receipt.schema.json")
        self.assertEqual(set(tabla), de_la_orden, "docs/arquitectura.md §4 frente a command.schema.json")


class DeclaracionesDeOrden(unittest.TestCase):
    def test_hay_al_menos_una_orden_declarada(self):
        self.assertTrue(ordenes(), f"{CONTRATOS / 'commands'} no tiene ninguna declaración")

    def test_cada_orden_cumple_orden_schema(self):
        esquema = esquema_orden()
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                self.assertEqual([], [describir(e) for e in errores(esquema, declaracion)])

    def test_entrada_y_datos_de_cada_orden_son_esquemas_bien_formados(self):
        for fichero, declaracion in ordenes().items():
            for campo in ("input", "data"):
                with self.subTest(orden=fichero, campo=campo):
                    Draft202012Validator.check_schema(declaracion[campo])

    def test_ningun_codigo_se_repite_en_una_orden(self):
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                codigos = [c["code"] for c in declaracion["codes"]]
                repetidos = sorted({c for c in codigos if codigos.count(c) > 1})
                self.assertEqual([], repetidos, "códigos repetidos")

    def test_todo_rechazado_o_no_evaluable_dice_que_si_funcionaria(self):
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                sin_remedio = [c["code"] for c in declaracion["codes"]
                               if c["verdict"] in VEREDICTOS_SIN_RESPUESTA and not c.get("what_would_work")]
                self.assertEqual([], sin_remedio, "códigos rejected/not_evaluable sin what_would_work")

    def test_el_nombre_del_fichero_es_el_nombre_de_la_orden(self):
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                self.assertEqual(fichero, declaracion.get("name"))

    def test_la_entrada_de_cada_orden_es_cerrada_y_x_papel_solo_va_en_campos_de_primer_nivel(self):
        for fichero, declaracion in ordenes().items():
            with self.subTest(orden=fichero):
                self.assertEqual([], incumplimientos_d032(declaracion["input"]), "D-032")

    def test_todo_campo_que_dice_ser_el_recibo_de_una_orden_lo_lleva_marcado_y_esa_orden_existe(self):
        """El núcleo solo coteja los campos con `x-receipt-of` (D-140): uno que lo dijera solo en su descripción entraría sin
        mirar."""
        nombres = {d["name"] for d in ordenes().values()}
        marcados = {}
        for fichero, declaracion in ordenes().items():
            for campo, esquema in declaracion["input"]["properties"].items():
                dice = promised_receipt(esquema.get("description", ""))
                with self.subTest(orden=fichero, campo=campo):
                    self.assertEqual(dice, esquema.get("x-receipt-of"))
                if "x-receipt-of" in esquema:
                    self.assertIn(esquema["x-receipt-of"], nombres)
                    marcados[f"{fichero}.{campo}"] = esquema["x-receipt-of"]
        self.assertEqual({"measure.print_receipt": "prints", "simulate.measure_receipts": "measure", "holds.measure_receipts": "measure",
                          "holds.print_receipts": "prints", "holds.simulate_receipt": "simulate"}, marcados)

    def test_a_field_that_promises_a_receipt_is_caught_in_either_word_order(self):
        for text, command in (("Receipt of `measure` of each part.", "measure"), ("The `measure` receipt of each part.", "measure"),
                              ("The `prints` receipts.", "prints"), ("Recibos de `measure`.", "measure"),
                              ("The loads file. The receipt of `simulate` says where.", None), ("Any receipt.", None)):
            with self.subTest(text):
                self.assertEqual(command, promised_receipt(text))

    def test_una_declaracion_mutada_contra_d032_se_rechaza_por_su_motivo(self):
        def con_defs(e):
            e.setdefault("$defs", {})["f"] = {"type": "string"}
        mutantes = {
            "additionalProperties true": (lambda e: e.update(additionalProperties=True), "additionalProperties no es"),
            "sin additionalProperties": (lambda e: e.pop("additionalProperties"), "additionalProperties no es"),
            "x-role en $defs por $ref": (
                lambda e: (e.setdefault("$defs", {}).update(f={"type": "string", "x-role": "mutante"}),
                           e["properties"].update(mutante={"$ref": "#/$defs/f"})), "fuera de properties"),
            "x-role en additionalProperties": (
                lambda e: e.update(additionalProperties={"type": "string", "x-role": "mutante"}), "fuera de properties"),
            "x-role en patternProperties": (
                lambda e: e.update(patternProperties={"^m_": {"type": "string", "x-role": "mutante"}}),
                "fuera de properties"),
            # R4 (revisión de A18): sin x-role, patternProperties también reabre la entrada.
            "patternProperties sin x-role": (
                lambda e: e.update(patternProperties={"^wait_s$": {"type": "number"}}), "patternProperties en entrada"),
            "patternProperties que lo abre todo": (
                lambda e: e.update(patternProperties={".*": {}}), "patternProperties en entrada"),
            "x-role en un combinador de la entrada": (
                lambda e: e.update(oneOf=[{"properties": {"mutante": {"type": "string", "x-role": "mutante"}}}]),
                "fuera de properties"),
            "x-role en items": (
                lambda e: e["properties"].update(mutante={"type": "array",
                                                          "items": {"type": "string", "x-role": "mutante"}}),
                "dentro de un campo"),
            "x-role en un campo anidado": (
                lambda e: e["properties"].update(mutante={"type": "object", "properties": {
                    "r": {"type": "string", "x-role": "mutante"}}}), "dentro de un campo"),
            "x-role en un entero": (
                lambda e: e["properties"].update(mutante={"type": "integer", "x-role": "mutante"}), "no es una ruta"),
            "x-role en un oneOf de campo": (
                lambda e: e["properties"].update(mutante={"oneOf": [{"type": "string"}], "x-role": "mutante"}),
                "no es una ruta"),
            "x-role con $ref": (
                lambda e: (con_defs(e), e["properties"].update(
                    mutante={"type": "string", "$ref": "#/$defs/f", "x-role": "mutante"})), "$ref en «mutante»"),
            "x-receipt-of sin x-role": (
                lambda e: e["properties"].update(mutante={"type": "string", "x-receipt-of": "measure"}),
                "que no tiene x-role"),
            "x-receipt-of en items": (
                lambda e: e["properties"].update(mutante={"type": "array", "x-role": "mutante",
                                                          "items": {"type": "string", "x-receipt-of": "measure"}}),
                "dentro de un campo"),
        }
        esquema = esquema_orden()
        for fichero, declaracion in ordenes().items():
            for nombre, (mutar, motivo) in mutantes.items():
                with self.subTest(orden=fichero, mutante=nombre):
                    mutada = copy.deepcopy(declaracion)
                    mutar(mutada["input"])
                    motivos = incumplimientos_d032(mutada["input"])
                    self.assertTrue(any(motivo in m for m in motivos), f"esperaba «{motivo}» en {motivos}")
                    if motivo.startswith(("additionalProperties", "patternProperties")):
                        self.assertTrue(errores(esquema, mutada), "command.schema.json no exige la entrada cerrada")


class ElCortoDeCadaOrden(unittest.TestCase):
    """`short` (D-098): qué sale del recibo cuando se enseña en corto. Que no esconde nada se mira con recibos de verdad
    (`core/talos-mcp/tests/comun/corto.rs`); aquí, que lo que nombra existe: un nombre mal escrito no hace nada y
    nadie lo vería."""

    def setUp(self):
        trabajadores = RAIZ / "workers" / "talos_trabajadores"
        self.codigo = "\n".join(p.read_text(encoding="utf-8") for p in sorted(trabajadores.rglob("*.py")))

    def literal(self, nombre):
        return f'"{nombre}"' in self.codigo

    def test_cada_orden_dice_que_umbrales_decidieron(self):
        for nombre, orden in declaracion_por_nombre().items():
            with self.subTest(nombre):
                self.assertTrue(orden.get("short", {}).get("thresholds"))

    def test_lo_que_nombra_umbrales_es_un_codigo_de_la_orden_o_un_texto_de_los_trabajadores(self):
        for nombre, orden in declaracion_por_nombre().items():
            codigos = {c["code"] for c in orden["codes"]}
            for cuando, umbrales in orden["short"]["thresholds"].items():
                with self.subTest(nombre, cuando=cuando):
                    self.assertTrue(cuando in codigos or self.literal(cuando))
                    # `holgura_*`: los que el trabajador nombra con algo del conjunto, f"holgura_{…}".
                    self.assertEqual([u for u in umbrales if not self.literal(u)
                                      and not (u.endswith("*") and f'f"{u[:-1]}{{' in self.codigo)], [])

    def test_ninguna_ruta_esta_dentro_de_otra(self):
        for nombre, orden in declaracion_por_nombre().items():
            rutas = sorted(orden["short"].get("to_detail", []) + list(orden["short"].get("rows", {})))
            with self.subTest(nombre):
                self.assertEqual([(a, b) for a in rutas for b in rutas if b.startswith(a + ".")], [])
                self.assertEqual(len(rutas), len(set(rutas)))


# Los argumentos opcionales que no mueven la vara (D-120), con su porqué. Los demás van en `corto.vara` de su declaración.
ES_LO_QUE_SE_COMPRUEBA = "es lo que se comprueba, no con qué vara"
SIN_VARA = {
    "prints": {"layers": "mira una parte: el recibo sale con completo false y nunca es «passes» ni «a mirar»"},
    "measure": {"mesh": ES_LO_QUE_SE_COMPRUEBA, "print_receipt": ES_LO_QUE_SE_COMPRUEBA},
    "fits": {"datasheets": ES_LO_QUE_SE_COMPRUEBA},
    "simulate": {"datasheets": ES_LO_QUE_SE_COMPRUEBA,
               **{a: "solo se transporta al fichero de cargas" for a in ("temperature_c", "holding_hours", "cycles")}},
    "holds": {"datasheets": ES_LO_QUE_SE_COMPRUEBA},
}
# Dónde está en el código de la orden cada valor de serie que es un número.
DE_SERIE = {
    ("measure", "mesh_tolerance_mm"): ("medir/recibo.py", "TOLERANCIA_MALLA"),
    ("simulate", "min_margin"): ("simula/recibo.py", "MARGEN_MINIMO"),
    ("simulate", "step_deg"): ("simula/recibo.py", "PASO_GRADOS"),
    ("holds", "min_safety_factor"): ("aguanta/operacion.py", "COEFICIENTE_MIN"),
    ("holds", "section_step_mm"): ("aguanta/operacion.py", "PASO_SECCION_MM"),
}


class LaVaraDeCadaOrden(unittest.TestCase):
    """D-120: lo que quien pide cambia de lo de serie, y mueve el veredicto, se tiene que ver en el corto y en `talos
    etapas`. Que se ve, con recibos de verdad, lo mira core/talos-mcp/tests/ (`comun/corto.rs` y las tablas de casos)."""

    def test_cada_argumento_opcional_mueve_la_vara_o_se_dice_por_que_no(self):
        for nombre, orden in declaracion_por_nombre().items():
            entrada = orden["input"]
            opcionales = set(entrada["properties"]) - set(entrada["required"])
            vara, sin = set(orden["short"].get("yardstick", {})), set(SIN_VARA.get(nombre, {}))
            with self.subTest(nombre):
                self.assertEqual((sorted(vara & sin), sorted(opcionales - vara - sin), sorted(sin - opcionales)),
                                 ([], [], []), "(en los dos sitios, en ninguno, ya no existe)")

    def test_el_valor_de_serie_es_el_del_codigo(self):
        vistos = set()
        for nombre, orden in declaracion_por_nombre().items():
            for argumento, vara in orden["short"].get("yardstick", {}).items():
                if isinstance(vara["default"], str):
                    continue
                with self.subTest(nombre, argumento=argumento):
                    fichero, constante = DE_SERIE[nombre, argumento]
                    codigo = (RAIZ / "workers" / "talos_trabajadores" / fichero).read_text(encoding="utf-8")
                    valor = re.search(rf"^{constante}\b[^=\n]*= *([0-9.]+)", codigo, flags=re.M)
                    self.assertTrue(valor, f"{fichero} ya no tiene {constante}")
                    self.assertEqual(float(valor.group(1)), vara["default"])
                    vistos.add((nombre, argumento))
        self.assertEqual(vistos, set(DE_SERIE))

    def test_cada_argumento_que_mueve_la_vara_tiene_un_caso_que_lo_pide_y_llega_a_un_resultado(self):
        pedidos = {}
        for tabla in tablas().values():
            for caso in tabla["cases"]:
                if caso["expected"].get("verdict") != "rejected" and "error" not in caso["expected"]:
                    pedidos.setdefault(tabla["command"], set()).update(caso["request"])
        for nombre, orden in declaracion_por_nombre().items():
            with self.subTest(nombre):
                self.assertEqual(sorted(set(orden["short"].get("yardstick", {})) - pedidos.get(nombre, set())), [])


class TablasDeCasos(unittest.TestCase):
    def casos(self):
        """(fichero de la tabla, declaración de su orden o None, caso) de todas las tablas."""
        declaraciones = declaracion_por_nombre()
        for fichero, tabla in tablas().items():
            for caso in tabla.get("cases", []):
                yield fichero, declaraciones.get(tabla.get("command")), caso

    def test_cada_tabla_tiene_la_forma_de_una_tabla_de_casos(self):
        for fichero, tabla in tablas().items():
            with self.subTest(tabla=fichero):
                self.assertEqual(tabla.get("format"), "talos-cases/1")
                self.assertIsInstance(tabla.get("command"), str)
                self.assertIsInstance(tabla.get("cases"), list)
                self.assertTrue(tabla["cases"], "tabla sin casos")
                for caso in tabla["cases"]:
                    faltan = [clave for clave in CLAVES_DE_CASO if clave not in caso]
                    self.assertEqual([], faltan, f"caso {caso.get('id')}: faltan claves")
                    self.assertIsInstance(caso["request"], dict, f"caso {caso['id']}: peticion")
                    self.assertIsInstance(caso["expected"], dict, f"caso {caso['id']}: espera")

    def test_cada_tabla_se_llama_como_su_orden_y_su_orden_esta_declarada(self):
        declaradas = set(declaracion_por_nombre())
        for fichero, tabla in tablas().items():
            with self.subTest(tabla=fichero):
                self.assertEqual(fichero, tabla.get("command"))
                self.assertIn(tabla.get("command"), declaradas, "la tabla es de una orden que no está declarada")

    def test_toda_orden_declarada_tiene_tabla_de_casos(self):
        con_tabla = {tabla.get("command") for tabla in tablas().values()}
        sin_tabla = sorted(set(declaracion_por_nombre()) - con_tabla)
        self.assertEqual([], sin_tabla, "órdenes sin tabla en contracts/cases/")

    def test_los_ids_de_caso_no_se_repiten(self):
        for fichero, tabla in tablas().items():
            with self.subTest(tabla=fichero):
                ids = [caso.get("id") for caso in tabla.get("cases", [])]
                self.assertEqual([], sorted({i for i in ids if ids.count(i) > 1}), "ids repetidos")

    def test_la_peticion_base_minima_cumple_el_esquema_de_entrada(self):
        for nombre, declaracion in declaracion_por_nombre().items():
            with self.subTest(orden=nombre):
                base = peticion_base(declaracion)
                self.assertEqual([], [describir(e) for e in errores(declaracion["input"], base)])

    def test_la_peticion_de_cada_caso_cumple_el_esquema_de_entrada(self):
        for fichero, declaracion, caso in self.casos():
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertIsNotNone(declaracion, "la orden de la tabla no está declarada")
                peticion = {**peticion_base(declaracion), **caso["request"]}
                self.assertEqual([], [describir(e) for e in errores(declaracion["input"], peticion)])

    def test_cada_codigo_esperado_esta_declarado_con_el_mismo_veredicto(self):
        # Un código de la orden o uno del núcleo con veredicto (un recibo del núcleo, contracts/README.md).
        del_nucleo = {c["code"]: c for c in codigos_del_nucleo() if c["verdict"] != "error"}
        for fichero, declaracion, caso in self.casos():
            espera = caso["expected"]
            if "code" not in espera:
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertIsNotNone(declaracion, "la orden de la tabla no está declarada")
                declarados = {c["code"]: c for c in declaracion["codes"]}
                declarado = declarados.get(espera["code"]) or del_nucleo.get(espera["code"])
                self.assertIsNotNone(declarado, "código no declarado en la orden ni en core/codes.json")
                self.assertEqual(declarado["verdict"], espera.get("verdict"),
                                 f"veredicto esperado frente al declarado para {espera['code']}")

    def test_ningun_caso_espera_un_codigo_retirado(self):
        for fichero, declaracion, caso in self.casos():
            if "code" not in caso["expected"] or declaracion is None:
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                retirados = {c["code"] for c in declaracion["codes"] if c.get("retired")}
                self.assertNotIn(caso["expected"]["code"], retirados, "el caso espera un código retirado")

    def test_un_caso_de_error_sin_trabajo_lleva_solo_un_error_del_nucleo_y_salida_3(self):
        de_error = {c["code"] for c in codigos_del_nucleo() if c["verdict"] == "error"}
        for fichero, _, caso in self.casos():
            espera = caso["expected"]
            if "error" not in espera:
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertEqual(CLAVES_DE_UN_CASO_DE_ERROR, set(espera),
                                 "un caso de error lleva error y salida, y nada más (ni veredicto ni codigo)")
                self.assertIn(espera["error"], de_error, "error que no está en core/codes.json con veredicto error")
                self.assertEqual(SALIDA_ERROR, espera["exit_code"])

    def test_un_caso_con_codigo_dice_veredicto_y_salida(self):
        for fichero, _, caso in self.casos():
            if "code" in caso["expected"]:
                with self.subTest(tabla=fichero, caso=caso.get("id")):
                    self.assertIn("verdict", caso["expected"])
                    self.assertIn("exit_code", caso["expected"])

    def test_la_salida_esperada_es_la_de_su_veredicto_en_arquitectura(self):
        tabla = salidas_de_arquitectura()
        for fichero, _, caso in self.casos():
            espera = caso["expected"]
            if "error" in espera or ("verdict" not in espera and "exit_code" not in espera):
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertIn(espera.get("verdict"), tabla, "veredicto fuera de la lista cerrada")
                self.assertEqual(tabla[espera["verdict"]], espera.get("exit_code"),
                                 f"salida esperada para {espera['verdict']} según docs/arquitectura.md §4")

    def test_un_caso_incompleto_nunca_espera_pasa(self):
        for fichero, _, caso in self.casos():
            if caso["expected"].get("complete") is False:
                with self.subTest(tabla=fichero, caso=caso.get("id")):
                    self.assertNotEqual("passes", caso["expected"].get("verdict"))

    def test_lo_que_un_caso_retoca_es_un_recibo_de_su_peticion_y_se_espera_que_no_entre(self):
        for fichero, declaracion, caso in self.casos():
            if "edits" not in caso:
                continue
            with self.subTest(tabla=fichero, caso=caso.get("id")):
                self.assertTrue(caso["edits"])
                self.assertIn(caso["expected"].get("error"), ("edited_receipt", "receipt_without_job"))
                for ruta, cambios in caso["edits"].items():
                    self.assertTrue(cambios and isinstance(cambios, dict), ruta)

    def test_las_referencias_entre_casos_apuntan_a_ids_que_existen(self):
        for fichero, tabla in tablas().items():
            ids = {caso.get("id") for caso in tabla.get("cases", [])}
            for caso in tabla.get("cases", []):
                for clave in REFERENCIAS_ENTRE_CASOS:
                    if clave in caso["expected"]:
                        with self.subTest(tabla=fichero, caso=caso.get("id"), referencia=clave):
                            self.assertIn(caso["expected"][clave], ids)

    def test_informe_de_codigos_sin_caso(self):
        # No falla: lista los códigos no retirados que ningún caso espera.
        usados = {}
        for tabla in tablas().values():
            usados.setdefault(tabla.get("command"), set()).update(
                caso["expected"]["code"] for caso in tabla.get("cases", []) if "code" in caso.get("expected", {}))
        for nombre, declaracion in declaracion_por_nombre().items():
            vivos = [c["code"] for c in declaracion["codes"] if not c.get("retired")]
            sin_caso = [c for c in vivos if c not in usados.get(nombre, set())]
            print(f"\n[informe] {nombre}: {len(sin_caso)} de {len(vivos)} códigos sin caso: "
                  f"{', '.join(sin_caso) or '(ninguno)'}", file=sys.stderr)


def recibo_de_ejemplo():
    """Un recibo de «¿se imprime?» con la forma real de los campos (puerta de G-code 2.5.0)."""
    return {
        "format": "talos-receipt/1",
        "command": "prints",
        "command_version": "0.2.0",
        "job_id": "3f9c0a7d5b21e8c4",
        "verdict": "fails",
        "code": "failures_in_gcode",
        "message": "It does not print as it is: 29 zones with failures. The worst: gap of 0.20 mm in layer 41.",
        "complete": True,
        "inputs": [
            {"role": "part", "path": "parts/hueco_0_20.stl", "sha256": "0" * 64, "bytes": 68484},
            {"role": "project", "path": "projects/neutro.3mf", "sha256": "1" * 64, "bytes": 412337},
            {"role": "rules", "path": "rules/de_serie.json", "sha256": "a" * 64, "bytes": 913},
            {"role": "accepted", "path": "accepted/uno.json", "sha256": "f" * 64, "bytes": 3},
        ],
        "tools": [
            {"name": "gcode_fino", "version": "2.5.0"},
            {"name": "BambuStudio", "version": "02.08.02.61"},
        ],
        "thresholds": {
            "min_gap": {"value": 0.3, "unit": "mm", "origin": "house_rule",
                          "origin_detail": "house rule 24-11-2026", "rule": "min_gap"},
            "line_width": {"value": 0.45, "unit": "mm", "origin": "gcode_header",
                            "origin_detail": "header line_width"},
            "tol": {"value": 0.1, "unit": "mm", "origin": "derived", "origin_detail": "2 × header resolution"},
        },
        "scope": {"measured_on": "G-code", "does_not_cover": ["the printed part", "the adhesion to the bed"]},
        "context": {"generated_at": "2026-11-28T20:30:00+01:00", "seconds": 188.0, "processes": 4,
                     "machine": "portatil", "base_folder": "/ejemplo/base", "detail_path": "/ejemplo/base/trabajo"},
        "data": {"slicing": {"time_s": 9457.0, "grams": 56.73}, "gate": {"n_failing_zones": 29}},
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
        declaracion = declaracion_por_nombre().get(recibo["command"])
        self.assertIsNotNone(declaracion, f"el recibo de ejemplo es de {recibo['command']}, que no está declarada")
        declarados = {c["code"]: c["verdict"] for c in declaracion["codes"]}
        self.assertEqual(declarados.get(recibo["code"]), recibo["verdict"])
        self.assertEqual([], [describir(e) for e in errores(declaracion["data"], recibo["data"])])

    def test_rechazado_y_no_evaluable_con_que_si_funcionaria_validan(self):
        for veredicto in VEREDICTOS_SIN_RESPUESTA:
            with self.subTest(veredicto=veredicto):
                recibo = recibo_de_ejemplo()
                recibo["verdict"] = veredicto
                recibo["what_would_work"] = "Run it again without `layers` to check the whole part."
                self.assertEqual([], [describir(e) for e in errores(esquema_recibo(), recibo)])

    def test_una_falla_con_analisis_parcial_valida(self):
        recibo = recibo_de_ejemplo()
        recibo["complete"] = False
        self.assertEqual([], [describir(e) for e in errores(esquema_recibo(), recibo)])

    def test_un_veredicto_inventado_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["verdict"] = "conforme"
        self.assertSeRechazaPor(recibo, "enum", ["verdict"], "conforme")

    def test_rechazado_o_no_evaluable_sin_que_si_funcionaria_se_rechaza(self):
        for veredicto in VEREDICTOS_SIN_RESPUESTA:
            with self.subTest(veredicto=veredicto):
                recibo = recibo_de_ejemplo()
                recibo["verdict"] = veredicto
                self.assertSeRechazaPor(recibo, "required", [], "what_would_work")

    def test_pasa_con_analisis_parcial_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["verdict"] = "passes"
        recibo["complete"] = False
        self.assertSeRechazaPor(recibo, "enum", ["verdict"], "passes", en_regla=("allOf", "then"))

    def test_un_campo_de_primer_nivel_sin_declarar_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["conforme"] = True
        self.assertSeRechazaPor(recibo, "additionalProperties", [], "conforme")

    def test_un_recibo_sin_herramientas_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        del recibo["tools"]
        self.assertSeRechazaPor(recibo, "required", [], "tools")
        recibo["tools"] = []
        self.assertSeRechazaPor(recibo, "minItems", ["tools"])

    def test_un_origen_de_umbral_fuera_de_la_lista_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["thresholds"]["tol"]["origin"] = "lo puso el agente"
        self.assertSeRechazaPor(recibo, "enum", ["thresholds", "tol", "origin"], "lo puso el agente")

    def test_una_huella_que_no_es_de_64_hex_se_rechaza(self):
        for huella in ("0" * 63, "A" * 64, "g" * 64, "0" * 65):
            with self.subTest(huella=huella):
                recibo = recibo_de_ejemplo()
                recibo["inputs"][0]["sha256"] = huella
                self.assertSeRechazaPor(recibo, "pattern", ["inputs", 0, "sha256"])

    def test_una_ruta_absoluta_en_entradas_se_rechaza(self):
        for ruta in ("/ejemplo/base/parts/hueco_0_20.stl", "C:\\piezas\\hueco_0_20.stl", "c:/parts/hueco.stl",
                     "\\\\servidor\\carpeta\\p.stl", "\\p.stl", "../fuera/p.stl", "parts/../../p.stl",
                     "parts/..", "~/p.stl", "file:///x/p.stl", ""):
            with self.subTest(ruta=ruta):
                recibo = recibo_de_ejemplo()
                recibo["inputs"][0]["path"] = ruta
                self.assertSeRechazaPor(recibo, "pattern", ["inputs", 0, "path"])

    def test_ruta_detalle_fuera_de_contexto_se_rechaza(self):
        recibo = recibo_de_ejemplo()
        recibo["detail_path"] = recibo["context"].pop("detail_path")
        self.assertSeRechazaPor(recibo, "additionalProperties", [], "detail_path")


def esquema_conjunto():
    return leer_json(CONTRATOS / "assembly.schema.json")


def conjuntos_de_ejemplo():
    """{nombre del fichero sin extensión: conjunto} de contracts/examples/conjunto_*.json."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted((CONTRATOS / "examples").glob("assembly_*.json"))}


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
# El fichero de cargas (talos-loads/1): lo escribe simula y lo leerá aguanta
# ------------------------------------------------------------------------------------------------------------------
def esquema_cargas():
    return leer_json(CONTRATOS / "loads.schema.json")


def cargas_de_ejemplo():
    """{nombre del fichero sin extensión: fichero de cargas} de contracts/examples/cargas_*.json."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted((CONTRATOS / "examples").glob("loads_*.json"))}


class ContratoDeLasCargas(unittest.TestCase):
    def test_el_esquema_de_las_cargas_es_json_schema_2020_12_bien_formado(self):
        esquema = esquema_cargas()
        self.assertEqual(esquema.get("$schema"), DRAFT_2020_12)
        Draft202012Validator.check_schema(esquema)

    def test_cada_ejemplo_cumple_el_esquema(self):
        ejemplos = cargas_de_ejemplo()
        self.assertTrue(ejemplos, f"{CONTRATOS / 'examples'} no tiene ningún cargas_*.json")
        for fichero, cargas in ejemplos.items():
            with self.subTest(ejemplo=fichero):
                self.assertEqual([], [describir(e) for e in errores(esquema_cargas(), cargas)])

    def test_en_cada_ejemplo_el_corte_de_la_salida_lleva_el_par_de_su_junta_en_la_peor_postura(self):
        for fichero, cargas in cargas_de_ejemplo().items():
            juntas = {j["id"]: j for j in cargas["joints"]}
            for caso in cargas["cases"]:
                if caso["type"] != "sustained":
                    continue
                j = juntas[caso["joint"]]
                par = next(p["torque_nm"] for p in j["torque_by_angle"] if p["angle_deg"] == caso["pose"][j["id"]])
                self.assertAlmostEqual(abs(par), j["max_torque_nm"], delta=1e-9)
                [corte] = [c for c in caso["cuts"] if c["joint"] == j["id"]]
                with self.subTest(ejemplo=fichero, caso=caso["id"]):
                    self.assertAlmostEqual(corte["axis_moment_nm"], par, delta=1e-6)

    def test_un_fichero_de_cargas_mutado_se_rechaza(self):
        base = next(iter(cargas_de_ejemplo().values()))

        def mutado(f):
            x = copy.deepcopy(base)
            f(x)
            return x
        casos = {
            "fuerza de dos componentes": lambda x: x["cases"][0]["cuts"][0].update(force_n=[0, 1]),
            "tipo de caso inventado": lambda x: x["cases"][0].update(type="eterna"),
            "uso sin undeclared": lambda x: x["usage"].pop("undeclared"),
            "campo sin declarar": lambda x: x.update(extra=1),
            "otro formato": lambda x: x.update(format="talos-loads/2"),
            "huella corta": lambda x: x["assembly"].update(sha256="abc"),
            "parte inventada": lambda x: x["cases"][0]["cuts"][0]["interfaces"][0].update(component_part="axis"),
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
        self.assertEqual(esquema.get("$schema"), DRAFT_2020_12, "assembly.schema.json no declara JSON Schema 2020-12")
        Draft202012Validator.check_schema(esquema)

    def test_cada_conjunto_de_ejemplo_cumple_el_esquema(self):
        ejemplos = conjuntos_de_ejemplo()
        self.assertTrue(ejemplos, f"{CONTRATOS / 'examples'} no tiene ningún conjunto_*.json")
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
                poner(["parts", 0, "solid"], "/ejemplo/base/parts/muslo.step"), "pattern", ["parts", 0, "solid"],
                None),
            "ruta con .. en un sólido": (
                poner(["parts", 1, "solid"], "parts/../../tibia.step"), "pattern", ["parts", 1, "solid"], None),
            "campo sin declarar en una pieza": (
                poner(["parts", 0, "mass_g"], 40), "additionalProperties", ["parts", 0], "mass_g"),
            "limits_deg con un solo número": (
                poner(["joints", 0, "limits_deg"], [90]), "minItems", ["joints", 0, "limits_deg"], None),
            "unión que no es tornillo": (
                poner(["connections", 0, "type"], "clip"), "enum", ["connections", 0, "type"], "clip"),
            "position_mm con dos números": (
                poner(["parts", 0, "placement", "position_mm"], [0, 0]), "minItems",
                ["parts", 0, "placement", "position_mm"], None),
            "formato distinto": (
                poner(["format"], "talos-assembly/2"), "const", ["format"], None),
            "identificador con mayúsculas": (
                poner(["parts", 0, "id"], "Muslo"), "pattern", ["parts", 0, "id"], "Muslo"),
            "une con un solo cuerpo": (
                poner(["connections", 0, "joins"], ["muslo"]), "minItems", ["connections", 0, "joins"], None),
            "travel_mm igual a 0": (
                poner(["assembly_steps", 0, "travel_mm"], 0), "exclusiveMinimum", ["assembly_steps", 0, "travel_mm"], None),
            "min_mm negativo": (
                poner(["clearances", 0, "min_mm"], -0.1), "minimum", ["clearances", 0, "min_mm"], None),
            "origen de holgura fuera de la lista": (
                poner(["clearances", 0, "origin"], "lo puso el agente"), "enum", ["clearances", 0, "origin"],
                "lo puso el agente"),
            "mass_g igual a 0 en una carga": (
                poner(["payloads", 0, "mass_g"], 0), "exclusiveMinimum", ["payloads", 0, "mass_g"], None),
            "sin piezas": (sin("parts"), "required", [], "parts"),
            "campo de primer nivel sin declarar": (
                poner(["conforme"], True), "additionalProperties", [], "conforme"),
        }
        rodilla = leer_json(CONTRATOS / "examples" / "assembly_knee.json")
        for nombre, (mutar, validador, ruta, palabra) in mutantes.items():
            with self.subTest(mutante=nombre):
                mutado = copy.deepcopy(rodilla)
                mutar(mutado)
                self.assertSeRechazaEn(mutado, validador, ruta, palabra)

    def test_en_cada_ejemplo_los_ids_de_piezas_y_componentes_no_se_repiten(self):
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            with self.subTest(ejemplo=fichero):
                cuerpos = ids_de(conjunto, "parts") + ids_de(conjunto, "components")
                self.assertEqual([], sorted({i for i in cuerpos if cuerpos.count(i) > 1}), "cuerpos repetidos")

    def test_en_cada_ejemplo_todo_cuerpo_nombrado_existe(self):
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            cuerpos = set(ids_de(conjunto, "parts") + ids_de(conjunto, "components"))
            componentes = set(ids_de(conjunto, "components"))
            nombrados = [("base", conjunto["base"])] if "base" in conjunto else []
            for i, union in enumerate(conjunto.get("connections", [])):
                nombrados += [(f"connections[{i}].joins", cuerpo) for cuerpo in union["joins"]]
            for i, junta in enumerate(conjunto.get("joints", [])):
                nombrados += [(f"joints[{i}].{clave}", junta[clave]) for clave in ("parent", "child", "actuator")
                              if clave in junta]
            for i, holgura in enumerate(conjunto.get("clearances", [])):
                nombrados += [(f"clearances[{i}].between", cuerpo) for cuerpo in holgura["between"]]
            for i, carga in enumerate(conjunto.get("payloads", [])):
                nombrados.append((f"payloads[{i}].on", carga["on"]))
            with self.subTest(ejemplo=fichero):
                self.assertTrue(nombrados, "el ejemplo no nombra ningún cuerpo")
                self.assertEqual([], [f"{donde}={id_}" for donde, id_ in nombrados if id_ not in cuerpos],
                                 "ids que no son pieza ni componente")
                actuadores = [junta["actuator"] for junta in conjunto.get("joints", []) if "actuator" in junta]
                self.assertEqual([], [a for a in actuadores if a not in componentes], "actuadores que no son componente")

    def test_en_cada_ejemplo_el_montaje_mueve_cuerpos_o_uniones_y_los_pone_todos(self):
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            with self.subTest(ejemplo=fichero):
                cuerpos = ids_de(conjunto, "parts") + ids_de(conjunto, "components")
                uniones = ids_de(conjunto, "connections")
                movidos = [id_ for paso in conjunto.get("assembly_steps", []) for id_ in paso["moves"]]
                self.assertEqual([], [m for m in movidos if m not in set(cuerpos) | set(uniones)],
                                 "el montaje mueve algo que no es cuerpo ni unión")
                sin_paso = [id_ for id_ in cuerpos + uniones if id_ not in movidos and id_ != conjunto.get("base")]
                self.assertEqual([], sin_paso, "cuerpos o uniones que no entran en ningún paso de montaje")

    def test_las_rutas_del_conjunto_usan_el_patron_de_las_entradas_de_la_peticion(self):
        conjunto = esquema_conjunto()
        peticion = leer_json(CONTRATOS / "core" / "request.schema.json")
        de_la_peticion = peticion["properties"]["inputs"]["items"]["properties"]["path"]["pattern"]
        for definicion, campo in (("part", "solid"), ("component", "datasheet")):
            with self.subTest(campo=f"{definicion}.{campo}"):
                ruta = resolver_ref(conjunto, conjunto["$defs"][definicion]["properties"][campo])
                self.assertEqual(de_la_peticion, ruta.get("pattern"))


# Lo que se admite entre la ficha y sus propias cuentas (posiciones sobre una superficie, caja, ejes), en mm.
TOL_MM = 0.01
# Cuánto se avanza por el eje de una fijación, en mm, para mirar a qué lado de la superficie queda.
PASO_EJE_MM = 0.1


def esquema_ficha():
    return leer_json(CONTRATOS / "datasheet.schema.json")


def fichas():
    """{nombre del fichero sin extensión: ficha} de datasheets/*.json (o de TALOS_DATASHEETS)."""
    return {ruta.stem: leer_json(ruta) for ruta in sorted(FICHAS.glob("*.json"))}


def ficha_nombrada(ruta):
    """La ficha que nombra un conjunto (ruta relativa a la raíz del repo); las de datasheets/ se leen de FICHAS."""
    camino = RAIZ / ruta
    try:
        return leer_json(FICHAS / camino.relative_to(RAIZ / "datasheets"))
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
                if not any((e.validator == "const" and list(e.relative_path) == ["type"])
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
    giro = colocacion.get("rotation")
    return girar(v, giro["axis"], sentido * giro["degrees"]) if giro else list(v)


def al_conjunto(p, colocacion):
    """Un punto del cuerpo en el sistema del conjunto: primero el giro alrededor del origen del cuerpo, después el
    traslado (assembly.schema.json, `colocacion`)."""
    return suma(girar_con(p, colocacion), colocacion["position_mm"])


def al_cuerpo(p, colocacion):
    """Un punto del conjunto en el sistema del cuerpo colocado con `colocacion`."""
    return girar_con(resta(p, colocacion["position_mm"]), colocacion, -1)


def caja_de_forma(forma):
    """(mínimo, máximo) de la caja alineada con los ejes que envuelve la forma."""
    if forma["type"] == "box":
        return list(forma["min"]), list(forma["max"])
    a = unitario(forma["axis"])
    bases = (forma["center"], suma(forma["center"], por(a, forma["length"])))
    sale = [forma["radius"] * math.sqrt(max(0.0, 1 - c * c)) for c in a]
    return ([min(b[i] for b in bases) - sale[i] for i in range(3)],
            [max(b[i] for b in bases) + sale[i] for i in range(3)])


def caja_de_formas(formas):
    cajas = [caja_de_forma(forma) for forma in formas]
    return [min(c[0][i] for c in cajas) for i in range(3)], [max(c[1][i] for c in cajas) for i in range(3)]


def en_el_cilindro(p, forma):
    """(t, r): cuánto avanza `p` por el eje del cilindro desde `centro` y a qué distancia queda del eje."""
    a = unitario(forma["axis"])
    d = resta(p, forma["center"])
    t = escalar(d, a)
    return t, norma(resta(d, por(a, t)))


def distancia_a_la_superficie(p, forma):
    """Distancia de `p` a la superficie de la forma, esté dentro o fuera."""
    if forma["type"] == "box":
        lo, hi = forma["min"], forma["max"]
        if all(l <= x <= h for x, l, h in zip(p, lo, hi)):
            return min(min(x - l, h - x) for x, l, h in zip(p, lo, hi))
        return norma([max(l - x, 0, x - h) for x, l, h in zip(p, lo, hi)])
    t, r = en_el_cilindro(p, forma)
    largo, radio = forma["length"], forma["radius"]
    if 0 <= t <= largo and r <= radio:
        return min(t, largo - t, radio - r)
    return math.hypot(max(r - radio, 0), max(-t, 0, t - largo))


def dentro_de(p, forma):
    """`p` está dentro de la forma, no en su superficie."""
    if forma["type"] == "box":
        return all(l < x < h for x, l, h in zip(p, forma["min"], forma["max"]))
    t, r = en_el_cilindro(p, forma)
    return 0 < t < forma["length"] and r < forma["radius"]


def centro_de_forma(forma):
    if forma["type"] == "box":
        return por(suma(forma["min"], forma["max"]), 0.5)
    return suma(forma["center"], por(unitario(forma["axis"]), forma["length"] / 2))


def distancia_a_la_recta(p, punto, direccion):
    return norma(cruz(resta(p, punto), unitario(direccion)))


def formas_de(ficha, *partes):
    return [forma for forma in ficha["shapes"] if forma["component_part"] in partes]


def citas(valor, donde=""):
    """(dónde, estado, fuente) de cada objeto con `fuente` dentro de `valor` (datos y formas)."""
    encontradas = []
    if isinstance(valor, dict):
        if isinstance(valor.get("source"), str):
            encontradas.append((donde or "(raíz)", valor.get("status"), valor["source"]))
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
        self.assertEqual(esquema.get("$schema"), DRAFT_2020_12, "datasheet.schema.json no declara JSON Schema 2020-12")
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
        datos = {"mass_g": ["mass_g"], "position_mm": ["mounting_holes", 0, "position_mm"],
                 "housing_material": ["housing_material"]}
        mutantes = {}
        for nombre, ruta in datos.items():
            mutantes.update({
                f"{nombre} fuente sin fuente": (quitar(ruta + ["source"]), "required", ruta, "source"),
                f"{nombre} fuente con valor null": (poner(ruta + ["value"], None), "not", ruta + ["value"], None),
                **{f"{nombre} {estado} con valor": (poner(ruta + ["status"], estado), "type", ruta + ["value"], None)
                   for estado in ("not_read", "not_published")},
                **{f"{nombre} {estado} sin nota": (y(poner(ruta + ["status"], estado), quitar(ruta + ["note"])),
                                                   "required", ruta, "note") for estado in ("measured", "assumed")},
                f"{nombre} estado inventado": (poner(ruta + ["status"], "leido_en_un_foro"), "enum", ruta + ["status"],
                                               "leido_en_un_foro"),
            })
        for url in ("http://emanual.robotis.com/docs/en/dxl/x/xl330-m288/", "emanual.robotis.com", "ftp://x", ""):
            mutantes[f"url {url!r}"] = (poner(["sources", 0, "url"], url), "pattern", ["sources", 0, "url"], None)
        for leida in ("ayer", "28-11-2026", "2026-11-28T10:00", "2026/11/28", "2026-13-45", "2026-02-30"):
            mutantes[f"leida {leida!r}"] = (poner(["sources", 0, "read_on"], leida), "pattern", ["sources", 0, "read_on"],
                                            None)
        for huella in ("0" * 63, "A" * 64, "g" * 64, "0" * 65):
            mutantes[f"sha256 {huella[:3]}…×{len(huella)}"] = (poner(["sources", 0, "sha256"], huella), "pattern",
                                                              ["sources", 0, "sha256"], None)
        mutantes.update({
            "tipo actuador sin actuador": (quitar(["actuator"]), "required", [], "actuator"),
            "sin formas": (quitar(["shapes"]), "required", [], "shapes"),
            "formas vacía": (poner(["shapes"], []), "minItems", ["shapes"], None),
            "caja con radio": (poner(["shapes", 0, "radius"], 8), "additionalProperties", ["shapes", 0], "radius"),
            "cilindro sin largo": (quitar(["shapes", 1, "length"]), "required", ["shapes", 1], "length"),
            "radio 0": (poner(["shapes", 1, "radius"], 0), "exclusiveMinimum", ["shapes", 1, "radius"], None),
            "parte inventada": (poner(["shapes", 0, "component_part"], "tapa"), "enum", ["shapes", 0, "component_part"], "tapa"),
            "fijación con en inventado": (poner(["mounting_holes", 0, "on"], "tapa"), "enum", ["mounting_holes", 0, "on"],
                                          "tapa"),
            "rosca con tipo inventado": (poner(["mounting_holes", 0, "thread", "type"], "remache"), "enum",
                                         ["mounting_holes", 0, "thread", "type"], "remache"),
            "posición con dos números": (poner(["mounting_holes", 0, "position_mm", "value"], [8, 7.5]), "minItems",
                                         ["mounting_holes", 0, "position_mm", "value"], None),
            "stall_torque vacío": (poner(["actuator", "stall_torque"], []), "minItems", ["actuator", "stall_torque"],
                                  None),
            "tensión 0 en el par de bloqueo": (poner(["actuator", "stall_torque", 0, "voltage_v"], 0),
                                               "exclusiveMinimum", ["actuator", "stall_torque", 0, "voltage_v"], None),
            "tensión 0 en la velocidad sin carga": (
                poner(["actuator", "no_load_speed", 0, "voltage_v"], 0), "exclusiveMinimum",
                ["actuator", "no_load_speed", 0, "voltage_v"], None),
            "dinamica a medias": (quitar(["actuator", "dynamics", "kt_nm_a"]), "required", ["actuator", "dynamics"],
                                  "kt_nm_a"),
            "dinamica sin un valor": (y(poner(["actuator", "dynamics", "kt_nm_a", "value"], None),
                                        poner(["actuator", "dynamics", "kt_nm_a", "status"], "not_published")), "type",
                                      ["actuator", "dynamics", "kt_nm_a", "value"], None),
            "dinamica con un rozamiento negativo": (
                poner(["actuator", "dynamics", "dry_friction_nm", "value"], -0.01), "exclusiveMinimum",
                ["actuator", "dynamics", "dry_friction_nm", "value"], None),
            "dinamica con un campo sin declarar": (poner(["actuator", "dynamics", "damping"], 1), "additionalProperties",
                                                   ["actuator", "dynamics"], "damping"),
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
            for clave in ("sources", "mounting_holes"):
                with self.subTest(ficha=fichero, lista=clave):
                    self.assertEqual([], repetidos(ids_de(ficha, clave)), "ids repetidos")

    def test_en_cada_ficha_toda_fuente_citada_esta_en_fuentes(self):
        for fichero, ficha in fichas().items():
            with self.subTest(ficha=fichero):
                listadas = set(ids_de(ficha, "sources"))
                todas = citas({clave: valor for clave, valor in ficha.items() if clave != "sources"})
                self.assertTrue(todas, "la ficha no cita ninguna fuente")
                self.assertEqual([], [f"{donde}: {fuente}" for donde, _, fuente in todas if fuente not in listadas])

    def test_ningun_dato_en_estado_fuente_cita_una_fuente_sin_leer(self):
        for fichero, ficha in fichas().items():
            with self.subTest(ficha=fichero):
                sin_leer = {f["id"] for f in ficha["sources"] if f.get("read_on") is None}
                todas = citas({clave: valor for clave, valor in ficha.items() if clave != "sources"})
                self.assertEqual([], [f"{donde}: {fuente}" for donde, estado, fuente in todas
                                      if estado == "source" and fuente in sin_leer])

    def test_toda_fuente_de_la_que_sale_un_dato_lleva_su_huella(self):
        # D-365: `fuente` admite lo que mide y publica un tercero, y entonces la huella es lo que dice qué se leyó
        for fichero, ficha in fichas().items():
            with self.subTest(ficha=fichero):
                sin_huella = {f["id"] for f in ficha["sources"] if "sha256" not in f}
                todas = citas({clave: valor for clave, valor in ficha.items() if clave != "sources"})
                self.assertEqual([], [f"{donde}: {fuente}" for donde, estado, fuente in todas
                                      if estado == "source" and fuente in sin_huella])

    def test_la_dinamica_es_optativa(self):
        ficha = leer_json(FICHAS / "xl330-m288-t.json")
        del ficha["actuator"]["dynamics"]
        self.assertEqual([], [describir(e) for e in errores(esquema_ficha(), ficha)])

    def test_las_formas_del_cuerpo_y_la_salida_miden_la_caja_de_la_ficha(self):
        for fichero, ficha in fichas().items():
            with self.subTest(ficha=fichero):
                formas = formas_de(ficha, "body", "output")
                self.assertTrue(formas, "sin formas de cuerpo ni de salida")
                minimo, maximo = caja_de_formas(formas)
                for i, eje in enumerate("xyz"):
                    dicho = ficha["box_mm"][eje]["value"]
                    if dicho is not None:
                        self.assertAlmostEqual(maximo[i] - minimo[i], dicho, delta=TOL_MM,
                                               msg=f"box_mm.{eje} frente a las formas ({minimo[i]} a {maximo[i]})")

    def test_cada_fijacion_esta_sobre_la_superficie_de_una_forma_de_su_parte(self):
        for fichero, ficha in fichas().items():
            for fijacion in ficha["mounting_holes"]:
                p = fijacion["position_mm"]["value"]
                if p is None:
                    continue
                with self.subTest(ficha=fichero, fijacion=fijacion["id"]):
                    formas = formas_de(ficha, fijacion["on"])
                    self.assertTrue(formas, f"la ficha no tiene formas de «{fijacion['on']}»")
                    distancia = min(distancia_a_la_superficie(p, forma) for forma in formas)
                    self.assertLess(distancia, TOL_MM, f"{p} queda a {distancia:.4g} mm de las formas de "
                                                       f"«{fijacion['on']}»")

    def test_el_eje_de_cada_fijacion_es_unitario_y_entra_en_el_componente(self):
        for fichero, ficha in fichas().items():
            for fijacion in ficha["mounting_holes"]:
                p, eje = fijacion["position_mm"]["value"], fijacion["axis"]
                with self.subTest(ficha=fichero, fijacion=fijacion["id"]):
                    self.assertAlmostEqual(norma(eje), 1.0, delta=1e-9, msg=f"eje {eje} no unitario")
                    if p is None:
                        continue
                    delante, detras = suma(p, por(eje, PASO_EJE_MM)), resta(p, por(eje, PASO_EJE_MM))
                    self.assertTrue(any(dentro_de(delante, f) for f in formas_de(ficha, fijacion["on"])),
                                    f"a {PASO_EJE_MM} mm por el eje, {delante} no está dentro de «{fijacion['on']}»")
                    self.assertFalse(any(dentro_de(detras, f) for f in ficha["shapes"]),
                                     f"a {PASO_EJE_MM} mm contra el eje, {detras} sigue dentro del componente")

    def test_el_eje_del_actuador_pasa_por_el_centro_de_las_formas_de_salida(self):
        for fichero, ficha in fichas().items():
            if "actuator" not in ficha:
                continue
            with self.subTest(ficha=fichero):
                eje = ficha["actuator"]["axis"]
                punto = eje["point_mm"]["value"]
                self.assertIsNotNone(punto, "el actuador no dice por dónde pasa su eje")
                salida = formas_de(ficha, "output")
                self.assertTrue(salida, "un actuador sin formas de salida")
                for forma in salida:
                    centro = centro_de_forma(forma)
                    self.assertLess(distancia_a_la_recta(centro, punto, eje["direction"]), TOL_MM,
                                    f"el eje no pasa por el centro {centro} de una forma de salida")

    def uniones_con_fijacion(self):
        """(ejemplo, unión, componente o None) de cada unión con `fijacion` de los conjunto_*.json: el componente es
        el último de `joins` (de la cabeza a la rosca), donde rosca el tornillo."""
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            componentes = {c["id"]: c for c in conjunto.get("components", [])}
            for union in conjunto.get("connections", []):
                if "mounting_hole" in union:
                    yield fichero, union, componentes.get(union["joins"][-1])

    def test_la_fijacion_de_cada_union_esta_en_la_ficha_de_su_componente(self):
        vistas = 0
        for fichero, union, componente in self.uniones_con_fijacion():
            with self.subTest(ejemplo=fichero, union=union["id"]):
                vistas += 1
                self.assertIsNotNone(componente, f"la unión rosca en «{union['joins'][-1]}», que no es un componente")
                self.assertIn(union["mounting_hole"], ids_de(ficha_nombrada(componente["datasheet"]), "mounting_holes"))
        self.assertTrue(vistas, "ningún conjunto de ejemplo tiene una unión con fijación")

    def test_cada_union_queda_en_la_recta_de_su_fijacion_por_fuera_y_con_su_eje(self):
        for fichero, union, componente in self.uniones_con_fijacion():
            with self.subTest(ejemplo=fichero, union=union["id"]):
                self.assertIsNotNone(componente)
                fijaciones = {f["id"]: f for f in ficha_nombrada(componente["datasheet"])["mounting_holes"]}
                fijacion = fijaciones[union["mounting_hole"]]
                f, eje = fijacion["position_mm"]["value"], unitario(fijacion["axis"])
                self.assertIsNotNone(f, "la fijación no tiene posición")
                cabeza = al_cuerpo(union["position_mm"], componente["placement"])
                self.assertLess(distancia_a_la_recta(cabeza, f, eje), TOL_MM,
                                f"bajo la cabeza, {cabeza} en el componente, fuera de la recta de {f} por {eje}")
                self.assertLess(escalar(resta(cabeza, f), eje), -TOL_MM,
                                f"bajo la cabeza, {cabeza}, no queda por fuera de la fijación {f}")
                entra = unitario(girar_con(union["axis"], componente["placement"], -1))
                self.assertLess(norma(resta(entra, eje)), TOL_MM, f"eje de la unión {entra} frente a {eje}")

    def test_el_eje_de_cada_junta_con_actuador_es_el_de_su_ficha(self):
        vistas = 0
        for fichero, conjunto in conjuntos_de_ejemplo().items():
            componentes = {c["id"]: c for c in conjunto.get("components", [])}
            for junta in conjunto.get("joints", []):
                if "actuator" not in junta:
                    continue
                with self.subTest(ejemplo=fichero, junta=junta["id"]):
                    vistas += 1
                    componente = componentes[junta["actuator"]]
                    eje = ficha_nombrada(componente["datasheet"])["actuator"]["axis"]
                    self.assertIsNotNone(eje["point_mm"]["value"], "el actuador no dice por dónde pasa su eje")
                    punto = al_conjunto(eje["point_mm"]["value"], componente["placement"])
                    direccion = unitario(girar_con(eje["direction"], componente["placement"]))
                    self.assertLess(norma(resta(direccion, unitario(junta["axis"]["direction"]))), TOL_MM,
                                    f"dirección de la junta frente a la del actuador ({direccion})")
                    self.assertLess(distancia_a_la_recta(punto, junta["axis"]["point_mm"], junta["axis"]["direction"]),
                                    TOL_MM, f"el eje del actuador pasa por {punto}, fuera del eje de la junta")
        self.assertTrue(vistas, "ningún conjunto de ejemplo tiene una junta con actuador")


if __name__ == "__main__":
    unittest.main()
