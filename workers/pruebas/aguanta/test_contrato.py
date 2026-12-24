"""La operación frente a contracts/: la lista de códigos del paquete es la de la declaración (frase a frase), la
precedencia nombra cada código una vez, los esquemas que viajan con el paquete son los de contracts/, y la tabla de
casos (contracts/cases/holds.json) contra la operación, con la base de cada caso montada como la monta el corredor
del núcleo (core/talos-mcp/tests/casos_aguanta.rs): la orden de su probeta y la petición base de la rodilla
(test_parts/_aguanta.py, PETICION) con lo que cambia el caso. Sin Bambu Studio, la probeta que lamina no deja
impresiones, medidas ni cargas: aquí se hacen con las impresiones sintéticas y el caso corre igual; por la terminal y
por MCP queda «NO CORRIDO»."""

from __future__ import annotations

import importlib
import json
import sys
import time
import unittest
from importlib import resources

from talos_trabajadores.aguanta import CODIGOS, PRECEDENCIA

from . import _comun as C
from ._comun import PA

# Lo que tiene que nombrar el mensaje de cada caso
NOMBRA = {
    "rodilla-sana": ("By calculation it holds", "tibia"),
    "rodilla-sana-sintetica": ("By calculation it holds", "tibia"),
    "rodilla-de-serie": ("Part tibia does not hold", "stall_rodilla"),
    "rodilla-pared-fina": ("Part tibia does not hold", "neither 100% infill, nor printing it lying down"),
    "rodilla-capas-en-contra": ("Part tibia does not hold", "lying down", "safety factor 1.1"),
    "rodilla-tornillo-al-borde": ("frente_3", "edge distance", "3 mm from the edge"),
    "rodilla-material-desconocido": ("ABS", "tibia"),
    "rodilla-cargas-ajenas": ("another assembly",),
    "cargas-rotas": ("it cannot be read as JSON",),
    "cargas-que-no-cuadran": ("tibia–servo_rodilla", "hold_rodilla", "is not at the center of its connections"),
    "rodilla-pieza-sin-impresion": ("tibia",),
    "materiales-sin-fuente": ("source",),
    "solido-sin-pasar": ("parts/tibia.step",),
    "pata-dos-servos": ("Part tibia does not hold", "stall_rodilla"),
    "materiales-de-quien-pide": ("By calculation it holds", "lowest safety factor 5.7", "tibia"),
    "cargas-retocadas": ("loads.json", "receipts/simulate.json"),
    "simulacion-de-otra-orden": ("receipts/tibia.prints.json", "not of simulate"),
    "coeficiente-de-quien-pide": ("By calculation it holds", "lowest safety factor 0.57", "(minimum 0.1)"),
    "brazos-estrechos": ("Part tibia does not hold", "stall_rodilla", "tibia in PETG"),
    "lengueta-entre-tornillos": ("Part tibia does not hold", "hold_rodilla", "times that of the beam because of the 2.4 mm hole"),
    "placa-con-agujero": ("Part tibia does not hold", "2.23 times that of the beam because of the 8 mm hole"),
    "hueco-de-lados-torcidos": ("It is not known whether it holds", "the two sides of the opening", "it could go down to 0.5",
                                "it is not the safety factor of the part"),
    "rodilla-puente-fino": ("Part tibia does not hold", "stall_rodilla"),
    "brazo-de-lado": ("Part tibia does not hold", "hold_rodilla"),
    "ranura-atravesada": ("Part tibia does not hold", "times that of the beam because of the 13 mm wide opening"),
}

# Un caso que espera un error sin trabajo lo da el núcleo antes de llamar a la operación (contracts/README.md)
CORREN = [c for c in C.CASOS if "error" not in c["expected"]]


class CodigosDeLaDeclaracion(unittest.TestCase):
    def test_los_codigos_del_paquete_son_los_de_la_declaracion_con_su_veredicto_frase_y_remedio(self):
        declarados = {c["code"]: (c["verdict"], c["sentence"], c.get("what_would_work"))
                      for c in C.DECLARACION["codes"]}
        self.assertEqual(CODIGOS, declarados)
        self.assertEqual(len(CODIGOS), 24)

    def test_la_precedencia_tiene_cada_codigo_una_vez_con_los_que_paran_delante(self):
        self.assertEqual(len(PRECEDENCIA), len(set(PRECEDENCIA)))
        self.assertEqual(set(PRECEDENCIA), set(CODIGOS))
        paran = [c for c in PRECEDENCIA if CODIGOS[c][0] in ("rejected", "not_evaluable")]
        self.assertEqual(list(PRECEDENCIA[:len(paran)]), paran)
        self.assertEqual(PRECEDENCIA[-5:], ("connection_does_not_hold", "section_does_not_hold", "zone_not_calculated", "holds_unverified",
                                            "holds"))

    def test_ningun_codigo_es_uno_de_los_del_nucleo(self):
        """El mismo nombre con dos remedios distintos: quien lo lea hace lo que dice el otro."""
        nucleo = json.loads((C.CONTRATOS / "core" / "codes.json").read_text(encoding="utf-8"))["codes"]
        self.assertEqual({c["code"] for c in nucleo} & set(CODIGOS), set())

    def test_el_alcance_dice_lo_que_la_concentracion_no_cubre(self):
        """D-174: lo que sigue sin cubrir va en cada recibo, también en los que se paran antes de calcular."""
        from talos_trabajadores.aguanta import recibo as RB
        for que in ("the shear and the torsion next to a shape change are taken without concentration",
                    "two shape changes close to each other are not added up",
                    "what goes from layer to layer at mid-depth next to the corner", "A raised area in the thickness",
                    "at its edges, at mid-depth, it is 2.3 to 4.6 times that",
                    "the area of the part that the path of no declared load goes through is not looked at",
                    "jams where the assembly declares no load is not looked at", "enters through the material it has nearest",
                    "is looked at from the edge of its head", "the two sides of an opening that is not round",
                    "a sharp corner: on paper its stress has no limit", "without test parts with holes"):
            with self.subTest(que=que):
                self.assertTrue(any(que in x for x in RB.alcance(None)["does_not_cover"]))

    def test_los_de_leer_el_conjunto_son_los_de_simula_con_la_misma_frase(self):
        from talos_trabajadores.simula import CODIGOS as SIMULA
        for c in ("invalid_assembly", "no_joints", "reference_without_input", "invalid_datasheet", "datasheet_without_actuator",
                  "unreadable_solid", "invalid_measure_receipt", "measure_receipt_of_another_solid", "part_without_mass", "incomplete_datasheet"):
            self.assertEqual(CODIGOS[c], SIMULA[c])

    def test_los_esquemas_que_viajan_con_el_paquete_son_los_de_contratos(self):
        for nombre in ("loads.schema.json", "materials.schema.json"):
            paquete = resources.files("talos_trabajadores.aguanta").joinpath(nombre).read_text(encoding="utf-8")
            self.assertEqual(json.loads(paquete), json.loads((C.CONTRATOS / nombre).read_text(encoding="utf-8")))

    def test_la_tabla_de_serie_cumple_su_esquema_y_no_dice_contrastado(self):
        tabla = json.loads(resources.files("talos_trabajadores.aguanta").joinpath("materials.json").read_text(
            encoding="utf-8"))
        esquema = json.loads((C.CONTRATOS / "materials.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(C.errores_de_esquema(tabla, esquema), [])
        self.assertEqual(sorted(tabla["materials"]), ["PETG", "PLA"])
        for m in tabla["materials"].values():
            self.assertFalse(m["verified_with_test_part"])
        pla, petg = tabla["materials"]["PLA"], tabla["materials"]["PETG"]
        self.assertEqual([pla[k]["value"] for k in ("tensile_strength_xy_mpa", "tensile_strength_z_mpa", "elongation_at_break_z_pct")],
                         [39, 35, 7.5])
        self.assertEqual([petg[k]["value"] for k in ("tensile_strength_xy_mpa", "tensile_strength_z_mpa", "elongation_at_break_z_pct")],
                         [48, 39, 5.7])

    def test_la_tabla_de_casos_solo_espera_codigos_declarados(self):
        self.assertEqual({c["expected"]["code"] for c in CORREN} - set(CODIGOS), set())


class TablaDeCasos(C.ConCarpeta):
    def montar_caso(self, caso: dict) -> tuple:
        """(entradas, parámetros) del caso, con su base en t/lanzar/<id> montada por la orden de su probeta."""
        lanzar = self.lanzar / caso["id"]
        lanzar.mkdir()
        r = C.EC.probeta(caso["test_part"], lanzar)
        if r.get("not_generated"):
            mod = importlib.import_module("test_parts." + caso["test_part"].split("/")[-1][:-3])
            self.assertEqual(set(r["not_generated"]), set(mod.no_generados()))
            PA.sin_bambu(lanzar, getattr(mod, "AJUSTES_SIN_BAMBU", None))
        return C.entradas_de({**PA.PETICION, **caso["request"]})

    def test_cada_caso_de_la_tabla_da_el_veredicto_el_codigo_y_la_salida_que_espera(self):
        self.assertEqual(len(C.CASOS), 26)
        t0 = time.monotonic()
        for caso in CORREN:
            with self.subTest(caso=caso["id"]):
                self.assertEqual(set(caso["request"]) - set(PA.PETICION) - {"materials", "min_safety_factor",
                                                                              "section_step_mm"}, set())
                entradas, parametros = self.montar_caso(caso)
                lanzar = self.lanzar / caso["id"]
                rec = self.correr(entradas, parametros, nombre=caso["id"], lanzar=lanzar)[0]
                e = caso["expected"]
                self.assertEqual((rec["verdict"], rec["code"]), (e["verdict"], e["code"]), rec["message"])
                self.assertEqual(C.SALIDA[rec["verdict"]], e["exit_code"])
                for palabra in NOMBRA[caso["id"]]:
                    self.assertIn(palabra, rec["message"])
        print(f"\n[aguanta] tabla de casos contra la operación: {len(CORREN)} casos en {time.monotonic() - t0:.0f} s",
              file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
