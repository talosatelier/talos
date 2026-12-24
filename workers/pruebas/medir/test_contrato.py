"""La tabla de casos de contracts/cases/measure.json contra la operación, con la base de cada caso montada como la monta
el corredor de casos del núcleo (core/talos-mcp/tests/casos_medir.rs): la orden de su probeta
(`<python> test_parts/solido_*.py --output <base>`) y nada más, con la pieza en pieza.step (en pieza.stl, los casos
malla-stl-*, que la nombran en su petición). Sin Bambu Studio, las tres
probetas que laminan de verdad (las de los casos «medido») no dejan el recibo y lo dicen en `not_generated`: aquí se pone
en su sitio el recibo de se_imprime de la operación de verdad con un laminador falso (sin `mesh`, el de laminar el STEP
mismo; con `mesh`, el de laminar la malla), así esos tres casos también se miran contra la operación; con Bambu Studio,
el de verdad que dejó la probeta (la cadena entera, con sus gramos, en test_bambu_real)."""

from __future__ import annotations

import json
import unittest

from . import _comun as C

from test_parts import LAMINAN, _solido as PS  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path

SOLIDO = "pieza.step"                    # la petición base de la tabla (casos_medir.rs)

# Un caso que espera un error sin trabajo lo da el núcleo antes de llamar a la operación (contracts/README.md)
CORREN = [c for c in C.CASOS if "error" not in c["expected"]]


class TablaDeCasos(C.ConCarpeta):
    def montar_caso(self, caso: dict) -> tuple:
        """(entradas, no_generados de la probeta) del caso, con su base en t/lanzar/<id> montada por la orden de su
        probeta."""
        lanzar = self.lanzar / caso["id"]
        lanzar.mkdir()
        r = C.probeta(caso["test_part"], lanzar)
        pet = {"solid": SOLIDO, **caso["request"]}
        return [(papel, pet[papel]) for papel in ("solid", "mesh", "print_receipt") if papel in pet], \
            r.get("not_generated", {})

    def test_cada_caso_de_la_tabla_da_el_veredicto_el_codigo_y_la_salida_que_espera(self):
        self.assertEqual(len(C.CASOS), 22)          # el 19, de la revisión F2b-R (M4: ni-step-ni-stl)
        bambu = C.SC.appimage() is not None
        for caso in CORREN:
            with self.subTest(caso=caso["id"]):
                self.assertEqual(set(caso["request"]) - {"solid", "mesh", "print_receipt", "mesh_tolerance_mm"}, set())
                parametros = {k: v for k, v in caso["request"].items() if k == "mesh_tolerance_mm"}
                self.assertIn(caso["request"].get("solid", SOLIDO), (SOLIDO, PS.PIEZA_STL))
                entradas, no_generados = self.montar_caso(caso)
                lanzar = self.lanzar / caso["id"]
                lamina = caso["test_part"] in {f"test_parts/{n}.py" for n in LAMINAN}
                self.assertEqual(no_generados, {PS.IMPRESION: PS.SIN_BAMBU} if lamina and not bambu else {})
                if no_generados:
                    self.lanzar, antes = lanzar, self.lanzar
                    try:
                        pieza = PS.MALLA if "mesh" in caso["request"] else caso["request"].get("solid", SOLIDO)
                        # la caja con agujero pesaría 7,2 g maciza (5 717 mm³ × 1,26 g/cm³): 6,5 g caben
                        self.impresion(pieza, PS.IMPRESION, gramos=6.5 if pieza == PS.PIEZA_STL else 9.5)
                    finally:
                        self.lanzar = antes
                for _papel, ruta in entradas:
                    self.assertTrue((lanzar / ruta).is_file(), f"{ruta} no lo dejó la probeta")
                rec = self.correr(entradas, parametros, nombre=caso["id"], lanzar=lanzar)[0]
                e = caso["expected"]
                self.assertEqual((rec["verdict"], rec["code"]), (e["verdict"], e["code"]), rec["message"])
                self.assertEqual(C.SALIDA[rec["verdict"]], e["exit_code"])

    def test_el_caso_de_la_masa_incoherente_es_el_del_recibo_gordo(self):
        from test_parts import solido_cubo_20_recibo_gordo as G

        [caso] = [c for c in CORREN if c["expected"]["code"] == "inconsistent_mass"]
        self.assertEqual((caso["id"], caso["test_part"]),
                         ("laminado-pesa-mas-que-macizo", "test_parts/solido_cubo_20_recibo_gordo.py"))
        self.assertEqual(G.GRAMOS, 2 * 8 * 1.26)
        G.generar(self.lanzar)
        lam = json.loads((self.lanzar / PS.IMPRESION).read_text(encoding="utf-8"))["data"]["slicing"]
        self.assertEqual(lam["filament_density_g_cm3"], G.DENSIDAD)
        self.assertAlmostEqual(lam["part_g"], G.GRAMOS, delta=0.01)

    def test_entre_la_tabla_y_las_pruebas_sale_cada_codigo_declarado(self):
        from talos_trabajadores.medir import CODIGOS

        provocados = {c["expected"]["code"] for c in CORREN}
        self.assertEqual(set(CODIGOS) - provocados, set())


if __name__ == "__main__":
    unittest.main()
