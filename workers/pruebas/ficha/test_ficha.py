"""El sólido de una ficha de componente (`talos-ficha/1`, contracts/ficha.schema.json): leer la ficha (una rota se
para con `ficha_invalida` y su motivo), construir un sólido de OCCT por parte y colocarlo como dice una `colocacion` del
conjunto. Las partes del XL330 se comparan con la cuenta a mano (cuerpo 20 × 34 × 23, plato y rueda loca de Ø16 × 3),
no con lo que devuelve OCCT de las mismas formas; la colocación, con un punto conocido girado y trasladado a mano.

Por defecto mira datasheets/ del repo; con TALOS_FICHAS=<carpeta>, otra."""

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
from talos_trabajadores.comun.ficha import colocar, leer_ficha, solidos_de_ficha

RAIZ = Path(__file__).resolve().parents[3]
CONTRATOS = RAIZ / "contracts"
FICHAS = Path(os.environ.get("TALOS_FICHAS") or RAIZ / "datasheets").resolve()
XL330 = FICHAS / "xl330-m288-t.json"
ESQUEMA = json.loads((CONTRATOS / "ficha.schema.json").read_text(encoding="utf-8"))
# La frase de `ficha_invalida`, la misma en encaja, simula y aguanta (contracts/ordenes/).
FRASE = {c["codigo"]: c["frase"] for c in
         json.loads((CONTRATOS / "ordenes" / "encaja.json").read_text(encoding="utf-8"))["codigos"]}["ficha_invalida"]

PLATO_MM3 = math.pi * 8 ** 2 * 3                    # Ø16 × 3 del plano: 603,19 mm³
CUERPO_MM3 = 20 * 34 * 23                           # 15 640 mm³
TOL_VOLUMEN = 1e-6                                  # relativa: OCCT calcula el volumen de una caja o un cilindro exacto
TOL_MM = 1e-6


def caja(forma) -> tuple:
    m = solido.medidas(forma)["caja_mm"]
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
        self.assertAlmostEqual(solido.medidas(forma)["volumen_mm3"], esperado, delta=esperado * TOL_VOLUMEN)

    def test_tiene_cuerpo_salida_y_apoyo_cada_uno_un_solido(self):
        self.assertEqual(set(self.partes), {"cuerpo", "salida", "apoyo"})
        for parte, forma in self.partes.items():
            with self.subTest(parte=parte):
                self.assertEqual(forma.ShapeType(), TopAbs_SOLID)
                self.assertEqual(1, solido.contar(forma)["solidos"])
                self.assertTrue(solido.contar(forma)["cerrado"])

    def test_el_cuerpo_es_la_caja_de_20_por_34_por_23(self):
        self.assertVolumen(self.partes["cuerpo"], CUERPO_MM3)
        self.assertCaja(self.partes["cuerpo"], [-10, -24.5, -19.5], [10, 9.5, 3.5])

    def test_el_plato_es_el_cilindro_de_16_por_3_sobre_la_cara_delantera(self):
        self.assertVolumen(self.partes["salida"], PLATO_MM3)
        self.assertCaja(self.partes["salida"], [-8, -8, 3.5], [8, 8, 6.5])

    def test_la_rueda_loca_es_el_cilindro_de_16_por_3_bajo_la_cara_trasera(self):
        self.assertVolumen(self.partes["apoyo"], PLATO_MM3)
        self.assertCaja(self.partes["apoyo"], [-8, -8, -22.5], [8, 8, -19.5])


class VariasFormas(unittest.TestCase):
    def test_una_parte_con_dos_formas_que_se_solapan_es_su_union(self):
        ficha = leer_ficha(XL330)
        # Dos cajas de 10 × 10 × 10 que comparten 5 × 10 × 10, y un cilindro de Ø4 × 2 que sale de la cara de arriba.
        ficha["formas"] = [
            {"tipo": "caja", "parte": "cuerpo", "min": [0, 0, 0], "max": [10, 10, 10], "estado": "supuesto"},
            {"tipo": "caja", "parte": "cuerpo", "min": [5, 0, 0], "max": [15, 10, 10], "estado": "supuesto"},
            {"tipo": "cilindro", "parte": "cuerpo", "centro": [5, 5, 10], "eje": [0, 0, 1], "radio": 2, "largo": 2,
             "estado": "supuesto"},
        ]
        [(parte, forma)] = solidos_de_ficha(ficha).items()
        self.assertEqual(parte, "cuerpo")
        self.assertEqual(1, solido.contar(forma)["solidos"])
        esperado = 15 * 10 * 10 + math.pi * 2 ** 2 * 2
        self.assertAlmostEqual(solido.medidas(forma)["volumen_mm3"], esperado, delta=esperado * TOL_VOLUMEN)
        lo, hi = caja(forma)
        self.assertEqual([round(v, 6) for v in lo + hi], [0, 0, 0, 15, 10, 12])

    def test_un_cilindro_con_eje_sin_normalizar_ni_alineado_mide_lo_mismo(self):
        ficha = leer_ficha(XL330)
        ficha["formas"] = [{"tipo": "cilindro", "parte": "salida", "centro": [1, 2, 3], "eje": [0, 3, 4], "radio": 1,
                            "largo": 5, "estado": "supuesto"}]
        forma = solidos_de_ficha(ficha)["salida"]
        self.assertAlmostEqual(solido.medidas(forma)["volumen_mm3"], math.pi * 5, delta=math.pi * 5 * TOL_VOLUMEN)
        # La otra base, en centro + 5 · (0, 0,6, 0,8) = (1, 5, 7): el centro de masas está en medio.
        for calculado, esperado in zip(solido.medidas(forma)["centro_mm"], [1, 3.5, 5]):
            self.assertAlmostEqual(calculado, esperado, delta=TOL_MM)


class Colocacion(unittest.TestCase):
    # Una esquina del cuerpo del XL330 y el traslado (1, 2, 3), a mano.
    ESQUINA = (10, 9.5, 3.5)
    TRASLADO = [1, 2, 3]

    def test_sin_giro_solo_traslada(self):
        movido = colocar(vertice(*self.ESQUINA), {"posicion_mm": self.TRASLADO})
        self.assertEqual([round(v, 9) for v in punto(movido)], [11, 11.5, 6.5])

    def test_90_grados_en_z_giran_alrededor_del_origen_del_cuerpo_y_despues_traslada(self):
        # (x, y, z) → (−y, x, z) y después + (1, 2, 3): (−9,5 + 1, 10 + 2, 3,5 + 3). Trasladar antes daría (−10,5, 13, 6,5).
        movido = colocar(vertice(*self.ESQUINA), {"posicion_mm": self.TRASLADO, "giro": {"eje": [0, 0, 1], "grados": 90}})
        self.assertEqual([round(v, 9) for v in punto(movido)], [-8.5, 12, 6.5])

    def test_180_grados_en_x(self):
        # (x, y, z) → (x, −y, −z) y después + (1, 2, 3).
        movido = colocar(vertice(*self.ESQUINA), {"posicion_mm": self.TRASLADO,
                                                   "giro": {"eje": [2, 0, 0], "grados": 180}})
        self.assertEqual([round(v, 9) for v in punto(movido)], [11, -7.5, -0.5])

    def test_el_cuerpo_girado_90_grados_en_z_tiene_la_caja_girada_y_el_original_no_cambia(self):
        cuerpo = solidos_de_ficha(leer_ficha(XL330))["cuerpo"]
        movido = colocar(cuerpo, {"posicion_mm": self.TRASLADO, "giro": {"eje": [0, 0, 1], "grados": 90}})
        lo, hi = caja(movido)
        # x ∈ −y del cuerpo [−9,5, 24,5] + 1; y ∈ x del cuerpo [−10, 10] + 2; z ∈ [−19,5, 3,5] + 3.
        self.assertEqual([round(v, 6) for v in lo + hi], [-8.5, -8, -16.5, 25.5, 12, 6.5])
        self.assertAlmostEqual(solido.medidas(movido)["volumen_mm3"], CUERPO_MM3, delta=CUERPO_MM3 * TOL_VOLUMEN)
        lo, hi = caja(cuerpo)
        self.assertEqual([round(v, 6) for v in lo + hi], [-10, -24.5, -19.5, 10, 9.5, 3.5])

    def test_un_giro_con_eje_nulo_no_se_admite(self):
        with self.assertRaises(ValueError):
            colocar(vertice(0, 0, 0), {"posicion_mm": [0, 0, 0], "giro": {"eje": [0, 0, 0], "grados": 90}})


class FichaRota(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="talos_ficha_")
        self.t = Path(self._tmp.name)
        self.buena = json.loads(XL330.read_text(encoding="utf-8"))

    def tearDown(self):
        self._tmp.cleanup()

    def assertParaCon(self, camino, palabra, ruta="fichas/rota.json"):
        with self.assertRaises(Parada) as c:
            leer_ficha(camino, ruta)
        p = c.exception
        self.assertEqual(p.codigo, "ficha_invalida")
        self.assertEqual(p.valores["ruta"], ruta)
        self.assertIn(palabra, p.valores["motivo"])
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
        self.assertParaCon(self.escribir(b"{\"formato\": "), "JSON")
        self.assertParaCon(self.escribir(b"\xff\xfe{}"), "UTF-8")
        self.assertParaCon(self.escribir(XL330.read_bytes()[:-40]), "JSON")

    def test_un_json_que_no_es_una_ficha(self):
        self.assertParaCon(self.escribir([1, 2]), "talos-ficha/1")
        self.assertParaCon(self.con(lambda f: f.update(formato="talos-ficha/2")), "talos-ficha/1")
        self.assertParaCon(self.con(lambda f: f.pop("formato")), "talos-ficha/1")

    def test_formas_que_no_valen(self):
        def forma(i, **cambios):
            return lambda f: f["formas"][i].update(cambios)

        casos = {
            "sin formas": (lambda f: f.pop("formas"), "formas"),
            "formas vacía": (lambda f: f.update(formas=[]), "formas"),
            "formas no es una lista": (lambda f: f.update(formas={"tipo": "caja"}), "formas"),
            "forma que no es un objeto": (lambda f: f["formas"].append("caja"), "formas[3]"),
            "tipo inventado": (forma(0, tipo="esfera"), "esfera"),
            "parte inventada": (forma(0, parte="tapa"), "tapa"),
            "caja con dos números": (forma(0, min=[-10, -24.5]), "formas[0].min"),
            "caja con un texto": (forma(0, max=[10, "9.5", 3.5]), "formas[0].max"),
            "caja con un booleano": (forma(0, max=[10, True, 3.5]), "formas[0].max"),
            "caja con NaN": (forma(0, max=[10, float("nan"), 3.5]), "formas[0].max"),
            "caja del revés": (forma(0, min=[10, -24.5, -19.5], max=[-10, 9.5, 3.5]), "formas[0]"),
            "caja plana": (forma(0, max=[10, 9.5, -19.5]), "formas[0]"),
            "cilindro sin largo": (lambda f: f["formas"][1].pop("largo"), "formas[1].largo"),
            "cilindro de radio 0": (forma(1, radio=0), "formas[1].radio"),
            "box with an integer of 400 digits": (forma(0, max=[10, 10 ** 400, 3.5]), "formas[0].max"),
            "cylinder with a radius of 400 digits": (forma(1, radio=10 ** 400), "formas[1].radio"),
            "cilindro de largo negativo": (forma(1, largo=-3), "formas[1].largo"),
            "cilindro de eje nulo": (forma(1, eje=[0, 0, 0]), "formas[1].eje"),
            "cilindro con el centro en texto": (forma(1, centro="0,0,3.5"), "formas[1].centro"),
        }
        for nombre, (mutar, palabra) in casos.items():
            with self.subTest(caso=nombre):
                texto = self.assertParaCon(self.con(mutar), palabra)
                self.assertTrue(texto.startswith("The datasheet fichas/rota.json is not valid: "), texto)

    def test_sin_ruta_la_frase_lleva_solo_el_nombre_del_fichero(self):
        with self.assertRaises(Parada) as c:
            leer_ficha(self.t / "no_esta.json")
        self.assertEqual(c.exception.valores["ruta"], "no_esta.json")


class FichasDelRepo(unittest.TestCase):
    def test_cada_ficha_que_cumple_el_esquema_se_lee_y_da_un_solido_por_parte_que_nombra(self):
        caminos = sorted(FICHAS.glob("*.json"))
        self.assertTrue(caminos, f"{FICHAS} sin fichas")
        for camino in caminos:
            with self.subTest(ficha=camino.name):
                ficha = leer_ficha(camino)
                self.assertEqual([], [e.message for e in Draft202012Validator(ESQUEMA).iter_errors(ficha)])
                partes = solidos_de_ficha(ficha)
                self.assertEqual(set(partes), {f["parte"] for f in ficha["formas"]})
                for forma in partes.values():
                    self.assertEqual(forma.ShapeType(), TopAbs_SOLID)
                    self.assertGreater(solido.medidas(forma)["volumen_mm3"], 0)

    def test_leer_una_ficha_no_importa_occt(self):
        guion = ("import sys; from talos_trabajadores.comun.ficha import leer_ficha; leer_ficha(sys.argv[1]); "
                 "print(sorted(m for m in ('OCP', 'cadquery') if m in sys.modules))")
        r = subprocess.run([sys.executable, "-c", guion, str(XL330)], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(r.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
