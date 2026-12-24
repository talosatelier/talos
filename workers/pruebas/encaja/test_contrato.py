"""La operación frente a contracts/: la lista de códigos del paquete es la de la declaración (frase a frase), la
precedencia nombra cada código una vez con los rechazos delante, y la tabla de casos (contracts/casos/encaja.json)
contra la operación, con la base de cada caso montada como la monta el corredor de casos del núcleo
(core/talos-mcp/tests/casos_encaja.rs): la orden de su probeta (`<python> test_parts/conjunto_*.py --salida <base>`) y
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

RECHAZOS = ("conjunto_invalido", "referencia_sin_entrada", "ficha_invalida", "solido_ilegible")
# Rechazos > choque_montado > union_desalineada > tornillo_no_sujeta > tornillo_no_cabe > choque_al_girar > zona_invadida >
# holgura_insuficiente >
# no_se_puede_montar > montaje_sin_declarar; ficha_incompleta para antes de medir nada y malla_no_evaluable para en el
# paso donde el motor de malla no pudo. El choque al girar va antes que
# la holgura: con una holgura declarada entre los dos cuerpos que chocan, la holgura mide 0 (test_rodilla)
FALLAS = ("choque_montado", "union_desalineada", "tornillo_no_sujeta", "tornillo_no_cabe", "choque_al_girar",
          "zona_invadida", "holgura_insuficiente", "no_se_puede_montar")


class CodigosDeLaDeclaracion(unittest.TestCase):
    def test_los_codigos_del_paquete_son_los_de_la_declaracion_con_su_veredicto_frase_y_remedio(self):
        declarados = {c["codigo"]: (c["veredicto"], c["frase"], c.get("que_si_funcionaria"))
                      for c in C.DECLARACION["codigos"]}
        self.assertEqual(CODIGOS, declarados)
        self.assertEqual(len(CODIGOS), 17)

    def test_la_precedencia_tiene_cada_codigo_una_vez_rechazos_primero_y_las_fallas_en_el_orden_propuesto(self):
        self.assertEqual(len(PRECEDENCIA), len(set(PRECEDENCIA)))
        self.assertEqual(set(PRECEDENCIA), set(CODIGOS))
        self.assertEqual(PRECEDENCIA[:4], RECHAZOS)
        self.assertEqual(PRECEDENCIA[4:6], ("ficha_incompleta", "malla_no_evaluable"))
        self.assertEqual(PRECEDENCIA[6:14], FALLAS)
        self.assertEqual(PRECEDENCIA[14:], ("montaje_sin_declarar", "encaja_con_a_mirar", "encaja"))

    def test_la_tabla_de_casos_solo_espera_codigos_declarados(self):
        self.assertEqual({c["espera"]["codigo"] for c in C.CASOS} - set(CODIGOS), set())


# Lo que tiene que nombrar el mensaje de cada variante rota: la pieza, el tornillo, la junta o el ángulo que toca
NOMBRA = {
    "rodilla-choca-montada": ("tibia", "servo_rodilla.cuerpo", "414 mm³"),
    "rodilla-choca-al-girar": ("rodilla", "tibia", "muslo", "at 58.8°", "from -90° to 57.6°"),     # paso de serie 1,2°
    "rodilla-no-se-monta": ("muslo_al_servo", "muslo", "servo_rodilla.cuerpo"),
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
    "salida-del-servo-contra-sus-tornillos": ("giro", "servo.salida", "t1", "at 71.3°", "from -69° to 69°"),     # toca a 70,5°
    "cabeza-contra-la-pieza-donde-rosca": ("base with t1", "0.376 mm³"),       # a mano, 0,2349 mm² × 1,6 = 0,3758
    "conjunto-id-repetido": ("muslo", "repeated"),
    "junta-a-cuerpo-que-no-existe": ("rodilla", "pie"),
    "solido-sin-pasar": ("piezas/tibia.step",),
    "ficha-rota": ("fichas/xl330-m288-t.json", "motor"),
    "step-truncado": ("piezas/tibia.step", "cut short"),
    "stl-abierto": ("piezas/muslo.stl", "edges"),
}


class TablaDeCasos(C.ConCarpeta):
    def montar_caso(self, caso: dict) -> list:
        """Las entradas del caso, con su base en t/lanzar/<id> montada por la orden de su probeta."""
        lanzar = self.lanzar / caso["id"]
        lanzar.mkdir()
        r = C.probeta(caso["probeta"], lanzar)
        self.assertNotIn("no_generados", r)
        pet = {**PETICION, **caso["peticion"]}
        return [("conjunto", pet["conjunto"]), *(("solido", s) for s in pet["solidos"]),
                *(("ficha", f) for f in pet.get("fichas", []))]

    def test_cada_caso_de_la_tabla_da_el_veredicto_el_codigo_y_la_salida_que_espera(self):
        self.assertEqual(len(C.CASOS), 28)
        t0 = time.monotonic()
        for caso in C.CASOS:
            with self.subTest(caso=caso["id"]):
                self.assertEqual(set(caso["peticion"]) - set(PETICION) - {"paso_grados"}, set())
                parametros = {k: v for k, v in caso["peticion"].items() if k == "paso_grados"}
                entradas = self.montar_caso(caso)
                lanzar = self.lanzar / caso["id"]
                for _papel, ruta in entradas:
                    self.assertTrue((lanzar / ruta).is_file(), f"{ruta} no lo dejó la probeta")
                rec = self.correr(entradas, parametros, nombre=caso["id"], lanzar=lanzar)[0]
                e = caso["espera"]
                self.assertEqual((rec["veredicto"], rec["codigo"]), (e["veredicto"], e["codigo"]), rec["mensaje"])
                self.assertEqual(C.SALIDA[rec["veredicto"]], e["salida"])
                for palabra in NOMBRA.get(caso["id"], ()):
                    self.assertIn(palabra, rec["mensaje"])
        print(f"\n[encaja] tabla de casos contra la operación: {len(C.CASOS)} casos en {time.monotonic() - t0:.0f} s",
              file=sys.stderr)

    def test_la_rodilla_sana_encaja_a_mirar_por_la_ficha_y_dos_pasos_justos_libre_de_menos_90_a_90_y_con_0_5(self):
        # C3-A: además de la ficha, dos pasos que salen rozando (el aire de cada paso de montaje, hallazgo 5): la tibia
        # entra a 0 mm del plato y los tornillos del muslo bajan a 0 mm de la barra delantera de la tibia. D1: y las
        # dos zonas de cable del servo (supuestas), con el disco trasero de la tibia 1 mm dentro: 2,895414 mm³ cada una
        # (∫(√(81 − x²) − 4) dx de 6,1 a √65, × 1 mm)
        [caso] = [c for c in C.CASOS if c["id"] == "rodilla-sana"]
        rec = self.correr(self.montar_caso(caso), nombre="sana", lanzar=self.lanzar / "rodilla-sana")[0]
        d = rec["datos"]
        self.assertEqual([x["tipo"] for x in d["a_mirar"]], ["ficha_sin_medir", "zona_supuesta_invadida",
                                                             "zona_supuesta_invadida", "paso_justo", "paso_justo"])
        x0, x1 = 6.1, math.sqrt(65)
        area = ((x1 * math.sqrt(81 - x1 ** 2) + 81 * math.asin(x1 / 9)) / 2
                - (x0 * math.sqrt(81 - x0 ** 2) + 81 * math.asin(x0 / 9)) / 2 - 4 * (x1 - x0))
        for z in d["a_mirar"][1:3]:
            self.assertEqual((z["cuerpo"], z["donde"]), ("tibia", "as assembled"))
            self.assertAlmostEqual(z["volumen_mm3"], area, places=4)
        self.assertEqual([(x["paso"], x["a"], x["b"], x["aire_mm"]) for x in d["a_mirar"][3:]],
                         [("tibia_al_servo", "tibia", "servo_rodilla", 0.0),
                          ("tornillos_del_muslo", "frente_1", "tibia", 0.0)])
        self.assertEqual((d["choques"], d["fuera_de_montaje"]), ([], []))
        [b] = d["barrido"]
        self.assertEqual((b["libre_desde_grados"], b["libre_hasta_grados"]), (-90, 90))
        [h] = d["holguras"]
        self.assertEqual((h["nombre"], h["medida_mm"], h["cumple"]), ("muslo_tibia", 0.5, True))
        self.assertEqual([(p["paso"], p["libre"]) for p in d["montaje"]],
                         [("muslo_al_servo", True), ("tibia_al_servo", True), ("tornillos_del_muslo", True),
                          ("tornillos_del_plato", True), ("tornillos_de_la_rueda_loca", True)])
        self.assertEqual(len(d["uniones"]), 12)
        self.assertTrue(all(u["alineada"] and u["largo"]["cabe"] and u["rosca"]["cabe"] for u in d["uniones"]))

    def test_entre_la_tabla_y_las_pruebas_sale_cada_codigo_declarado_salvo_ficha_incompleta(self):
        # ficha_incompleta no tiene caso en la tabla: la provoca test_lectura (un dato de ficha sin valor); ni
        # malla_no_evaluable, que no sale con ninguna entrada conocida: la provoca test_revision_f2b con un doble
        provocados = {c["espera"]["codigo"] for c in C.CASOS}
        self.assertEqual(set(CODIGOS) - provocados, {"ficha_incompleta", "malla_no_evaluable"})


if __name__ == "__main__":
    unittest.main()
