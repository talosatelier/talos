"""Los arreglos de aguanta tras su revisión adversarial (encargo C6-A, apartado 4) sobre la rodilla de probetas: cada
valor esperado sale de una fórmula a la vista o de lo que dice el fichero de cargas de simula, no de la salida."""

from __future__ import annotations

import copy
import json
import unittest
import unittest.mock

import numpy as np

from talos_trabajadores.aguanta import cobertura as CB

from . import _comun as C
from ._comun import PA, R

G = 9.80665


def _corte(cargas: dict, caso: str, entre: list) -> dict:
    c = next(x for x in cargas["cases"] if x["id"] == caso)
    return next(k for k in c["cuts"] if set(k["between"]) == set(entre))


class Base(C.ConCarpeta):
    """3.1 (C4): la pieza con un solo punto de carga."""

    def test_el_muslo_de_serie_sosteniendo_lleva_su_peso_y_como_base_va_a_mirar_con_su_fuerza(self):
        f, _ = C.sana()
        rec = self.con(f, nombre="serie")[0]
        [fila] = [x for x in rec["data"]["sections"] if x["part"] == "muslo"]
        self.assertEqual(fila["status"], "no_length")
        # sosteniendo, su corte solo lleva su peso; en bloqueo pasa además el par de bloqueo camino del servo (encargo
        # D5b, H4: antes decía «solo lleva el peso»): part_not_held_anywhere por el par (test_revision_d5)
        self.assertNotIn("only carries the weight", fila["text"])
        # su corte con el servo lleva su peso: el de su nodo (el muslo y sus dos tornillos), contra la masa de medir
        medida = json.loads(f[PA.PS.MEDIDAS[R.MUSLO]])
        m_muslo = medida["data"]["mass"]["value_g"]
        self.assertGreater(fila["weight_n"], m_muslo / 1000 * G)
        cargas = json.loads(f[PA.CARGAS])
        f_corte = np.linalg.norm(_corte(cargas, "hold_rodilla", ["muslo", "servo_rodilla"])["force_n"])
        self.assertAlmostEqual(fila["force_n"], f_corte, places=5)
        self.assertLess(abs(f_corte - fila["weight_n"]), 0.02 * fila["weight_n"])
        [a] = [x for x in rec["data"]["to_review"] if x["type"] == "part_not_held_anywhere"]
        self.assertEqual((a["part"], a["force_case"], a["moment_case"]), ("muslo", "hold_rodilla",
                                                                             "stall_rodilla"))

        c = PA.conjunto_sano()
        c["base"] = "muslo"
        c["assembly_steps"][0]["moves"] = ["servo_rodilla"]
        c["assembly_steps"][0]["direction"] = [0, 0, 1]
        f, _ = C.sana(c=c)
        rec = self.con(f, nombre="base_muslo")[0]
        [a] = [x for x in rec["data"]["to_review"] if x["type"] == "part_not_held_anywhere"]
        cargas = json.loads(f[PA.CARGAS])
        # (en bloqueo, las secciones se cargan con los cortes de sostener: el fichero no repite muslo–servo)
        f_corte = np.linalg.norm(_corte(cargas, "hold_rodilla", ["muslo", "servo_rodilla"])["force_n"])
        self.assertAlmostEqual(a["force_n"], f_corte, places=5)
        self.assertAlmostEqual(a["force_n"], 1.21, delta=0.01)                   # el servo, la tibia y el pie
        par = next(j for j in cargas["joints"] if j["id"] == "rodilla")["stall_torque_nm"]
        self.assertAlmostEqual(a["stall_torque_nm"], par, places=6)
        self.assertIn("does not declare where it is held", a["text"])
        self.assertTrue(any("the base of the assembly (muslo)" in x and "where it is held to the world" in x
                            for x in rec["scope"]["does_not_cover"]))
        self.assertNotEqual(rec["code"], "holds")


class CargasCompletas(C.ConCarpeta):
    """3.2 (A3): el fichero de cargas con un caso de menos o con el par de bloqueo tocado no vale."""

    def test_sin_bloqueo_o_con_el_par_entre_cuatro_da_cargas_invalidas(self):
        def sin_bloqueo(b, _):
            c = json.loads(b)
            c["cases"] = [x for x in c["cases"] if x["id"] != "stall_rodilla"]
            return json.dumps(c).encode()

        def par_entre_4(b, _):
            c = json.loads(b)
            for x in c["cases"]:
                if x["id"] == "stall_rodilla":
                    for k in x["cuts"]:
                        k["moment_nm"] = [v / 4 for v in k["moment_nm"]]
                        if k["axis_moment_nm"] is not None:
                            k["axis_moment_nm"] /= 4
            return json.dumps(c).encode()
        for nombre, cambio, palabra in (("sin_bloqueo", sin_bloqueo, "case stall_rodilla of joint rodilla is missing"),
                                        ("par4", par_entre_4, "the stall torque of the joint is 0.52")):
            with self.subTest(nombre):
                f, _ = C.sana(cambiar={PA.CARGAS: cambio})
                rec = self.con(f, nombre=nombre)[0]
                self.assertEqual(rec["code"], "invalid_loads", rec["message"])
                self.assertIn(palabra, rec["message"])


class Cascara(C.ConCarpeta):
    """3.3 (C1): con relleno < 100 % un grueso 0 no vuelve maciza la sección."""

    def correr_tibia(self, nombre: str, colocacion: dict, **ajustes) -> dict:
        f, _ = PA.ficheros(PA.SANA, PA.conjunto_sano(), colocaciones={"tibia": colocacion},
                           ajustes={R.TIBIA: {**PA.AJUSTES, **ajustes}})
        rec = self.con(f, nombre=nombre)[0]
        return rec, [x for x in rec["data"]["sections"] if x["part"] == "tibia"]

    def test_tumbada_sin_tapa_de_arriba_no_es_maciza_y_de_pie_sin_paredes_no_aguanta(self):
        rec, filas = self.correr_tibia("capas_5_3", PA.TUMBADA)
        con_tapa = min(x["safety_factor"] for x in filas)
        rec, filas = self.correr_tibia("arriba_0", PA.TUMBADA, top_solid_layers=0)
        sin_tapa = min(x["safety_factor"] for x in filas)
        self.assertEqual(rec["code"], "section_does_not_hold", rec["message"])
        self.assertTrue(all(x["section"] == "shell" for x in filas))
        self.assertLess(sin_tapa, con_tapa)                       # menos piel, menos coeficiente (antes: 1,351 maciza)
        # de pie (la normal a las capas a lo largo del tramo: cada sección es una capa) y sin perímetros: área 0
        rec, filas = self.correr_tibia("de_pie_sin_paredes", R.COLOCACION_TIBIA, perimeters=0)
        self.assertEqual(rec["code"], "section_does_not_hold", rec["message"])
        peor = min(filas, key=lambda x: x["safety_factor"])
        self.assertEqual(peor["safety_factor"], 0.0)
        self.assertEqual(peor["area_mm2"], 0.0)
        self.assertAlmostEqual(peor["nz"], 1.0)


def _con_entalla(y0: float, ancho: float = 0.5):
    """La tibia sana con una entalla de `ancho` en y0…y0+ancho que deja 3 × 3 mm de cada brazo (x de 3 a 6)."""
    orig = R.tibia

    def tib(r):
        import cadquery as cq
        corte = cq.Workplane().box(9, ancho, 200, centered=False).translate((-6, y0, -100))
        return cq.Workplane().add(orig(r)).cut(corte).val()
    R.tibia = tib
    try:
        return C.sana()[0]
    finally:
        R.tibia = orig


class Entalla(C.ConCarpeta):
    """3.4 (C2): una entalla más estrecha que el paso de las estaciones se ve."""

    def test_entalla_de_medio_milimetro_entre_dos_estaciones(self):
        rec, salida = self.con(_con_entalla(20.25), nombre="notch")
        self.assertEqual(rec["code"], "section_does_not_hold", rec["message"])
        est = [x for x in C.estaciones(rec, salida) if x["part"] == "tibia" and x["case"] == "stall_rodilla"]
        peor = min(est, key=lambda x: x["safety_factor"] if x["safety_factor"] is not None else 1e9)
        self.assertTrue(20.25 < peor["s_mm"] < 20.75, peor)
        self.assertAlmostEqual(peor["area_mm2"], 3 * 3, places=3)
        # la rama del plato lleva el par a lo largo del eje de la rodilla (z) entero: flexión con la x, I = 3⁴/12
        m = abs(peor["axis_moment_nm"]) * 1000
        sigma = m * 1.5 / (3 ** 4 / 12)                                           # ≈ 0,50 N·m → ≈ 111 MPa
        self.assertGreater(m, 490)
        viga = min((x for x in est if x["stress_concentration"] is None and 20.25 < x["s_mm"] < 20.75),
                   key=lambda x: x["safety_factor"])
        self.assertAlmostEqual(viga["safety_factor"], 39 * 0.25 / sigma, delta=0.05 * 39 * 0.25 / sigma)   # ≈ 0,09
        # encargo C12: y en las esquinas de la entalla, más (a 1 mm de la esquina, la mitad de lo que queda: poco más)
        self.assertEqual(peor["stress_concentration"]["type"], "sharp_corner")
        self.assertLess(peor["safety_factor"], viga["safety_factor"])
        self.assertGreater(peor["safety_factor"], 0.8 * viga["safety_factor"])


class Rebaje(C.ConCarpeta):
    """3.5 (C3): un rebaje en parte del grosor deja el borde más cerca a esas alturas."""

    def test_rebaje_anular_de_medio_milimetro_bajo_el_plato(self):
        r = R.replace(PA.SANA, rebaje_r=(8.5, 13.5), rebaje_z1=7.0)            # z de 6,5 a 7,0 bajo el plato
        rec, salida = self.con(C.sana(r=r)[0], nombre="rebaje")
        self.assertEqual(rec["code"], "connection_does_not_hold", rec["message"])
        bordes = [x for x in C.filas(rec, salida)["connections"] if x["mode"] == "edge_distance" and x["connection"] == "plato_1"]
        e = 8.5 - 6.0                          # el borde del rebaje (r = 8,5) menos el radio del círculo de tornillos
        self.assertTrue(bordes)
        for x in bordes:
            self.assertEqual(x["by"], "rule")
            self.assertAlmostEqual(x["distance_mm"], e, delta=0.01)
            self.assertAlmostEqual(x["safety_factor"], x["distance_mm"] / (1.5 * 2), places=6)   # ≈ 0,833
        self.assertAlmostEqual(rec["data"]["min_safety_factor"], e / 3, delta=0.005)


def _tibia_con(*piezas):
    """La tibia sana con cajas añadidas: (x0, y0, z0, dx, dy, dz)."""
    orig = R.tibia

    def tib(r):
        import cadquery as cq
        s = cq.Workplane().add(orig(r))
        for x0, y0, z0, dx, dy, dz in piezas:
            s = s.union(cq.Workplane().box(dx, dy, dz, centered=False).translate((x0, y0, z0)))
        return s.val()
    return tib


class Ramas(C.ConCarpeta):
    """3.6 (A1 y A2): la horquilla como sección compuesta y la rama que no lleva carga."""

    def test_horquilla_con_300_g_en_el_plano_medio_reparte_sin_torsion(self):
        c = PA.conjunto_sano()
        c["payloads"][0]["mass_g"] = 300
        f = C.sana(c=c)[0]
        rec, salida = self.con(f, nombre="pie300")
        self.assertEqual(rec["code"], "holds_unverified", rec["message"])
        est = [x for x in C.estaciones(rec, salida) if x["part"] == "tibia" and x["case"] == "hold_rodilla"]
        en9 = sorted((x for x in est if abs(x["s_mm"] - 9.0) < 1e-6), key=lambda x: x["sigma_mpa"])
        self.assertEqual(len(en9), 2)
        # el pie (0,3 kg, con la gravedad ⟂ al tramo en sostener) a 42 − 9 = 33 mm; los dos brazos de 12 × 3 juntos:
        # I = 2·3·12³/12 = 864, c = 6 → σ = M·6/864 = 0,3·g·33·6/864 ≈ 0,674 MPa en el brazo de la rueda loca (el peso
        # de la tibia suma < 1 %)
        sigma = 0.3 * G * 33 * 6 / (2 * 3 * 12 ** 3 / 12)
        otro, brazo = en9
        self.assertAlmostEqual(otro["sigma_mpa"], sigma, delta=0.02 * sigma)
        # C6-A2: el brazo de la salida lleva solo el par de la junta (el del corte, mayor que el de la sección en s = 9):
        # σ = par·6/(3·12²)·1000
        cs = next(x for x in json.loads(f[PA.CARGAS])["cases"] if x["id"] == "hold_rodilla")
        [k] = [k for k in cs["cuts"] if "tibia" in k["between"] and k.get("joint")]
        par = abs(float(k["axis_moment_nm"]))
        self.assertGreater(par, 0.3 * G * 0.033)
        w = 6 / (3 * 12 ** 2) * 1000
        self.assertGreaterEqual(brazo["sigma_mpa"], par * w * 0.999)
        self.assertLess(brazo["sigma_mpa"], par * w * 1.05)
        for x in en9:
            self.assertAlmostEqual(x["t_nm"], 0.0, places=6)                  # sin torsión inventada

    def test_aleta_libre_se_descarta_y_no_falla(self):
        orig = R.tibia
        R.tibia = _tibia_con((12, 10, 6.5, 1, 24, 3), (6, 30, 6.5, 7, 4, 3))    # aleta x 12–13, y 10–34, y su puente
        try:
            f = C.sana()[0]
        finally:
            R.tibia = orig
        rec, salida = self.con(f, nombre="aleta")
        self.assertEqual(rec["code"], "holds_unverified", rec["message"])
        est = [x for x in C.estaciones(rec, salida) if x["part"] == "tibia" and 11 <= x["s_mm"] <= 29]
        self.assertTrue(est)
        for x in est:
            [d] = x["discarded_branches"]
            self.assertAlmostEqual(d["area_mm2"], 1 * 3, places=3)
            self.assertNotAlmostEqual(x["area_mm2"], 3.0, places=3)


class FueraDelEje(C.ConCarpeta):
    """3.7 (C5): la pieza en L no se calcula con secciones oblicuas; desde C12, con las perpendiculares al material."""

    def test_tibia_con_pata_lateral(self):
        orig = R.tibia
        R.tibia = _tibia_con((6, 28, -9.5, 34, 8, 3))                  # pata x 6–40, y 28–36, z −9,5…−6,5
        r = R.replace(PA.SANA, barra_hasta_y=36.0)
        c = PA.conjunto_sano(r)
        c["payloads"][0]["position_mm"] = [38.0, 32.0, -8.0]            # el pie en la punta de la pata
        try:
            f = C.sana(r=r, c=c)[0]
        finally:
            R.tibia = orig
        rec, salida = self.con(f, nombre="ele")
        # u va del corte (0, 0, −8) al pie (38, 32, −8): la pata (a lo largo de x) a acos(u·x) ≈ 40° de él
        u = np.array([38.0, 32.0, 0.0]) / np.hypot(38.0, 32.0)
        self.assertGreater(np.degrees(np.arccos(u[0])), 15.0)
        # la pata, lejos del codo, cortada de través: 8 × 3 mm = 24 mm²; al sesgo serían 24/cos 40° ≈ 31
        pata = [x for x in C.estaciones(rec, salida) if x["part"] == "tibia" and x["case"] == "stall_rodilla"
                and 14 < x["point_mm"][0] < 36 and x["stress_concentration"] is None]
        self.assertGreater(len(pata), 10)
        [caso] = [x for x in rec["data"]["cases"] if x["id"] == "stall_rodilla"]
        for x in pata:
            self.assertAlmostEqual(x["area_mm2"], 8 * 3, places=3)
            # el par que añade el bloqueo, entero, y el pie (0,1 kg) con su brazo hasta la punta, a lo sumo
            self.assertGreaterEqual(x["m_nm"], abs(caso["delta_nm"]) - 1e-6)
            self.assertLess(x["m_nm"], abs(caso["delta_nm"]) + 0.12 * G * (38 - x["point_mm"][0]) / 1000)
            sigma = 6000 * x["m_nm"] / (3 * 8 ** 2)                               # ≈ 15 MPa: más que los 9,75 del PLA
            self.assertAlmostEqual(x["sigma_mpa"], sigma, delta=0.01 * sigma)
        self.assertEqual(rec["code"], "section_does_not_hold", rec["message"])
        peor = min(rec["data"]["sections"], key=lambda x: x["safety_factor"] or 9)
        self.assertGreaterEqual(peor["point_mm"][0], 6.0 - 1e-6)                    # la pata nace en x = 6, en una esquina
        self.assertAlmostEqual(peor["u"][0], 1.0, places=3)


class Zonas(C.ConCarpeta):
    """3.9 (M8): cada fila de sección dice qué queda sin calcular. Hasta 0.3.0, de 0 a 8 mm: junto a los tornillos."""

    def test_la_tibia_se_calcula_tambien_junto_a_los_tornillos_del_plato(self):
        rec, salida = self.con(C.sana()[0], nombre="zones")
        filas = [x for x in rec["data"]["sections"] if x["part"] == "tibia"]
        self.assertTrue(filas)
        for x in filas:
            self.assertEqual(x["zone_not_calculated_mm"], [])
        self.assertEqual(rec["data"]["zones_not_calculated"], [])
        # el corte tibia–servo en s = 0 y sus tornillos a r = 6 del eje: del primero al último, y hasta el pie
        # (las secciones que van a lo largo de la pieza; las del puente que junta los dos brazos, de través, son otras)
        a_lo_largo = [x for x in C.estaciones(rec, salida) if x["part"] == "tibia" and x["u"][1] > 0.99]
        s = sorted({x["s_mm"] for x in a_lo_largo})
        self.assertLess(s[0], -5.9)
        self.assertLess(max(b - a for a, b in zip(s, s[1:])), 1.0 + 1e-6)
        # entre los tornillos no pasa el par entero: el primero mete su parte, y en el último ya ha entrado todo
        en = {x: max(abs(e["axis_moment_nm"]) for e in a_lo_largo if e["case"] == "stall_rodilla" and e["s_mm"] == x)
              for x in s}
        self.assertLess(max(v for x, v in en.items() if x < -2), 0.15)
        self.assertGreater(min(v for x, v in en.items() if 6.1 < x <= 42.0), 0.47)
        self.assertGreater(s[-1], 43.5)                               # y pasa del pie (42): su ojo se mira hasta que se cierra


if __name__ == "__main__":
    unittest.main()


class SinCamino(C.ConCarpeta):
    """C12 (D-173): donde nada de lo que hay une las cargas no se calcula, y entonces no hay coeficiente."""

    def test_un_trozo_que_ninguna_rama_cruza_es_una_zona_sin_calcular(self):
        from talos_trabajadores.aguanta import operacion as O, ramales as RA
        de_verdad, rectos, codos = O._ramas_que_llevan, RA.trozos_rectos, RA.codos

        def rota(geo, *a):
            return [[x and not 20 < s < 25 for x in ok] for (s, _), ok in zip(geo, de_verdad(geo, *a))]

        def fuera(cortes):
            return [x for x in cortes if not 18.5 < x.plano[0][1] < 26.5]
        # lo que no corta el tramo lo corta el camino de la carga: se quitan los dos, y lo tiene que ver cobertura.py
        with unittest.mock.patch.object(O, "_ramas_que_llevan", rota), \
                unittest.mock.patch.object(RA, "trozos_rectos", lambda *a: ([], [])), \
                unittest.mock.patch.object(RA, "codos", lambda *a: fuera(codos(*a))):
            rec = self.con(C.sana()[0], nombre="sin_camino")[0]
        self.assertEqual(rec["code"], "zone_not_calculated", rec["message"])
        zonas = rec["data"]["zones_not_calculated"]
        self.assertEqual({z["part"] for z in zonas}, {"tibia"})
        # una por cada punto de carga que deja de estar mirado: el pie, por el brazo del plato, y la rueda loca, por el otro
        for z, entra in zip(zonas, ("load pie", "(idler)")):
            self.assertIn(entra, z["reason"])
            self.assertTrue(20 < z["from_mm"] < 23 and 22.5 < z["to_mm"] < 25, z)
        self.assertEqual(len(zonas), 2)
        self.assertIsNone(rec["data"]["min_safety_factor"])
        self.assertGreater(rec["data"]["calculated_only"]["safety_factor"], 1)


class ParDeLaJuntaEnHorquilla(C.ConCarpeta):
    """C6-A2: en una horquilla, el par de la junta va entero por el brazo de la salida (por la rueda loca no pasa par),
    también cuando el corte de la salida queda al otro lado de la estación."""

    def test_el_brazo_de_la_salida_lleva_el_par_de_la_junta_en_sostener_y_en_bloqueo(self):
        f = C.sana()[0]
        cargas = json.loads(f[PA.CARGAS])
        visto, de_verdad = set(), CB.de_las_dudas

        def espia(ctx, pid, caso, filas):
            visto.update((pid, caso.id, x["doubt_about"]) for x in filas if x.get("doubt_mpa", 0.0) > 0)
            return de_verdad(ctx, pid, caso, filas)
        with unittest.mock.patch.object(CB, "de_las_dudas", espia):
            rec, salida = self.con(f, nombre="par_junta")
        # y lo que el reparto entre los dos brazos no ve llega a quien decide las zonas
        self.assertLessEqual({("tibia", c, "fork") for c in ("hold_rodilla", "stall_rodilla")}, visto)
        self.assertTrue(any("is put entirely on the arm of the output" in x for x in rec["scope"]["does_not_cover"]))
        est = [x for x in C.estaciones(rec, salida) if x["part"] == "tibia" and abs(x["s_mm"] - 9.0) < 1e-6]
        # brazo de 12 × 3 flexado por el par a lo largo del eje de la junta (3 mm en la dirección del eje):
        # σ = M·c/I = M·1000·6/(3·12³/12) = M·6/(3·12²)·1000 MPa
        w = 6 / (3 * 12 ** 2) * 1000
        for caso, par in (("hold_rodilla", None), ("stall_rodilla", 0.52)):
            if par is None:
                c = next(x for x in cargas["cases"] if x["id"] == caso)
                [k] = [k for k in c["cuts"] if "tibia" in k["between"] and k.get("joint")]
                par = abs(float(k["axis_moment_nm"]))           # ≈ 0,0419 N·m en la sana
            filas = sorted((x for x in est if x["case"] == caso), key=lambda x: x["sigma_mpa"])
            self.assertEqual(len(filas), 2, caso)
            otro, brazo = filas
            self.assertGreaterEqual(brazo["sigma_mpa"], par * w * 0.999, caso)
            self.assertLess(brazo["sigma_mpa"], par * w * 1.05, caso)   # ± lo poco de las otras componentes
            self.assertLess(otro["sigma_mpa"], 0.6 * par * w, caso)     # el otro brazo no lo lleva
