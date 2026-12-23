"""El veredicto de la puerta (0 pasa, 1 falla, 2 no evaluable; parcial: 1 con fallas, 2 sin ellas, nunca 0), la tabla
por comprobación y nivel, la línea de cabecera, la versión y la hora, sobre recibos crudos sintéticos."""

from __future__ import annotations

import re
import unittest
from datetime import datetime

import talos_trabajadores
from talos_trabajadores import puerta as PU

from . import _comun as C


@C.requiere_corte
class Codigos(unittest.TestCase):
    def test_pared_de_dos_perimetros_y_hueco_abierto_son_a_mirar_y_la_puerta_pasa_con_n_a_mirar(self):
        r = C.puerta(*[C.pared(c, 2, 2) for c in range(1, 4)], *[C.hueco(c, 7, 7) for c in range(1, 3)])
        self.assertEqual(r["codigo"], 1, "el análisis crudo sigue diciendo «hay hallazgos»")
        self.assertEqual((r["puerta"]["codigo"], r["puerta"]["veredicto"]), (0, "pasa"))
        self.assertIn(": PASA CON 5 A MIRAR [rc 0]", r["puerta"]["linea"])

    def test_sin_hallazgos_la_linea_dice_pasa_a_secas(self):
        self.assertIn(": PASA [rc 0] — ", C.puerta()["puerta"]["linea"])

    def test_una_falla_da_1_y_la_cabecera_cuenta_familias_grupos_hallazgos_y_zonas(self):
        r = C.puerta(*[C.hueco(c, 5, 5, ancho=0.2) for c in range(1, 4)], C.pared(1, 1, 1))
        self.assertEqual((r["puerta"]["codigo"], r["puerta"]["veredicto"]), (1, "falla"))
        self.assertIn("FALLA [rc 1] — 1 familias / 1 grupos / 3 hallazgos con falla sin aceptar; 1 zonas con falla; "
                      "1 hallazgos a mirar; 0 aceptados; 0 aceptados caducados", r["puerta"]["linea"])

    def test_analisis_no_evaluable_da_2_aunque_el_recibo_diga_completo(self):
        r = C.recibo(C.hueco(1, 5, 5))
        r["codigo"], r["mensaje"] = 2, "No evaluable: simulado."
        x = PU.evaluar(PU.enriquecer(r), [], reloj=C.reloj)
        self.assertEqual((x["puerta"]["codigo"], x["puerta"]["veredicto"]), (2, "no_evaluable"))
        self.assertIn("NO EVALUABLE [rc 2] — No evaluable: simulado.", x["puerta"]["linea"])

    def test_capa_que_no_se_pudo_mirar_da_2_aunque_lo_demas_sea_a_mirar(self):
        r = C.recibo(C.hueco(1, 5, 5))
        r["comprobaciones"]["huecos"].update(capas_con_error={6: "RuntimeError: simulado"}, veredicto="falla")
        x = PU.evaluar(PU.enriquecer(r), [], reloj=C.reloj)
        self.assertEqual(x["puerta"]["codigo"], 2)
        self.assertIn("no se pudieron mirar: huecos (1 capas: 6)", x["puerta"]["linea"])

    def test_hueco_abierto_sin_ancho_minimo_da_2_y_dice_que_hay_que_volver_a_mirar(self):
        hs = [C.hueco(c, 5, 5) for c in range(1, 4)]
        for h in hs:
            h["detalle"].pop("ancho_hueco_min_mm")
            h["detalle"].pop("largo_bajo_imprimible_mm")
        x = C.puerta(*hs)
        self.assertEqual(x["puerta"]["codigo"], 2)
        self.assertIn("recibo anterior a 2.5.0: falta el ancho mínimo de los huecos; vuelve a mirar", x["puerta"]["linea"])
        self.assertEqual(C.puerta()["puerta"]["codigo"], 0)          # sin huecos abiertos no hace falta el dato


@C.requiere_corte
class Parcial(unittest.TestCase):
    def test_parcial_sin_fallas_da_2_y_con_fallas_1_y_nunca_0(self):
        sin = C.puerta(C.pared(1, 2, 2), completo=False)
        self.assertEqual(sin["puerta"]["codigo"], 2)
        self.assertIn("NO EVALUABLE (PARCIAL: sin fallas en lo mirado, pero no se miró todo) [rc 2]", sin["puerta"]["linea"])
        self.assertIn("PARCIAL: capas 1–3 de", sin["puerta"]["linea"])
        con = C.puerta(C.hueco(1, 5, 5, ancho=0.2), completo=False)
        self.assertEqual(con["puerta"]["codigo"], 1)
        self.assertIn("PARCIAL", con["puerta"]["linea"])
        self.assertEqual(C.puerta(completo=False)["puerta"]["codigo"], 2)

    def test_partes_sin_mirar_es_parcial_y_las_nombra(self):
        r = C.recibo(C.pared(1, 2, 2))
        r["completo"], r["partes_sin_mirar"] = False, [f"parte_{i}" for i in range(7)]
        x = PU.evaluar(PU.enriquecer(r), [], reloj=C.reloj)
        self.assertEqual(x["puerta"]["codigo"], 2)
        self.assertIn("PARCIAL: partes sin mirar: parte_0, parte_1, parte_2, parte_3, parte_4 y 2 más",
                      x["puerta"]["linea"])


@C.requiere_corte
class Tabla(unittest.TestCase):
    def test_tabla_resta_lo_aceptado_y_la_suma_de_cuentan_en_falla_es_la_cabecera(self):
        r = C.puerta(*[C.hueco(c, 5, 5, ancho=0.2) for c in range(1, 4)],
                     *[C.hueco(c, 5, 5, ancho=0.2, estado="soldado", soldado=2.0) for c in range(4, 6)])
        fams = [f for f in r["comprobaciones"]["huecos"]["familias"] if f["nivel"] == "falla"]
        self.assertEqual(len(fams), 2)
        f0 = fams[0]
        e = {"id": f0["id"], "motivo": "sabido", "fecha": "2026-11-28T12:00:00+01:00", "huella": r["huella"],
             "grupos_aceptados": f0["grupos"],
             "peores": {g["id"]: g["peor_medida"] for g in r["comprobaciones"]["huecos"]["grupos"]},
             "reglas": {x["regla"]: x["valor"] for x in r["proceso"]["reglas"]}}
        x = PU.evaluar(r, [e], reloj=C.reloj)
        n = int(re.search(r"/ (\d+) hallazgos con falla sin aceptar", x["puerta"]["linea"]).group(1))
        falla = [f for f in x["puerta"]["tabla"] if f["nivel"] == "falla"]
        self.assertEqual(sum(f["cuentan"] for f in falla), n)
        self.assertGreater(n, 0)
        self.assertTrue(any(f["aceptados"] for f in falla))
        self.assertTrue(all(f["cuentan"] == f["hallazgos"] - f["aceptados"] for f in x["puerta"]["tabla"]))

    def test_pasa_con_n_a_mirar_no_cuenta_los_a_mirar_aceptados(self):
        r = C.puerta(*[C.pared(c, 2, 2) for c in range(1, 4)], *[C.hueco(c, 7, 7) for c in range(1, 3)])
        f = r["comprobaciones"]["paredes"]["familias"][0]
        e = {"id": f["id"], "motivo": "visto", "fecha": "2026-11-28T12:00:00+01:00", "huella": r["huella"],
             "grupos_aceptados": f["grupos"],
             "peores": {g["id"]: g["peor_medida"] for g in r["comprobaciones"]["paredes"]["grupos"]}}
        x = PU.evaluar(r, [e], reloj=C.reloj)
        self.assertIn(f"PASA CON {5 - f['n_hallazgos']} A MIRAR [rc 0]", x["puerta"]["linea"])


@C.requiere_corte
class VersionYHora(unittest.TestCase):
    def test_version_es_la_del_paquete_y_procede_de_la_puerta_2_5_0(self):
        r = C.puerta()
        self.assertEqual((r["puerta"]["version"], r["puerta"]["procede_de"]),
                         (talos_trabajadores.__version__, "puerta 2.5.0"))
        self.assertTrue(r["puerta"]["linea"].startswith(f"PUERTA gcode_fino {talos_trabajadores.__version__}: "))

    def test_la_hora_sale_del_reloj_que_se_le_da_con_su_zona(self):
        self.assertEqual(C.puerta()["puerta"]["evaluado"], "2026-11-28T12:00:00+01:00")
        r = C.recibo()
        with self.assertRaises(ValueError):
            PU.evaluar(PU.enriquecer(r), [], reloj=lambda: datetime(2026, 11, 28, 12, 0))
        self.assertRegex(PU.hoy(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")
