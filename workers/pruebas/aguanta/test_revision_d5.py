"""aguanta 0.2.1 (encargo D5b, arreglos de la revisión adversarial D5a) sobre la rodilla de probetas.

- H4: una pieza con un solo punto de carga por la que pasa el par de bloqueo (el Δ que recorre el camino hasta la base
  por el tope, o la pieza del extremo que empuja trabada) no «solo lleva su peso»: «a mirar» `part_not_held_anywhere` con
  la fuerza y el par que pasan y en qué caso, igual colgando que de pie.
- H5: la base con dos o más puntos de carga y sin sujeción declarada no es «¿un corte hiperestático?»: es la base,
  `part_not_held_anywhere` con lo que le llega, y `scope.does_not_cover` lo dice.
- El mismo objeto colgando (base el muslo) y de pie (base la tibia): los mismos «a mirar» para las piezas que hacen el
  mismo papel y los coeficientes de las uniones en `stall_rodilla` casi iguales (la diferencia, por el peso que
  cuelga: se dice con números en la prueba)."""

from __future__ import annotations

import json
import math
import unittest

import numpy as np

from . import _comun as C
from ._comun import PA, R


def colgando() -> dict:
    """La rodilla sana con la base en el muslo (como C9 colgando): el servo entra en el muslo desde abajo."""
    c = PA.conjunto_sano()
    c["base"] = "muslo"
    c["assembly_steps"][0]["moves"] = ["servo_rodilla"]
    c["assembly_steps"][0]["direction"] = [0, 0, 1]
    return c


def de_pie() -> dict:
    return R.desde_la_tibia(PA.conjunto_sano())


def mirar(rec: dict, tipo: str, pieza: str) -> list:
    return [a for a in rec["data"]["to_review"] if a["type"] == tipo and a.get("part") == pieza]


def delta(rec: dict) -> float:
    return abs(next(x for x in rec["data"]["cases"] if x["id"] == "stall_rodilla")["delta_nm"])


class ParDeBloqueoPorUnSoloPunto(C.ConCarpeta):
    def comprobar_muslo(self, rec: dict):
        [fila] = [x for x in rec["data"]["sections"] if x["part"] == "muslo"]
        self.assertEqual(fila["status"], "no_length")
        self.assertNotIn("only carries the weight", fila["text"])
        [a] = mirar(rec, "part_not_held_anywhere", "muslo")
        d = delta(rec)
        self.assertGreater(d, 0.4)
        self.assertAlmostEqual(a["delta_nm"], d, places=6)
        self.assertEqual(a["case"], "stall_rodilla")
        self.assertEqual(a["moment_case"], "stall_rodilla")
        self.assertGreaterEqual(a["moment_nm"], d - 0.01)               # lo que sostiene ± el Δ: no menos que Δ
        self.assertIn("stall_rodilla", a["text"])
        self.assertIn("stall torque", a["text"])
        return a

    def test_h4_de_pie_el_muslo_del_extremo_lleva_el_par_de_bloqueo(self):
        f, _ = C.sana(c=de_pie())
        rec = self.con(f, nombre="pie")[0]
        a = self.comprobar_muslo(rec)
        self.assertNotIn("is the base", a["text"])

    def test_h4_de_serie_el_muslo_por_el_que_pasa_el_par_hasta_el_servo_tambien(self):
        f, _ = C.sana()
        rec = self.con(f, nombre="serie")[0]
        self.comprobar_muslo(rec)

    def test_h4_colgando_el_muslo_es_la_base_y_lleva_el_par(self):
        f, _ = C.sana(c=colgando())
        rec = self.con(f, nombre="colgando")[0]
        a = self.comprobar_muslo(rec)
        self.assertIn("is the base", a["text"])


class BaseSinSujecion(C.ConCarpeta):
    def test_h5_de_pie_la_tibia_es_la_base_sin_sujecion_y_no_un_corte_hiperestatico(self):
        f, _ = C.sana(c=de_pie())
        rec = self.con(f, nombre="pie")[0]
        self.assertEqual(mirar(rec, "part_not_in_equilibrium", "tibia"), [])
        self.assertNotIn("statically indeterminate", json.dumps(rec["data"]["to_review"], ensure_ascii=False))
        [a] = mirar(rec, "part_not_held_anywhere", "tibia")
        self.assertIn("is the base", a["text"])
        self.assertIn("does not declare where it is held", a["text"])
        self.assertIn("are not checked", a["text"])
        self.assertGreater(a["force_n"], 0)
        self.assertIn(a["force_case"], ("hold_rodilla", "stall_rodilla"))
        # en bloqueo le llega el par de bloqueo entero por el plato (0,52 N·m): sale por la sujeción que no está
        self.assertEqual(a["moment_case"], "stall_rodilla")
        self.assertAlmostEqual(a["moment_nm"], 0.52, delta=0.01)
        self.assertEqual({x["status"] for x in rec["data"]["sections"] if x["part"] == "tibia"}, {"not_held"})
        self.assertTrue(any("tibia" in x and "base" in x and "are not checked" in x
                            for x in rec["scope"]["does_not_cover"]), rec["scope"]["does_not_cover"])


class MismoObjetoColgandoYDePie(C.ConCarpeta):
    def test_mismos_a_mirar_por_papel_y_coeficientes_de_las_uniones_en_bloqueo(self):
        fc, _ = C.sana(c=colgando())
        fp, _ = C.sana(c=de_pie())
        rc, sc = self.con(fc, nombre="colgando")
        rp, sp = self.con(fp, nombre="pie")

        def claves(rec):
            return {(a["type"], a.get("part") or str(a.get("cut")) if a["type"] != "unverified_material"
                     else a["material"]) for a in rec["data"]["to_review"]}
        # De pie, la tibia es la base (colgando se calcula: es lo que cambia de papel). Y colgando, los dos tornillos en
        # línea de muslo–servo no tienen brazo para el momento que mete el peso que cuelga de ellos (el servo, la tibia y
        # el pie: 0,017 N·m alrededor de su línea, medido con uniones.reparto); de pie solo cuelga de ellos el muslo
        # (1e-20 N·m): es el peso que cuelga, no el par de bloqueo, que va a lo largo de sus ejes. Lo demás, igual.
        sin_brazo = ("connection_without_lever_arm", str(["muslo", "servo_rodilla"]))
        self.assertIn(sin_brazo, claves(rc))
        self.assertEqual(claves(rp), (claves(rc) - {sin_brazo}) | {("part_not_held_anywhere", "tibia")})
        for rec in (rc, rp):
            textos = json.dumps([*rec["data"]["to_review"], *rec["data"]["sections"]], ensure_ascii=False)
            self.assertNotIn("only carries the weight", textos)
            self.assertNotIn("statically indeterminate", textos)

        def minimos(rec, salida):      # el menor coeficiente de cada unión en bloqueo (el que manda: el del par)
            out = {}
            for u in C.filas(rec, salida)["connections"]:
                if u["case"] == "stall_rodilla" and u["safety_factor"] is not None:
                    out[u["connection"]] = min(out.get(u["connection"], math.inf), u["safety_factor"])
            return out
        mc, mp = minimos(rc, sc), minimos(rp, sp)
        self.assertEqual(sorted(mc), sorted(mp))
        # las que llevan el par (la salida y el cuerpo: plato_n y frente_n), casi iguales; las del apoyo (la rueda
        # loca) no llevan par, solo el peso que cuelga, y sus coeficientes (cientos) siguen a ese peso
        par_ = [k for k in mc if not k.startswith("apoyo_")]
        self.assertEqual(sorted(par_), sorted([*(f"plato_{n}" for n in range(1, 5)), "frente_3", "frente_4"]))
        for k in par_:
            self.assertLess(mc[k], 10, k)
            self.assertAlmostEqual(mp[k] / mc[k], 1.0, delta=0.03, msg=(k, mc[k], mp[k]))
        for k in mc:
            if k.startswith("apoyo_"):
                self.assertGreater(min(mc[k], mp[k]), 100, k)
        # De dónde sale la diferencia en los tornillos del plato (cuatro a r = 6 mm, aplastamiento en la tibia): por
        # el corte tibia–servo pasan en bloqueo el par de bloqueo (0,52 N·m, el mismo en los dos) y el peso que cuelga
        # de él (colgando, la tibia y el pie; de pie, el servo y el muslo). El tornillo más cargado lleva M/(4·r) + F/4
        # (su tangente va con la gravedad), y el aplastamiento es proporcional a esa fuerza.
        def corte(f, caso, entre):
            c = json.loads(f[PA.CARGAS])
            x = next(x for x in c["cases"] if x["id"] == caso)
            return next(k for k in x["cuts"] if set(k["between"]) == set(entre))
        kc, kp = (corte(f, "stall_rodilla", ["tibia", "servo_rodilla"]) for f in (fc, fp))
        self.assertAlmostEqual(abs(kc["axis_moment_nm"]), abs(kp["axis_moment_nm"]), places=9)
        par = abs(kc["axis_moment_nm"]) * 1000 / (4 * 6)              # N, de cada tornillo
        fc_, fp_ = (float(np.linalg.norm(k["force_n"])) / 4 for k in (kc, kp))
        plato = [f"plato_{n}" for n in range(1, 5)]
        visto = min(mp[x] for x in plato) / min(mc[x] for x in plato)
        self.assertAlmostEqual(visto, (par + fc_) / (par + fp_), delta=0.002, msg=(visto, par, fc_, fp_))


# ------------------------------------------------------------------------------------------------------------------
# H14: una carga declarada fuera de la pieza
# ------------------------------------------------------------------------------------------------------------------
class CargaFueraDeLaPieza(C.ConCarpeta):
    def test_h14_el_tramo_hasta_una_carga_de_fuera_no_se_calcula_y_lo_dice(self):
        c = PA.conjunto_sano()
        [carga] = c["payloads"]
        carga["position_mm"][1] = 70.0          # el pie a 70 mm de la rodilla: la tibia acaba hacia y = 51
        f, _ = C.sana(c=c)
        rec = self.con(f, nombre="fuera")[0]
        self.assertNotEqual(rec["verdict"], "not_evaluable", rec["message"])
        [a] = mirar(rec, "stretch_outside_material", "tibia")
        self.assertEqual(a["load"], "load pie")
        self.assertIn("is outside tibia", a["text"])
        self.assertGreater(a["s_mm"], 40)
        self.assertEqual([x["status"] for x in rec["data"]["sections"] if x["part"] == "tibia"],
                         ["outside_the_material"])
        self.assertFalse(any(x.get("safety_factor") == 0 for x in rec["data"]["sections"]))
        self.assertEqual(rec["thresholds"]["min_section_area_mm2"]["value"], 0.08)

    def test_h14_los_mensajes_de_que_lo_arreglaria_no_dividen_por_cero(self):
        from talos_trabajadores.aguanta import operacion as O
        texto = O._que_seccion(None, "cadera", {}, 1.0, {"safety_factor": 0.0, "sigma_eq_mpa": 1.0, "sigma_mpa": 1.0,
                                                         "tau_mpa": 1.0})
        self.assertIn("cadera", texto)
        fila = {"connection": "u1", "mode": "bearing", "d_mm": 2.0, "shear_n": 10.0, "allowable": 0.0,
                "part": "p", "thickness_mm": 2.0}
        self.assertIn("u1", O._que_union(None, fila, 1.0))
        fila = {"connection": "u2", "mode": "pull_out", "d_mm": 2.0, "allowable": 1.0, "threaded_length_mm": 0.0,
                "axial_n": 3.0, "part": "p"}
        self.assertIn("u2", O._que_union(None, fila, 1.0))


# ------------------------------------------------------------------------------------------------------------------
# H15: la rueda loca no lleva par a lo largo del eje de su junta, venga del caso que venga
# ------------------------------------------------------------------------------------------------------------------
def pata_con_apoyo() -> dict:
    """{ruta: bytes} de aguanta de la pata de dos servos (ejes paralelos, +Y) con el servo de prueba con rueda loca (un
    disco de Ø6 en la cara de atrás, servo z −14…−10, y la fijación apoyo_1 en su centro) y la cadera en horquilla: una
    segunda placa al otro lado del servo de la cadera (y −17…−14) unida por un puente (x −10…−6) y un M2x6 (cadera_c_1)
    que entra por ella en la rueda loca, en el eje de la junta (x = 0, z = 0)."""
    from unittest import mock

    from test_parts import _pata_dos_servos as P2
    ficha = P2.ficha_servo()
    ficha["shapes"].append({"type": "cylinder", "component_part": "idler", "center": [0, 0, -14], "axis": [0, 0, 1], "radius": 3,
                            "length": 4, "status": "measured", "note": P2.NOTA})
    ficha["mounting_holes"].append(P2._fijacion("apoyo_1", "idler", (0, 0, -14), (0, 0, 1)))
    solido_de_serie = P2.solido

    def solido(k):
        s = solido_de_serie(k)
        if k != "cadera":
            return s
        cq = P2.S._cq()
        placa = P2.S.caja(-6, -17, -6, 6, -14, 6).cut(
            cq.Solid.makeCylinder(P2.AGUJERO_D / 2, 5, cq.Vector(0, -18, 0), cq.Vector(0, 1, 0)))
        return s.fuse(placa).fuse(P2.S.caja(-10, -17, -6, -6, 6.5, 6))
    c = P2.conjunto()
    c["connections"].append(P2._union("cadera_c_1", ["cadera", "servo_cadera"], "apoyo_1", 0, -17, 1))
    with mock.patch.object(P2, "ficha_servo", lambda: ficha), mock.patch.object(P2, "solido", solido):
        return P2.ficheros("holds", c)


class RuedaLoca(C.ConCarpeta):
    def test_h15_en_bloqueo_de_la_junta_de_abajo_el_tornillo_del_apoyo_de_la_de_arriba_no_lleva_el_par(self):
        from test_parts import _pata_dos_servos as P2
        f = pata_con_apoyo()
        lanzar = self.t / "lanzar_apoyo"
        self.dejar(f, lanzar)
        entradas, extra = C.entradas_de(P2.PETICION_AGUANTA)
        rec, _, salida = self.correr(entradas, extra, nombre="idler", lanzar=lanzar)
        self.assertNotEqual(rec["verdict"], "rejected", rec["message"])
        caso = next(x for x in rec["data"]["cases"] if x["id"] == "stall_rodilla")
        [k] = [x for x in caso["cuts"] if x["between"] == ["cadera", "servo_cadera"]]
        self.assertTrue(k["built"])                     # el Δ de la rodilla pasa por la cadera camino de la base
        F, M, p = (np.asarray(k[n], dtype=float) for n in ("force_n", "moment_nm", "point_mm"))
        e = np.array([0.0, 1.0, 0.0])                        # la cadera es la base: su eje no se mueve
        m = float((M + np.cross(p / 1000, F)) @ e)           # el momento a lo largo del eje de cadera_cabeceo (q = 0)
        self.assertGreater(abs(m), 0.4)                      # el par de bloqueo de la rodilla (0,5 N·m) va en él

        def cortante(union):
            return next(u["shear_n"] for u in C.filas(rec, salida)["connections"]
                        if u["connection"] == union and u["case"] == "stall_rodilla" and u["mode"] == "screw_shear")
        # A mano: el tornillo de la rueda loca, en el eje, solo lleva la fuerza del corte (el peso de lo que cuelga,
        # a lo largo de −Z, perpendicular a su eje): ni el par de bloqueo ni nada a lo largo del eje de la junta
        self.assertAlmostEqual(cortante("cadera_c_1"), float(np.linalg.norm(F)), delta=1e-6)
        # y los dos de la salida (a x = ±3 del eje) llevan ese momento entero: m / (2 · 3 mm) más la mitad de F
        self.assertAlmostEqual(max(cortante("cadera_a_1"), cortante("cadera_a_2")),
                               abs(m) / 0.006 + float(np.linalg.norm(F)) / 2, delta=1e-3)
        # lo demás, como antes: cada interfaz lleva la fuerza entera y los otros dos momentos (los dos tornillos en
        # línea de la salida y el solo del apoyo dan connection_without_lever_arm por la flexión, como sin esta regla)


# ------------------------------------------------------------------------------------------------------------------
# H16: el mensaje dice de qué piezas se han calculado secciones
# ------------------------------------------------------------------------------------------------------------------
class PiezasCalculadas(C.ConCarpeta):
    def test_h16_colgando_y_de_pie_el_mensaje_y_datos_dicen_que_piezas_faltan_y_por_que(self):
        rc = self.con(C.sana(c=colgando())[0], nombre="colgando")[0]
        x = rc["data"]["sections_by_part"]
        self.assertEqual(x["calculated"], ["tibia"])
        self.assertEqual([s["part"] for s in x["not_calculated"]], ["muslo"])
        self.assertEqual(x["not_calculated"][0]["reason"], "it is the base, with a single load point, and the assembly "
                                                         "does not declare where it is held (part_not_held_anywhere)")
        self.assertIn("sections calculated in 1 of 2 parts; not calculated: muslo", rc["message"])
        rp = self.con(C.sana(c=de_pie())[0], nombre="pie")[0]
        x = rp["data"]["sections_by_part"]
        self.assertEqual(x["calculated"], [])
        self.assertEqual({s["part"]: s["reason"] for s in x["not_calculated"]}["tibia"],
                         "it is the base and the assembly does not declare where it is held (part_not_held_anywhere)")
        self.assertIn("sections calculated in 0 of 2 parts; not calculated: muslo, tibia", rp["message"])
        self.assertEqual({s["part"]: s["reason"] for s in x["not_calculated"]}["muslo"],
                         "a single load point through which more than its weight goes (part_not_held_anywhere)")


if __name__ == "__main__":
    unittest.main()
