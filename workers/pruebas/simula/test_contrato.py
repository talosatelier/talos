"""La operación frente a contracts/: la lista de códigos del paquete es la de la declaración (frase a frase), la
precedencia nombra cada código una vez, y la tabla de casos (contracts/casos/simula.json) contra la operación, con la
base de cada caso montada como la monta el corredor del núcleo (core/talos-mcp/tests/casos_simula.rs): la orden de
su probeta (`<python> test_parts/simula_*.py --salida <base>`) y la petición base de la rodilla (test_parts/_simula.py,
PETICION) con lo que cambia el caso. Sin Bambu Studio, las probetas que laminan no dejan las medidas: aquí se hacen con
el laminado sintético (`_simula.sin_bambu`) y el caso corre igual; por la terminal y por MCP quedan «NO CORRIDO»."""

from __future__ import annotations

import sys
import time
import unittest

from talos_trabajadores.simula import CODIGOS, PRECEDENCIA

from . import _comun as C
from ._comun import PS

# Lo que tiene que nombrar el mensaje de cada caso
NOMBRA = {
    "rodilla-sana": ("rodilla", "the stall torque of servo_rodilla at 5 V is “fuente”"),
    "todo-medido-sostiene": ("rodilla",),
    "rodilla-brazo-largo": ("The motor of rodilla cannot hold the pose", "0.52 N·m at 5 V", "the load pie weighing"),
    "rodilla-justa": ("rodilla", "2× is asked for"),
    "rodilla-a-menos-tension": ("The motor of rodilla cannot hold the pose", "0.42 N·m at 3.7 V"),
    "rodilla-pieza-sin-masa": ("muslo",),
    "rodilla-medida-ajena": ("medidas/tibia.medir.json",),
    "rodilla-sin-base": ("base",),
    "pata-en-cadena": ("cadera is left with a margin of 1.6", "2× is asked for"),
    "margen-de-quien-pide": ("The motors hold the pose with a margin of 1.6", "cadera"),
    "rodilla-ficha-sin-par": ("servo_rodilla", "rodilla"),
    "solido-sin-pasar": ("piezas/tibia.step",),
}

# Un caso que espera un error sin trabajo lo da el núcleo antes de llamar a la operación (contracts/README.md)
CORREN = [c for c in C.CASOS if "error" not in c["espera"]]


class CodigosDeLaDeclaracion(unittest.TestCase):
    def test_los_codigos_del_paquete_son_los_de_la_declaracion_con_su_veredicto_frase_y_remedio(self):
        declarados = {c["codigo"]: (c["veredicto"], c["frase"], c.get("que_si_funcionaria"))
                      for c in C.DECLARACION["codigos"]}
        self.assertEqual(CODIGOS, declarados)
        self.assertEqual(len(CODIGOS), 16)

    def test_la_precedencia_tiene_cada_codigo_una_vez_con_los_que_paran_delante(self):
        self.assertEqual(len(PRECEDENCIA), len(set(PRECEDENCIA)))
        self.assertEqual(set(PRECEDENCIA), set(CODIGOS))
        paran = [c for c in PRECEDENCIA if CODIGOS[c][0] in ("rechazado", "no_evaluable")]
        self.assertEqual(list(PRECEDENCIA[:len(paran)]), paran)
        self.assertEqual(PRECEDENCIA[-4:], ("no_sostiene", "sostiene_justo", "sostiene_sin_contrastar", "sostiene"))

    def test_la_tabla_de_casos_solo_espera_codigos_declarados(self):
        self.assertEqual({c["espera"]["codigo"] for c in CORREN} - set(CODIGOS), set())


class TablaDeCasos(C.ConCarpeta):
    def montar_caso(self, caso: dict) -> tuple:
        """(entradas, parámetros) del caso, con su base en t/lanzar/<id> montada por la orden de su probeta."""
        lanzar = self.lanzar / caso["id"]
        lanzar.mkdir()
        r = C.EC.probeta(caso["probeta"], lanzar)
        if r.get("no_generados"):
            self.assertEqual(set(r["no_generados"]), {*PS.IMPRESIONES.values(), *PS.MEDIDAS.values()})
            PS.sin_bambu(lanzar)
        return C.entradas_de({**PS.PETICION, **caso["peticion"]})

    def test_cada_caso_de_la_tabla_da_el_veredicto_el_codigo_y_la_salida_que_espera(self):
        self.assertEqual(len(C.CASOS), 15)
        t0 = time.monotonic()
        for caso in CORREN:
            with self.subTest(caso=caso["id"]):
                self.assertEqual(set(caso["peticion"]) - set(PS.PETICION) - {"tension_v", "paso_grados",
                                                                              "margen_minimo"}, set())
                entradas, parametros = self.montar_caso(caso)
                lanzar = self.lanzar / caso["id"]
                rec = self.correr(entradas, parametros, nombre=caso["id"], lanzar=lanzar)[0]
                e = caso["espera"]
                self.assertEqual((rec["veredicto"], rec["codigo"]), (e["veredicto"], e["codigo"]), rec["mensaje"])
                self.assertEqual(C.SALIDA[rec["veredicto"]], e["salida"])
                for palabra in NOMBRA.get(caso["id"], ()):
                    self.assertIn(palabra, rec["mensaje"])
        print(f"\n[simula] tabla de casos contra la operación: {len(CORREN)} casos en {time.monotonic() - t0:.0f} s",
              file=sys.stderr)

    def test_entre_la_tabla_y_las_pruebas_sale_cada_codigo_declarado(self):
        # los que no tienen caso en la tabla los provoca test_rodilla (o, solido_ilegible y ficha_invalida, este fichero)
        provocados = {c["espera"]["codigo"] for c in CORREN}
        self.assertEqual(set(CODIGOS) - provocados,
                         {"masa_no_cuadra", "modelo_no_carga", "medida_invalida", "ficha_incompleta",
                          "solido_ilegible", "ficha_invalida"})

    def test_un_step_cortado_da_solido_ilegible_y_una_ficha_rota_ficha_invalida(self):
        lanzar = self.lanzar / "cortado"
        lanzar.mkdir()
        ficheros, _ = PS.ficheros(modo="sin_masa")
        ficheros[C.R.TIBIA] = ficheros[C.R.TIBIA][:2000]
        self.dejar(ficheros, lanzar)
        entradas, _ = C.entradas_de(PS.PETICION)
        rec = self.correr(entradas, nombre="cortado", lanzar=lanzar)[0]
        self.assertEqual((rec["codigo"], rec["veredicto"]), ("solido_ilegible", "rechazado"))
        self.assertIn("piezas/tibia.step", rec["mensaje"])
        lanzar = self.lanzar / "rota"
        lanzar.mkdir()
        ficheros, _ = PS.ficheros(modo="sin_masa")
        ficheros[C.R.FICHA] = b"{"
        self.dejar(ficheros, lanzar)
        rec = self.correr(entradas, nombre="rota", lanzar=lanzar)[0]
        self.assertEqual((rec["codigo"], rec["veredicto"]), ("ficha_invalida", "rechazado"))


if __name__ == "__main__":
    unittest.main()
