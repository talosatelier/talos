"""«explicar»: cada tema cabe en 8000 caracteres, las reglas salen de gcode_fino.proceso y no de un texto fijo, y lo
que dice cuadra con las reglas y los códigos de la puerta."""

from __future__ import annotations

import re
import unittest
from unittest import mock

from talos_trabajadores import puerta as PU
from talos_trabajadores.gcode_fino import proceso as PR
from talos_trabajadores.puerta.comun import REGLAS

from . import _comun as C


class Explicar(unittest.TestCase):
    def test_cada_tema_cabe_y_sin_tema_dice_cuales_hay(self):
        rc, txt = C.orden("explicar")
        self.assertEqual(rc, 0)
        self.assertTrue(all(t in txt for t in PU.TEMAS))
        for tema in PU.TEMAS:
            with self.subTest(tema=tema):
                rc, txt = C.orden("explicar", tema)
                self.assertEqual(rc, 0)
                self.assertTrue(300 < len(txt) < 8000, len(txt))
        self.assertEqual(C.orden("explicar", "nada")[0], 2)
        self.assertIn("explicar", C.orden("--help")[1])

    def test_comprobaciones_tiene_una_linea_por_comprobacion_y_habla_de_cobertura_zona_y_astilla(self):
        txt = PU.explicar("comprobaciones")
        self.assertTrue(all(re.search(rf"^{r}\b", txt, re.M) for r in REGLAS), txt)
        self.assertIn("astilla_cubierta", txt)
        self.assertIn("zona", txt.lower())
        self.assertNotIn("puerta.py", txt)

    def test_las_reglas_se_generan_de_proceso_con_su_valor_exigencia_y_origen(self):
        txt = PU.explicar("reglas")
        for r in PR.generar({}):
            self.assertRegex(txt, rf"(?m)^{r['regla']}\b")
        linea = next(x for x in txt.splitlines() if x.startswith("hueco_min_imprimible"))
        self.assertIn("0.3 mm", linea)
        self.assertIn("higher", linea)
        self.assertIn("the owner's rule 24-11-2026", linea)
        linea = next(x for x in txt.splitlines() if x.startswith("nivel_hueco_no_imprimible"))
        self.assertIn("falla > a_mirar", linea)
        for n in ("astilla_cobertura_min", "cobertura_ventana", "zona_distancia"):
            self.assertIn(n, txt)
        orig = PR.generar
        with mock.patch.object(PR, "generar", lambda cab: orig(cab) + [
                PR._r("regla_de_prueba", "p", 7, "u", None, "origen de prueba", "propuesta")]):
            txt2 = PU.explicar("reglas")
        self.assertRegex(txt2, r"(?m)^regla_de_prueba\b.*7")

    def test_las_reglas_de_zona_no_vienen_del_3mf_ni_deciden(self):
        for n in ("zona_distancia", "zona_isla_distancia"):
            ln = next(x for x in PU.explicar("reglas").splitlines() if x.startswith(n + " ="))
            self.assertIn("stricter: does not decide", ln)

    def test_codigos_dice_los_tres_y_que_parcial_nunca_es_0(self):
        txt = PU.explicar("codigos")
        for x in ("rc 0", "rc 1", "rc 2", "PARTIAL", "a_mirar does not block", "never rc 0"):
            self.assertIn(x, txt)
        self.assertNotIn("convert", txt)
        self.assertNotIn("see:", txt)

    def test_campos_explica_cada_campo_de_las_vistas_y_las_rutas(self):
        txt = PU.explicar("campos")
        for x in ("cad_encogido_mm", "xy_cama", "A@B", "veredicto_crudo", "before applying levels", "cuentan",
                  "cobertura", "falta_grosor_mm", "zona", "dura_capas", "repeticion", "paths", "--base"):
            self.assertIn(x, txt)

    def test_ningun_texto_de_ayuda_lleva_el_interprete_ni_un_guion_con_ruta(self):
        textos = [PU.explicar(t) for t in (None, *PU.TEMAS)]
        for args in (["--help"], *([o, "--help"] for o in ("mirar", "resumen", "consultar", "aceptar", "aceptados",
                                                           "explicar"))):
            textos.append(C.orden(*args)[1])
        for t in textos:
            self.assertNotIn("puerta.py", t)
            self.assertNotIn("/bin/python", t)
            self.assertNotRegex(t, r"(?<![\w.])/home/")


@C.requiere_corte
class ExplicarConRecibo(C.ConCarpeta):
    def test_con_recibo_ensena_el_valor_de_cada_regla_en_ese_recibo(self):
        r = C.recibo()
        for x in r["proceso"]["reglas"]:
            if x["regla"] == "nivel_anchos":
                x["valor"] = "falla"
        rec = self.guardado(PU.evaluar(PU.enriquecer(r), [], reloj=C.reloj))
        rc, txt = C.orden("explicar", "reglas", "--recibo", rec, "--base", self.t)
        self.assertEqual(rc, 0)
        self.assertIn("that of the receipt", txt)
        linea = next(x for x in txt.splitlines() if x.startswith("nivel_anchos"))
        self.assertTrue(linea.startswith("nivel_anchos = falla level (default a_mirar"), linea)
