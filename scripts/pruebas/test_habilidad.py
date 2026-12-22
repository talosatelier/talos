"""Pruebas de habilidad/ contra los contratos.

La habilidad nombra órdenes, campos de entrada, códigos y rutas de contratos. Si un contrato cambia y la
habilidad no, el agente que la lee recibe instrucciones falsas: estas pruebas lo cazan.

La habilidad va por etapas (D-097): SKILL.md es la entrada y remite a los ficheros de su carpeta (etapas/*.md,
recibos.md, plantilla/). Lo que se comprueba de lo que nombra se comprueba en todos ellos; README.md no es para el agente.

Por defecto leen la habilidad y los contratos del repo; para probar otra copia:
TALOS_HABILIDAD=<ruta de un SKILL.md, con lo demás en su carpeta> y TALOS_CONTRATOS=<carpeta con la forma de contratos/>.
"""

import json
import os
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
HABILIDAD = Path(os.environ.get("TALOS_HABILIDAD", RAIZ / "habilidad" / "SKILL.md"))
CONTRATOS = Path(os.environ.get("TALOS_CONTRATOS", RAIZ / "contratos"))
TRABAJADORES = RAIZ / "trabajadores" / "talos_trabajadores"
# Lo que se lee de una vez: la entrada, en una pantalla larga; cada fichero, en una página.
MAX_LINEAS_ENTRADA = 60
MAX_LINEAS = 70
MAX_LINEAS_PROYECTO = 60   # PROYECTO.md: lo que lee cada agente que llega (la misma cifra que `talos etapas`)
MAX_LINEAS_PLANTILLA = 25  # una etapa de la plantilla, de una pantalla como mucho
# Caracteres de los manuales de una etapa (SKILL.md, su fichero y, en la 3 y la 4, recibos.md) sin las respuestas de
# `explicar`, que se miden en nucleo/talos-mcp/tests/. Unos 7 000 tokens: en la transcripción de C9 este texto salió a
# 2,15 caracteres por token.
MAX_CARACTERES_ETAPA = 15000
ETAPAS = {1: ("1-encargo", ()), 2: ("2-forma", ()), 3: ("3-piezas", ("se_imprime", "medir")),
          4: ("4-conjunto", ("encaja", "simula", "aguanta")), 5: ("5-informe", ())}

IDENTIFICADOR = re.compile(r"(?<![A-Za-z0-9_])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![A-Za-z0-9_])")
# `sostener_<junta>`, `bloqueo_<junta>`: nombres con marcador, no identificadores; se quitan antes de buscar.
CON_MARCADOR = re.compile(r"[a-z][a-z0-9_]*_<[a-z_]+>")

# Nombres con guion bajo que la habilidad usa y no son orden, campo de entrada ni código. Lista mínima.
OTROS_NOMBRES = {
    "id_trabajo",          # recibo.schema.json, propiedad de primer nivel
    "que_si_funcionaria",  # recibo.schema.json, propiedad de primer nivel
    "no_cubre",            # recibo.schema.json, alcance.no_cubre
    "ruta_detalle",        # recibo.schema.json, contexto.ruta_detalle
    "a_mirar",             # recibo.schema.json, veredicto y datos.a_mirar
    "no_evaluable",        # recibo.schema.json, veredicto (lo cruza con el enum la prueba de «Leer un recibo»)
    "punto_mm",            # cargas.schema.json y datos de aguanta
    "carpeta_base",        # adaptador MCP, argumento de cada herramienta (nucleo/talos-mcp)
    "motor_de_malla",      # contratos/ordenes/encaja.json, datos.motor_de_malla (desde 0.5.0, F2b)
    "sin_ejecutor",        # nucleo/explicacion.schema.json, lista de órdenes sin ejecutor
    "actuador_cuerpo_en",  # conjunto.schema.json, juntas[].actuador_cuerpo_en (D-070)
    "secciones_por_pieza", # datos de aguanta, qué piezas tienen secciones calculadas (D-072)
    "zonas_sin_calcular",  # datos de aguanta, las zonas que pueden mandar y no se saben calcular (D-173)
    "lo_calculado",        # datos de aguanta, el menor coeficiente de lo que sí se calculó (D-173)
    "hueco_mm",            # datos de encaja, uniones[].hueco_mm (D-067)
    "aire_min_mm",         # datos de encaja, zonas[].aire_min_mm (D-068)
    "aprieta_luego",       # datos de encaja, a_mirar[] de tipo paso_justo (D-067)
    "diametro_agujero_mm", # ficha.schema.json, rosca de una fijación
    "no_coinciden",        # talos-etapas/1, motivo de una comprobación (D-096)
    "no_se_puede_comprobar",  # talos-etapas/1, motivo de una comprobación que TALOS no sabe hacer (D-122)
    "mas_justa",           # nucleo/recibo-corto.schema.json, de una lista recortada (D-120)
    "n_zonas_falla",       # datos.puerta de se_imprime: cuántas zonas con falla hay
}
# Ruta de un campo del recibo que nombra la habilidad → las órdenes en cuyo recibo está. Se mira que es así contra el
# esquema de su `datos` y, donde el esquema está abierto, contra lo que escriben los trabajadores.
CON_A_MIRAR = ("encaja", "simula", "aguanta")
RUTAS_DEL_RECIBO = {
    "datos.a_mirar": CON_A_MIRAR, "datos.a_mirar[].tipo": CON_A_MIRAR,
    # Lo que hay que mirar de se_imprime no está en `zonas`: solo lleva lo que falla (test_resumen.py de la puerta).
    "datos.puerta.zonas": ("se_imprime",), "datos.puerta.peores": ("se_imprime",), "datos.puerta.tabla": ("se_imprime",),
    "datos.impresion.claves": ("se_imprime",),
    "datos.choques": ("encaja",), "datos.holguras": ("encaja",), "datos.zonas": ("encaja",), "datos.montaje": ("encaja",),
    "datos.zonas[].aire_min_mm": ("encaja",), "datos.motor_de_malla": ("encaja",),
    "datos.uniones": ("encaja", "aguanta"),
    "datos.secciones": ("aguanta",), "datos.secciones_por_pieza": ("aguanta",),
    "datos.zonas_sin_calcular": ("aguanta",), "datos.lo_calculado": ("aguanta",),
}
# Tipos de datos.a_mirar[].tipo que la habilidad nombra (los que el diseño no quita y los que sí): se buscan en el
# código de los trabajadores.
TIPOS_A_MIRAR = ("ficha_sin_medir", "masa_supuesta", "rosca_sin_dato", "material_sin_contrastar",
                 "pieza_sin_sujecion", "union_con_hueco", "paso_justo", "zona_supuesta_invadida", "hueco_sin_medir",
                 "agujero_sin_comprobar")

# Campos del recibo que la habilidad manda leer.
CAMPOS_DEL_RECIBO = ("veredicto", "codigo", "mensaje", "completo", "alcance", "umbrales", "entradas", "datos",
                     "contexto", "que_si_funcionaria")


def leer_json(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def declaraciones():
    return {d["nombre"]: d for d in map(leer_json, sorted((CONTRATOS / "ordenes").glob("*.json")))}


def sin_bloques_de_codigo(texto):
    return re.sub(r"^```.*?^```", "", texto, flags=re.S | re.M)


def bloques_sh(texto):
    return re.findall(r"^```sh\n(.*?)^```", texto, flags=re.S | re.M)


def entre_acentos(texto):
    return re.findall(r"`([^`\n]+)`", texto)


def es_ruta_de_contratos(trozo):
    return re.fullmatch(r"contratos/[\w./-]+", trozo) is not None


def seccion(texto, titulo):
    m = re.search(rf"^## {re.escape(titulo)}\n(.*?)(?=^## |\Z)", texto, flags=re.S | re.M)
    assert m, f"la habilidad no tiene la sección «{titulo}»"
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
        cls.manuales = {r: t for r, t in cls.ficheros.items() if not r.startswith("plantilla/")}
        cls.texto = "\n".join(cls.ficheros.values())
        cls.ordenes = declaraciones()
        cls.recibo = leer_json(CONTRATOS / "recibo.schema.json")

    def entrada(self, orden):
        self.assertIn(orden, self.ordenes, f"«{orden}» no es una orden declarada en contratos/ordenes/")
        e = self.ordenes[orden]["entrada"]
        return set(e["properties"]), set(e.get("required", []))

    def test_la_cabecera_yaml_se_llama_talos_y_trae_descripcion(self):
        m = re.match(r"---\n(.*?)\n---\n", self.entrada_md, flags=re.S)
        self.assertTrue(m, "la habilidad no empieza con una cabecera YAML entre dos líneas ---")
        campos = dict(l.split(":", 1) for l in m.group(1).splitlines() if ":" in l)
        self.assertEqual(campos.get("name", "").strip(), "talos")
        self.assertTrue(campos.get("description", "").strip(), "la cabecera no trae description")

    def test_nombra_todas_las_ordenes_declaradas(self):
        self.assertTrue(self.ordenes, "contratos/ordenes/ no tiene declaraciones")
        nombradas = set(entre_acentos(sin_bloques_de_codigo(self.texto)))
        faltan = sorted(set(self.ordenes) - nombradas)
        self.assertFalse(faltan, f"la habilidad no nombra estas órdenes: {faltan}")

    def test_los_argumentos_de_cada_ejemplo_existen_en_su_declaracion(self):
        ejemplos = []
        for bloque in bloques_sh(self.texto):
            ejemplos += re.findall(r"echo '(\{.*?\})' > args/\S+?\.([a-z_]+)\.json", bloque)
        self.assertTrue(ejemplos, "no hay ningún `echo '{…}' > args/<algo>.<orden>.json` en los bloques sh")
        for args, orden in ejemplos:
            with self.subTest(orden=orden):
                propiedades, obligatorios = self.entrada(orden)
                claves = set(json.loads(args))
                self.assertEqual((sorted(claves - propiedades), sorted(obligatorios - claves)), ([], []),
                                 f"el ejemplo de {orden}: (argumentos que no declara, obligatorios que faltan)")

    def test_las_tablas_de_la_cadena_dan_a_cada_orden_campos_suyos_y_todos_sus_obligatorios(self):
        filas = []
        for texto in self.manuales.values():
            if re.search(r"^## The chain$", texto, flags=re.M):
                filas += tabla(seccion(texto, "The chain"))
        self.assertTrue(filas, "ninguna tabla de «The chain» tiene filas")
        self.assertEqual([f["#"] for f in filas], [str(i + 1) for i in range(len(filas))],
                         "los pasos de la cadena no van seguidos entre los ficheros")
        self.assertEqual(sorted(entre_acentos(f["Command"])[0] for f in filas), sorted(self.ordenes),
                         "la cadena no lleva cada orden declarada una vez")
        for fila in filas:
            orden = entre_acentos(fila["Command"])[0]
            with self.subTest(fila=fila["#"], orden=orden):
                propiedades, obligatorios = self.entrada(orden)
                campos = {re.match(r"[a-z0-9_]+", c).group(0) for c in entre_acentos(fila["You give"])}
                self.assertEqual((sorted(campos - propiedades), sorted(obligatorios - campos)), ([], []),
                                 f"la fila de {orden}: (campos que no declara, obligatorios que no da)")

    def test_cada_identificador_que_nombra_es_una_orden_un_campo_un_codigo_o_un_nombre_conocido(self):
        campos = set().union(*(set(d["entrada"]["properties"]) for d in self.ordenes.values()))
        codigos = {c["codigo"] for d in self.ordenes.values() for c in d["codigos"]}
        codigos |= {c["codigo"] for c in leer_json(CONTRATOS / "nucleo" / "codigos.json")["codigos"]}
        # El recibo en corto, el de una lista recortada y las partes de `explicar`, de sus esquemas.
        nucleo = CONTRATOS / "nucleo"
        corto = set(leer_json(nucleo / "recibo-corto.schema.json")["properties"])
        conocidos = set(self.ordenes) | campos | codigos | corto | OTROS_NOMBRES | set(TIPOS_A_MIRAR)
        nombrados = set()
        for trozo in entre_acentos(sin_bloques_de_codigo(self.texto)):
            if es_ruta_de_contratos(trozo):
                continue  # las rutas las mira test_las_rutas_de_contratos_que_nombra_existen
            nombrados |= set(IDENTIFICADOR.findall(CON_MARCADOR.sub("", trozo)))
        desconocidos = sorted(nombrados - conocidos)
        self.assertFalse(desconocidos, f"la habilidad nombra identificadores que no existen: {desconocidos}")

    def test_los_tipos_a_mirar_que_nombra_existen_en_los_trabajadores(self):
        codigo = "".join(p.read_text(encoding="utf-8") for p in sorted(TRABAJADORES.rglob("*.py")))
        for tipo in TIPOS_A_MIRAR:
            with self.subTest(tipo=tipo):
                self.assertIn(f"`{tipo}`", self.texto, f"la habilidad ya no nombra «{tipo}»: quitarlo de la prueba")
                self.assertRegex(codigo, rf"[\"']{tipo}[\"']",
                                 f"ningún .py de los trabajadores escribe el tipo «{tipo}»")

    def test_los_que_el_diseno_no_quita_son_los_mismos_que_separa_el_informe_del_proyecto(self):
        informe = (RAIZ / "scripts" / "informe_proyecto.py").read_text(encoding="utf-8")
        no_quita = set(re.findall(r'"(\w+)"', re.search(r"^NO_QUITA = \((.*?)\)", informe, re.S | re.M).group(1)))
        frase = re.search(r"Those the design cannot remove today.*?: (.*?)\.", self.ficheros["recibos.md"], re.S).group(1)
        self.assertEqual(set(entre_acentos(frase)), no_quita)
        self.assertIn("agujero_sin_comprobar", no_quita)

    def test_dice_que_el_agujero_de_un_componente_se_declara_en_su_ficha(self):
        etapa = self.ficheros["etapas/4-conjunto.md"]
        self.assertRegex(etapa, r"`agujero_sin_comprobar`[^.]*`paso`[^.]*`diametro_agujero_mm`")

    def test_las_rutas_de_contratos_que_nombra_existen(self):
        # Quien lee la habilidad instalada no tiene el repositorio: lo que haga falta de contratos/ se pide a `explicar`.
        for nombre, texto in self.ficheros.items():
            with self.subTest(fichero=nombre):
                self.assertEqual([t for t in entre_acentos(texto) if es_ruta_de_contratos(t)], [])

    def test_cada_ruta_de_un_recibo_que_nombra_esta_en_el_recibo_de_su_orden(self):
        rutas = {t for texto in self.manuales.values() for t in entre_acentos(texto)
                 if re.fullmatch(r"(datos|contexto|alcance)(\.\w+(\[\])?)+", t)}
        self.assertEqual({r for r in rutas if r.startswith("datos.")}, set(RUTAS_DEL_RECIBO),
                         "las rutas que nombra la habilidad no son las de RUTAS_DEL_RECIBO")
        codigo = "".join(p.read_text(encoding="utf-8") for p in sorted(TRABAJADORES.rglob("*.py")))
        for ruta in sorted(rutas):
            primero, *resto = ruta.replace("[]", "").split(".")
            de = RUTAS_DEL_RECIBO.get(ruta, tuple(self.ordenes))
            for orden in de:
                esquema = self.ordenes[orden]["datos"] if primero == "datos" else self.recibo["properties"][primero]
                for i, campo in enumerate(resto):
                    with self.subTest(ruta=ruta, orden=orden, campo=campo):
                        if "properties" not in esquema:   # abierto: que alguien lo escriba
                            self.assertGreater(i, 0)
                            self.assertRegex(codigo, rf"[\"']{campo}[\"']")
                            continue
                        self.assertIn(campo, esquema["properties"])
                        esquema = esquema["properties"][campo]

    def test_lo_que_no_es_de_serie_se_nombra_entero_donde_se_dice_que_no_se_toca_y_donde_se_cuenta(self):
        """D-120: los argumentos que mueven el veredicto, los de `corto.vara` de cada declaración. Los `cambios` de laminado
        son del agente y van aparte."""
        vara = {a for d in self.ordenes.values() for a in d["corto"]["vara"]} - {"cambios"}
        self.assertIn("materiales", vara)
        informe = self.manuales["etapas/5-informe.md"]
        no_se_toca = seccion(self.manuales["recibos.md"], "When something fails")
        for donde, texto in (("recibos.md", no_se_toca), ("5-informe.md", informe)):
            with self.subTest(donde=donde):
                self.assertEqual(sorted(vara - set(entre_acentos(texto))), [])
        self.assertIn("`cambios`", informe)
        self.assertIn("`no_de_serie`", informe)

    def test_quitar_un_redondeo_para_subir_el_coeficiente_no_arregla_la_pieza(self):
        """D-171: la esquina viva sale con más coeficiente que el mismo rincón redondeado. Se dice donde se lee qué falla en
        `aguanta`, que es cuando a un agente se le ocurre quitar el redondeo, y qué hacer en su lugar."""
        donde = " ".join(seccion(self.manuales["etapas/4-conjunto.md"], "Where the failures are").split())
        self.assertRegex(donde, r"\*\*Removing a fillet to raise the coefficient does not fix the part\*\*: "
                                r"[^.]*sharp corner[^.]*\. More radius or more material\.")

    def test_la_entrada_manda_leer_los_avisos_de_etapas(self):
        self.assertIn("avisos", entre_acentos(seccion(self.entrada_md, "Which stage is next")))

    def test_lo_que_talos_no_sabe_comprobar_se_dice_con_la_linea_que_busca_etapas(self):
        etapas = (RAIZ / "nucleo" / "talos-ventana" / "src" / "etapas.rs").read_text(encoding="utf-8")
        self.assertIn('format!("- Sin comprobar: {} sobre {}", c.orden, c.sobre)', etapas)
        self.assertRegex(self.manuales["etapas/5-informe.md"], r"`- Sin comprobar: <command> sobre <assembly>\.json: <[^>]+>`")

    def test_los_campos_y_veredictos_de_leer_un_recibo_son_los_del_esquema(self):
        propiedades = self.recibo["properties"]
        nombrados = set(re.findall(r"[a-z_]+", " ".join(entre_acentos(self.texto))))
        for campo in CAMPOS_DEL_RECIBO:
            with self.subTest(campo=campo):
                self.assertTrue(campo in nombrados, f"la habilidad ya no nombra «{campo}»")
                self.assertIn(campo, propiedades, f"«{campo}» no es propiedad de recibo.schema.json")
        con_tabla = [t for t in self.manuales.values() if re.search(r"^## Reading a receipt$", t, flags=re.M)]
        self.assertEqual(len(con_tabla), 1, "«Reading a receipt» tiene que estar en un solo fichero")
        filas = tabla(seccion(con_tabla[0], "Reading a receipt"))
        veredictos = [entre_acentos(f["Verdict"])[0] for f in filas]
        self.assertEqual(sorted(veredictos), sorted(propiedades["veredicto"]["enum"]),
                         "los veredictos de la tabla no son el enum de veredicto de recibo.schema.json")
        self.assertEqual(len(veredictos), len(set(veredictos)), f"veredicto repetido en la tabla: {veredictos}")

    def test_la_entrada_manda_a_cada_fichero_y_cada_fichero_existe(self):
        nombrados = {m for m in entre_acentos(self.entrada_md) if re.fullmatch(r"[\w/-]+\.md", m)}
        # Los del proyecto (PROYECTO.md, AVANCE.md) no son de la habilidad.
        self.assertEqual(nombrados - {"PROYECTO.md", "AVANCE.md"}, set(self.manuales) - {HABILIDAD.name},
                         "la entrada no manda a los mismos ficheros que hay en la carpeta")
        self.assertIn("plantilla/", entre_acentos(self.entrada_md))

    def test_cada_etapa_tiene_su_manual_y_su_plantilla_y_manda_pedir_solo_lo_de_sus_ordenes(self):
        filas = tabla(seccion(self.entrada_md, "Which stage is next"))
        self.assertEqual(len(filas), len(ETAPAS))
        for fila, (numero, (nombre, suyas)) in zip(filas, ETAPAS.items()):
            with self.subTest(etapa=numero):
                self.assertTrue(fila["Stage"].startswith(f"{numero} "), fila)
                self.assertIn(f"etapas/{nombre}.md", entre_acentos(fila["File"]))
                self.assertEqual(set(entre_acentos(fila["Commands"])), set(suyas))
                manual = self.ficheros[f"etapas/{nombre}.md"]
                for parte in ("**In:**", "**Out:**", "**Closed by"):
                    self.assertIn(parte, manual)
                # Pide el manual de sus órdenes y de ninguna otra.
                pide = {o for frase in re.findall(r"`talos explicar[^.]*\.", manual) for o in self.ordenes
                        if re.search(rf"\b{o}\b", frase)}
                self.assertEqual(pide, set(suyas), "las órdenes de las que manda pedir el manual")
                plantilla = self.ficheros[f"plantilla/etapas/{nombre}.md"]
                cabeceras = list(tabla(plantilla)[0])
                self.assertEqual(cabeceras, ["In", "Out", "Check"])
                self.assertIn(f"`etapas/{nombre}.md` of the `talos` skill", plantilla)

    def test_la_pagina_del_proyecto_lleva_lo_que_hace_falta_para_seguir(self):
        pagina = self.ficheros["plantilla/PROYECTO.md"]
        titulos = re.findall(r"^## (.+)$", pagina, flags=re.M)
        self.assertEqual(titulos, ["Goal", "Components and slicing", "Measurements and decisions by the person", "Vales",
                                   "Where it stands"])
        vales = re.findall(r"^- (\d) (\w+): (.+)$", seccion(pagina, "Vales"), flags=re.M)
        self.assertEqual(vales, [("1", "Encargo", "sin vale"), ("2", "Forma", "sin vale"), ("5", "Informe", "sin vale")])
        for que in ("Current stage", "What is missing", "Tried and ruled out"):
            self.assertIn(que, seccion(pagina, "Where it stands"))

    def test_cada_fichero_se_lee_de_una_vez(self):
        for ruta, texto in self.ficheros.items():
            tope = (MAX_LINEAS_ENTRADA if ruta == HABILIDAD.name else MAX_LINEAS_PROYECTO if ruta.endswith("PROYECTO.md")
                    else MAX_LINEAS_PLANTILLA if ruta.startswith("plantilla/") else MAX_LINEAS)
            with self.subTest(fichero=ruta):
                n = len(texto.splitlines())
                self.assertLessEqual(n, tope, f"{ruta} tiene {n} líneas; el tope es {tope}")

    def test_lo_que_lee_un_agente_en_una_etapa_cabe_en_su_presupuesto(self):
        for numero, (nombre, suyas) in ETAPAS.items():
            lee = [HABILIDAD.name, f"etapas/{nombre}.md"] + (["recibos.md"] if suyas else [])
            lee += ["plantilla/PROYECTO.md", f"plantilla/etapas/{nombre}.md"]
            n = sum(len(self.ficheros[r]) for r in lee)
            with self.subTest(etapa=numero):
                self.assertLessEqual(n, MAX_CARACTERES_ETAPA, f"la etapa {numero} son {n} caracteres")


if __name__ == "__main__":
    unittest.main()
