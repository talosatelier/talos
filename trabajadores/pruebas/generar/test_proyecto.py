"""Lo que `generar` encuentra en la carpeta del proyecto y lo que contesta cuando falta o ya no es de hoy."""

from __future__ import annotations

import os
import unittest

from generar._comun import SIMULA, ConProyecto, huella

from talos_trabajadores.generar.fallos import Fallo, PeticionMala
from talos_trabajadores.generar.proyecto import reunir


class Reunir(ConProyecto):
    def falla(self, codigo: str, dice: str = "", clase=Fallo, conjunto="conjunto", pieza="tibia"):
        with self.assertRaises(clase) as e:
            reunir(self.p, conjunto, pieza)
        self.assertEqual(codigo, e.exception.codigo, e.exception.texto)
        self.assertIn(dice, e.exception.texto)
        self.assertLess(len(e.exception.texto), 200)

    def test_reune_todo_lo_que_cambia_el_resultado_con_su_huella_de_hoy(self):
        d = reunir(self.p, "conjunto", "tibia")
        self.assertEqual(
            [("cargas", "cargas.json"), ("conjunto", "conjunto.json"), ("ficha", "fichas/xl330-m288-t.json"),
             ("impresion", "recibos/muslo.se_imprime.json"), ("impresion", "recibos/tibia.se_imprime.json"),
             ("medida", "medidas/muslo.medir.json"), ("medida", "medidas/tibia.medir.json"),
             ("simulacion", SIMULA), ("solido", "piezas/muslo.step"), ("solido", "piezas/tibia.step")],
            sorted((e.papel, e.ruta) for e in d.entradas))
        for e in d.entradas:
            self.assertEqual(huella((self.p / e.ruta).read_bytes()), e.sha256)

    def test_sin_se_sostiene_dice_que_prueba_pasar(self):
        (self.p / SIMULA).unlink()
        self.falla("faltan_cargas", "Primero pasa «Se sostiene»")

    def test_el_recibo_de_otro_conjunto_no_vale(self):
        self.cambiar(SIMULA, lambda x: x["entradas"][0].update(ruta="otro.json"))
        self.falla("faltan_cargas", "Primero pasa «Se sostiene»")

    def test_si_cambia_una_pieza_las_cargas_ya_no_son_de_hoy(self):
        with open(self.p / "piezas/muslo.step", "ab") as f:
            f.write(b" ")
        self.falla("cargas_viejas", "Ha cambiado piezas/muslo.step: pasa otra vez «Se sostiene»")

    def test_las_cargas_se_encuentran_por_su_huella_se_llamen_como_se_llamen(self):
        (self.p / "cargas").mkdir()
        os.rename(self.p / "cargas.json", self.p / "cargas" / "colgando.json")
        (self.p / "cargas.json").write_text('{"formato": "talos-cargas/1"}')
        self.assertIn("cargas/colgando.json", [e.ruta for e in reunir(self.p, "conjunto", "tibia").entradas])

    def test_un_fichero_de_cargas_tocado_no_vale(self):
        self.cambiar("cargas.json", lambda x: x["gravedad"].update(m_s2=1.0))
        self.falla("cargas_perdidas", "«Se sostiene»")

    def test_una_impresion_cambiada_para(self):
        self.cambiar("recibos/tibia.se_imprime.json", lambda x: x.update(nota="otra"))
        self.falla("impresion_vieja", "pasa otra vez «Se imprime»")

    def test_lo_que_no_esta_es_peticion_mala(self):
        self.falla("conjunto_no_existe", clase=PeticionMala, conjunto="otro")
        self.falla("conjunto_no_existe", clase=PeticionMala, conjunto="../conjunto")
        self.falla("pieza_no_existe", clase=PeticionMala, pieza="femur")
        self.falla("falta_pieza", clase=PeticionMala, pieza=None)

    def test_un_enlace_que_sale_del_proyecto_no_se_lee(self):
        fuera = self.t / "fuera.step"
        os.rename(self.p / "piezas/muslo.step", fuera)
        (self.p / "piezas/muslo.step").symlink_to(fuera)
        self.falla("cargas_viejas", "piezas/muslo.step")


if __name__ == "__main__":
    unittest.main()
