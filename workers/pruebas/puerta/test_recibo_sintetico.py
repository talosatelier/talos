"""Los hallazgos sembrados de `_comun` tienen la forma de los de verdad: mismas claves (y anidadas) que los que da
`gcode_fino.analizar` sobre 3MF sintéticos para detalle, sobra, anchos y huecos (paredes y detalle_z se comprueban
contra laminados de verdad en `test_bambu_real`)."""

from __future__ import annotations

from talos_trabajadores.gcode_fino import analizar

from . import _comun as C
from ._comun import GC


@C.requiere_corte
class FormaReal(C.ConCarpeta):
    def assertMismaForma(self, sembrado: dict, real: dict):
        self.assertEqual(C.claves(sembrado), C.claves(real), (sembrado, real))
        for k in ("regla", "unidad", "umbral"):
            self.assertEqual(sembrado[k], real[k], k)

    def test_detalle_sobra_y_anchos_sembrados_tienen_las_claves_de_los_de_verdad(self):
        extra = ["G1 X111.000 Y102.000 F30000", "G1 X111.000 Y108.000 E0.05"]
        fino = ["; FEATURE: Gap infill", "; LINE_WIDTH: 0.1", "G1 X105 Y105 F30000", "G1 X106 Y105 E0.01"]
        f, s = C.cubo_3mf(self.t, capas=4, lineas_capa=lambda n: (
            [] if n == 2 else GC.loop(100, 100, 110, 110) + (extra if n == 3 else []) + (fino if n == 4 else [])))
        r = analizar(f, [s], base=self.t)
        c = r["comprobaciones"]
        self.assertMismaForma(C.detalle(2, 5, 5), c["detalle"]["hallazgos"][0])
        self.assertMismaForma(C.sobra(3, 5, 5), c["sobra"]["hallazgos"][0])
        self.assertMismaForma(C.ancho(4, 5, 5), c["anchos"]["hallazgos"][0])

    def test_huecos_sembrados_tienen_las_claves_de_los_de_verdad(self):
        f, s = C.bloques_3mf(self.t, 0.2, capas=3, soldar_capas=(2,))
        hs = analizar(f, [s], base=self.t)["comprobaciones"]["huecos"]["hallazgos"]
        self.assertEqual(len(hs), 3)
        for h in hs:
            self.assertMismaForma(C.hueco(h["capa"], 5, 5), h)
        self.assertEqual({h["detalle"]["estado"] for h in hs} - {"abierto"}, {"soldado"})

    def test_el_recibo_base_es_el_de_verdad_sin_hallazgos_y_completo(self):
        r = C.recibo_base()
        self.assertEqual((r["modulo"], r["codigo"], r["completo"], r["capas"]["total"]), ("gcode_fino", 0, True, C.CAPAS))
        self.assertTrue(all(c["veredicto"] == "pasa" for c in r["comprobaciones"].values()))
        self.assertEqual(r["entradas"]["stl"][0]["desplazamiento_a_cama"][:2], list(C.DESPLAZA))
        self.assertEqual(C.rutas_absolutas(r, ("/tmp", "/home")), [])
