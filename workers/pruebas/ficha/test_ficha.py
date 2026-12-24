"""El sólido de una ficha de componente (`talos-datasheet/1`, contracts/datasheet.schema.json): leer la ficha (una rota se
para con `invalid_datasheet` y su motivo), construir un sólido de OCCT por parte y colocarlo como dice una `colocacion` del
conjunto. Las partes del XL330 se comparan con la cuenta a mano (cuerpo 20 × 34 × 23, plato y rueda loca de Ø16 × 3),
no con lo que devuelve OCCT de las mismas formas; la colocación, con un punto conocido girado y trasladado a mano.

Por defecto mira datasheets/ del repo; con TALOS_DATASHEETS=<carpeta>, otra."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopoDS import TopoDS

from talos_trabajadores.comun import solido
from talos_trabajadores.comun.codigos import Parada, frase
from talos_trabajadores.comun.ficha import FIELDS, VALUE, colocar, leer_ficha, solidos_de_ficha

RAIZ = Path(__file__).resolve().parents[3]
CONTRATOS = RAIZ / "contracts"
FICHAS = Path(os.environ.get("TALOS_DATASHEETS") or RAIZ / "datasheets").resolve()
XL330 = FICHAS / "xl330-m288-t.json"
ESQUEMA = json.loads((CONTRATOS / "datasheet.schema.json").read_text(encoding="utf-8"))
# La frase de `invalid_datasheet`, la misma en encaja, simula y aguanta (contracts/commands/).
FRASE = {c["code"]: c["sentence"] for c in
         json.loads((CONTRATOS / "commands" / "fits.json").read_text(encoding="utf-8"))["codes"]}["invalid_datasheet"]

PLATO_MM3 = math.pi * 8 ** 2 * 3                    # Ø16 × 3 del plano: 603,19 mm³
CUERPO_MM3 = 20 * 34 * 23                           # 15 640 mm³
TOL_VOLUMEN = 1e-6                                  # relativa: OCCT calcula el volumen de una caja o un cilindro exacto
TOL_MM = 1e-6


def caja(forma) -> tuple:
    m = solido.medidas(forma)["box_mm"]
    return m["min"], m["max"]


def punto(forma) -> list:
    p = BRep_Tool.Pnt_s(TopoDS.Vertex_s(forma))
    return [p.X(), p.Y(), p.Z()]


def vertice(x, y, z):
    return BRepBuilderAPI_MakeVertex(gp_Pnt(x, y, z)).Vertex()


class PartesDelXL330(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.partes = solidos_de_ficha(leer_ficha(XL330))

    def assertCaja(self, forma, minimo, maximo):
        lo, hi = caja(forma)
        for i in range(3):
            self.assertAlmostEqual(lo[i], minimo[i], delta=TOL_MM, msg=f"mínimo {lo} frente a {minimo}")
            self.assertAlmostEqual(hi[i], maximo[i], delta=TOL_MM, msg=f"máximo {hi} frente a {maximo}")

    def assertVolumen(self, forma, esperado):
        self.assertAlmostEqual(solido.medidas(forma)["volume_mm3"], esperado, delta=esperado * TOL_VOLUMEN)

    def test_tiene_cuerpo_salida_y_apoyo_cada_uno_un_solido(self):
        self.assertEqual(set(self.partes), {"body", "output", "idler"})
        for parte, forma in self.partes.items():
            with self.subTest(parte=parte):
                self.assertEqual(forma.ShapeType(), TopAbs_SOLID)
                self.assertEqual(1, solido.contar(forma)["solids"])
                self.assertTrue(solido.contar(forma)["closed"])

    def test_el_cuerpo_es_la_caja_de_20_por_34_por_23(self):
        self.assertVolumen(self.partes["body"], CUERPO_MM3)
        self.assertCaja(self.partes["body"], [-10, -24.5, -19.5], [10, 9.5, 3.5])

    def test_el_plato_es_el_cilindro_de_16_por_3_sobre_la_cara_delantera(self):
        self.assertVolumen(self.partes["output"], PLATO_MM3)
        self.assertCaja(self.partes["output"], [-8, -8, 3.5], [8, 8, 6.5])

    def test_la_rueda_loca_es_el_cilindro_de_16_por_3_bajo_la_cara_trasera(self):
        self.assertVolumen(self.partes["idler"], PLATO_MM3)
        self.assertCaja(self.partes["idler"], [-8, -8, -22.5], [8, 8, -19.5])


class VariasFormas(unittest.TestCase):
    def test_una_parte_con_dos_formas_que_se_solapan_es_su_union(self):
        ficha = leer_ficha(XL330)
        # Dos cajas de 10 × 10 × 10 que comparten 5 × 10 × 10, y un cilindro de Ø4 × 2 que sale de la cara de arriba.
        ficha["shapes"] = [
            {"type": "box", "component_part": "body", "min": [0, 0, 0], "max": [10, 10, 10], "status": "assumed"},
            {"type": "box", "component_part": "body", "min": [5, 0, 0], "max": [15, 10, 10], "status": "assumed"},
            {"type": "cylinder", "component_part": "body", "center": [5, 5, 10], "axis": [0, 0, 1], "radius": 2, "length": 2,
             "status": "assumed"},
        ]
        [(parte, forma)] = solidos_de_ficha(ficha).items()
        self.assertEqual(parte, "body")
        self.assertEqual(1, solido.contar(forma)["solids"])
        esperado = 15 * 10 * 10 + math.pi * 2 ** 2 * 2
        self.assertAlmostEqual(solido.medidas(forma)["volume_mm3"], esperado, delta=esperado * TOL_VOLUMEN)
        lo, hi = caja(forma)
        self.assertEqual([round(v, 6) for v in lo + hi], [0, 0, 0, 15, 10, 12])

    def test_un_cilindro_con_eje_sin_normalizar_ni_alineado_mide_lo_mismo(self):
        ficha = leer_ficha(XL330)
        ficha["shapes"] = [{"type": "cylinder", "component_part": "output", "center": [1, 2, 3], "axis": [0, 3, 4], "radius": 1,
                            "length": 5, "status": "assumed"}]
        forma = solidos_de_ficha(ficha)["output"]
        self.assertAlmostEqual(solido.medidas(forma)["volume_mm3"], math.pi * 5, delta=math.pi * 5 * TOL_VOLUMEN)
        # La otra base, en centro + 5 · (0, 0,6, 0,8) = (1, 5, 7): el centro de masas está en medio.
        for calculado, esperado in zip(solido.medidas(forma)["center_mm"], [1, 3.5, 5]):
            self.assertAlmostEqual(calculado, esperado, delta=TOL_MM)


class Colocacion(unittest.TestCase):
    # Una esquina del cuerpo del XL330 y el traslado (1, 2, 3), a mano.
    ESQUINA = (10, 9.5, 3.5)
    TRASLADO = [1, 2, 3]

    def test_sin_giro_solo_traslada(self):
        movido = colocar(vertice(*self.ESQUINA), {"position_mm": self.TRASLADO})
        self.assertEqual([round(v, 9) for v in punto(movido)], [11, 11.5, 6.5])

    def test_90_grados_en_z_giran_alrededor_del_origen_del_cuerpo_y_despues_traslada(self):
        # (x, y, z) → (−y, x, z) y después + (1, 2, 3): (−9,5 + 1, 10 + 2, 3,5 + 3). Trasladar antes daría (−10,5, 13, 6,5).
        movido = colocar(vertice(*self.ESQUINA), {"position_mm": self.TRASLADO, "rotation": {"axis": [0, 0, 1], "degrees": 90}})
        self.assertEqual([round(v, 9) for v in punto(movido)], [-8.5, 12, 6.5])

    def test_180_grados_en_x(self):
        # (x, y, z) → (x, −y, −z) y después + (1, 2, 3).
        movido = colocar(vertice(*self.ESQUINA), {"position_mm": self.TRASLADO,
                                                   "rotation": {"axis": [2, 0, 0], "degrees": 180}})
        self.assertEqual([round(v, 9) for v in punto(movido)], [11, -7.5, -0.5])

    def test_el_cuerpo_girado_90_grados_en_z_tiene_la_caja_girada_y_el_original_no_cambia(self):
        cuerpo = solidos_de_ficha(leer_ficha(XL330))["body"]
        movido = colocar(cuerpo, {"position_mm": self.TRASLADO, "rotation": {"axis": [0, 0, 1], "degrees": 90}})
        lo, hi = caja(movido)
        # x ∈ −y del cuerpo [−9,5, 24,5] + 1; y ∈ x del cuerpo [−10, 10] + 2; z ∈ [−19,5, 3,5] + 3.
        self.assertEqual([round(v, 6) for v in lo + hi], [-8.5, -8, -16.5, 25.5, 12, 6.5])
        self.assertAlmostEqual(solido.medidas(movido)["volume_mm3"], CUERPO_MM3, delta=CUERPO_MM3 * TOL_VOLUMEN)
        lo, hi = caja(cuerpo)
        self.assertEqual([round(v, 6) for v in lo + hi], [-10, -24.5, -19.5, 10, 9.5, 3.5])

    def test_un_giro_con_eje_nulo_no_se_admite(self):
        with self.assertRaises(ValueError):
            colocar(vertice(0, 0, 0), {"position_mm": [0, 0, 0], "rotation": {"axis": [0, 0, 0], "degrees": 90}})


class FichaRota(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="talos_ficha_")
        self.t = Path(self._tmp.name)
        self.buena = json.loads(XL330.read_text(encoding="utf-8"))

    def tearDown(self):
        self._tmp.cleanup()

    def assertParaCon(self, camino, palabra, ruta="datasheets/rota.json"):
        with self.assertRaises(Parada) as c:
            leer_ficha(camino, ruta)
        p = c.exception
        self.assertEqual(p.codigo, "invalid_datasheet")
        self.assertEqual(p.valores["path"], ruta)
        self.assertIn(palabra, p.valores["reason"])
        texto = frase(FRASE, p.valores)
        self.assertNotIn(str(self.t), texto, "la frase lleva una ruta del equipo")
        self.assertNotIn("Traceback", texto)
        return texto

    def escribir(self, datos) -> Path:
        camino = self.t / "rota.json"
        camino.write_bytes(datos if isinstance(datos, bytes) else json.dumps(datos).encode("utf-8"))
        return camino

    def con(self, mutar):
        ficha = json.loads(json.dumps(self.buena))
        mutar(ficha)
        return self.escribir(ficha)

    def test_un_fichero_que_no_esta_o_no_es_json(self):
        self.assertParaCon(self.t / "no_esta.json", "does not exist")
        self.assertParaCon(self.escribir(b"{\"format\": "), "JSON")
        self.assertParaCon(self.escribir(b"\xff\xfe{}"), "UTF-8")
        self.assertParaCon(self.escribir(XL330.read_bytes()[:-40]), "JSON")

    def test_un_json_que_no_es_una_ficha(self):
        self.assertParaCon(self.escribir([1, 2]), "talos-datasheet/1")
        self.assertParaCon(self.con(lambda f: f.update(format="talos-datasheet/2")), "talos-datasheet/1")
        self.assertParaCon(self.con(lambda f: f.pop("format")), "talos-datasheet/1")

    def test_formas_que_no_valen(self):
        def forma(i, **cambios):
            return lambda f: f["shapes"][i].update(cambios)

        casos = {
            "sin formas": (lambda f: f.pop("shapes"), "shapes"),
            "formas vacía": (lambda f: f.update(shapes=[]), "shapes"),
            "formas no es una lista": (lambda f: f.update(shapes={"type": "box"}), "shapes"),
            "forma que no es un objeto": (lambda f: f["shapes"].append("box"), "shapes[3]"),
            "tipo inventado": (forma(0, type="sphere"), "sphere"),
            "parte inventada": (forma(0, component_part="tapa"), "tapa"),
            "caja con dos números": (forma(0, min=[-10, -24.5]), "shapes[0].min"),
            "caja con un texto": (forma(0, max=[10, "9.5", 3.5]), "shapes[0].max"),
            "caja con un booleano": (forma(0, max=[10, True, 3.5]), "shapes[0].max"),
            "caja con NaN": (forma(0, max=[10, float("nan"), 3.5]), "shapes[0].max"),
            "caja del revés": (forma(0, min=[10, -24.5, -19.5], max=[-10, 9.5, 3.5]), "shapes[0]"),
            "caja plana": (forma(0, max=[10, 9.5, -19.5]), "shapes[0]"),
            "cilindro sin largo": (lambda f: f["shapes"][1].pop("length"), "shapes[1].length"),
            "cilindro de radio 0": (forma(1, radius=0), "shapes[1].radius"),
            "box with an integer of 400 digits": (forma(0, max=[10, 10 ** 400, 3.5]), "shapes[0].max"),
            "cylinder with a radius of 400 digits": (forma(1, radius=10 ** 400), "shapes[1].radius"),
            "cilindro de largo negativo": (forma(1, length=-3), "shapes[1].length"),
            "cilindro de eje nulo": (forma(1, axis=[0, 0, 0]), "shapes[1].axis"),
            "cilindro con el centro en texto": (forma(1, center="0,0,3.5"), "shapes[1].center"),
        }
        for nombre, (mutar, palabra) in casos.items():
            with self.subTest(caso=nombre):
                texto = self.assertParaCon(self.con(mutar), palabra)
                self.assertTrue(texto.startswith("The datasheet datasheets/rota.json is not valid: "), texto)

    def test_a_field_that_the_contract_does_not_know_stops_wherever_it_is(self):
        """Also the names from before: read past, the zones or the free length were not looked at and the check passed."""
        def objects(x, at=()):
            if isinstance(x, dict):
                yield at
            for k, v in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
                yield from objects(v, (*at, k))
        entera = json.loads(XL330.read_text(encoding="utf-8"))
        where = list(objects(entera))
        self.assertGreater(len(where), 40)
        for at in where:
            for name in ("zonas", "tramo_libre_mm", "mine"):
                datos = json.loads(json.dumps(entera))
                x = datos
                for k in at:
                    x = x[k]
                x[name] = 1
                with self.subTest(at=at, name=name):
                    self.assertParaCon(self.escribir(datos), name)

    def test_it_says_where_a_note_of_the_person_goes(self):
        self.assertIn("the `note` of the datasheet", self.assertParaCon(self.con(lambda f: f["box_mm"]["x"].update(my_note="x")), "box_mm.x"))

    def test_one_with_very_many_levels_does_not_crash(self):
        whole = XL330.read_text(encoding="utf-8")
        for levels in (400, 2_000, 200_000):
            text = json.dumps({**json.loads(whole), "box_mm": "HERE"}).replace('"HERE"', "[" * levels + '{"mine": 1}' + "]" * levels)
            with self.subTest(levels=levels):
                self.assertLess(len(self.assertParaCon(self.escribir(text.encode()), "mine" if levels == 400 else "too many levels")), 600)

    def test_the_fields_are_the_ones_of_the_contract(self):
        found = {}

        def nodes(n):
            yield n
            if "$ref" in n:
                yield from nodes(ESQUEMA["$defs"][n["$ref"].rsplit("/", 1)[1]])
            for k in ("oneOf", "anyOf", "allOf"):
                for x in n.get(k, []):
                    yield from nodes(x)

        def walk(n, at):
            for x in nodes(n):
                if "items" in x:
                    walk(x["items"], f"{at}[]")
                for k, v in x.get("properties", {}).items():
                    found.setdefault(at, set()).add(k)
                    if isinstance(v, dict):
                        walk(v, f"{at}.{k}" if at else k)
        walk(ESQUEMA, "")
        self.assertEqual({at: x for at, x in found.items() if x != VALUE}, FIELDS)

    def test_sin_ruta_la_frase_lleva_solo_el_nombre_del_fichero(self):
        with self.assertRaises(Parada) as c:
            leer_ficha(self.t / "no_esta.json")
        self.assertEqual(c.exception.valores["path"], "no_esta.json")


class FichasDelRepo(unittest.TestCase):
    def test_cada_ficha_que_cumple_el_esquema_se_lee_y_da_un_solido_por_parte_que_nombra(self):
        caminos = sorted(FICHAS.glob("*.json"))
        self.assertTrue(caminos, f"{FICHAS} sin fichas")
        for camino in caminos:
            with self.subTest(ficha=camino.name):
                ficha = leer_ficha(camino)
                self.assertEqual([], [e.message for e in Draft202012Validator(ESQUEMA).iter_errors(ficha)])
                partes = solidos_de_ficha(ficha)
                self.assertEqual(set(partes), {f["component_part"] for f in ficha["shapes"]})
                for forma in partes.values():
                    self.assertEqual(forma.ShapeType(), TopAbs_SOLID)
                    self.assertGreater(solido.medidas(forma)["volume_mm3"], 0)

    def test_leer_una_ficha_no_importa_occt(self):
        guion = ("import sys; from talos_trabajadores.comun.ficha import leer_ficha; leer_ficha(sys.argv[1]); "
                 "print(sorted(m for m in ('OCP', 'cadquery') if m in sys.modules))")
        r = subprocess.run([sys.executable, "-c", guion, str(XL330)], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(r.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
