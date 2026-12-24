"""Pruebas de scripts/informe_proyecto.py (solo biblioteca estándar: corren con el python3 del sistema, en el CI).

Cada prueba monta en una carpeta temporal un proyecto mínimo con recibos sintéticos con la forma de los de verdad
(`se_imprime`, `medir` y `simula` de una pieza) y su carpeta de estado (cada recibo publicado en
`estado/trabajos/<id_trabajo>/recibo.json`, su `peticion.json` y el `salida/cargas.json` de `simula`), y cambia lo que
mira. Las láminas se omiten (`--sin-laminas`) salvo en la prueba que mira qué pasa sin CadQuery."""

import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import informe_proyecto as I  # noqa: E402

FECHA = "2026-12-01T12:00+01:00"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Proyecto:
    """Un proyecto sintético con su carpeta de estado."""

    def __init__(self, raiz: Path):
        self.raiz = raiz
        self.p = raiz / "proyecto"
        self.e = raiz / "estado"
        (self.p / "recibos").mkdir(parents=True)
        (self.e / "trabajos").mkdir(parents=True)
        self.salida = raiz / "expediente.html"
        self.como_terminal = False

    def fichero(self, ruta: str, contenido) -> bytes:
        b = contenido if isinstance(contenido, bytes) else contenido.encode("utf-8")
        f = self.p / ruta
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b)
        return b

    def recibo(self, nombre, orden, veredicto="pasa", codigo="medido", mensaje="Medido.", entradas=(), datos=None,
               version="0.1.0", no_cubre=("the printed part",), publicar=True, peticion=None, id_trabajo=None,
               como_terminal=False):
        """El recibo en `recibos/<nombre>` y, si `publicar`, en el estado. `como_terminal`: el de `recibos/` con las
        claves ordenadas y un salto de línea final (como `talos … > recibos/x.json`); el publicado, con sangría."""
        d = {"formato": "talos-recibo/1", "orden": orden, "version_orden": version,
             "id_trabajo": id_trabajo or sha(nombre.encode()), "veredicto": veredicto, "codigo": codigo,
             "mensaje": mensaje, "completo": True,
             "entradas": [{"papel": papel, "ruta": ruta, "sha256": sha((self.p / ruta).read_bytes()),
                           "bytes": (self.p / ruta).stat().st_size} for papel, ruta in entradas],
             "herramientas": [{"nombre": "talos_trabajadores", "version": "0.1.0"}],
             "umbrales": {}, "alcance": {"medido_sobre": "the solid", "no_cubre": list(no_cubre)},
             "contexto": {"generado": "2026-12-01T16:07:02.752+01:00", "segundos": 1.4,
                          "ruta_detalle": f"/otra/carpeta/trabajos/{sha(nombre.encode())}"},
             "datos": datos if datos is not None else {}}
        b = json.dumps(d, ensure_ascii=False, indent=2).encode("utf-8")
        local = (json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8") \
            if como_terminal or self.como_terminal else b
        (self.p / "recibos" / nombre).write_bytes(local)
        if publicar and re.fullmatch(r"[0-9a-f]{16,64}", d["id_trabajo"]):
            t = self.e / "trabajos" / d["id_trabajo"]
            t.mkdir(parents=True, exist_ok=True)
            (t / "recibo.json").write_bytes(b)
            (t / "peticion.json").write_text(json.dumps(peticion or {
                "formato": "talos-trabajo/1", "id_trabajo": d["id_trabajo"], "orden": orden,
                "entradas": d["entradas"], "umbrales": {}, "parametros": {}}), encoding="utf-8")
        return d

    def trabajo(self, nombre_recibo: str) -> Path:
        d = json.loads((self.p / "recibos" / nombre_recibo).read_text(encoding="utf-8"))
        return self.e / "trabajos" / d["id_trabajo"]


def base(raiz: Path, medir=None, simula_a_mirar=True, se_imprime_a_mirar=True, completo=True,
         como_terminal=False) -> Proyecto:
    """Proyecto con una pieza (`pata`) y la cadena entera: se_imprime, medir, simula y (si `completo`) encaja y
    aguanta, todos publicados. Sin `completo`, solo los tres primeros."""
    P = Proyecto(raiz)
    P.como_terminal = como_terminal
    P.fichero("piezas/pata.step", "ISO-10303-21;\nsintetico pata\n")
    P.fichero("proyecto.3mf", b"PK sintetico")
    P.fichero("fichas/servo.json", '{"formato": "talos-ficha/1"}')
    P.fichero("conjunto.json", json.dumps({"formato": "talos-conjunto/1", "nombre": "pata_de_prueba",
                                            "piezas": [{"id": "pata", "solido": "piezas/pata.step"}],
                                            "juntas": [{"id": "rodilla", "limites_grados": [-90, 90]}]}))
    P.fichero("AVANCE.md", "# Diario\n\n- 1 · first version <b>in bold</b>\n")
    peores = [{"capas": "20–20", "comprobacion": "anchos", "medida": "Gap infill of 0.094 mm (min. 0.2), 3 stretches",
               "n_grupos": 1, "n_hallazgos": 1, "nivel": "a_mirar"}]
    P.recibo("pata.se_imprime.json", "se_imprime", version="0.6.0",
             veredicto="a_mirar" if se_imprime_a_mirar else "pasa",
             codigo="listo_con_a_mirar" if se_imprime_a_mirar else "listo",
             mensaje="It prints, with findings to review: 1." if se_imprime_a_mirar else "It prints.",
             entradas=[("pieza", "piezas/pata.step"), ("proyecto", "proyecto.3mf")],
             datos={"puerta": {"peores": peores if se_imprime_a_mirar else [], "peores_fuera": 0, "zonas": [],
                               "n_zonas_falla": 0,
                               "tabla": [{"comprobacion": "anchos", "nivel": "a_mirar", "hallazgos": 1,
                                          "cuentan": 1}] if se_imprime_a_mirar else []}},
             no_cubre=("overhangs and bridges", "the printed part"))
    P.recibo("pata.medir.json", "medir",
             entradas=[("impresion", "recibos/pata.se_imprime.json"), ("solido", "piezas/pata.step")],
             datos=medir if medir is not None else {"masa": {"valor_g": 3.87, "origen": "laminado"},
                                                    "volumen_mm3": 5077.465492},
             mensaje="Measured: 5077.465 mm³, 3.87 g from slicing.")
    cargas = P.fichero("cargas.json", '{"formato": "talos-cargas/1", "casos": []}')
    a_mirar = [{"tipo": "ficha_sin_medir", "texto": "the stall torque of servo at 5 V is «fuente» (not measured)"},
               {"tipo": "actuador_sin_uniones", "texto": "servo has no connections on one side"}]
    P.recibo("conjunto.simula.json", "simula", veredicto="a_mirar" if simula_a_mirar else "pasa",
             codigo="sostiene_sin_contrastar" if simula_a_mirar else "sostiene",
             mensaje="Enough torque, with a margin of 12.043× (rodilla).",
             entradas=[("conjunto", "conjunto.json"), ("ficha", "fichas/servo.json"),
                       ("medida", "recibos/pata.medir.json"), ("solido", "piezas/pata.step")],
             datos={"a_mirar": a_mirar if simula_a_mirar else [], "masa_total_g": 135.351508,
                    "cargas": {"ruta": "salida/cargas.json", "sha256": sha(cargas)},
                    "juntas": [{"id": "rodilla", "par_max_nm": 0.043176867, "par_bloqueo_nm": 0.52,
                                "margen": 12.043486249, "postura": {"rodilla": 90.0}}]},
             no_cubre=("the printed part", "impacts"))
    sal = P.trabajo("conjunto.simula.json") / "salida"
    sal.mkdir()
    (sal / "cargas.json").write_bytes(cargas)
    if completo:
        P.recibo("conjunto.encaja.json", "encaja", codigo="encaja", mensaje="It fits.",
                 entradas=[("conjunto", "conjunto.json"), ("solido", "piezas/pata.step")],
                 datos={"holguras": [], "uniones": [], "zonas": []}, no_cubre=("the printed part",))
        P.recibo("conjunto.aguanta.json", "aguanta", codigo="aguanta", mensaje="It holds: lowest safety factor 7.78.",
                 entradas=[("cargas", "cargas.json"), ("conjunto", "conjunto.json"),
                           ("impresion", "recibos/pata.se_imprime.json"), ("medida", "recibos/pata.medir.json"),
                           ("simulacion", "recibos/conjunto.simula.json"), ("solido", "piezas/pata.step")],
                 datos={"coeficiente_min": 7.784, "donde": "the section of pata", "uniones": [], "secciones": []},
                 no_cubre=("impacts",))
    return P


class Informe(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def correr(self, P: Proyecto, *extra, estado=True, laminas=False):
        args = [str(P.p), "--salida", str(P.salida), "--fecha", FECHA]
        if estado:
            args += ["--estado", str(P.e)]
        if not laminas:
            args.append("--sin-laminas")
        args += [str(x) for x in extra]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = I.principal(args)
        html = P.salida.read_text(encoding="utf-8") if P.salida.exists() else ""
        return rc, html, out.getvalue(), err.getvalue()

    def arriba(self, html: str) -> str:
        """Lo que hay antes de la primera sección (h2): lo que se ve primero."""
        return html[:html.index("<h2")]

    # -- Todo bien ------------------------------------------------------------------------------------------------
    def test_todo_bien_sale_0_con_las_frases_del_cotejo(self):
        P = base(self.raiz)
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertIn("5 of 5 receipts the same as the published one", html)
        self.assertIn("same as the published one", html)
        self.assertIn("input up to date", html)
        self.assertIn("16 of 16 inputs up to date", html)
        self.assertIn("cargas.json is the one simula left", html)
        self.assertIn("all the commands refer to the same files", html)
        self.assertIn("with the default arguments", html)
        self.assertNotIn("NOT RELIABLE", html)
        self.assertNotIn("DIFFERENT", html)
        self.assertIn("Nothing fails; things left to review: 3", self.arriba(html))
        self.assertRegex(out.strip(), r"^informe_proyecto: 5 receipt\(s\) · worst verdict: to review · cross-check: ok")
        self.assertTrue(out.strip().endswith(str(P.salida)))

    def test_el_agujero_sin_comprobar_de_un_componente_no_lo_quita_el_diseno_sino_su_ficha(self):
        html = "".join(I.seccion_a_mirar([("encaja", "agujero_sin_comprobar", "t1 on the board", 2)]))
        del_dato, del_diseno = html.split("<h3>The rest")
        self.assertIn("What the design cannot remove today (2)", del_dato)
        self.assertIn("t1 on the board", del_dato)
        self.assertIn("to clear it, declare in its datasheet the clearance hole, measured", del_dato)
        self.assertIn("<p>None.</p>", del_diseno)

    def test_explica_que_es_un_recibo_y_nunca_dice_listo_para_imprimir_ni_verificado(self):
        P = base(self.raiz, simula_a_mirar=False, se_imprime_a_mirar=False)
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 0)
        self.assertIn("Everything passes", self.arriba(html))
        self.assertIn("Each TALOS command answers with a receipt: what it looked at, with which files and with what result",
                      self.arriba(html))
        self.assertNotIn("ready to print", html.lower())
        self.assertNotIn("verified", html.lower())
        # Lo que no cubre: la unión sin repetir, siempre
        self.assertEqual(html.count("<li>the printed part"), 1)
        for x in ("overhangs and bridges", "impacts"):
            self.assertIn(x, html)
        self.assertNotIn("<script", html)
        self.assertNotIn("http://", html.replace("http://www.w3.org", ""))

    # -- El cotejo falla ------------------------------------------------------------------------------------------
    def test_un_recibo_con_un_numero_cambiado_sale_1_y_lo_dice_arriba(self):
        P = base(self.raiz)
        f = P.p / "recibos" / "pata.medir.json"
        f.write_text(f.read_text(encoding="utf-8").replace("3.87", "1.0"), encoding="utf-8")
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE", top)
        self.assertIn("DIFFERENT from the published one", top)
        self.assertIn("pata.medir.json", top)
        self.assertIn('class="caja mal"', top)
        self.assertIn("cross-check: FAILS", out)

    def test_una_entrada_cambiada_sale_1(self):
        P = base(self.raiz)
        P.fichero("piezas/pata.step", "ISO-10303-21;\nanother geometry\n")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE", top)
        self.assertIn("the input piezas/pata.step has changed since this receipt", top)

    def test_una_entrada_que_falta_sale_1(self):
        P = base(self.raiz)
        (P.p / "fichas" / "servo.json").unlink()
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("the file fichas/servo.json is missing", self.arriba(html))

    def test_un_cargas_cambiado_sale_1(self):
        P = base(self.raiz)
        P.fichero("cargas.json", '{"formato": "talos-cargas/1", "casos": [], "a mano": 1}')
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE", top)
        self.assertIn("cargas.json is NOT the one simula left", top)

    def test_un_cargas_que_casa_con_el_recibo_pero_no_con_el_publicado_sale_1(self):
        P = base(self.raiz)
        (P.trabajo("conjunto.simula.json") / "salida" / "cargas.json").write_text("{}", encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("cargas.json is DIFFERENT from the one simula published in the state folder", self.arriba(html))

    def test_un_recibo_que_no_esta_en_el_estado_sale_1(self):
        P = base(self.raiz)
        P.recibo("otra.medir.json", "medir", entradas=[("solido", "piezas/pata.step")], publicar=False,
                 datos={"masa": {"valor_g": 3.87, "origen": "laminado"}})
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("not in the state folder", self.arriba(html))

    def test_un_id_de_trabajo_que_sale_de_la_carpeta_no_se_sigue(self):
        P = base(self.raiz)
        P.recibo("raro.medir.json", "medir", entradas=[("solido", "piezas/pata.step")], publicar=False,
                 id_trabajo="../../../etc")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("job identifier not valid", self.arriba(html))

    def test_una_entrada_que_apunta_fuera_del_proyecto_no_se_lee(self):
        P = base(self.raiz)
        (self.raiz / "fuera.txt").write_text("fuera", encoding="utf-8")
        d = P.recibo("fuera.medir.json", "medir", entradas=[("solido", "piezas/pata.step")])
        d["entradas"].append({"papel": "solido", "ruta": "../fuera.txt", "sha256": sha(b"fuera"), "bytes": 5})
        b = json.dumps(d, ensure_ascii=False).encode("utf-8")
        (P.p / "recibos" / "fuera.medir.json").write_bytes(b)
        (P.trabajo("fuera.medir.json") / "recibo.json").write_bytes(b)
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("the input ../fuera.txt points outside the project", self.arriba(html))

    def test_dos_recibos_que_no_hablan_del_mismo_solido_se_dicen(self):
        P = base(self.raiz)
        viejo = P.fichero("piezas/pata.step", "ISO-10303-21;\nversion vieja\n")
        P.recibo("vieja.medir.json", "medir", entradas=[("solido", "piezas/pata.step")])
        P.fichero("piezas/pata.step", "ISO-10303-21;\nsintetico pata\n")
        self.assertNotEqual(viejo, (P.p / "piezas/pata.step").read_bytes())
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("the receipts do not refer to the same piezas/pata.step", self.arriba(html))

    def test_una_zona_sin_calcular_se_dice_junto_a_los_coeficientes(self):
        """C12 (D-173): con una zona que no se sabe calcular no hay coeficiente mínimo, y los de abajo no la cuentan."""
        P = base(self.raiz)
        P.recibo("conjunto.aguanta.json", "aguanta", veredicto="a_mirar", codigo="zona_sin_calcular",
                 mensaje="Not known whether it holds.", entradas=[("conjunto", "conjunto.json"), ("cargas", "cargas.json")],
                 datos={"coeficiente_min": None, "donde": None, "lo_calculado": {"coeficiente": 1.496, "donde": "pata"},
                        "secciones": [{"pieza": "pata", "caso": "sostener", "coeficiente": 1.496}],
                        "zonas_sin_calcular": [{"pieza": "pata", "desde_mm": 16.2, "hasta_mm": None,
                                                "motivo": "both sides of the gap", "cota": 0.5, "caso": "sostener"}]})
        _, html, _, _ = self.correr(P)
        self.assertIn("the safety factors below do not count them", html)
        self.assertIn("pata, from 16.2 to — mm: both sides of the gap", html)

    def test_dice_si_de_cada_union_solo_se_ve_la_peor(self):
        """Encargo 5 (`aguanta` 0.7.0): el recibo trae la peor fila de cada unión y cuántas tiene; los de antes, todas."""
        P = base(self.raiz)
        fila = {"union": "u_1", "caso": "bloqueo", "modo": "aplastamiento", "pieza": "pata", "coeficiente": 1.25}
        for union, dice in (({**fila, "filas": 8}, True), (fila, False)):
            P.recibo("conjunto.aguanta.json", "aguanta", codigo="aguanta", mensaje="It holds.",
                     entradas=[("conjunto", "conjunto.json"), ("cargas", "cargas.json")],
                     datos={"coeficiente_min": 1.25, "donde": "u_1", "uniones": [union], "secciones": []})
            _, html, _, _ = self.correr(P)
            self.assertIn("connection u_1", html)
            self.assertEqual("of each connection, only the worst" in html, dice)

    def _aguanta(self, P, datos: dict, **recibo) -> str:
        P.recibo("conjunto.aguanta.json", "aguanta", entradas=[("conjunto", "conjunto.json"), ("cargas", "cargas.json")],
                 datos={"todas_las_filas": {"ruta": "salida/filas.json", "sha256": "0" * 64}, **datos},
                 **{"codigo": "aguanta", "mensaje": "Aguanta.", **recibo})
        return self.correr(P)[1]

    def test_dice_que_faltan_secciones_y_donde_estan_todas(self):
        """Encargo 5b, B1: con un robot entero, `aguanta` 0.7.0 recorta también las secciones (una por pieza, con `filas`)."""
        P = base(self.raiz)
        union = {"union": "u_1", "caso": "bloqueo", "modo": "aplastamiento", "pieza": "pata", "coeficiente": 1.25, "filas": 8}
        seccion = {"pieza": "pata", "caso": "bloqueo", "coeficiente": 1.5}
        for s, dice in (({**seccion, "filas": 30}, True), (seccion, False)):
            html = self._aguanta(P, {"coeficiente_min": 1.25, "donde": "u_1", "uniones": [union], "secciones": [s]})
            self.assertEqual("of each connection and of each part, only the worst" in html, dice)
            self.assertEqual("of each connection, only the worst" in html, not dice)
            self.assertIn("all of them, in <code>salida/filas.json</code>", html)

    def test_un_recibo_que_no_cabe_dice_lo_que_falta_en_el_y_donde_esta(self):
        """Encargo 5b, B2: las listas van vacías, y no es que no haya ni secciones ni zonas sin calcular."""
        P = base(self.raiz)
        vacias = {k: [] for k in ("uniones", "secciones", "casos", "a_mirar", "zonas_sin_calcular")}
        html = self._aguanta(P, {"coeficiente_min": 0.025, "donde": "the section of pata", **vacias}, veredicto="no_evaluable",
                             codigo="recibo_demasiado_grande", mensaje="The receipt would take 1100 KiB and the limit is 1024.")
        self.assertIn("Lowest safety factor: <b>0.025</b>", html)
        self.assertIn("does not show the connections, the sections, what is left to review, or the zones that may govern and "
                      "cannot be calculated", html)
        self.assertIn("<code>salida/filas.json</code>", html)
        self.assertNotIn("The receipt carries no safety factors", html)
        # el que cabe y no trae ninguna no dice eso
        html = self._aguanta(P, {"coeficiente_min": None, "donde": None, **vacias})
        self.assertNotIn("does not show the connections, the sections", html)
        self.assertIn("The receipt carries no safety factors", html)

    # -- Veredicto ------------------------------------------------------------------------------------------------
    def test_un_recibo_con_falla_sale_1_y_no_vale_como_esta(self):
        P = base(self.raiz)
        P.recibo("conjunto.aguanta.json", "aguanta", veredicto="falla", codigo="no_aguanta",
                 mensaje="It does not hold: safety factor 0.315.", entradas=[("conjunto", "conjunto.json"),
                                                                     ("cargas", "cargas.json")],
                 datos={"coeficiente_min": 0.315, "donde": "the section of pata"})
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("NOT valid as it is", top)
        self.assertNotIn("NOT RELIABLE", top)
        self.assertIn("worst verdict: fails", out)
        self.assertIn("cross-check: ok", out)

    def test_no_evaluable_y_rechazado_tambien_salen_1(self):
        for veredicto in ("no_evaluable", "rechazado"):
            with self.subTest(veredicto=veredicto), tempfile.TemporaryDirectory() as t:
                P = base(Path(t))
                P.recibo("conjunto.encaja.json", "encaja", veredicto=veredicto, codigo="sin_montaje",
                         entradas=[("conjunto", "conjunto.json")])
                rc, html, _, _ = self.correr(P)
                self.assertEqual(rc, 1)
                self.assertIn("NOT valid as it is", self.arriba(html))

    def test_sin_estado_lo_dice_arriba_como_salvedad_y_sale_0(self):
        P = base(self.raiz)
        rc, html, out, _ = self.correr(P, estado=False)
        self.assertEqual(rc, 0)
        top = self.arriba(html)
        self.assertIn("not cross-checked with the state folder", top)
        self.assertIn('class="caja mirar"', top)
        self.assertIn("cross-check: not cross-checked with the state folder", out)

    def test_argumentos_que_no_son_los_de_serie_se_listan(self):
        P = base(self.raiz)
        pet = P.trabajo("conjunto.simula.json") / "peticion.json"
        d = json.loads(pet.read_text(encoding="utf-8"))
        d["parametros"] = {"margen_minimo": 1.5}
        pet.write_text(json.dumps(d), encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 0)
        top = self.arriba(html)
        self.assertIn("arguments that are not the defaults", top)
        self.assertIn("margen_minimo", top)


    # -- H6: «igual al publicado» por contenido, no por bytes ------------------------------------------------------
    def test_recibos_escritos_por_la_terminal_son_iguales_al_publicado(self):
        P = base(self.raiz, como_terminal=True)
        f = P.p / "recibos" / "pata.medir.json"
        self.assertNotEqual(f.read_bytes(), (P.trabajo("pata.medir.json") / "recibo.json").read_bytes())
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("NOT RELIABLE", html)
        self.assertNotIn("DIFFERENT", html)
        self.assertIn("5 of 5 receipts the same as the published one", html)
        self.assertIn("same content", html)          # el detalle dice que los bytes no son los mismos
        self.assertIn("cross-check: ok", out)

    def test_un_cargas_con_el_mismo_contenido_y_otros_bytes_que_el_publicado_vale(self):
        P = base(self.raiz)
        pub = P.trabajo("conjunto.simula.json") / "salida" / "cargas.json"
        pub.write_text('{\n  "casos": [],\n  "formato": "talos-cargas/1"\n}\n', encoding="utf-8")
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("NOT RELIABLE", html)

    def test_contenido_que_solo_cambia_un_tipo_no_es_igual(self):
        P = base(self.raiz)
        f = P.p / "recibos" / "pata.medir.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        d["completo"] = 1                                # true → 1: en Python, 1 == True
        f.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("DIFFERENT from the published one", self.arriba(html))

    def test_un_recibo_con_una_clave_repetida_no_es_igual_al_publicado(self):
        P = base(self.raiz)
        f = P.p / "recibos" / "pata.medir.json"
        texto = f.read_text(encoding="utf-8")
        # Python se queda con la última; otro lector puede quedarse con la primera (1,0 g)
        f.write_text(texto.replace('"valor_g": 3.87', '"valor_g": 1.0, "valor_g": 3.87'), encoding="utf-8")
        self.assertNotEqual(texto, f.read_text(encoding="utf-8"))
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("DIFFERENT from the published one", self.arriba(html))

    # -- H7: los recibos y las cargas que pasan de una orden a otra ----------------------------------------------
    def forjar_medida(self, P, ruta="medidas/pata.medir.json", publicar=False, valor=1.0):
        """Una copia del recibo de medir con la masa cambiada, en `ruta`; simula y aguanta, relanzados con ella (y
        publicados: la orden la acepta). Si `publicar`, el recibo cambiado también está publicado con otro trabajo."""
        d = json.loads((P.p / "recibos" / "pata.medir.json").read_text(encoding="utf-8"))
        d["datos"]["masa"]["valor_g"] = valor
        if publicar:
            d["id_trabajo"] = sha(b"otro medir")
            t = P.e / "trabajos" / d["id_trabajo"]
            t.mkdir(parents=True)
            (t / "recibo.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        P.fichero(ruta, json.dumps(d, ensure_ascii=False))
        sim = json.loads((P.p / "recibos" / "conjunto.simula.json").read_text(encoding="utf-8"))
        ent = [(x["papel"], ruta if x["papel"] == "medida" else x["ruta"]) for x in sim["entradas"]]
        P.recibo("conjunto.simula.json", "simula", veredicto=sim["veredicto"], codigo=sim["codigo"],
                 mensaje=sim["mensaje"], entradas=ent, datos=sim["datos"])
        ag = json.loads((P.p / "recibos" / "conjunto.aguanta.json").read_text(encoding="utf-8"))
        ent = [(x["papel"], ruta if x["papel"] == "medida" else x["ruta"]) for x in ag["entradas"]]
        P.recibo("conjunto.aguanta.json", "aguanta", codigo=ag["codigo"], mensaje=ag["mensaje"], entradas=ent,
                 datos=ag["datos"])

    def test_simula_con_una_medida_forjada_en_otra_carpeta_no_es_fiable(self):
        P = base(self.raiz)
        self.forjar_medida(P)
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1, out)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE: simula used as medida a receipt that is not the published one "
                      "(medidas/pata.medir.json)", top)
        self.assertIn("aguanta used as medida a receipt that is not the published one (medidas/pata.medir.json)", top)
        self.assertIn("cross-check: FAILS", out)

    def test_sin_estado_una_medida_que_no_es_la_que_se_enseña_tambien_sale_1(self):
        P = base(self.raiz)
        self.forjar_medida(P)
        rc, html, _, _ = self.correr(P, estado=False)
        self.assertEqual(rc, 1)
        self.assertIn("simula used as medida a medir receipt of pata that is not the one shown in this dossier "
                      "(medidas/pata.medir.json)", self.arriba(html))

    def test_una_medida_publicada_que_no_es_la_que_se_enseña_no_es_fiable(self):
        P = base(self.raiz)
        self.forjar_medida(P, publicar=True)        # otra medida, publicada de verdad, pero no la de la tabla
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE: simula used as medida a medir receipt of pata that is not the one "
                      "shown in this dossier (medidas/pata.medir.json)", top)
        self.assertNotIn("a receipt that is not the published one", top)

    def test_una_copia_identica_de_la_medida_en_otra_carpeta_vale(self):
        P = base(self.raiz)
        self.forjar_medida(P, valor=3.87)           # mismo contenido que el de recibos/, otros bytes
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("NOT RELIABLE", html)
        self.assertIn("same content as pata.medir.json", html)

    def test_el_recibo_entrada_se_reconoce_por_el_contenido_y_no_por_el_papel(self):
        P = base(self.raiz)
        d = json.loads((P.p / "recibos" / "pata.medir.json").read_text(encoding="utf-8"))
        d["datos"]["masa"]["valor_g"] = 1.0
        P.fichero("otras/cosa.txt", json.dumps(d))
        P.recibo("conjunto.encaja.json", "encaja", entradas=[("conjunto", "conjunto.json"),
                                                             ("solido", "piezas/pata.step"),
                                                             ("ficha", "otras/cosa.txt")])
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("encaja used as ficha a receipt that is not the published one (otras/cosa.txt)", self.arriba(html))

    def test_aguanta_con_cargas_de_otro_nombre_que_no_son_las_de_simula_no_es_fiable(self):
        P = base(self.raiz)
        P.fichero("cargas_b.json", '{"formato": "talos-cargas/1", "casos": [], "at one fifth": true}')
        P.recibo("conjunto.aguanta.json", "aguanta", codigo="aguanta", mensaje="It holds.",
                 entradas=[("cargas", "cargas_b.json"), ("conjunto", "conjunto.json")],
                 datos={"coeficiente_min": 7.784})
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1, out)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE: aguanta used as cargas a loads file that is not the one simula left "
                      "(cargas_b.json)", top)
        # Sin estado, igual: la huella no es la del recibo de simula
        rc, html, _, _ = self.correr(P, estado=False)
        self.assertEqual(rc, 1)
        self.assertIn("aguanta used as cargas a loads file that is not the one simula left", self.arriba(html))

    def test_cargas_reconocidas_por_el_contenido_con_cualquier_papel(self):
        P = base(self.raiz)
        P.fichero("datos/x.json", '{"formato": "talos-cargas/1", "casos": [1]}')
        P.recibo("conjunto.aguanta.json", "aguanta", codigo="aguanta", mensaje="It holds.",
                 entradas=[("cargas", "cargas.json"), ("conjunto", "conjunto.json"), ("otra", "datos/x.json")],
                 datos={"coeficiente_min": 7.784})
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("aguanta used as otra a loads file that is not the one simula left (datos/x.json)",
                      self.arriba(html))

    def test_cargas_copiadas_con_otro_nombre_valen(self):
        P = base(self.raiz)
        P.fichero("cargas_colgando.json", (P.p / "cargas.json").read_bytes())
        (P.p / "cargas.json").unlink()
        P.recibo("conjunto.aguanta.json", "aguanta", codigo="aguanta", mensaje="It holds.",
                 entradas=[("cargas", "cargas_colgando.json"), ("conjunto", "conjunto.json")],
                 datos={"coeficiente_min": 7.784})
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertIn("Loads file: the one used by aguanta (cargas_colgando.json) is the one simula left", html)

    def test_cargas_con_la_huella_del_recibo_pero_distintas_del_publicado_no_son_fiables(self):
        P = base(self.raiz)
        (P.trabajo("conjunto.simula.json") / "salida" / "cargas.json").write_text('{"otra": 1}', encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("aguanta used as cargas a loads file that is not the same as the one simula published in the "
                      "state folder (cargas.json)", self.arriba(html))

    def test_sin_estado_la_salvedad_dice_que_no_se_comprobo_lo_que_pasa_entre_ordenes(self):
        P = base(self.raiz)
        rc, html, _, _ = self.correr(P, estado=False)
        self.assertEqual(rc, 0)
        self.assertIn("it could not be checked that the receipts some commands pass to others are the published ones",
                      self.arriba(html))

    # -- H8: la cadena incompleta ---------------------------------------------------------------------------------
    def test_faltan_ordenes_de_la_cadena_es_incompleto_y_sale_1(self):
        P = base(self.raiz, completo=False)
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1, out)
        top = self.arriba(html)
        self.assertIn("INCOMPLETE: missing encaja of the assembly; aguanta of the assembly. Nothing fails", top)
        self.assertNotIn("NOT RELIABLE", top)
        self.assertIn("INCOMPLETE", out)
        # Con --parcial: salvedad y 0
        rc, html, out, _ = self.correr(P, "--parcial")
        self.assertEqual(rc, 0, out)
        top = self.arriba(html)
        self.assertNotIn("INCOMPLETE", top)
        self.assertIn("Partial dossier (asked for with --parcial): receipts of the chain missing: 2", top)
        self.assertIn('class="caja mirar"', top)

    def test_falta_el_medir_de_una_pieza_es_incompleto(self):
        P = base(self.raiz)
        (P.p / "recibos" / "pata.medir.json").rename(P.p / "medir_aparte.json")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("INCOMPLETE: missing medir of pata (piezas/pata.step)", self.arriba(html))

    def test_no_fiable_va_delante_de_incompleto(self):
        P = base(self.raiz, completo=False)
        f = P.p / "recibos" / "pata.medir.json"
        f.write_text(f.read_text(encoding="utf-8").replace("3.87", "1.0"), encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        frase = re.search(r'<p class="veredicto">(.*?)</p>', html, re.S).group(1)
        self.assertLess(frase.index("DOSSIER NOT RELIABLE"), frase.index("INCOMPLETE"))
        self.assertLess(frase.index("INCOMPLETE"), frase.index("Nothing fails"))

    def test_un_recibo_de_otro_conjunto_no_cuenta_para_la_cadena(self):
        P = base(self.raiz)
        P.fichero("otro_conjunto.json", '{"nombre": "otro"}')
        P.recibo("conjunto.encaja.json", "encaja", entradas=[("conjunto", "otro_conjunto.json"),
                                                             ("solido", "piezas/pata.step")])
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("conjunto.encaja.json (encaja) is from another assembly (otro_conjunto.json), not from "
                      "conjunto.json", top)
        self.assertIn("INCOMPLETE: missing encaja of the assembly", top)

    # -- Dos recibos de la misma orden y la misma pieza -----------------------------------------------------------
    def test_dos_recibos_de_la_misma_orden_y_pieza_salen_arriba_y_gana_el_peor(self):
        P = base(self.raiz)
        P.recibo("pata.medir.b.json", "medir", veredicto="falla", codigo="sin_masa",
                 entradas=[("impresion", "recibos/pata.se_imprime.json"), ("solido", "piezas/pata.step")],
                 datos={"masa": {"valor_g": 3.87, "origen": "laminado"}})
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("NOT valid as it is", top)
        self.assertIn("2 medir receipts of pata: pata.medir.b.json (fails), pata.medir.json (passes)", top)
        self.assertIn('class="caja mirar"', top)

    # -- H9: datos de otro tipo -----------------------------------------------------------------------------------
    def test_datos_de_otro_tipo_salen_como_raya_y_nunca_tumban_el_guion(self):
        malos = (5, "texto", [1, 2], None, True, 1.5)
        nombres = ("pata.se_imprime.json", "pata.medir.json", "conjunto.simula.json", "conjunto.encaja.json",
                   "conjunto.aguanta.json")
        P = base(self.raiz)
        for nombre in nombres:
            fichero = P.p / "recibos" / nombre
            guardado = fichero.read_bytes()
            original = json.loads(guardado)
            claves = ["holguras", "barrido", "montaje", "uniones", "zonas", "a_mirar", "puerta", "tapas", "masa",
                      "volumen_mm3", "juntas", "masa_total_g", "cargas", "coeficiente_min", "donde", "secciones"]
            casos = [("datos", m) for m in malos] + [(k, m) for k in claves for m in malos]
            casos += [("puerta", {"peores": m, "tabla": m, "zonas": m}) for m in malos]
            casos += [(k, [m]) for k in ("holguras", "barrido", "montaje", "uniones", "zonas", "a_mirar", "juntas",
                                          "secciones") for m in malos]
            casos += [("masa", {"valor_g": m, "origen": m}) for m in malos]
            casos += [("uniones", [{"hueco_mm": m, "union": m}]) for m in malos]
            casos += [("juntas", [{"id": m, "postura": m, "par_max_nm": m}]) for m in malos]
            for clave, valor in casos:
                with self.subTest(recibo=nombre, clave=clave, valor=valor):
                    d = dict(original)
                    if clave == "datos":
                        d["datos"] = valor
                    else:
                        d["datos"] = dict(d["datos"], **{clave: valor})
                    fichero.write_text(json.dumps(d), encoding="utf-8")
                    P.salida.unlink(missing_ok=True)
                    rc, html, out, err = self.correr(P)
                    self.assertIn(rc, (0, 1), err)
                    self.assertIn("</html>", html)
                    if nombre == "conjunto.encaja.json" and clave == "zonas" and not isinstance(valor, list):
                        self.assertIn(f"Zones the component needs free: {I.RAYA}", html)
            fichero.write_bytes(guardado)

    def test_campos_del_recibo_de_otro_tipo_nunca_tumban_el_guion(self):
        P = base(self.raiz)
        for nombre in ("pata.medir.json", "conjunto.aguanta.json", "conjunto.encaja.json"):
            fichero = P.p / "recibos" / nombre
            guardado = fichero.read_bytes()
            original = json.loads(guardado)
            for clave in ("entradas", "id_trabajo", "alcance", "contexto", "umbrales", "orden", "veredicto",
                          "mensaje", "codigo", "version_orden"):
                for valor in (5, "texto", [1, 2], [None, 5, "x", {"ruta": 5, "papel": [1]}], None, True, {"a": 1}):
                    with self.subTest(recibo=nombre, clave=clave, valor=valor):
                        fichero.write_text(json.dumps(dict(original, **{clave: valor})), encoding="utf-8")
                        P.salida.unlink(missing_ok=True)
                        rc, html, _, err = self.correr(P)
                        self.assertIn(rc, (0, 1), err)
                        self.assertIn("</html>", html)
            fichero.write_bytes(guardado)

    # -- Lo que se escribe ----------------------------------------------------------------------------------------
    def test_un_mensaje_con_script_sale_como_texto(self):
        P = base(self.raiz)
        P.recibo("conjunto.encaja.json", "encaja", veredicto="a_mirar", codigo="encaja_con_a_mirar",
                 mensaje='<script>alert("hola")</script> y <img src=x onerror=alert(1)>',
                 entradas=[("conjunto", "conjunto.json")],
                 datos={"a_mirar": [{"tipo": "<b>tipo</b>", "texto": "<i>texto</i>"}]})
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 0)
        self.assertNotIn("<script", html)
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("<i>texto", html)
        self.assertIn("&lt;script&gt;alert(&quot;hola&quot;)&lt;/script&gt;", html)
        self.assertIn("&lt;b&gt;tipo&lt;/b&gt;", html)
        # El diario sale tal cual, escapado y plegado
        self.assertIn("<details>", html)
        self.assertIn("first version &lt;b&gt;in bold&lt;/b&gt;", html)

    def test_un_fichero_que_no_es_recibo_se_nombra_y_no_rompe(self):
        P = base(self.raiz)
        (P.p / "recibos" / "notas.json").write_text('{"hola": 1}', encoding="utf-8")
        (P.p / "recibos" / "roto.json").write_text("{no es json", encoding="utf-8")
        (P.p / "recibos" / "historial").mkdir()
        P.recibo("historial/viejo.medir.json", "medir", entradas=[("solido", "piezas/pata.step")], publicar=False)
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        top = self.arriba(html)
        self.assertIn("notas.json: not a receipt", top)
        self.assertIn("roto.json: not a receipt", top)
        self.assertNotIn("viejo.medir.json", html)      # las subcarpetas no se leen
        self.assertIn("5 receipt(s)", out)

    def test_un_campo_de_datos_que_falta_sale_como_raya(self):
        P = base(self.raiz, medir={"volumen_mm3": 5077.465492})   # sin masa
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 0)
        fila = re.search(r'<table id="masas">.*?</table>', html, re.S).group(0)
        self.assertRegex(fila, r"<td>pata</td><td class=\"n\">—</td>")
        P2 = base(self.raiz / "b", medir={"masa": "not an object", "volumen_mm3": "not a number either"})
        rc, html, _, _ = self.correr(P2)
        self.assertEqual(rc, 0)
        self.assertIn('<td>pata</td><td class="n">—</td>', html)

    def test_los_numeros_que_importan(self):
        P = base(self.raiz)
        rc, html, _, _ = self.correr(P)
        masas = re.search(r'<table id="masas">.*?</table>', html, re.S).group(0)
        self.assertIn("3.87 g", masas)
        juntas = re.search(r'<table id="juntas">.*?</table>', html, re.S).group(0)
        self.assertIn("12.04×", juntas)
        self.assertIn("0.043 N·m", juntas)
        self.assertIn("rodilla at 90°", juntas)
        lam = re.search(r'<table id="laminado">.*?</table>', html, re.S).group(0)
        self.assertIn("Gap infill of 0.094 mm", lam)
        self.assertIn("layer 20", lam)

    def test_las_cosas_a_mirar_en_dos_bloques_y_contadas(self):
        P = base(self.raiz)
        rc, html, _, _ = self.correr(P)
        sec = html[html.index('id="a-mirar"'):]
        sec = sec[:sec.index("<h2", 10)]
        no_quita = sec.index("What the design cannot remove today (1)")
        demas = sec.index("The rest (2)")
        self.assertLess(no_quita, sec.index("the stall torque of servo"))
        self.assertLess(sec.index("the stall torque of servo"), demas)
        self.assertLess(demas, sec.index("servo has no connections on one side"))
        self.assertLess(demas, sec.index("Gap infill of 0.094 mm"))

    def test_dos_corridas_con_la_misma_fecha_dan_los_mismos_bytes(self):
        P = base(self.raiz)
        self.correr(P)
        a = P.salida.read_bytes()
        self.correr(P)
        self.assertEqual(a, P.salida.read_bytes())
        self.assertIn(FECHA, a.decode("utf-8"))

    def test_sin_cadquery_el_expediente_sale_sin_laminas(self):
        P = base(self.raiz)
        quitados = {m: sys.modules.get(m) for m in ("cadquery", "talos_trabajadores")}
        try:
            for m in quitados:
                sys.modules[m] = None           # import cadquery → ImportError, como en el python3 del CI
            rc, html, _, _ = self.correr(P, laminas=True)
        finally:
            for m, v in quitados.items():
                if v is None:
                    sys.modules.pop(m, None)
                else:
                    sys.modules[m] = v
        self.assertEqual(rc, 0)
        self.assertIn("sheets not generated:", html)
        self.assertNotIn("data:image/png", html)

    def test_sin_laminas_no_las_intenta(self):
        P = base(self.raiz)
        rc, html, _, _ = self.correr(P)
        self.assertIn("sheets left out (--sin-laminas)", html)

    def test_un_proyecto_que_no_se_puede_leer_sale_2_con_el_motivo(self):
        P = Proyecto(self.raiz)
        rc, html, _, err = self.correr(P)
        self.assertEqual(rc, 2)
        self.assertIn("conjunto", err)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = I.principal([str(self.raiz / "no_existe"), "--salida", str(self.raiz / "x.html")])
        self.assertEqual(rc, 2)
        self.assertIn("no_existe", err.getvalue())
        self.assertFalse((self.raiz / "x.html").exists())

    def test_una_carpeta_de_estado_sin_trabajos_sale_2(self):
        P = base(self.raiz)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = I.principal([str(P.p), "--salida", str(P.salida), "--estado", str(P.p), "--sin-laminas"])
        self.assertEqual(rc, 2)
        self.assertIn("trabajos", err.getvalue())

    # -- Orden de las secciones y rutas -----------------------------------------------------------------------------
    def test_las_secciones_van_en_el_orden_de_quien_no_conoce_el_proyecto(self):
        P = base(self.raiz)
        rc, html, _, _ = self.correr(P)
        marcas = ["<h1>", 'class="veredicto"', '<ul class="cotejo">', 'id="laminas"', 'id="recibos"',
                  'id="numeros"', 'id="a-mirar"', 'id="no-cubre"', 'id="ficheros"', 'id="diario"', "<footer>"]
        pos = [html.index(m) for m in marcas]
        self.assertEqual(pos, sorted(pos), list(zip(marcas, pos)))
        # Arriba, una sola línea con cuántas cosas no se comprueban y un enlace a la sección del final
        top = html[:html.index('id="laminas"')]
        self.assertIn('Things the receipts declare that TALOS does not check: 3; <a href="#no-cubre">they are at the end</a>',
                      top)
        self.assertNotIn("overhangs and bridges", top)
        # Al final, completa y plegada, y abierta al imprimir
        nc = html[html.index('id="no-cubre"'):html.index('id="ficheros"')]
        self.assertIn("<details", nc)
        for x in ("overhangs and bridges", "the printed part", "impacts"):
            self.assertIn(x, nc)
        self.assertIn('<details class="imprimir">', nc)
        self.assertRegex(html, r"@media print \{[^@]*details\.imprimir::details-content \{ content-visibility: "
                               r"visible; display: block")

    def test_arriba_solo_la_primera_lamina_y_las_demas_tras_lo_que_queda_a_mirar(self):
        P = base(self.raiz)
        tres = [(f"pata: joint rodilla at {x}°", f"PNG{x}".encode()) for x in (0, -90, 90)]
        with mock.patch.object(I, "laminas", return_value=(tres, None)):
            rc, html, _, _ = self.correr(P, laminas=True)
        self.assertEqual(rc, 0)
        figuras = [html.index(f"pata: joint rodilla at {x}°</figcaption>") for x in (0, -90, 90)]
        marcas = [html.index(m) for m in ('id="laminas"', 'id="recibos"', 'id="a-mirar"', 'id="mas-laminas"',
                                          'id="no-cubre"')]
        self.assertTrue(marcas[0] < figuras[0] < marcas[1], (marcas, figuras))           # la de 0°, arriba
        for f in figuras[1:]:
            self.assertTrue(marcas[3] < f < marcas[4], (marcas, figuras))                 # las otras, en «Más»
        self.assertLess(marcas[2], marcas[3])
        self.assertIn('<a href="#mas-laminas">', html[marcas[0]:marcas[1]])
        # Con una sola lámina, todo arriba y sin «Más láminas»
        with mock.patch.object(I, "laminas", return_value=(tres[:1], None)):
            rc, html, _, _ = self.correr(P, laminas=True)
        self.assertNotIn("mas-laminas", html)
        self.assertLess(html.index("at 0°</figcaption>"), html.index('id="recibos"'))

    def test_de_serie_no_sale_la_carpeta_personal(self):
        casa = self.raiz / "casa"
        P = base(casa)                       # el proyecto vive dentro de la «carpeta personal»
        P.recibo("ruta.medir.json", "medir", mensaje=f"measured in {casa}/proyecto/piezas/pata.step",
                 entradas=[("solido", "piezas/pata.step")])
        with mock.patch.dict(os.environ, {"HOME": str(casa)}):
            rc, html, _, _ = self.correr(P)
            self.assertNotIn(str(casa), html)
            self.assertNotIn(os.path.expanduser("~"), html)
            self.assertIn("measured in ~/proyecto/piezas/pata.step", html)
            self.assertIn("~/proyecto --salida ~/expediente.html", html)       # la orden, con ~
            self.assertIn("Design in <code>proyecto</code>", html)              # cabecera: solo el nombre
            rc, html, _, _ = self.correr(P, "--rutas-completas")
            self.assertIn(f"Design in <code>{casa / 'proyecto'}</code>", html)
            self.assertIn(f"measured in {casa}/proyecto", html)
        # Y la carpeta personal de verdad de quien corre la prueba tampoco
        P2 = base(self.raiz / "otro")
        self.assertNotIn(os.path.expanduser("~"), self.correr(P2)[1])

    def test_por_la_terminal(self):
        P = base(self.raiz)
        r = subprocess.run([sys.executable, str(SCRIPTS / "informe_proyecto.py"), str(P.p), "--salida",
                            str(P.salida), "--estado", str(P.e), "--sin-laminas", "--fecha", FECHA],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        html = P.salida.read_text(encoding="utf-8")
        self.assertIn("informe_proyecto.py", html)
        self.assertIn("--estado", html)


if __name__ == "__main__":
    unittest.main()
