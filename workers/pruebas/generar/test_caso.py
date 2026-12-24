"""Cómo se plantea una pieza: el caso es el peor de `aguanta`, las fuerzas son las del fichero de cargas y nada se inventa
sin decirlo."""

from __future__ import annotations

import json
import unittest

import numpy as np
from aguanta import _comun as AC
from generar._comun import ConProyecto, proyecto

from talos_trabajadores.generar import caso, simulacion
from talos_trabajadores.generar.fallos import Fallo
from talos_trabajadores.generar.proyecto import reunir


class Planteo(ConProyecto):
    def lectura(self, pieza="tibia"):
        return caso.Lectura(reunir(self.p, "assembly", pieza))

    def test_las_filas_son_las_del_recibo_de_aguanta_y_el_caso_el_de_menor_coeficiente(self):
        class Uno(AC.ConCarpeta):
            def runTest(self):
                pass
        uno = Uno()
        uno.setUp()
        self.addCleanup(uno.doCleanups)
        todas = AC.filas(*uno.con(proyecto()))
        lec = self.lectura()
        for pid in ("muslo", "tibia"):
            filas = [f for f in todas["connections"] + todas["sections"]
                     if f.get("part") == pid and f.get("safety_factor") is not None and f.get("by") != "rule"]
            peor = min(filas, key=lambda f: f["safety_factor"])
            mio = lec.ordenados(pid)[0]
            self.assertAlmostEqual(peor["safety_factor"], mio[0], places=4)
            self.assertEqual(peor["case"], mio[1].id)
        p = caso.plantear(lec, "tibia")
        self.assertEqual("stall_rodilla", p.caso)
        self.assertIn("rodilla jammed and its motor pushing as hard as it can, 0.52 N·m (stall_rodilla", p.supuestos[0])

    def test_la_tibia_cuelga_de_los_ocho_tornillos_del_servo_y_la_rueda_loca_gira(self):
        p = caso.plantear(self.lectura(), "tibia")
        self.assertIsInstance(p.sujecion, caso.Grupo)
        self.assertEqual("servo_rodilla", p.sujecion.nombre)
        self.assertEqual([f"apoyo_{i}" for i in range(1, 5)] + [f"plato_{i}" for i in range(1, 5)],
                         sorted(x.id for x in p.sujecion.tornillos))
        self.assertEqual({f"apoyo_{i}" for i in range(1, 5)}, {x.id for x in p.sujecion.libres})

    def test_lo_que_hacen_los_apoyos_de_la_tibia_es_el_corte_del_fichero_de_cargas(self):
        p = caso.plantear(self.lectura(), "tibia")
        F = sum((q.fuerza for q in p.puntos), p.peso + p.sujecion.fuerza)
        corte = json.loads((self.p / "loads.json").read_text())
        peor = next(c for c in corte["cases"] if c["id"] == p.caso)
        suyo = next(k for k in peor["cuts"] if k["between"] == ["servo_rodilla", "tibia"] or
                    k["between"] == ["tibia", "servo_rodilla"])
        self.assertAlmostEqual(np.linalg.norm(suyo["force_n"]), np.linalg.norm(F), delta=0.02 * np.linalg.norm(F))

    def test_el_tope_que_traba_la_rodilla_no_esta_en_el_proyecto_y_se_dice(self):
        p = caso.plantear(self.lectura(), "tibia")
        self.assertTrue(p.caso.startswith("stall"), p.caso)
        self.assertTrue(any("The stop that jams it is not in the project" in x for x in p.supuestos), p.supuestos)
        self.assertEqual(1, sum(f.tipo == "torque" and "assumed" in f.texto for f in p.flechas))

    def test_si_el_peor_caso_no_se_puede_plantear_no_hay_simulacion_y_se_dice_que_falta(self):
        # el muslo cuelga del servo por un lado y por el otro no hay nada: el proyecto no dice contra qué topa. Antes iba el
        # siguiente peor, y se enseñaban 0,0036 MPa (solo su peso) como «tensión máxima»
        lec = self.lectura("muslo")
        self.assertEqual("stall_rodilla", lec.ordenados("muslo")[0][1].id)
        self.assertEqual("hold_rodilla", caso._caso(lec, "muslo", lec.ordenados("muslo")[1][1]).caso)   # ese sí se puede
        with self.assertRaises(Fallo) as e:
            caso.plantear(lec, "muslo")
        self.assertEqual(("unknown_stop", 1), (e.exception.codigo, e.exception.salida))
        for trozo in ("muslo cannot be calculated in its worst case, rodilla jammed", "does not say what muslo hits",
                      "The assembly is missing what is attached to muslo at its other side", "none is shown"):
            self.assertIn(trozo, e.exception.texto)

    def test_solo_dice_que_este_es_el_peor_si_aguanta_lo_ha_calculado_todo(self):
        solo = "The other cases of “Holds”: only the worst one is here."
        lec = self.lectura()
        for tipo, quita in ((None, False), ("path_off_axis", True), ("stall_without_output", True), ("edge_too_close", False)):
            with self.subTest(tipo):
                lec.ctx.a_mirar[:] = [] if tipo is None else [{"type": tipo, "text": "", "part": "tibia"}]
                p = caso.plantear(lec, "tibia")
                dice = simulacion._no_cubre(p, simulacion.rigidez("PLA"))
                self.assertEqual(quita, solo not in dice)
                self.assertEqual(quita, any("there may be a worse one" in x for x in dice))
        lec.ctx.a_mirar[:] = [{"type": "path_off_axis", "text": "", "part": "muslo"}]        # de otra pieza
        self.assertFalse(lec.sin_mirar("tibia"))

    def test_lo_que_se_aparta_junto_a_cada_esquina_sale_de_la_pared_de_alli(self):
        p = caso.plantear(self.lectura(), "tibia")           # brazos de 3 mm y un puente de 4
        self.assertEqual(len(p.esquinas), len(p.paredes))
        self.assertTrue((p.paredes <= p.grosor + 1e-9).all())
        self.assertTrue(all(0 < q.pared <= p.grosor for q in p.puntos))

    def test_si_lo_que_llega_no_cuadra_con_el_corte_no_se_calcula(self):
        lec = self.lectura()
        carga = next(m for m in lec.ctx.masas if m.tipo == "payload")
        carga.masa_g *= 3
        with self.assertRaises(Fallo) as e:
            caso.plantear(lec, "tibia")
        self.assertEqual("mismatch", e.exception.codigo)

    def test_unida_por_dos_caminos_no_se_reparte_a_ojo(self):
        lec = self.lectura()
        for c in lec.casos:
            for k in c.cortes_secciones + c.cortes_uniones:
                k["statically_indeterminate"] = True
        with self.assertRaises(Fallo) as e:
            caso.plantear(lec, "tibia")
        self.assertEqual("statically_indeterminate", e.exception.codigo)

    def test_una_pieza_a_la_que_no_llega_nada_lo_dice(self):
        lec = self.lectura()
        lec.uniones, lec.secciones = [], []
        with self.assertRaises(Fallo) as e:
            caso.plantear(lec, "tibia")
        self.assertEqual("no_loads", e.exception.codigo)


class ConUnaZonaSinCalcular(ConProyecto):
    """La probeta del hueco de lados torcidos: `aguanta` calcula el brazo (1,50) y no los lados del hueco, que son los que más
    trabajan. En data.to_review no lo dice: lo dice en data.zones_not_calculated (D-173)."""
    base = "hueco_torcido"

    def setUp(self):
        super().setUp()
        self.lec = caso.Lectura(reunir(self.p, "assembly", "tibia"))
        self.p_ = caso.plantear(self.lec, "tibia")

    def test_avisa_de_que_puede_haber_un_caso_peor(self):
        self.assertFalse([x for x in self.lec.ctx.a_mirar if x["type"] in caso.SIN_CALCULAR and x.get("part") == "tibia"])
        self.assertTrue(self.lec.sin_mirar("tibia"))
        dice = simulacion._no_cubre(self.p_, simulacion.rigidez("PLA"))
        self.assertNotIn("The other cases of “Holds”: only the worst one is here.", dice)
        self.assertTrue(any("there may be a worse one" in x for x in dice), dice)

    def test_una_zona_de_otra_pieza_no_cuenta(self):
        for z in self.lec.ctx.zonas:
            z["part"] = "muslo"
        self.assertFalse(self.lec.sin_mirar("tibia"))

    def test_el_coeficiente_de_lo_calculado_no_se_da_como_el_de_la_pieza(self):
        self.assertIn("the worst of those that “Holds” could calculate in this part", self.p_.supuestos[0])
        self.assertIn("not the safety factor of the part: something is left not calculated", simulacion._de_aguanta(self.p_, None)[1]["note"])


class JuntoAUnAgujero(ConProyecto):
    base = "placa_con_agujero"

    def test_el_numero_de_aguanta_dice_cuanto_sube_la_tension_y_por_que(self):
        # 5,47 MPa frente a los 4,04 de N/A + M·c/I aquí: sin decir que lleva el agujero, parece que las cuentas no cuadran
        p = caso.plantear(caso.Lectura(reunir(self.p, "assembly", "tibia")), "tibia")
        maciza, impresa = simulacion._de_aguanta(p, None)
        self.assertRegex(maciza["note"], r"^by its formula, \d\.\d+ times that of the beam because of the 8 mm hole;")
        self.assertNotIn("not the safety factor of the part", impresa["note"])


class LaBase(ConProyecto):
    base = "muslo"

    def test_si_el_conjunto_no_dice_por_donde_se_sujeta_la_base_no_se_calcula(self):
        with self.assertRaises(Fallo) as e:
            caso.plantear(caso.Lectura(reunir(self.p, "assembly", "muslo")), "muslo")
        self.assertEqual(("part_not_held_anywhere", 1), (e.exception.codigo, e.exception.salida))
        self.assertIn("does not say where it is held", e.exception.texto)
        self.assertIn("make that the base", e.exception.texto)


class ColgadoDeLaBase(ConProyecto):
    """Lo que se le pide a quien quiere el muslo: añadir aquello a lo que va atornillado y ponerlo de base."""
    base = "cadera"

    def test_entonces_el_muslo_se_plantea_trabado_con_lo_que_le_llega_del_servo(self):
        p = caso.plantear(caso.Lectura(reunir(self.p, "assembly", "muslo")), "muslo")
        self.assertEqual("stall_rodilla", p.caso)
        self.assertEqual(("cadera", [f"cadera_{i}" for i in range(1, 5)]),
                         (p.sujecion.nombre, sorted(x.id for x in p.sujecion.tornillos)))
        llega, = p.empujan
        self.assertEqual(["frente_3", "frente_4"], sorted(x.id for x in llega.tornillos))
        self.assertAlmostEqual(520, float(np.linalg.norm(llega.momento)), delta=520 * 0.02)        # N·mm
        self.assertFalse(any("The stop" in x for x in p.supuestos), p.supuestos)


if __name__ == "__main__":
    unittest.main()
