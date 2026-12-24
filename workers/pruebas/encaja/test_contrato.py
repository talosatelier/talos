"""La operación frente a contracts/: la lista de códigos del paquete es la de la declaración (frase a frase), la
precedencia nombra cada código una vez con los rechazos delante, y la tabla de casos (contracts/cases/fits.json)
contra la operación, con la base de cada caso montada como la monta el corredor de casos del núcleo
(core/talos-mcp/tests/casos_encaja.rs): la orden de su probeta (`<python> test_parts/conjunto_*.py --output <base>`) y
la petición base de la rodilla (test_parts/_rodilla.py, PETICION) con lo que cambia el caso. Ningún caso necesita Bambu
Studio."""

from __future__ import annotations

import math
import sys
import time
import unittest

from talos_trabajadores.encaja import CODIGOS, PRECEDENCIA

from . import _comun as C

from test_parts._rodilla import PETICION  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path

RECHAZOS = ("invalid_assembly", "reference_without_input", "invalid_datasheet", "unreadable_solid")
# Rechazos > collision_when_assembled > misaligned_connection > screw_does_not_clamp > screw_does_not_go_in > collision_when_turning > zone_invaded >
# not_enough_clearance >
# cannot_be_assembled > assembly_steps_not_declared; incomplete_datasheet para antes de medir nada y mesh_not_evaluable para en el
# paso donde el motor de malla no pudo. El choque al girar va antes que
# la holgura: con una holgura declarada entre los dos cuerpos que chocan, la holgura mide 0 (test_rodilla)
FALLAS = ("collision_when_assembled", "misaligned_connection", "screw_does_not_clamp", "screw_does_not_go_in", "collision_when_turning",
          "zone_invaded", "not_enough_clearance", "cannot_be_assembled")


class CodigosDeLaDeclaracion(unittest.TestCase):
    def test_los_codigos_del_paquete_son_los_de_la_declaracion_con_su_veredicto_frase_y_remedio(self):
        declarados = {c["code"]: (c["verdict"], c["sentence"], c.get("what_would_work"))
                      for c in C.DECLARACION["codes"]}
        self.assertEqual(CODIGOS, declarados)
        self.assertEqual(len(CODIGOS), 17)

    def test_la_precedencia_tiene_cada_codigo_una_vez_rechazos_primero_y_las_fallas_en_el_orden_propuesto(self):
        self.assertEqual(len(PRECEDENCIA), len(set(PRECEDENCIA)))
        self.assertEqual(set(PRECEDENCIA), set(CODIGOS))
        self.assertEqual(PRECEDENCIA[:4], RECHAZOS)
        self.assertEqual(PRECEDENCIA[4:6], ("incomplete_datasheet", "mesh_not_evaluable"))
        self.assertEqual(PRECEDENCIA[6:14], FALLAS)
        self.assertEqual(PRECEDENCIA[14:], ("assembly_steps_not_declared", "fits_with_items_to_review", "fits"))

    def test_la_tabla_de_casos_solo_espera_codigos_declarados(self):
        self.assertEqual({c["expected"]["code"] for c in C.CASOS} - set(CODIGOS), set())


# Lo que tiene que nombrar el mensaje de cada variante rota: la pieza, el tornillo, la junta o el ángulo que toca
NOMBRA = {
    "rodilla-choca-montada": ("tibia", "servo_rodilla.body", "414 mm³"),
    "rodilla-choca-al-girar": ("rodilla", "tibia", "muslo", "at 58.8°", "from -90° to 57.6°"),     # paso de serie 1,2°
    "rodilla-no-se-monta": ("muslo_al_servo", "muslo", "servo_rodilla.body"),
    "rodilla-tornillo-tapado": ("tornillos_del_muslo", "frente_1", "tibia"),
    "rodilla-holgura-corta": ("muslo_tibia", "0.2 mm", "(as assembled)", "0.5 mm"),
    # el disco trasero de la tibia (r = 9, z −25,5 a −22,5) 1 mm dentro de cable_1 (x 6,1 a 9,9; y −14 a −4)
    "rodilla-zona-invadida": ("tibia takes up zone cable_1 of servo_rodilla", "2.895 mm³ as assembled"),
    "rodilla-tornillo-desalineado": ("frente_1", "1 mm off", "hole of muslo"),
    "rodilla-tornillo-largo": ("plato_1", "M2x8", "it goes 5 mm into"),
    "rodilla-tornillo-corto": ("frente_1", "M2x5", "free stretch"),
    "rodilla-cabeza-en-el-aire": ("plato_1", "tibia", "is 2 mm", "does not rest"),
    "cabeza-sobre-un-componente": ("things to review: 2.", "t1", "controladora", "does not declare the hole it goes "
                                                                                "through"),
    "salida-del-servo-contra-sus-tornillos": ("giro", "servo.output", "t1", "at 71.3°", "from -69° to 69°"),     # toca a 70,5°
    "cabeza-contra-la-pieza-donde-rosca": ("base with t1", "0.376 mm³"),       # a mano, 0,2349 mm² × 1,6 = 0,3758
    "conjunto-id-repetido": ("muslo", "repeated"),
    "junta-a-cuerpo-que-no-existe": ("rodilla", "pie"),
    "solido-sin-pasar": ("parts/tibia.step",),
    "ficha-rota": ("datasheets/xl330-m288-t.json", "engine"),
    "step-truncado": ("parts/tibia.step", "cut short"),
    "stl-abierto": ("parts/muslo.stl", "edges"),
}


class TablaDeCasos(C.ConCarpeta):
    def montar_caso(self, caso: dict) -> list:
        """Las entradas del caso, con su base en t/lanzar/<id> montada por la orden de su probeta."""
        lanzar = self.lanzar / caso["id"]
        lanzar.mkdir()
        r = C.probeta(caso["test_part"], lanzar)
        self.assertNotIn("not_generated", r)
        pet = {**PETICION, **caso["request"]}
        return [("assembly", pet["assembly"]), *(("solid", s) for s in pet["solids"]),
                *(("datasheet", f) for f in pet.get("datasheets", []))]

    def test_cada_caso_de_la_tabla_da_el_veredicto_el_codigo_y_la_salida_que_espera(self):
        self.assertEqual(len(C.CASOS), 28)
        t0 = time.monotonic()
        for caso in C.CASOS:
            with self.subTest(caso=caso["id"]):
                self.assertEqual(set(caso["request"]) - set(PETICION) - {"step_deg"}, set())
                parametros = {k: v for k, v in caso["request"].items() if k == "step_deg"}
                entradas = self.montar_caso(caso)
                lanzar = self.lanzar / caso["id"]
                for _papel, ruta in entradas:
                    self.assertTrue((lanzar / ruta).is_file(), f"{ruta} no lo dejó la probeta")
                rec = self.correr(entradas, parametros, nombre=caso["id"], lanzar=lanzar)[0]
                e = caso["expected"]
                self.assertEqual((rec["verdict"], rec["code"]), (e["verdict"], e["code"]), rec["message"])
                self.assertEqual(C.SALIDA[rec["verdict"]], e["exit_code"])
                for palabra in NOMBRA.get(caso["id"], ()):
                    self.assertIn(palabra, rec["message"])
        print(f"\n[encaja] tabla de casos contra la operación: {len(C.CASOS)} casos en {time.monotonic() - t0:.0f} s",
              file=sys.stderr)

    def test_la_rodilla_sana_encaja_a_mirar_por_la_ficha_y_dos_pasos_justos_libre_de_menos_90_a_90_y_con_0_5(self):
        # C3-A: además de la ficha, dos pasos que salen rozando (el aire de cada paso de montaje, hallazgo 5): la tibia
        # entra a 0 mm del plato y los tornillos del muslo bajan a 0 mm de la barra delantera de la tibia. D1: y las
        # dos zonas de cable del servo (supuestas), con el disco trasero de la tibia 1 mm dentro: 2,895414 mm³ cada una
        # (∫(√(81 − x²) − 4) dx de 6,1 a √65, × 1 mm)
        [caso] = [c for c in C.CASOS if c["id"] == "rodilla-sana"]
        rec = self.correr(self.montar_caso(caso), nombre="sana", lanzar=self.lanzar / "rodilla-sana")[0]
        d = rec["data"]
        self.assertEqual([x["type"] for x in d["to_review"]], ["datasheet_not_measured", "assumed_zone_invaded",
                                                             "assumed_zone_invaded", "tight_step", "tight_step"])
        x0, x1 = 6.1, math.sqrt(65)
        area = ((x1 * math.sqrt(81 - x1 ** 2) + 81 * math.asin(x1 / 9)) / 2
                - (x0 * math.sqrt(81 - x0 ** 2) + 81 * math.asin(x0 / 9)) / 2 - 4 * (x1 - x0))
        for z in d["to_review"][1:3]:
            self.assertEqual((z["body"], z["where"]), ("tibia", "as assembled"))
            self.assertAlmostEqual(z["volume_mm3"], area, places=4)
        self.assertEqual([(x["step"], x["a"], x["b"], x["air_gap_mm"]) for x in d["to_review"][3:]],
                         [("tibia_al_servo", "tibia", "servo_rodilla", 0.0),
                          ("tornillos_del_muslo", "frente_1", "tibia", 0.0)])
        self.assertEqual((d["collisions"], d["not_in_assembly_steps"]), ([], []))
        [b] = d["sweep"]
        self.assertEqual((b["free_from_deg"], b["free_to_deg"]), (-90, 90))
        [h] = d["clearances"]
        self.assertEqual((h["name"], h["measured_mm"], h["met"]), ("muslo_tibia", 0.5, True))
        self.assertEqual([(p["step"], p["free"]) for p in d["assembly_steps"]],
                         [("muslo_al_servo", True), ("tibia_al_servo", True), ("tornillos_del_muslo", True),
                          ("tornillos_del_plato", True), ("tornillos_de_la_rueda_loca", True)])
        self.assertEqual(len(d["connections"]), 12)
        self.assertTrue(all(u["aligned"] and u["length"]["goes_in"] and u["thread"]["goes_in"] for u in d["connections"]))

    def test_entre_la_tabla_y_las_pruebas_sale_cada_codigo_declarado_salvo_ficha_incompleta(self):
        # incomplete_datasheet no tiene caso en la tabla: la provoca test_lectura (un dato de ficha sin valor); ni
        # mesh_not_evaluable, que no sale con ninguna entrada conocida: la provoca test_revision_f2b con un doble
        provocados = {c["expected"]["code"] for c in C.CASOS}
        self.assertEqual(set(CODIGOS) - provocados, {"incomplete_datasheet", "mesh_not_evaluable"})


if __name__ == "__main__":
    unittest.main()
