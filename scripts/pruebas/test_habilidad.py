"""Pruebas de skill/ contra los contratos.

La habilidad nombra órdenes, campos de entrada, códigos y rutas de contratos. Si un contrato cambia y la
habilidad no, el agente que la lee recibe instrucciones falsas: estas pruebas lo cazan.

La habilidad va por etapas (D-097): SKILL.md es la entrada y remite a los ficheros de su carpeta (stages/*.md,
receipts.md, template/). Lo que se comprueba de lo que nombra se comprueba en todos ellos; README.md no es para el agente.

Por defecto leen la habilidad y los contratos del repo; para probar otra copia:
TALOS_SKILL=<ruta de un SKILL.md, con lo demás en su carpeta> y TALOS_CONTRACTS=<carpeta con la forma de contracts/>.
"""

import json
import os
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
HABILIDAD = Path(os.environ.get("TALOS_SKILL", RAIZ / "skill" / "SKILL.md"))
CONTRATOS = Path(os.environ.get("TALOS_CONTRACTS", RAIZ / "contracts"))
TRABAJADORES = RAIZ / "workers" / "talos_trabajadores"
# Lo que se lee de una vez: la entrada, en una pantalla larga; cada fichero, en una página.
MAX_LINEAS_ENTRADA = 60
MAX_LINEAS = 70
# electronics.md is no page of a stage: it is read alone, when somebody asks for it, and half of it is an example and two commands.
MAX_LINES_ELECTRONICS = 140
MAX_LINEAS_PROYECTO = 60   # PROJECT.md: lo que lee cada agente que llega (la misma cifra que `talos stages`)
MAX_LINEAS_PLANTILLA = 25  # una etapa de la plantilla, de una pantalla como mucho
# Caracteres de los manuales de una etapa (SKILL.md, su fichero y, en la 3 y la 4, receipts.md) sin las respuestas de
# `explicar`, que se miden en core/talos-mcp/tests/. Unos 7 000 tokens: en la transcripción de C9 este texto salió a
# 2,15 caracteres por token.
MAX_CARACTERES_ETAPA = 15000
ETAPAS = {1: ("1-brief", ()), 2: ("2-shape", ()), 3: ("3-parts", ("prints", "measure")),
          4: ("4-assembly", ("fits", "simulate", "holds")), 5: ("5-report", ())}

IDENTIFICADOR = re.compile(r"(?<![A-Za-z0-9_])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![A-Za-z0-9_])")
# `hold_<joint>`, `stall_<joint>`: nombres con marcador, no identificadores; se quitan antes de buscar.
CON_MARCADOR = re.compile(r"[a-z][a-z0-9_]*_<[a-z_]+>")

# Nombres con guion bajo que la habilidad usa y no son orden, campo de entrada ni código. Lista mínima.
OTROS_NOMBRES = {
    "job_id",          # receipt.schema.json, propiedad de primer nivel
    "what_would_work",  # receipt.schema.json, propiedad de primer nivel
    "does_not_cover",            # receipt.schema.json, scope.does_not_cover
    "detail_path",        # receipt.schema.json, context.detail_path
    "to_review",             # receipt.schema.json, veredicto y data.to_review
    "not_evaluable",        # receipt.schema.json, veredicto (lo cruza con el enum la prueba de «Leer un recibo»)
    "point_mm",            # loads.schema.json y datos de aguanta
    "base_folder",        # adaptador MCP, argumento de cada herramienta (core/talos-mcp)
    "mesh_engine",      # contracts/commands/fits.json, data.mesh_engine (desde 0.5.0, F2b)
    "without_executor",        # core/explanation.schema.json, lista de órdenes sin ejecutor
    "actuator_body_on",  # assembly.schema.json, joints[].actuator_body_on (D-070)
    "sections_by_part", # datos de aguanta, qué piezas tienen secciones calculadas (D-072)
    "zones_not_calculated",  # datos de aguanta, las zonas que pueden mandar y no se saben calcular (D-173)
    "calculated_only",        # datos de aguanta, el menor coeficiente de lo que sí se calculó (D-173)
    "gap_mm",            # datos de encaja, connections[].gap_mm (D-067)
    "min_air_gap_mm",         # datos de encaja, zones[].min_air_gap_mm (D-068)
    "tightens_later",       # datos de encaja, to_review[] de tipo tight_step (D-067)
    "hole_diameter_mm", # datasheet.schema.json, rosca de una fijación
    "do_not_match",        # talos-stages/1, motivo de una comprobación (D-096)
    "cannot_be_checked",  # talos-stages/1, motivo de una comprobación que TALOS no sabe hacer (D-122)
    "tightest",           # core/short-receipt.schema.json, de una lista recortada (D-120)
    "n_failing_zones",       # datos.puerta de se_imprime: cuántas zonas con falla hay
    "assembly_steps",      # assembly.schema.json, top level
    "line_to_add",         # talos-stages/1, stages[]
    "print_settings",      # receipt of `measure`, data
    "safety_factor",       # receipt of `holds`, data.sections[] and data.connections[]
}
# Ruta de un campo del recibo que nombra la habilidad → las órdenes en cuyo recibo está. Se mira que es así contra el
# esquema de su `data` y, donde el esquema está abierto, contra lo que escriben los trabajadores.
CON_A_MIRAR = ("fits", "simulate", "holds")
RUTAS_DEL_RECIBO = {
    "data.to_review": CON_A_MIRAR, "data.to_review[].type": CON_A_MIRAR,
    # Lo que hay que mirar de se_imprime no está en `zonas`: solo lleva lo que falla (test_resumen.py de la puerta).
    "data.gate.zones": ("prints",), "data.gate.worst": ("prints",), "data.gate.table": ("prints",),
    "data.print_settings.keys": ("prints",),
    "data.collisions": ("fits",), "data.clearances": ("fits",), "data.zones": ("fits",), "data.assembly_steps": ("fits",),
    "data.zones[].min_air_gap_mm": ("fits",), "data.mesh_engine": ("fits",),
    "data.connections": ("fits", "holds"),
    "data.sections": ("holds",), "data.sections_by_part": ("holds",),
    "data.zones_not_calculated": ("holds",), "data.calculated_only": ("holds",),
}
# Tipos de data.to_review[].type que la habilidad nombra (los que el diseño no quita y los que sí): se buscan en el
# código de los trabajadores.
TIPOS_A_MIRAR = ("datasheet_not_measured", "assumed_mass", "thread_without_data", "unverified_material",
                 "part_not_held_anywhere", "connection_with_gap", "tight_step", "assumed_zone_invaded", "gap_not_measured",
                 "hole_not_checked")

# Campos del recibo que la habilidad manda leer.
CAMPOS_DEL_RECIBO = ("verdict", "code", "message", "complete", "scope", "thresholds", "inputs", "data",
                     "context", "what_would_work")


def leer_json(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def names_of_electronics():
    """The fields and the values that the schemas of a design and of a part have: what electronics.md may name, and no other file of the skill."""
    names = set()

    def look(x):
        for k, v in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
            if k == "properties":
                names.update(v)
            elif k == "enum":
                names.update(e for e in v if isinstance(e, str))
            look(v)
    for name in ("design", "part"):
        look(leer_json(CONTRATOS / "electronics" / f"{name}.schema.json"))
    return names


def declaraciones():
    return {d["name"]: d for d in map(leer_json, sorted((CONTRATOS / "commands").glob("*.json")))}


def sin_bloques_de_codigo(texto):
    return re.sub(r"^```.*?^```", "", texto, flags=re.S | re.M)


def bloques_sh(texto):
    return re.findall(r"^```sh\n(.*?)^```", texto, flags=re.S | re.M)


def entre_acentos(texto):
    return re.findall(r"`([^`\n]+)`", texto)


def es_ruta_de_contratos(trozo):
    return re.fullmatch(r"contracts/[\w./-]+", trozo) is not None


def seccion(texto, titulo):
    m = re.search(rf"^## {re.escape(titulo)}\n(.*?)(?=^## |\Z)", texto, flags=re.S | re.M)
    assert m, f"the skill has no section «{titulo}»"
    return m.group(1)


def tabla(texto_seccion):
    """Filas de la primera tabla de la sección, como diccionarios cabecera -> celda."""
    lineas = [l for l in texto_seccion.splitlines() if l.startswith("|")]
    celdas = [[c.strip() for c in l.strip().strip("|").split("|")] for l in lineas]
    cabecera, filas = celdas[0], celdas[2:]
    return [dict(zip(cabecera, f)) for f in filas]


def ficheros():
    """{ruta relativa a la carpeta de la habilidad: texto} de SKILL.md y de todo lo que lee el agente con ella."""
    carpeta = HABILIDAD.parent
    rutas = [HABILIDAD] + sorted(p for p in carpeta.rglob("*.md") if p != HABILIDAD and p.name != "README.md")
    return {p.relative_to(carpeta).as_posix(): p.read_text(encoding="utf-8") for p in rutas}


class Habilidad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ficheros = ficheros()
        cls.entrada_md = cls.ficheros[HABILIDAD.name]
        # Lo que no es plantilla: los manuales.
        cls.manuales = {r: t for r, t in cls.ficheros.items() if not r.startswith("template/")}
        cls.texto = "\n".join(cls.ficheros.values())
        cls.ordenes = declaraciones()
        cls.recibo = leer_json(CONTRATOS / "receipt.schema.json")

    def entrada(self, orden):
        self.assertIn(orden, self.ordenes, f"«{orden}» is not a command declared in contracts/commands/")
        e = self.ordenes[orden]["input"]
        return set(e["properties"]), set(e.get("required", []))

    def test_la_cabecera_yaml_se_llama_talos_y_trae_descripcion(self):
        m = re.match(r"---\n(.*?)\n---\n", self.entrada_md, flags=re.S)
        self.assertTrue(m, "the skill does not start with a YAML header between two --- lines")
        campos = dict(l.split(":", 1) for l in m.group(1).splitlines() if ":" in l)
        self.assertEqual(campos.get("name", "").strip(), "talos")
        self.assertTrue(campos.get("description", "").strip(), "the header has no description")

    def test_nombra_todas_las_ordenes_declaradas(self):
        self.assertTrue(self.ordenes, "contracts/commands/ has no declarations")
        nombradas = set(entre_acentos(sin_bloques_de_codigo(self.texto)))
        faltan = sorted(set(self.ordenes) - nombradas)
        self.assertFalse(faltan, f"the skill does not name these commands: {faltan}")

    def test_los_argumentos_de_cada_ejemplo_existen_en_su_declaracion(self):
        ejemplos = []
        for bloque in bloques_sh(self.texto):
            ejemplos += re.findall(r"echo '(\{.*?\})' > args/\S+?\.([a-z_]+)\.json", bloque)
        self.assertTrue(ejemplos, "there is no `echo '{…}' > args/<something>.<command>.json` in the sh blocks")
        for args, orden in ejemplos:
            with self.subTest(orden=orden):
                propiedades, obligatorios = self.entrada(orden)
                claves = set(json.loads(args))
                self.assertEqual((sorted(claves - propiedades), sorted(obligatorios - claves)), ([], []),
                                 f"the example of {orden}: (arguments it does not declare, required ones missing)")

    def test_las_tablas_de_la_cadena_dan_a_cada_orden_campos_suyos_y_todos_sus_obligatorios(self):
        filas = []
        for texto in self.manuales.values():
            if re.search(r"^## The chain$", texto, flags=re.M):
                filas += tabla(seccion(texto, "The chain"))
        self.assertTrue(filas, "no table of «The chain» has rows")
        self.assertEqual([f["#"] for f in filas], [str(i + 1) for i in range(len(filas))],
                         "the steps of the chain are not consecutive across the files")
        self.assertEqual(sorted(entre_acentos(f["Command"])[0] for f in filas), sorted(self.ordenes),
                         "the chain does not carry each declared command once")
        for fila in filas:
            orden = entre_acentos(fila["Command"])[0]
            with self.subTest(fila=fila["#"], orden=orden):
                propiedades, obligatorios = self.entrada(orden)
                campos = {re.match(r"[a-z0-9_]+", c).group(0) for c in entre_acentos(fila["You give"])}
                self.assertEqual((sorted(campos - propiedades), sorted(obligatorios - campos)), ([], []),
                                 f"the row of {orden}: (fields it does not declare, required ones it does not give)")

    def test_cada_identificador_que_nombra_es_una_orden_un_campo_un_codigo_o_un_nombre_conocido(self):
        campos = set().union(*(set(d["input"]["properties"]) for d in self.ordenes.values()))
        codigos = {c["code"] for d in self.ordenes.values() for c in d["codes"]}
        codigos |= {c["code"] for c in leer_json(CONTRATOS / "core" / "codes.json")["codes"]}
        # El recibo en corto, el de una lista recortada y las partes de `explicar`, de sus esquemas.
        nucleo = CONTRATOS / "core"
        corto = set(leer_json(nucleo / "short-receipt.schema.json")["properties"])
        conocidos = set(self.ordenes) | campos | codigos | corto | OTROS_NOMBRES | set(TIPOS_A_MIRAR)
        nombrados = set()
        for ruta, texto in self.ficheros.items():
            suyos = names_of_electronics() | {"talos_trabajadores"} if ruta == "electronics.md" else set()
            for trozo in entre_acentos(sin_bloques_de_codigo(texto)):
                if es_ruta_de_contratos(trozo):
                    continue  # las rutas las mira test_las_rutas_de_contratos_que_nombra_existen
                nombrados |= set(IDENTIFICADOR.findall(CON_MARCADOR.sub("", trozo))) - suyos
        desconocidos = sorted(nombrados - conocidos)
        self.assertFalse(desconocidos, f"the skill names identifiers that do not exist: {desconocidos}")

    def test_los_tipos_a_mirar_que_nombra_existen_en_los_trabajadores(self):
        codigo = "".join(p.read_text(encoding="utf-8") for p in sorted(TRABAJADORES.rglob("*.py")))
        for tipo in TIPOS_A_MIRAR:
            with self.subTest(tipo=tipo):
                self.assertIn(f"`{tipo}`", self.texto, f"the skill no longer names «{tipo}»: remove it from the test")
                self.assertRegex(codigo, rf"[\"']{tipo}[\"']",
                                 f"no .py of the workers writes the type «{tipo}»")

    def test_los_que_el_diseno_no_quita_son_los_mismos_que_separa_el_informe_del_proyecto(self):
        informe = (RAIZ / "scripts" / "informe_proyecto.py").read_text(encoding="utf-8")
        no_quita = set(re.findall(r'"(\w+)"', re.search(r"^NO_QUITA = \((.*?)\)", informe, re.S | re.M).group(1)))
        frase = re.search(r"Those the design cannot remove today.*?: (.*?)\.", self.ficheros["receipts.md"], re.S).group(1)
        self.assertEqual(set(entre_acentos(frase)), no_quita)
        self.assertIn("hole_not_checked", no_quita)

    def test_dice_que_el_agujero_de_un_componente_se_declara_en_su_ficha(self):
        etapa = self.ficheros["stages/4-assembly.md"]
        self.assertRegex(etapa, r"`hole_not_checked`[^.]*`through`[^.]*`hole_diameter_mm`")

    def test_las_rutas_de_contratos_que_nombra_existen(self):
        # Quien lee la habilidad instalada no tiene el repositorio: lo que haga falta de contracts/ se pide a `explicar`.
        for nombre, texto in self.ficheros.items():
            with self.subTest(fichero=nombre):
                self.assertEqual([t for t in entre_acentos(texto) if es_ruta_de_contratos(t)], [])

    def test_cada_ruta_de_un_recibo_que_nombra_esta_en_el_recibo_de_su_orden(self):
        rutas = {t for texto in self.manuales.values() for t in entre_acentos(texto)
                 if re.fullmatch(r"(data|context|scope)(\.\w+(\[\])?)+", t)}
        self.assertEqual({r for r in rutas if r.startswith("data.")}, set(RUTAS_DEL_RECIBO),
                         "the paths the skill names are not those of RUTAS_DEL_RECIBO")
        codigo = "".join(p.read_text(encoding="utf-8") for p in sorted(TRABAJADORES.rglob("*.py")))
        for ruta in sorted(rutas):
            primero, *resto = ruta.replace("[]", "").split(".")
            de = RUTAS_DEL_RECIBO.get(ruta, tuple(self.ordenes))
            for orden in de:
                esquema = self.ordenes[orden]["data"] if primero == "data" else self.recibo["properties"][primero]
                for i, campo in enumerate(resto):
                    with self.subTest(ruta=ruta, orden=orden, campo=campo):
                        if "properties" not in esquema:   # abierto: que alguien lo escriba
                            self.assertGreater(i, 0)
                            self.assertRegex(codigo, rf"[\"']{campo}[\"']")
                            continue
                        self.assertIn(campo, esquema["properties"])
                        esquema = esquema["properties"][campo]

    def test_lo_que_no_es_de_serie_se_nombra_entero_donde_se_dice_que_no_se_toca_y_donde_se_cuenta(self):
        """D-120: los argumentos que mueven el veredicto, los de `corto.vara` de cada declaración. Los `overrides` de laminado
        son del agente y van aparte."""
        vara = {a for d in self.ordenes.values() for a in d["short"]["yardstick"]} - {"overrides"}
        self.assertIn("materials", vara)
        informe = self.manuales["stages/5-report.md"]
        no_se_toca = seccion(self.manuales["receipts.md"], "When something fails")
        for donde, texto in (("receipts.md", no_se_toca), ("5-report.md", informe)):
            with self.subTest(donde=donde):
                self.assertEqual(sorted(vara - set(entre_acentos(texto))), [])
        self.assertIn("`overrides`", informe)
        self.assertIn("`non_default`", informe)

    def test_quitar_un_redondeo_para_subir_el_coeficiente_no_arregla_la_pieza(self):
        """D-171: la esquina viva sale con más coeficiente que el mismo rincón redondeado. Se dice donde se lee qué falla en
        `holds`, que es cuando a un agente se le ocurre quitar el redondeo, y qué hacer en su lugar."""
        donde = " ".join(seccion(self.manuales["stages/4-assembly.md"], "Where the failures are").split())
        self.assertRegex(donde, r"\*\*Removing a fillet to raise the safety factor does not fix the part\*\*: "
                                r"[^.]*sharp corner[^.]*\. More radius or more material\.")

    def test_la_entrada_manda_leer_los_avisos_de_etapas(self):
        self.assertIn("warnings", entre_acentos(seccion(self.entrada_md, "Which stage is next")))

    def test_lo_que_talos_no_sabe_comprobar_se_dice_con_la_linea_que_busca_etapas(self):
        etapas = (RAIZ / "core" / "talos-ventana" / "src" / "etapas.rs").read_text(encoding="utf-8")
        self.assertIn('format!("- Not checked: {} on {}", c.orden, c.sobre)', etapas)
        self.assertRegex(self.manuales["stages/5-report.md"], r"`- Not checked: <command> on <assembly>\.json: <[^>]+>`")

    def test_los_campos_y_veredictos_de_leer_un_recibo_son_los_del_esquema(self):
        propiedades = self.recibo["properties"]
        nombrados = set(re.findall(r"[a-z_]+", " ".join(entre_acentos(self.texto))))
        for campo in CAMPOS_DEL_RECIBO:
            with self.subTest(campo=campo):
                self.assertTrue(campo in nombrados, f"the skill no longer names «{campo}»")
                self.assertIn(campo, propiedades, f"«{campo}» is not a property of receipt.schema.json")
        con_tabla = [t for t in self.manuales.values() if re.search(r"^## Reading a receipt$", t, flags=re.M)]
        self.assertEqual(len(con_tabla), 1, "«Reading a receipt» has to be in one file only")
        filas = tabla(seccion(con_tabla[0], "Reading a receipt"))
        veredictos = [entre_acentos(f["Verdict"])[0] for f in filas]
        self.assertEqual(sorted(veredictos), sorted(propiedades["verdict"]["enum"]),
                         "the verdicts of the table are not the verdict enum of receipt.schema.json")
        self.assertEqual(len(veredictos), len(set(veredictos)), f"repeated verdict in the table: {veredictos}")

    def test_la_entrada_manda_a_cada_fichero_y_cada_fichero_existe(self):
        nombrados = {m for m in entre_acentos(self.entrada_md) if re.fullmatch(r"[\w/-]+\.md", m)}
        # Los del proyecto (PROJECT.md, PROGRESS.md) no son de la habilidad.
        self.assertEqual(nombrados - {"PROJECT.md", "PROGRESS.md"}, set(self.manuales) - {HABILIDAD.name},
                         "the entry file does not send to the same files that are in the folder")
        self.assertIn("template/", entre_acentos(self.entrada_md))

    def test_cada_etapa_tiene_su_manual_y_su_plantilla_y_manda_pedir_solo_lo_de_sus_ordenes(self):
        filas = tabla(seccion(self.entrada_md, "Which stage is next"))
        self.assertEqual(len(filas), len(ETAPAS))
        for fila, (numero, (nombre, suyas)) in zip(filas, ETAPAS.items()):
            with self.subTest(etapa=numero):
                self.assertTrue(fila["Stage"].startswith(f"{numero} "), fila)
                self.assertIn(f"stages/{nombre}.md", entre_acentos(fila["File"]))
                self.assertEqual(set(entre_acentos(fila["Commands"])), set(suyas))
                manual = self.ficheros[f"stages/{nombre}.md"]
                for parte in ("**In:**", "**Out:**", "**Closed by"):
                    self.assertIn(parte, manual)
                # Pide el manual de sus órdenes y de ninguna otra.
                pide = {o for frase in re.findall(r"`talos explain[^.]*\.", manual) for o in self.ordenes
                        if re.search(rf"\b{o}\b", frase)}
                self.assertEqual(pide, set(suyas), "the commands whose manual it tells to ask for")
                plantilla = self.ficheros[f"template/stages/{nombre}.md"]
                cabeceras = list(tabla(plantilla)[0])
                self.assertEqual(cabeceras, ["In", "Out", "Check"])
                self.assertIn(f"`stages/{nombre}.md` of the `talos` skill", plantilla)

    def test_la_pagina_del_proyecto_lleva_lo_que_hace_falta_para_seguir(self):
        pagina = self.ficheros["template/PROJECT.md"]
        titulos = re.findall(r"^## (.+)$", pagina, flags=re.M)
        self.assertEqual(titulos, ["Goal", "Components and slicing", "Measurements and decisions by the person", "Sign-offs",
                                   "Where it stands"])
        vales = re.findall(r"^- (\d) (\w+): (.+)$", seccion(pagina, "Sign-offs"), flags=re.M)
        self.assertEqual(vales, [("1", "Brief", "no sign-off"), ("2", "Shape", "no sign-off"), ("5", "Report", "no sign-off")])
        for que in ("Current stage", "What is missing", "Tried and ruled out"):
            self.assertIn(que, seccion(pagina, "Where it stands"))

    def test_cada_fichero_se_lee_de_una_vez(self):
        for ruta, texto in self.ficheros.items():
            tope = (MAX_LINEAS_ENTRADA if ruta == HABILIDAD.name else MAX_LINEAS_PROYECTO if ruta.endswith("PROJECT.md")
                    else MAX_LINEAS_PLANTILLA if ruta.startswith("template/") else MAX_LINES_ELECTRONICS if ruta == "electronics.md" else MAX_LINEAS)
            with self.subTest(fichero=ruta):
                n = len(texto.splitlines())
                self.assertLessEqual(n, tope, f"{ruta} has {n} lines; the limit is {tope}")

    def test_lo_que_lee_un_agente_en_una_etapa_cabe_en_su_presupuesto(self):
        for numero, (nombre, suyas) in ETAPAS.items():
            lee = [HABILIDAD.name, f"stages/{nombre}.md"] + (["receipts.md"] if suyas else [])
            lee += ["template/PROJECT.md", f"template/stages/{nombre}.md"]
            n = sum(len(self.ficheros[r]) for r in lee)
            with self.subTest(etapa=numero):
                self.assertLessEqual(n, MAX_CARACTERES_ETAPA, f"stage {numero} is {n} characters")


if __name__ == "__main__":
    unittest.main()
