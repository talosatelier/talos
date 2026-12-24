"""Lo que `generar` encuentra en la carpeta del proyecto y lo que contesta cuando falta o ya no es de hoy."""

from __future__ import annotations

import os
import unittest

from generar._comun import SIMULA, ConProyecto, huella

from talos_trabajadores.generar.fallos import Fallo, PeticionMala
from talos_trabajadores.generar.proyecto import reunir


class Reunir(ConProyecto):
    def falla(self, codigo: str, dice: str = "", clase=Fallo, conjunto="assembly", pieza="tibia"):
        with self.assertRaises(clase) as e:
            reunir(self.p, conjunto, pieza)
        self.assertEqual(codigo, e.exception.codigo, e.exception.texto)
        self.assertIn(dice, e.exception.texto)
        self.assertLess(len(e.exception.texto), 200)

    def test_reune_todo_lo_que_cambia_el_resultado_con_su_huella_de_hoy(self):
        d = reunir(self.p, "assembly", "tibia")
        self.assertEqual(
            [("assembly", "assembly.json"), ("datasheet", "datasheets/xl330-m288-t.json"), ("loads", "loads.json"),
             ("measure_receipt", "medidas/muslo.measure.json"), ("measure_receipt", "medidas/tibia.measure.json"),
             ("print_receipt", "receipts/muslo.prints.json"), ("print_receipt", "receipts/tibia.prints.json"),
             ("simulate_receipt", SIMULA), ("solid", "parts/muslo.step"), ("solid", "parts/tibia.step")],
            sorted((e.papel, e.ruta) for e in d.entradas))
        for e in d.entradas:
            self.assertEqual(huella((self.p / e.ruta).read_bytes()), e.sha256)

    def test_sin_se_sostiene_dice_que_prueba_pasar(self):
        (self.p / SIMULA).unlink()
        self.falla("missing_loads", "First run “Stands”")

    def test_el_recibo_de_otro_conjunto_no_vale(self):
        self.cambiar(SIMULA, lambda x: x["inputs"][0].update(path="otro.json"))
        self.falla("missing_loads", "First run “Stands”")

    def test_si_cambia_una_pieza_las_cargas_ya_no_son_de_hoy(self):
        with open(self.p / "parts/muslo.step", "ab") as f:
            f.write(b" ")
        self.falla("outdated_loads", "parts/muslo.step changed: run “Stands” again")

    def test_las_cargas_se_encuentran_por_su_huella_se_llamen_como_se_llamen(self):
        (self.p / "loads").mkdir()
        os.rename(self.p / "loads.json", self.p / "loads" / "colgando.json")
        (self.p / "loads.json").write_text('{"format": "talos-loads/1"}')
        self.assertIn("loads/colgando.json", [e.ruta for e in reunir(self.p, "assembly", "tibia").entradas])

    def test_un_fichero_de_cargas_tocado_no_vale(self):
        self.cambiar("loads.json", lambda x: x["gravity"].update(m_s2=1.0))
        self.falla("lost_loads", "“Stands”")

    def test_una_impresion_cambiada_para(self):
        self.cambiar("receipts/tibia.prints.json", lambda x: x.update(note="otra"))
        self.falla("outdated_print_receipt", "run “Prints” and “Size and mass” again")

    def test_lo_que_no_esta_es_peticion_mala(self):
        self.falla("assembly_not_found", clase=PeticionMala, conjunto="otro")
        self.falla("assembly_not_found", clase=PeticionMala, conjunto="../conjunto")
        self.falla("part_not_found", clase=PeticionMala, pieza="femur")
        self.falla("missing_part", clase=PeticionMala, pieza=None)

    def test_un_enlace_que_sale_del_proyecto_no_se_lee(self):
        fuera = self.t / "fuera.step"
        os.rename(self.p / "parts/muslo.step", fuera)
        (self.p / "parts/muslo.step").symlink_to(fuera)
        self.falla("outdated_loads", "parts/muslo.step")


if __name__ == "__main__":
    unittest.main()
