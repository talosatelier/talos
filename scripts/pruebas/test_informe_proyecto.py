"""Pruebas de scripts/informe_proyecto.py (solo biblioteca estándar: corren con el python3 del sistema, en el CI).

Cada prueba monta en una carpeta temporal un proyecto mínimo con recibos sintéticos con la forma de los de verdad
(`prints`, `medir` y `simulate` de una pieza) y su carpeta de estado (cada recibo publicado en
`estado/jobs/<job_id>/receipt.json`, su `request.json` y el `output/loads.json` de `simulate`), y cambia lo que
mira. Las láminas se omiten (`--without-drawings`) salvo en la prueba que mira qué pasa sin CadQuery."""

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
        (self.p / "receipts").mkdir(parents=True)
        (self.e / "jobs").mkdir(parents=True)
        self.salida = raiz / "expediente.html"
        self.como_terminal = False

    def fichero(self, ruta: str, contenido) -> bytes:
        b = contenido if isinstance(contenido, bytes) else contenido.encode("utf-8")
        f = self.p / ruta
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b)
        return b

    def recibo(self, nombre, orden, veredicto="passes", codigo="measured", mensaje="Medido.", entradas=(), datos=None,
               version="0.1.0", no_cubre=("the printed part",), publicar=True, peticion=None, id_trabajo=None,
               como_terminal=False):
        """El recibo en `receipts/<name>` y, si `publicar`, en el estado. `como_terminal`: el de `receipts/` con las
        claves ordenadas y un salto de línea final (como `talos … > receipts/x.json`); el publicado, con sangría."""
        d = {"format": "talos-receipt/1", "command": orden, "command_version": version,
             "job_id": id_trabajo or sha(nombre.encode()), "verdict": veredicto, "code": codigo,
             "message": mensaje, "complete": True,
             "inputs": [{"role": papel, "path": ruta, "sha256": sha((self.p / ruta).read_bytes()),
                           "bytes": (self.p / ruta).stat().st_size} for papel, ruta in entradas],
             "tools": [{"name": "talos_trabajadores", "version": "0.1.0"}],
             "thresholds": {}, "scope": {"measured_on": "the solid", "does_not_cover": list(no_cubre)},
             "context": {"generated_at": "2026-12-01T16:07:02.752+01:00", "seconds": 1.4,
                          "detail_path": f"/otra/carpeta/jobs/{sha(nombre.encode())}"},
             "data": datos if datos is not None else {}}
        b = json.dumps(d, ensure_ascii=False, indent=2).encode("utf-8")
        local = (json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8") \
            if como_terminal or self.como_terminal else b
        (self.p / "receipts" / nombre).write_bytes(local)
        if publicar and re.fullmatch(r"[0-9a-f]{16,64}", d["job_id"]):
            t = self.e / "jobs" / d["job_id"]
            t.mkdir(parents=True, exist_ok=True)
            (t / "receipt.json").write_bytes(b)
            (t / "request.json").write_text(json.dumps(peticion or {
                "format": "talos-job/1", "job_id": d["job_id"], "command": orden,
                "inputs": d["inputs"], "thresholds": {}, "parameters": {}}), encoding="utf-8")
        return d

    def trabajo(self, nombre_recibo: str) -> Path:
        d = json.loads((self.p / "receipts" / nombre_recibo).read_text(encoding="utf-8"))
        return self.e / "jobs" / d["job_id"]


def base(raiz: Path, medir=None, simula_a_mirar=True, se_imprime_a_mirar=True, completo=True,
         como_terminal=False) -> Proyecto:
    """Proyecto con una pieza (`pata`) y la cadena entera: se_imprime, medir, simula y (si `completo`) encaja y
    aguanta, todos publicados. Sin `completo`, solo los tres primeros."""
    P = Proyecto(raiz)
    P.como_terminal = como_terminal
    P.fichero("parts/pata.step", "ISO-10303-21;\nsintetico pata\n")
    P.fichero("project.3mf", b"PK sintetico")
    P.fichero("datasheets/servo.json", '{"format": "talos-datasheet/1"}')
    P.fichero("assembly.json", json.dumps({"format": "talos-assembly/1", "name": "pata_de_prueba",
                                            "parts": [{"id": "pata", "solid": "parts/pata.step"}],
                                            "joints": [{"id": "rodilla", "limits_deg": [-90, 90]}]}))
    P.fichero("PROGRESS.md", "# Diario\n\n- 1 · first version <b>in bold</b>\n")
    peores = [{"layers": "20–20", "check": "widths", "measurement": "Gap infill of 0.094 mm (min. 0.2), 3 stretches",
               "n_groups": 1, "n_findings": 1, "level": "to_review"}]
    P.recibo("pata.prints.json", "prints", version="0.6.0",
             veredicto="to_review" if se_imprime_a_mirar else "passes",
             codigo="ready_with_items_to_review" if se_imprime_a_mirar else "ready",
             mensaje="It prints, with findings to review: 1." if se_imprime_a_mirar else "It prints.",
             entradas=[("part", "parts/pata.step"), ("project", "project.3mf")],
             datos={"gate": {"worst": peores if se_imprime_a_mirar else [], "worst_left_out": 0, "zones": [],
                               "n_failing_zones": 0,
                               "table": [{"check": "widths", "level": "to_review", "findings": 1,
                                          "counting": 1}] if se_imprime_a_mirar else []}},
             no_cubre=("overhangs and bridges", "the printed part"))
    P.recibo("pata.measure.json", "measure",
             entradas=[("print_receipt", "receipts/pata.prints.json"), ("solid", "parts/pata.step")],
             datos=medir if medir is not None else {"mass": {"value_g": 3.87, "origin": "slicing"},
                                                    "volume_mm3": 5077.465492},
             mensaje="Measured: 5077.465 mm³, 3.87 g from slicing.")
    cargas = P.fichero("loads.json", '{"format": "talos-loads/1", "cases": []}')
    a_mirar = [{"type": "datasheet_not_measured", "text": "the stall torque of servo at 5 V is «source» (not measured)"},
               {"type": "actuator_without_connections", "text": "servo has no connections on one side"}]
    P.recibo("assembly.simulate.json", "simulate", veredicto="to_review" if simula_a_mirar else "passes",
             codigo="enough_torque_unverified" if simula_a_mirar else "enough_torque",
             mensaje="Enough torque, with a margin of 12.043× (rodilla).",
             entradas=[("assembly", "assembly.json"), ("datasheet", "datasheets/servo.json"),
                       ("measure_receipt", "receipts/pata.measure.json"), ("solid", "parts/pata.step")],
             datos={"to_review": a_mirar if simula_a_mirar else [], "total_mass_g": 135.351508,
                    "loads": {"path": "output/loads.json", "sha256": sha(cargas)},
                    "joints": [{"id": "rodilla", "max_torque_nm": 0.043176867, "stall_torque_nm": 0.52,
                                "margin": 12.043486249, "pose": {"rodilla": 90.0}}]},
             no_cubre=("the printed part", "impacts"))
    sal = P.trabajo("assembly.simulate.json") / "output"
    sal.mkdir()
    (sal / "loads.json").write_bytes(cargas)
    if completo:
        P.recibo("assembly.fits.json", "fits", codigo="fits", mensaje="It fits.",
                 entradas=[("assembly", "assembly.json"), ("solid", "parts/pata.step")],
                 datos={"clearances": [], "connections": [], "zones": []}, no_cubre=("the printed part",))
        P.recibo("assembly.holds.json", "holds", codigo="holds", mensaje="It holds: lowest safety factor 7.78.",
                 entradas=[("loads", "loads.json"), ("assembly", "assembly.json"),
                           ("print_receipt", "receipts/pata.prints.json"), ("measure_receipt", "receipts/pata.measure.json"),
                           ("simulate_receipt", "receipts/assembly.simulate.json"), ("solid", "parts/pata.step")],
                 datos={"min_safety_factor": 7.784, "where": "the section of pata", "connections": [], "sections": []},
                 no_cubre=("impacts",))
    return P


class Informe(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def correr(self, P: Proyecto, *extra, estado=True, laminas=False):
        args = [str(P.p), "--output", str(P.salida), "--date", FECHA]
        if estado:
            args += ["--state", str(P.e)]
        if not laminas:
            args.append("--without-drawings")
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
        self.assertIn("loads.json is the one simulate left", html)
        self.assertIn("all the commands refer to the same files", html)
        self.assertIn("with the default arguments", html)
        self.assertNotIn("NOT RELIABLE", html)
        self.assertNotIn("DIFFERENT", html)
        self.assertIn("Nothing fails; things left to review: 3", self.arriba(html))
        self.assertRegex(out.strip(), r"^informe_proyecto: 5 receipt\(s\) · worst verdict: to review · cross-check: ok")
        self.assertTrue(out.strip().endswith(str(P.salida)))

    def test_el_agujero_sin_comprobar_de_un_componente_no_lo_quita_el_diseno_sino_su_ficha(self):
        html = "".join(I.seccion_a_mirar([("fits", "hole_not_checked", "t1 on the board", 2)]))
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
        f = P.p / "receipts" / "pata.measure.json"
        f.write_text(f.read_text(encoding="utf-8").replace("3.87", "1.0"), encoding="utf-8")
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE", top)
        self.assertIn("DIFFERENT from the published one", top)
        self.assertIn("pata.measure.json", top)
        self.assertIn('class="caja mal"', top)
        self.assertIn("cross-check: FAILS", out)

    def test_una_entrada_cambiada_sale_1(self):
        P = base(self.raiz)
        P.fichero("parts/pata.step", "ISO-10303-21;\nanother geometry\n")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE", top)
        self.assertIn("the input parts/pata.step has changed since this receipt", top)

    def test_una_entrada_que_falta_sale_1(self):
        P = base(self.raiz)
        (P.p / "datasheets" / "servo.json").unlink()
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("the file datasheets/servo.json is missing", self.arriba(html))

    def test_un_cargas_cambiado_sale_1(self):
        P = base(self.raiz)
        P.fichero("loads.json", '{"format": "talos-loads/1", "cases": [], "a mano": 1}')
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE", top)
        self.assertIn("loads.json is NOT the one simulate left", top)

    def test_un_cargas_que_casa_con_el_recibo_pero_no_con_el_publicado_sale_1(self):
        P = base(self.raiz)
        (P.trabajo("assembly.simulate.json") / "output" / "loads.json").write_text("{}", encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("loads.json is DIFFERENT from the one simulate published in the state folder", self.arriba(html))

    def test_un_recibo_que_no_esta_en_el_estado_sale_1(self):
        P = base(self.raiz)
        P.recibo("otra.measure.json", "measure", entradas=[("solid", "parts/pata.step")], publicar=False,
                 datos={"mass": {"value_g": 3.87, "origin": "slicing"}})
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("not in the state folder", self.arriba(html))

    def test_un_id_de_trabajo_que_sale_de_la_carpeta_no_se_sigue(self):
        P = base(self.raiz)
        P.recibo("raro.measure.json", "measure", entradas=[("solid", "parts/pata.step")], publicar=False,
                 id_trabajo="../../../etc")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("job identifier not valid", self.arriba(html))

    def test_una_entrada_que_apunta_fuera_del_proyecto_no_se_lee(self):
        P = base(self.raiz)
        (self.raiz / "fuera.txt").write_text("fuera", encoding="utf-8")
        d = P.recibo("fuera.measure.json", "measure", entradas=[("solid", "parts/pata.step")])
        d["inputs"].append({"role": "solid", "path": "../fuera.txt", "sha256": sha(b"fuera"), "bytes": 5})
        b = json.dumps(d, ensure_ascii=False).encode("utf-8")
        (P.p / "receipts" / "fuera.measure.json").write_bytes(b)
        (P.trabajo("fuera.measure.json") / "receipt.json").write_bytes(b)
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("the input ../fuera.txt points outside the project", self.arriba(html))

    def test_dos_recibos_que_no_hablan_del_mismo_solido_se_dicen(self):
        P = base(self.raiz)
        viejo = P.fichero("parts/pata.step", "ISO-10303-21;\nversion vieja\n")
        P.recibo("vieja.measure.json", "measure", entradas=[("solid", "parts/pata.step")])
        P.fichero("parts/pata.step", "ISO-10303-21;\nsintetico pata\n")
        self.assertNotEqual(viejo, (P.p / "parts/pata.step").read_bytes())
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("the receipts do not refer to the same parts/pata.step", self.arriba(html))

    def test_una_zona_sin_calcular_se_dice_junto_a_los_coeficientes(self):
        """C12 (D-173): con una zona que no se sabe calcular no hay coeficiente mínimo, y los de abajo no la cuentan."""
        P = base(self.raiz)
        P.recibo("assembly.holds.json", "holds", veredicto="to_review", codigo="zone_not_calculated",
                 mensaje="Not known whether it holds.", entradas=[("assembly", "assembly.json"), ("loads", "loads.json")],
                 datos={"min_safety_factor": None, "where": None, "calculated_only": {"safety_factor": 1.496, "where": "pata"},
                        "sections": [{"part": "pata", "case": "sostener", "safety_factor": 1.496}],
                        "zones_not_calculated": [{"part": "pata", "from_mm": 16.2, "to_mm": None,
                                                "reason": "both sides of the gap", "upper_bound": 0.5, "case": "sostener"}]})
        _, html, _, _ = self.correr(P)
        self.assertIn("the safety factors below do not count them", html)
        self.assertIn("pata, from 16.2 to — mm: both sides of the gap", html)

    def test_dice_si_de_cada_union_solo_se_ve_la_peor(self):
        """Encargo 5 (`holds` 0.7.0): el recibo trae la peor fila de cada unión y cuántas tiene; los de antes, todas."""
        P = base(self.raiz)
        fila = {"connection": "u_1", "case": "stall", "mode": "bearing", "part": "pata", "safety_factor": 1.25}
        for union, dice in (({**fila, "rows": 8}, True), (fila, False)):
            P.recibo("assembly.holds.json", "holds", codigo="holds", mensaje="It holds.",
                     entradas=[("assembly", "assembly.json"), ("loads", "loads.json")],
                     datos={"min_safety_factor": 1.25, "where": "u_1", "connections": [union], "sections": []})
            _, html, _, _ = self.correr(P)
            self.assertIn("connection u_1", html)
            self.assertEqual("of each connection, only the worst" in html, dice)

    def _aguanta(self, P, datos: dict, **recibo) -> str:
        P.recibo("assembly.holds.json", "holds", entradas=[("assembly", "assembly.json"), ("loads", "loads.json")],
                 datos={"all_rows": {"path": "output/rows.json", "sha256": "0" * 64}, **datos},
                 **{"codigo": "holds", "mensaje": "Aguanta.", **recibo})
        return self.correr(P)[1]

    def test_dice_que_faltan_secciones_y_donde_estan_todas(self):
        """Encargo 5b, B1: con un robot entero, `holds` 0.7.0 recorta también las secciones (una por pieza, con `rows`)."""
        P = base(self.raiz)
        union = {"connection": "u_1", "case": "stall", "mode": "bearing", "part": "pata", "safety_factor": 1.25, "rows": 8}
        seccion = {"part": "pata", "case": "stall", "safety_factor": 1.5}
        for s, dice in (({**seccion, "rows": 30}, True), (seccion, False)):
            html = self._aguanta(P, {"min_safety_factor": 1.25, "where": "u_1", "connections": [union], "sections": [s]})
            self.assertEqual("of each connection and of each part, only the worst" in html, dice)
            self.assertEqual("of each connection, only the worst" in html, not dice)
            self.assertIn("all of them, in <code>output/rows.json</code>", html)

    def test_un_recibo_que_no_cabe_dice_lo_que_falta_en_el_y_donde_esta(self):
        """Encargo 5b, B2: las listas van vacías, y no es que no haya ni secciones ni zonas sin calcular."""
        P = base(self.raiz)
        vacias = {k: [] for k in ("connections", "sections", "cases", "to_review", "zones_not_calculated")}
        html = self._aguanta(P, {"min_safety_factor": 0.025, "where": "the section of pata", **vacias}, veredicto="not_evaluable",
                             codigo="result_too_large", mensaje="The receipt would take 1100 KiB and the limit is 1024.")
        self.assertIn("Lowest safety factor: <b>0.025</b>", html)
        self.assertIn("does not show the connections, the sections, what is left to review, or the zones that may govern and "
                      "cannot be calculated", html)
        self.assertIn("<code>output/rows.json</code>", html)
        self.assertNotIn("The receipt carries no safety factors", html)
        # el que cabe y no trae ninguna no dice eso
        html = self._aguanta(P, {"min_safety_factor": None, "where": None, **vacias})
        self.assertNotIn("does not show the connections, the sections", html)
        self.assertIn("The receipt carries no safety factors", html)

    # -- Veredicto ------------------------------------------------------------------------------------------------
    def test_un_recibo_con_falla_sale_1_y_no_vale_como_esta(self):
        P = base(self.raiz)
        P.recibo("assembly.holds.json", "holds", veredicto="fails", codigo="no_aguanta",
                 mensaje="It does not hold: safety factor 0.315.", entradas=[("assembly", "assembly.json"),
                                                                     ("loads", "loads.json")],
                 datos={"min_safety_factor": 0.315, "where": "the section of pata"})
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("NOT valid as it is", top)
        self.assertNotIn("NOT RELIABLE", top)
        self.assertIn("worst verdict: fails", out)
        self.assertIn("cross-check: ok", out)

    def test_no_evaluable_y_rechazado_tambien_salen_1(self):
        for veredicto in ("not_evaluable", "rejected"):
            with self.subTest(veredicto=veredicto), tempfile.TemporaryDirectory() as t:
                P = base(Path(t))
                P.recibo("assembly.fits.json", "fits", veredicto=veredicto, codigo="sin_montaje",
                         entradas=[("assembly", "assembly.json")])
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
        pet = P.trabajo("assembly.simulate.json") / "request.json"
        d = json.loads(pet.read_text(encoding="utf-8"))
        d["parameters"] = {"min_margin": 1.5}
        pet.write_text(json.dumps(d), encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 0)
        top = self.arriba(html)
        self.assertIn("arguments that are not the defaults", top)
        self.assertIn("min_margin", top)


    # -- H6: «igual al publicado» por contenido, no por bytes ------------------------------------------------------
    def test_recibos_escritos_por_la_terminal_son_iguales_al_publicado(self):
        P = base(self.raiz, como_terminal=True)
        f = P.p / "receipts" / "pata.measure.json"
        self.assertNotEqual(f.read_bytes(), (P.trabajo("pata.measure.json") / "receipt.json").read_bytes())
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("NOT RELIABLE", html)
        self.assertNotIn("DIFFERENT", html)
        self.assertIn("5 of 5 receipts the same as the published one", html)
        self.assertIn("same content", html)          # el detalle dice que los bytes no son los mismos
        self.assertIn("cross-check: ok", out)

    def test_un_cargas_con_el_mismo_contenido_y_otros_bytes_que_el_publicado_vale(self):
        P = base(self.raiz)
        pub = P.trabajo("assembly.simulate.json") / "output" / "loads.json"
        pub.write_text('{\n  "cases": [],\n  "format": "talos-loads/1"\n}\n', encoding="utf-8")
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("NOT RELIABLE", html)

    def test_contenido_que_solo_cambia_un_tipo_no_es_igual(self):
        P = base(self.raiz)
        f = P.p / "receipts" / "pata.measure.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        d["complete"] = 1                                # true → 1: en Python, 1 == True
        f.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("DIFFERENT from the published one", self.arriba(html))

    def test_un_recibo_con_una_clave_repetida_no_es_igual_al_publicado(self):
        P = base(self.raiz)
        f = P.p / "receipts" / "pata.measure.json"
        texto = f.read_text(encoding="utf-8")
        # Python se queda con la última; otro lector puede quedarse con la primera (1,0 g)
        f.write_text(texto.replace('"value_g": 3.87', '"value_g": 1.0, "value_g": 3.87'), encoding="utf-8")
        self.assertNotEqual(texto, f.read_text(encoding="utf-8"))
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("DIFFERENT from the published one", self.arriba(html))

    # -- H7: los recibos y las cargas que pasan de una orden a otra ----------------------------------------------
    def forjar_medida(self, P, ruta="medidas/pata.measure.json", publicar=False, valor=1.0):
        """Una copia del recibo de medir con la masa cambiada, en `ruta`; simula y aguanta, relanzados con ella (y
        publicados: la orden la acepta). Si `publicar`, el recibo cambiado también está publicado con otro trabajo."""
        d = json.loads((P.p / "receipts" / "pata.measure.json").read_text(encoding="utf-8"))
        d["data"]["mass"]["value_g"] = valor
        if publicar:
            d["job_id"] = sha(b"otro medir")
            t = P.e / "jobs" / d["job_id"]
            t.mkdir(parents=True)
            (t / "receipt.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        P.fichero(ruta, json.dumps(d, ensure_ascii=False))
        sim = json.loads((P.p / "receipts" / "assembly.simulate.json").read_text(encoding="utf-8"))
        ent = [(x["role"], ruta if x["role"] == "measure_receipt" else x["path"]) for x in sim["inputs"]]
        P.recibo("assembly.simulate.json", "simulate", veredicto=sim["verdict"], codigo=sim["code"],
                 mensaje=sim["message"], entradas=ent, datos=sim["data"])
        ag = json.loads((P.p / "receipts" / "assembly.holds.json").read_text(encoding="utf-8"))
        ent = [(x["role"], ruta if x["role"] == "measure_receipt" else x["path"]) for x in ag["inputs"]]
        P.recibo("assembly.holds.json", "holds", codigo=ag["code"], mensaje=ag["message"], entradas=ent,
                 datos=ag["data"])

    def test_simula_con_una_medida_forjada_en_otra_carpeta_no_es_fiable(self):
        P = base(self.raiz)
        self.forjar_medida(P)
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1, out)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE: simulate used as measure_receipt a receipt that is not the published one "
                      "(medidas/pata.measure.json)", top)
        self.assertIn("holds used as measure_receipt a receipt that is not the published one (medidas/pata.measure.json)", top)
        self.assertIn("cross-check: FAILS", out)

    def test_sin_estado_una_medida_que_no_es_la_que_se_enseña_tambien_sale_1(self):
        P = base(self.raiz)
        self.forjar_medida(P)
        rc, html, _, _ = self.correr(P, estado=False)
        self.assertEqual(rc, 1)
        self.assertIn("simulate used as measure_receipt a measure receipt of pata that is not the one shown in this dossier "
                      "(medidas/pata.measure.json)", self.arriba(html))

    def test_una_medida_publicada_que_no_es_la_que_se_enseña_no_es_fiable(self):
        P = base(self.raiz)
        self.forjar_medida(P, publicar=True)        # otra medida, publicada de verdad, pero no la de la tabla
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE: simulate used as measure_receipt a measure receipt of pata that is not the one "
                      "shown in this dossier (medidas/pata.measure.json)", top)
        self.assertNotIn("a receipt that is not the published one", top)

    def test_una_copia_identica_de_la_medida_en_otra_carpeta_vale(self):
        P = base(self.raiz)
        self.forjar_medida(P, valor=3.87)           # mismo contenido que el de receipts/, otros bytes
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("NOT RELIABLE", html)
        self.assertIn("same content as pata.measure.json", html)

    def test_el_recibo_entrada_se_reconoce_por_el_contenido_y_no_por_el_papel(self):
        P = base(self.raiz)
        d = json.loads((P.p / "receipts" / "pata.measure.json").read_text(encoding="utf-8"))
        d["data"]["mass"]["value_g"] = 1.0
        P.fichero("otras/cosa.txt", json.dumps(d))
        P.recibo("assembly.fits.json", "fits", entradas=[("assembly", "assembly.json"),
                                                             ("solid", "parts/pata.step"),
                                                             ("datasheet", "otras/cosa.txt")])
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("fits used as datasheet a receipt that is not the published one (otras/cosa.txt)", self.arriba(html))

    def test_aguanta_con_cargas_de_otro_nombre_que_no_son_las_de_simula_no_es_fiable(self):
        P = base(self.raiz)
        P.fichero("cargas_b.json", '{"format": "talos-loads/1", "cases": [], "at one fifth": true}')
        P.recibo("assembly.holds.json", "holds", codigo="holds", mensaje="It holds.",
                 entradas=[("loads", "cargas_b.json"), ("assembly", "assembly.json")],
                 datos={"min_safety_factor": 7.784})
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 1, out)
        top = self.arriba(html)
        self.assertIn("DOSSIER NOT RELIABLE: holds used as loads a loads file that is not the one simulate left "
                      "(cargas_b.json)", top)
        # Sin estado, igual: la huella no es la del recibo de simula
        rc, html, _, _ = self.correr(P, estado=False)
        self.assertEqual(rc, 1)
        self.assertIn("holds used as loads a loads file that is not the one simulate left", self.arriba(html))

    def test_cargas_reconocidas_por_el_contenido_con_cualquier_papel(self):
        P = base(self.raiz)
        P.fichero("datos/x.json", '{"format": "talos-loads/1", "cases": [1]}')
        P.recibo("assembly.holds.json", "holds", codigo="holds", mensaje="It holds.",
                 entradas=[("loads", "loads.json"), ("assembly", "assembly.json"), ("otra", "datos/x.json")],
                 datos={"min_safety_factor": 7.784})
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("holds used as otra a loads file that is not the one simulate left (datos/x.json)",
                      self.arriba(html))

    def test_cargas_copiadas_con_otro_nombre_valen(self):
        P = base(self.raiz)
        P.fichero("cargas_colgando.json", (P.p / "loads.json").read_bytes())
        (P.p / "loads.json").unlink()
        P.recibo("assembly.holds.json", "holds", codigo="holds", mensaje="It holds.",
                 entradas=[("loads", "cargas_colgando.json"), ("assembly", "assembly.json")],
                 datos={"min_safety_factor": 7.784})
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        self.assertIn("Loads file: the one used by holds (cargas_colgando.json) is the one simulate left", html)

    def test_cargas_con_la_huella_del_recibo_pero_distintas_del_publicado_no_son_fiables(self):
        P = base(self.raiz)
        (P.trabajo("assembly.simulate.json") / "output" / "loads.json").write_text('{"otra": 1}', encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("holds used as loads a loads file that is not the same as the one simulate published in the "
                      "state folder (loads.json)", self.arriba(html))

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
        self.assertIn("INCOMPLETE: missing fits of the assembly; holds of the assembly. Nothing fails", top)
        self.assertNotIn("NOT RELIABLE", top)
        self.assertIn("INCOMPLETE", out)
        # Con --partial: salvedad y 0
        rc, html, out, _ = self.correr(P, "--partial")
        self.assertEqual(rc, 0, out)
        top = self.arriba(html)
        self.assertNotIn("INCOMPLETE", top)
        self.assertIn("Partial dossier (asked for with --partial): receipts of the chain missing: 2", top)
        self.assertIn('class="caja mirar"', top)

    def test_falta_el_medir_de_una_pieza_es_incompleto(self):
        P = base(self.raiz)
        (P.p / "receipts" / "pata.measure.json").rename(P.p / "medir_aparte.json")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        self.assertIn("INCOMPLETE: missing measure of pata (parts/pata.step)", self.arriba(html))

    def test_no_fiable_va_delante_de_incompleto(self):
        P = base(self.raiz, completo=False)
        f = P.p / "receipts" / "pata.measure.json"
        f.write_text(f.read_text(encoding="utf-8").replace("3.87", "1.0"), encoding="utf-8")
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        frase = re.search(r'<p class="verdict">(.*?)</p>', html, re.S).group(1)
        self.assertLess(frase.index("DOSSIER NOT RELIABLE"), frase.index("INCOMPLETE"))
        self.assertLess(frase.index("INCOMPLETE"), frase.index("Nothing fails"))

    def test_un_recibo_de_otro_conjunto_no_cuenta_para_la_cadena(self):
        P = base(self.raiz)
        P.fichero("otro_conjunto.json", '{"name": "otro"}')
        P.recibo("assembly.fits.json", "fits", entradas=[("assembly", "otro_conjunto.json"),
                                                             ("solid", "parts/pata.step")])
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("assembly.fits.json (fits) is from another assembly (otro_conjunto.json), not from "
                      "assembly.json", top)
        self.assertIn("INCOMPLETE: missing fits of the assembly", top)

    # -- Dos recibos de la misma orden y la misma pieza -----------------------------------------------------------
    def test_dos_recibos_de_la_misma_orden_y_pieza_salen_arriba_y_gana_el_peor(self):
        P = base(self.raiz)
        P.recibo("pata.measure.b.json", "measure", veredicto="fails", codigo="no_mass",
                 entradas=[("print_receipt", "receipts/pata.prints.json"), ("solid", "parts/pata.step")],
                 datos={"mass": {"value_g": 3.87, "origin": "slicing"}})
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 1)
        top = self.arriba(html)
        self.assertIn("NOT valid as it is", top)
        self.assertIn("2 measure receipts of pata: pata.measure.b.json (fails), pata.measure.json (passes)", top)
        self.assertIn('class="caja mirar"', top)

    # -- H9: datos de otro tipo -----------------------------------------------------------------------------------
    def test_datos_de_otro_tipo_salen_como_raya_y_nunca_tumban_el_guion(self):
        malos = (5, "text", [1, 2], None, True, 1.5)
        nombres = ("pata.prints.json", "pata.measure.json", "assembly.simulate.json", "assembly.fits.json",
                   "assembly.holds.json")
        P = base(self.raiz)
        for nombre in nombres:
            fichero = P.p / "receipts" / nombre
            guardado = fichero.read_bytes()
            original = json.loads(guardado)
            claves = ["clearances", "sweep", "assembly_steps", "connections", "zones", "to_review", "gate", "skins", "mass",
                      "volume_mm3", "joints", "total_mass_g", "loads", "min_safety_factor", "where", "sections"]
            casos = [("data", m) for m in malos] + [(k, m) for k in claves for m in malos]
            casos += [("gate", {"worst": m, "table": m, "zones": m}) for m in malos]
            casos += [(k, [m]) for k in ("clearances", "sweep", "assembly_steps", "connections", "zones", "to_review", "joints",
                                          "sections") for m in malos]
            casos += [("mass", {"value_g": m, "origin": m}) for m in malos]
            casos += [("connections", [{"gap_mm": m, "connection": m}]) for m in malos]
            casos += [("joints", [{"id": m, "pose": m, "max_torque_nm": m}]) for m in malos]
            for clave, valor in casos:
                with self.subTest(recibo=nombre, clave=clave, valor=valor):
                    d = dict(original)
                    if clave == "data":
                        d["data"] = valor
                    else:
                        d["data"] = dict(d["data"], **{clave: valor})
                    fichero.write_text(json.dumps(d), encoding="utf-8")
                    P.salida.unlink(missing_ok=True)
                    rc, html, out, err = self.correr(P)
                    self.assertIn(rc, (0, 1), err)
                    self.assertIn("</html>", html)
                    if nombre == "assembly.fits.json" and clave == "zones" and not isinstance(valor, list):
                        self.assertIn(f"Zones the component needs free: {I.RAYA}", html)
            fichero.write_bytes(guardado)

    def test_campos_del_recibo_de_otro_tipo_nunca_tumban_el_guion(self):
        P = base(self.raiz)
        for nombre in ("pata.measure.json", "assembly.holds.json", "assembly.fits.json"):
            fichero = P.p / "receipts" / nombre
            guardado = fichero.read_bytes()
            original = json.loads(guardado)
            for clave in ("inputs", "job_id", "scope", "context", "thresholds", "command", "verdict",
                          "message", "code", "command_version"):
                for valor in (5, "text", [1, 2], [None, 5, "x", {"path": 5, "role": [1]}], None, True, {"a": 1}):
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
        P.recibo("assembly.fits.json", "fits", veredicto="to_review", codigo="fits_with_items_to_review",
                 mensaje='<script>alert("hola")</script> y <img src=x onerror=alert(1)>',
                 entradas=[("assembly", "assembly.json")],
                 datos={"to_review": [{"type": "<b>tipo</b>", "text": "<i>texto</i>"}]})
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
        (P.p / "receipts" / "notas.json").write_text('{"hola": 1}', encoding="utf-8")
        (P.p / "receipts" / "roto.json").write_text("{no es json", encoding="utf-8")
        (P.p / "receipts" / "historial").mkdir()
        P.recibo("historial/viejo.measure.json", "measure", entradas=[("solid", "parts/pata.step")], publicar=False)
        rc, html, out, _ = self.correr(P)
        self.assertEqual(rc, 0, out)
        top = self.arriba(html)
        self.assertIn("notas.json: not a receipt", top)
        self.assertIn("roto.json: not a receipt", top)
        self.assertNotIn("viejo.measure.json", html)      # las subcarpetas no se leen
        self.assertIn("5 receipt(s)", out)

    def test_un_campo_de_datos_que_falta_sale_como_raya(self):
        P = base(self.raiz, medir={"volume_mm3": 5077.465492})   # sin masa
        rc, html, _, _ = self.correr(P)
        self.assertEqual(rc, 0)
        fila = re.search(r'<table id="masses">.*?</table>', html, re.S).group(0)
        self.assertRegex(fila, r"<td>pata</td><td class=\"n\">—</td>")
        P2 = base(self.raiz / "b", medir={"mass": "not an object", "volume_mm3": "not a number either"})
        rc, html, _, _ = self.correr(P2)
        self.assertEqual(rc, 0)
        self.assertIn('<td>pata</td><td class="n">—</td>', html)

    def test_los_numeros_que_importan(self):
        P = base(self.raiz)
        rc, html, _, _ = self.correr(P)
        masas = re.search(r'<table id="masses">.*?</table>', html, re.S).group(0)
        self.assertIn("3.87 g", masas)
        juntas = re.search(r'<table id="joints">.*?</table>', html, re.S).group(0)
        self.assertIn("12.04×", juntas)
        self.assertIn("0.043 N·m", juntas)
        self.assertIn("rodilla at 90°", juntas)
        lam = re.search(r'<table id="slicing">.*?</table>', html, re.S).group(0)
        self.assertIn("Gap infill of 0.094 mm", lam)
        self.assertIn("layer 20", lam)

    def test_las_cosas_a_mirar_en_dos_bloques_y_contadas(self):
        P = base(self.raiz)
        rc, html, _, _ = self.correr(P)
        sec = html[html.index('id="to-review"'):]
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
        self.assertIn("sheets left out (--without-drawings)", html)

    def test_un_proyecto_que_no_se_puede_leer_sale_2_con_el_motivo(self):
        P = Proyecto(self.raiz)
        rc, html, _, err = self.correr(P)
        self.assertEqual(rc, 2)
        self.assertIn("assembly", err)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = I.principal([str(self.raiz / "no_existe"), "--output", str(self.raiz / "x.html")])
        self.assertEqual(rc, 2)
        self.assertIn("no_existe", err.getvalue())
        self.assertFalse((self.raiz / "x.html").exists())

    def test_una_carpeta_de_estado_sin_trabajos_sale_2(self):
        P = base(self.raiz)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = I.principal([str(P.p), "--output", str(P.salida), "--state", str(P.p), "--without-drawings"])
        self.assertEqual(rc, 2)
        self.assertIn("jobs", err.getvalue())

    # -- Orden de las secciones y rutas -----------------------------------------------------------------------------
    def test_las_secciones_van_en_el_orden_de_quien_no_conoce_el_proyecto(self):
        P = base(self.raiz)
        rc, html, _, _ = self.correr(P)
        marcas = ["<h1>", 'class="verdict"', '<ul class="cross_check">', 'id="sheets"', 'id="receipts"',
                  'id="numbers"', 'id="to-review"', 'id="not-covered"', 'id="files"', 'id="design-log"', "<footer>"]
        pos = [html.index(m) for m in marcas]
        self.assertEqual(pos, sorted(pos), list(zip(marcas, pos)))
        # Arriba, una sola línea con cuántas cosas no se comprueban y un enlace a la sección del final
        top = html[:html.index('id="sheets"')]
        self.assertIn('Things the receipts declare that TALOS does not check: 3; <a href="#not-covered">they are at the end</a>',
                      top)
        self.assertNotIn("overhangs and bridges", top)
        # Al final, completa y plegada, y abierta al imprimir
        nc = html[html.index('id="not-covered"'):html.index('id="files"')]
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
        marcas = [html.index(m) for m in ('id="sheets"', 'id="receipts"', 'id="to-review"', 'id="more-sheets"',
                                          'id="not-covered"')]
        self.assertTrue(marcas[0] < figuras[0] < marcas[1], (marcas, figuras))           # la de 0°, arriba
        for f in figuras[1:]:
            self.assertTrue(marcas[3] < f < marcas[4], (marcas, figuras))                 # las otras, en «Más»
        self.assertLess(marcas[2], marcas[3])
        self.assertIn('<a href="#more-sheets">', html[marcas[0]:marcas[1]])
        # Con una sola lámina, todo arriba y sin «Más láminas»
        with mock.patch.object(I, "laminas", return_value=(tres[:1], None)):
            rc, html, _, _ = self.correr(P, laminas=True)
        self.assertNotIn("more-sheets", html)
        self.assertLess(html.index("at 0°</figcaption>"), html.index('id="receipts"'))

    def test_de_serie_no_sale_la_carpeta_personal(self):
        casa = self.raiz / "casa"
        P = base(casa)                       # el proyecto vive dentro de la «carpeta personal»
        P.recibo("ruta.measure.json", "measure", mensaje=f"measured in {casa}/proyecto/parts/pata.step",
                 entradas=[("solid", "parts/pata.step")])
        with mock.patch.dict(os.environ, {"HOME": str(casa)}):
            rc, html, _, _ = self.correr(P)
            self.assertNotIn(str(casa), html)
            self.assertNotIn(os.path.expanduser("~"), html)
            self.assertIn("measured in ~/proyecto/parts/pata.step", html)
            self.assertIn("~/proyecto --output ~/expediente.html", html)       # la orden, con ~
            self.assertIn("Design in <code>proyecto</code>", html)              # cabecera: solo el nombre
            rc, html, _, _ = self.correr(P, "--full-paths")
            self.assertIn(f"Design in <code>{casa / 'proyecto'}</code>", html)
            self.assertIn(f"measured in {casa}/proyecto", html)
        # Y la carpeta personal de verdad de quien corre la prueba tampoco
        P2 = base(self.raiz / "otro")
        self.assertNotIn(os.path.expanduser("~"), self.correr(P2)[1])

    def test_por_la_terminal(self):
        P = base(self.raiz)
        r = subprocess.run([sys.executable, str(SCRIPTS / "informe_proyecto.py"), str(P.p), "--output",
                            str(P.salida), "--state", str(P.e), "--without-drawings", "--date", FECHA],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        html = P.salida.read_text(encoding="utf-8")
        self.assertIn("informe_proyecto.py", html)
        self.assertIn("--state", html)


if __name__ == "__main__":
    unittest.main()
