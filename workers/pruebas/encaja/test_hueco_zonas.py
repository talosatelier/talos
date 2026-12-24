"""encaja 0.3.0 (encargo D1): la unión con hueco y las zonas que un componente necesita libres.

- `hueco_mm` de cada unión: lo que el tornillo cierra a lo largo de su eje entre la pieza donde apoya la cabeza y donde
  rosca (sumando los huecos con las piezas de en medio, caso E); por encima de 0,05 mm, «a mirar» `union_con_hueco`.
- `zonas` de la ficha: no son material (ni choques, ni masa); `encaja` las mira montado (caso C) y en el barrido de
  cada junta, girando con su parte y con el paso que fija el arco (caso D). Una zona de fuente o medida invadida es
  `falla` `zona_invadida`; una con algún dato supuesto, «a mirar» `zona_supuesta_invadida`.
Cada recibo, validado contra contracts/."""

from __future__ import annotations

import copy
import re
import unittest
from pathlib import Path

from . import _comun as C


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


def tipos(rec: dict) -> list:
    return [a["tipo"] for a in rec["datos"]["a_mirar"]]


# ------------------------------------------------------------------------------------------------------------------
# Huecos
# ------------------------------------------------------------------------------------------------------------------
def tres_placas(hueco_ac: float, hueco_cb: float) -> tuple:
    """A arriba, C en medio y B abajo (20 × 20 × 3 cada una), con `hueco_ac` de aire entre A y C y `hueco_cb` entre C
    y B; un M2x8 entra por A, atraviesa C y rosca en el plástico de B (une [A, C, B])."""
    zc0 = 3 + hueco_cb
    za0 = zc0 + 3 + hueco_ac
    placa = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO)
    guia = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], 1.6)
    c = C.conjunto([C.pieza("b"), C.pieza("c", (0, 0, zc0)), C.pieza("a", (0, 0, za0))], base="b",
                   uniones=[C.tornillo("t1", ["a", "c", "b"], "M2x8", (0, 0, za0 + 3), rosca_en="plastico")],
                   montaje=[{"paso": "poner_c", "mueve": ["c"], "direccion": [0, 0, -1], "recorrido_mm": 10},
                            {"paso": "poner_a", "mueve": ["a"], "direccion": [0, 0, -1], "recorrido_mm": 10},
                            {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 10}])
    return c, {"piezas/b.step": guia.val(), "piezas/c.step": placa.val(), "piezas/a.step": placa.val()}


def dos_placas(hueco: float) -> tuple:
    """dos_piezas con la placa de arriba levantada `hueco` mm (el tornillo, con ella)."""
    c, solidos = C.dos_piezas()
    c["piezas"][1]["colocacion"]["posicion_mm"] = [0, 0, 3 + hueco]
    c["uniones"][0]["posicion_mm"] = [0, 0, 6 + hueco]
    c["uniones"][0]["tornillo"]["designacion"] = "M2x10"
    return c, solidos


class Hueco(C.ConCarpeta):
    def test_caso_e_un_tornillo_que_atraviesa_a_y_c_y_rosca_en_b_suma_los_dos_huecos(self):
        rec = self.encaja(*tres_placas(0.1, 0.2))
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertAlmostEqual(u["hueco_mm"], 0.3, places=6)
        mirar = una(rec["datos"]["a_mirar"], tipo="union_con_hueco")
        self.assertEqual((mirar["union"], mirar["piezas"], mirar["hueco_mm"]), ("t1", ["a", "c", "b"], 0.3))
        self.assertEqual(mirar["texto"], "screw t1 closes a gap of 0.3 mm between a and b: tightening it bends the "
                                         "part; the command does not calculate that stress")
        self.assertTrue(u["sujeta"])

    def test_solo_el_hueco_de_en_medio_tambien_cuenta(self):
        rec = self.encaja(*tres_placas(0.0, 0.2))
        self.assertAlmostEqual(una(rec["datos"]["uniones"], union="t1")["hueco_mm"], 0.2, places=6)

    def test_dos_placas_con_0_25_de_aire_quedan_a_mirar_por_el_hueco_y_atraviesa_sigue_contandolo(self):
        rec = self.encaja(*dos_placas(0.25))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "encaja_con_a_mirar"), rec["mensaje"])
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertAlmostEqual(u["hueco_mm"], 0.25, places=6)
        self.assertAlmostEqual(u["largo"]["atraviesa_mm"], 6.25, places=6)          # 3 + 0,25 + 3: no cambia
        self.assertTrue(u["sujeta"])
        self.assertIn("union_con_hueco", tipos(rec))
        self.assertEqual(rec["umbrales"]["hueco_union_max_mm"]["valor"], 0.05)
        self.assertEqual(rec["umbrales"]["hueco_union_max_mm"]["origen"], "decision_herramienta")
        self.assertTrue(any("closing a gap when tightening" in x for x in rec["alcance"]["no_cubre"]))

    def test_en_contacto_el_hueco_es_0_y_bajo_0_05_no_queda_a_mirar(self):
        rec = self.encaja(*C.dos_piezas())
        self.assertEqual(rec["codigo"], "encaja", rec["mensaje"])
        self.assertEqual(una(rec["datos"]["uniones"], union="t1")["hueco_mm"], 0)
        rec = self.encaja(*dos_placas(0.04), nombre="casi")
        self.assertAlmostEqual(una(rec["datos"]["uniones"], union="t1")["hueco_mm"], 0.04, places=6)
        self.assertNotIn("union_con_hueco", tipos(rec))


# ------------------------------------------------------------------------------------------------------------------
# Zonas
# ------------------------------------------------------------------------------------------------------------------
ZONA_C = {"id": "conector", "tipo": "conector", "parte": "cuerpo",
          "forma": {"tipo": "caja", "min": [5, -2, -6], "max": [10, 2, -2]},
          "para": "la clavija y su cable", "estado": "fuente", "fuente": "hoja"}


def ficha_con_zonas(*zonas, **k) -> dict:
    f = C.ficha_bloque(**k)
    f["zonas"] = [copy.deepcopy(z) for z in zonas]
    return f


def caso_c(x0: float, zona: dict = ZONA_C) -> tuple:
    """Un bloque comprado (x, y de −5 a 5; z de −10 a 0) con la zona `zona` (de serie, x 5..10, y −2..2, z −6..−2) y una
    placa (x de x0 a x0 + 4,5; y −2..2; z −6..−5) que entra en su sitio a lo largo de −X. Con x0 = 7,5, ocupa
    2,5 × 4 × 1 = 10 mm³ de la zona; con x0 = 10,5, queda a 0,5 mm."""
    c = C.conjunto([C.pieza("placa", (x0, -2, -6))], base="bloque",
                   componentes=[{"id": "bloque", "ficha": "fichas/bloque.json",
                                 "colocacion": {"posicion_mm": [0, 0, 0]}}],
                   montaje=[{"paso": "poner_placa", "mueve": ["placa"], "direccion": [-1, 0, 0], "recorrido_mm": 20}])
    placa = C.caja(x0, -2, -6, x0 + 4.5, 2, -5)
    return c, {"piezas/placa.step": C.a_su_sistema(placa, (x0, -2, -6))}, {"fichas/bloque.json": ficha_con_zonas(
        zona, estado="fuente")}


class ZonaMontada(C.ConCarpeta):
    def test_caso_c_una_placa_que_ocupa_10_mm3_de_una_zona_de_fuente_falla_zona_invadida(self):
        rec = self.encaja(*caso_c(7.5))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "zona_invadida"), rec["mensaje"])
        self.assertEqual(rec["mensaje"], "placa takes up zone conector of bloque (la clavija y su cable): 10 mm³ as "
                                         "assembled.")
        self.assertIn("window", rec["que_si_funcionaria"])
        [z] = rec["datos"]["zonas"]
        self.assertEqual((z["componente"], z["zona"], z["tipo"], z["invadida"]), ("bloque", "conector", "conector", True))
        [inv] = z["invasiones"]
        self.assertEqual((inv["cuerpo"], inv["donde"]), ("placa", "montado"))
        self.assertAlmostEqual(inv["volumen_mm3"], 10, places=4)
        self.assertEqual(z["aire_min_mm"], 0)
        self.assertEqual(rec["datos"]["choques"], [])            # una zona no es material

    def test_caso_c_la_misma_placa_a_0_5_mm_no_la_invade_y_dice_cuanto_le_sobra(self):
        rec = self.encaja(*caso_c(10.5))
        self.assertIn(rec["veredicto"], ("pasa", "a_mirar"), rec["mensaje"])
        self.assertNotIn("zone", rec["mensaje"])
        self.assertNotIn("zona_supuesta_invadida", tipos(rec))
        [z] = rec["datos"]["zonas"]
        self.assertFalse(z["invadida"])
        self.assertEqual(z["invasiones"], [])
        self.assertAlmostEqual(z["aire_min_mm"], 0.5, places=6)
        self.assertEqual((z["aire_contra"], z["aire_junta"], z["aire_angulo"]), ("placa", None, None))

    def test_una_zona_con_un_dato_supuesto_invadida_queda_a_mirar_con_su_nota(self):
        zona = {**ZONA_C, "estado": "supuesto", "nota": "SUPUESTO: nadie ha medido la clavija"}
        del zona["fuente"]
        rec = self.encaja(*caso_c(7.5, zona))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "encaja_con_a_mirar"), rec["mensaje"])
        mirar = una(rec["datos"]["a_mirar"], tipo="zona_supuesta_invadida")
        self.assertEqual((mirar["zona"], mirar["componente"], mirar["cuerpo"], mirar["donde"]),
                         ("conector", "bloque", "placa", "as assembled"))
        self.assertAlmostEqual(mirar["volumen_mm3"], 10, places=4)
        self.assertIn("SUPUESTO: nadie ha medido la clavija", mirar["texto"])
        self.assertTrue(mirar["texto"].startswith("placa takes up zone conector of bloque (la clavija y su cable): 10 "
                                                  "mm³ as assembled"), mirar["texto"])

    def test_una_zona_dentro_del_propio_componente_no_es_choque_ni_se_invade_con_el(self):
        zona = {**ZONA_C, "forma": {"tipo": "caja", "min": [-4, -4, -9], "max": [4, 4, -1]}}
        rec = self.encaja(*caso_c(10.5, zona))
        [z] = rec["datos"]["zonas"]
        self.assertFalse(z["invadida"])
        self.assertEqual(rec["datos"]["choques"], [])

    def test_una_ficha_sin_zonas_da_zonas_vacias(self):
        c, solidos, _ = caso_c(10.5)
        rec = self.encaja(c, solidos, {"fichas/bloque.json": C.ficha_bloque(estado="fuente")})
        self.assertEqual(rec["datos"]["zonas"], [])

    def test_una_zona_mal_escrita_es_ficha_invalida(self):
        malas = [({**ZONA_C, "tipo": "tuberia"}, "tipo"), ({**ZONA_C, "parte": "tapa"}, "parte"),
                 ({**ZONA_C, "forma": {"tipo": "caja", "min": [5, -2, -6], "max": [4, 2, -2]}}, "min < max"),
                 ({**ZONA_C, "id": 3}, "id"), ({**ZONA_C, "estado": "no_publicado"}, "estado")]
        for i, (zona, palabra) in enumerate(malas):
            with self.subTest(palabra=palabra):
                c, solidos, fichas = caso_c(10.5, zona)
                rec = self.encaja(c, solidos, fichas, validar=False, nombre=f"mala{i}")
                self.assertEqual(rec["codigo"], "ficha_invalida", rec["mensaje"])
                self.assertIn("zonas[0]", rec["mensaje"])
                self.assertIn(palabra, rec["mensaje"])
        zona = copy.deepcopy(ZONA_C)
        c, solidos, _ = caso_c(10.5)
        rec = self.encaja(c, solidos, {"fichas/bloque.json": ficha_con_zonas(zona, zona, estado="fuente")},
                          validar=False, nombre="repetida")
        self.assertEqual(rec["codigo"], "ficha_invalida", rec["mensaje"])
        self.assertIn("repeated", rec["mensaje"])


# Caso D: la zona va con el componente, que gira (hijo de la junta); el poste, fijo, la corta solo entre dos ángulos
ZONA_D = {"id": "acceso", "tipo": "acceso", "parte": "cuerpo",
          "forma": {"tipo": "caja", "min": [40, -1, -6], "max": [45, 1, -4]},
          "para": "meter el destornillador", "estado": "fuente", "fuente": "hoja"}
POSTE_ANGULO = 7.5                    # grados: centro del poste; la zona lo corta entre ≈ 5,4° y ≈ 9,6°


def caso_d() -> tuple:
    import math
    a = math.radians(POSTE_ANGULO)
    c = C.conjunto([C.pieza("poste")], base="poste",
                   componentes=[{"id": "modulo", "ficha": "fichas/modulo.json",
                                 "colocacion": {"posicion_mm": [0, 0, 0]}}],
                   juntas=[{"id": "giro", "tipo": "giro", "padre": "poste", "hijo": "modulo",
                            "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}, "limites_grados": [-30, 30]}],
                   montaje=[{"paso": "poner_modulo", "mueve": ["modulo"], "direccion": [0, 0, -1], "recorrido_mm": 20}])
    # el poste: x 41..43 (radial), 1 mm de ancho, z −8..−2, girado POSTE_ANGULO alrededor de Z
    poste = C.caja(41, -0.5, -8, 43, 0.5, -2).rotate((0, 0, 0), (0, 0, 1), POSTE_ANGULO)
    return c, {"piezas/poste.step": poste.val()}, {"fichas/modulo.json": ficha_con_zonas(ZONA_D, estado="fuente")}, a


class ZonaAlGirar(C.ConCarpeta):
    def test_caso_d_la_zona_que_gira_con_su_parte_se_invade_solo_entre_dos_angulos_y_sale_con_el_paso_del_arco(self):
        c, solidos, fichas, _ = caso_d()
        rec = self.encaja(c, solidos, fichas)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "zona_invadida"), rec["mensaje"])
        [b] = rec["datos"]["barrido"]
        # el paso lo fija el arco de la punta de lo que gira, la zona incluida (r ≈ 45 mm → 1,2°): con el de 5° sin
        # ella, la invasión (≈ 5,4° a 9,6°, más estrecha que 5°) caería entre 5° y 10° y no se vería
        self.assertEqual(b["paso_grados"], 1.2)
        self.assertGreater(b["radio_max_mm"], 45)
        [z] = rec["datos"]["zonas"]
        self.assertTrue(z["invadida"])
        [inv] = z["invasiones"]
        self.assertEqual((inv["cuerpo"], inv["donde"], inv["junta"], inv["angulo"]), ("poste", "barrido", "giro", 6))
        [bz] = z["barrido"]
        self.assertEqual((bz["junta"], bz["primera_positiva"], bz["primera_negativa"]), ("giro", 6, None))
        self.assertEqual((bz["libre_desde_grados"], bz["libre_hasta_grados"]), (-30, 4.8))
        self.assertTrue(rec["mensaje"].startswith("poste takes up zone acceso of modulo (meter el destornillador): "),
                        rec["mensaje"])
        self.assertTrue(rec["mensaje"].endswith(" mm³ when turning giro to 6° (free from -30° to 4.8°)."), rec["mensaje"])
        self.assertEqual(rec["datos"]["choques"], [])
        self.assertEqual((z["aire_min_mm"], z["aire_contra"], z["aire_junta"], z["aire_angulo"]), (0, "poste", "giro", 6))

    def test_caso_d_sin_el_poste_en_su_camino_queda_libre_y_el_aire_minimo_lleva_su_angulo(self):
        c, _, fichas, _ = caso_d()
        poste = C.caja(41, -0.5, -8, 43, 0.5, -7).rotate((0, 0, 0), (0, 0, 1), POSTE_ANGULO)    # por debajo de z −6
        rec = self.encaja(c, {"piezas/poste.step": poste.val()}, fichas)
        [z] = rec["datos"]["zonas"]
        self.assertFalse(z["invadida"])
        self.assertAlmostEqual(z["aire_min_mm"], 1.0, places=6)          # de z −7 a z −6, en todo el giro
        self.assertEqual(z["aire_contra"], "poste")


# ------------------------------------------------------------------------------------------------------------------
# Lo que una zona no es
# ------------------------------------------------------------------------------------------------------------------
class ZonaNoEsMaterial(unittest.TestCase):
    def test_las_zonas_no_cambian_el_solido_del_componente(self):
        from talos_trabajadores.comun.ficha import solidos_de_ficha
        from talos_trabajadores.encaja.geometria import volumen
        sin = {p: volumen(s) for p, s in solidos_de_ficha(C.ficha_bloque()).items()}
        con = {p: volumen(s) for p, s in solidos_de_ficha(ficha_con_zonas(ZONA_C)).items()}
        self.assertEqual(sin, con)

    def test_ni_simula_ni_aguanta_ni_la_ficha_comun_leen_zonas(self):
        paquete = Path(C.encaja.__code__.co_filename).resolve().parents[1]
        for ruta in [*sorted((paquete / "simula").glob("*.py")), *sorted((paquete / "aguanta").glob("*.py")),
                     paquete / "comun" / "ficha.py"]:
            with self.subTest(ruta=ruta.name):
                self.assertIsNone(re.search(r"[\"']zonas[\"']", ruta.read_text(encoding="utf-8")), ruta)


if __name__ == "__main__":
    unittest.main()
