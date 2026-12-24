"""encaja 0.3.0 (encargo D1): la unión con hueco y las zonas que un componente necesita libres.

- `gap_mm` de cada unión: lo que el tornillo cierra a lo largo de su eje entre la pieza donde apoya la cabeza y donde
  rosca (sumando los huecos con las piezas de en medio, caso E); por encima de 0,05 mm, «a mirar» `connection_with_gap`.
- `zonas` de la ficha: no son material (ni choques, ni masa); `encaja` las mira montado (caso C) y en el barrido de
  cada junta, girando con su parte y con el paso que fija el arco (caso D). Una zona de fuente o medida invadida es
  `fails` `zone_invaded`; una con algún dato supuesto, «a mirar» `assumed_zone_invaded`.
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
    return [a["type"] for a in rec["data"]["to_review"]]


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
                   connections=[C.tornillo("t1", ["a", "c", "b"], "M2x8", (0, 0, za0 + 3), rosca_en="plastic")],
                   assembly_steps=[{"step": "poner_c", "moves": ["c"], "direction": [0, 0, -1], "travel_mm": 10},
                            {"step": "poner_a", "moves": ["a"], "direction": [0, 0, -1], "travel_mm": 10},
                            {"step": "screw", "moves": ["t1"], "direction": [0, 0, -1], "travel_mm": 10}])
    return c, {"parts/b.step": guia.val(), "parts/c.step": placa.val(), "parts/a.step": placa.val()}


def dos_placas(hueco: float) -> tuple:
    """dos_piezas con la placa de arriba levantada `hueco` mm (el tornillo, con ella)."""
    c, solidos = C.dos_piezas()
    c["parts"][1]["placement"]["position_mm"] = [0, 0, 3 + hueco]
    c["connections"][0]["position_mm"] = [0, 0, 6 + hueco]
    c["connections"][0]["screw"]["designation"] = "M2x10"
    return c, solidos


class Hueco(C.ConCarpeta):
    def test_caso_e_un_tornillo_que_atraviesa_a_y_c_y_rosca_en_b_suma_los_dos_huecos(self):
        rec = self.encaja(*tres_placas(0.1, 0.2))
        u = una(rec["data"]["connections"], connection="t1")
        self.assertAlmostEqual(u["gap_mm"], 0.3, places=6)
        mirar = una(rec["data"]["to_review"], type="connection_with_gap")
        self.assertEqual((mirar["connection"], mirar["parts"], mirar["gap_mm"]), ("t1", ["a", "c", "b"], 0.3))
        self.assertEqual(mirar["text"], "screw t1 closes a gap of 0.3 mm between a and b: tightening it bends the "
                                         "part; the command does not calculate that stress")
        self.assertTrue(u["clamped"])

    def test_solo_el_hueco_de_en_medio_tambien_cuenta(self):
        rec = self.encaja(*tres_placas(0.0, 0.2))
        self.assertAlmostEqual(una(rec["data"]["connections"], connection="t1")["gap_mm"], 0.2, places=6)

    def test_dos_placas_con_0_25_de_aire_quedan_a_mirar_por_el_hueco_y_atraviesa_sigue_contandolo(self):
        rec = self.encaja(*dos_placas(0.25))
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "fits_with_items_to_review"), rec["message"])
        u = una(rec["data"]["connections"], connection="t1")
        self.assertAlmostEqual(u["gap_mm"], 0.25, places=6)
        self.assertAlmostEqual(u["length"]["goes_through_mm"], 6.25, places=6)          # 3 + 0,25 + 3: no cambia
        self.assertTrue(u["clamped"])
        self.assertIn("connection_with_gap", tipos(rec))
        self.assertEqual(rec["thresholds"]["max_connection_gap_mm"]["value"], 0.05)
        self.assertEqual(rec["thresholds"]["max_connection_gap_mm"]["origin"], "tool_decision")
        self.assertTrue(any("closing a gap when tightening" in x for x in rec["scope"]["does_not_cover"]))

    def test_en_contacto_el_hueco_es_0_y_bajo_0_05_no_queda_a_mirar(self):
        rec = self.encaja(*C.dos_piezas())
        self.assertEqual(rec["code"], "fits", rec["message"])
        self.assertEqual(una(rec["data"]["connections"], connection="t1")["gap_mm"], 0)
        rec = self.encaja(*dos_placas(0.04), nombre="casi")
        self.assertAlmostEqual(una(rec["data"]["connections"], connection="t1")["gap_mm"], 0.04, places=6)
        self.assertNotIn("connection_with_gap", tipos(rec))


# ------------------------------------------------------------------------------------------------------------------
# Zonas
# ------------------------------------------------------------------------------------------------------------------
ZONA_C = {"id": "conector", "type": "connector", "component_part": "body",
          "shape": {"type": "box", "min": [5, -2, -6], "max": [10, 2, -2]},
          "purpose": "la clavija y su cable", "status": "source", "source": "hoja"}


def ficha_con_zonas(*zonas, **k) -> dict:
    f = C.ficha_bloque(**k)
    f["zones"] = [copy.deepcopy(z) for z in zonas]
    return f


def caso_c(x0: float, zona: dict = ZONA_C) -> tuple:
    """Un bloque comprado (x, y de −5 a 5; z de −10 a 0) con la zona `zona` (de serie, x 5..10, y −2..2, z −6..−2) y una
    placa (x de x0 a x0 + 4,5; y −2..2; z −6..−5) que entra en su sitio a lo largo de −X. Con x0 = 7,5, ocupa
    2,5 × 4 × 1 = 10 mm³ de la zona; con x0 = 10,5, queda a 0,5 mm."""
    c = C.conjunto([C.pieza("placa", (x0, -2, -6))], base="bloque",
                   components=[{"id": "bloque", "datasheet": "datasheets/bloque.json",
                                 "placement": {"position_mm": [0, 0, 0]}}],
                   assembly_steps=[{"step": "poner_placa", "moves": ["placa"], "direction": [-1, 0, 0], "travel_mm": 20}])
    placa = C.caja(x0, -2, -6, x0 + 4.5, 2, -5)
    return c, {"parts/placa.step": C.a_su_sistema(placa, (x0, -2, -6))}, {"datasheets/bloque.json": ficha_con_zonas(
        zona, estado="source")}


class ZonaMontada(C.ConCarpeta):
    def test_caso_c_una_placa_que_ocupa_10_mm3_de_una_zona_de_fuente_falla_zona_invadida(self):
        rec = self.encaja(*caso_c(7.5))
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "zone_invaded"), rec["message"])
        self.assertEqual(rec["message"], "placa takes up zone conector of bloque (la clavija y su cable): 10 mm³ as "
                                         "assembled.")
        self.assertIn("window", rec["what_would_work"])
        [z] = rec["data"]["zones"]
        self.assertEqual((z["component"], z["zone"], z["type"], z["invaded"]), ("bloque", "conector", "connector", True))
        [inv] = z["invasions"]
        self.assertEqual((inv["body"], inv["where"]), ("placa", "assembled"))
        self.assertAlmostEqual(inv["volume_mm3"], 10, places=4)
        self.assertEqual(z["min_air_gap_mm"], 0)
        self.assertEqual(rec["data"]["collisions"], [])            # una zona no es material

    def test_caso_c_la_misma_placa_a_0_5_mm_no_la_invade_y_dice_cuanto_le_sobra(self):
        rec = self.encaja(*caso_c(10.5))
        self.assertIn(rec["verdict"], ("passes", "to_review"), rec["message"])
        self.assertNotIn("zone", rec["message"])
        self.assertNotIn("assumed_zone_invaded", tipos(rec))
        [z] = rec["data"]["zones"]
        self.assertFalse(z["invaded"])
        self.assertEqual(z["invasions"], [])
        self.assertAlmostEqual(z["min_air_gap_mm"], 0.5, places=6)
        self.assertEqual((z["air_gap_against"], z["air_gap_joint"], z["air_gap_angle"]), ("placa", None, None))

    def test_una_zona_con_un_dato_supuesto_invadida_queda_a_mirar_con_su_nota(self):
        zona = {**ZONA_C, "status": "assumed", "note": "SUPUESTO: nadie ha medido la clavija"}
        del zona["source"]
        rec = self.encaja(*caso_c(7.5, zona))
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "fits_with_items_to_review"), rec["message"])
        mirar = una(rec["data"]["to_review"], type="assumed_zone_invaded")
        self.assertEqual((mirar["zone"], mirar["component"], mirar["body"], mirar["where"]),
                         ("conector", "bloque", "placa", "as assembled"))
        self.assertAlmostEqual(mirar["volume_mm3"], 10, places=4)
        self.assertIn("SUPUESTO: nadie ha medido la clavija", mirar["text"])
        self.assertTrue(mirar["text"].startswith("placa takes up zone conector of bloque (la clavija y su cable): 10 "
                                                  "mm³ as assembled"), mirar["text"])

    def test_una_zona_dentro_del_propio_componente_no_es_choque_ni_se_invade_con_el(self):
        zona = {**ZONA_C, "shape": {"type": "box", "min": [-4, -4, -9], "max": [4, 4, -1]}}
        rec = self.encaja(*caso_c(10.5, zona))
        [z] = rec["data"]["zones"]
        self.assertFalse(z["invaded"])
        self.assertEqual(rec["data"]["collisions"], [])

    def test_una_ficha_sin_zonas_da_zonas_vacias(self):
        c, solidos, _ = caso_c(10.5)
        rec = self.encaja(c, solidos, {"datasheets/bloque.json": C.ficha_bloque(estado="source")})
        self.assertEqual(rec["data"]["zones"], [])

    def test_una_zona_mal_escrita_es_ficha_invalida(self):
        malas = [({**ZONA_C, "type": "tuberia"}, "type"), ({**ZONA_C, "component_part": "tapa"}, "component_part"),
                 ({**ZONA_C, "shape": {"type": "box", "min": [5, -2, -6], "max": [4, 2, -2]}}, "min < max"),
                 ({**ZONA_C, "id": 3}, "id"), ({**ZONA_C, "status": "not_published"}, "status")]
        for i, (zona, palabra) in enumerate(malas):
            with self.subTest(palabra=palabra):
                c, solidos, fichas = caso_c(10.5, zona)
                rec = self.encaja(c, solidos, fichas, validar=False, nombre=f"mala{i}")
                self.assertEqual(rec["code"], "invalid_datasheet", rec["message"])
                self.assertIn("zones[0]", rec["message"])
                self.assertIn(palabra, rec["message"])
        zona = copy.deepcopy(ZONA_C)
        c, solidos, _ = caso_c(10.5)
        rec = self.encaja(c, solidos, {"datasheets/bloque.json": ficha_con_zonas(zona, zona, estado="source")},
                          validar=False, nombre="cyclic")
        self.assertEqual(rec["code"], "invalid_datasheet", rec["message"])
        self.assertIn("repeated", rec["message"])


# Caso D: la zona va con el componente, que gira (hijo de la junta); el poste, fijo, la corta solo entre dos ángulos
ZONA_D = {"id": "acceso", "type": "access", "component_part": "body",
          "shape": {"type": "box", "min": [40, -1, -6], "max": [45, 1, -4]},
          "purpose": "meter el destornillador", "status": "source", "source": "hoja"}
POSTE_ANGULO = 7.5                    # grados: centro del poste; la zona lo corta entre ≈ 5,4° y ≈ 9,6°


def caso_d() -> tuple:
    import math
    a = math.radians(POSTE_ANGULO)
    c = C.conjunto([C.pieza("poste")], base="poste",
                   components=[{"id": "modulo", "datasheet": "datasheets/modulo.json",
                                 "placement": {"position_mm": [0, 0, 0]}}],
                   joints=[{"id": "giro", "type": "revolute", "parent": "poste", "child": "modulo",
                            "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}, "limits_deg": [-30, 30]}],
                   assembly_steps=[{"step": "poner_modulo", "moves": ["modulo"], "direction": [0, 0, -1], "travel_mm": 20}])
    # el poste: x 41..43 (radial), 1 mm de ancho, z −8..−2, girado POSTE_ANGULO alrededor de Z
    poste = C.caja(41, -0.5, -8, 43, 0.5, -2).rotate((0, 0, 0), (0, 0, 1), POSTE_ANGULO)
    return c, {"parts/poste.step": poste.val()}, {"datasheets/modulo.json": ficha_con_zonas(ZONA_D, estado="source")}, a


class ZonaAlGirar(C.ConCarpeta):
    def test_caso_d_la_zona_que_gira_con_su_parte_se_invade_solo_entre_dos_angulos_y_sale_con_el_paso_del_arco(self):
        c, solidos, fichas, _ = caso_d()
        rec = self.encaja(c, solidos, fichas)
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "zone_invaded"), rec["message"])
        [b] = rec["data"]["sweep"]
        # el paso lo fija el arco de la punta de lo que gira, la zona incluida (r ≈ 45 mm → 1,2°): con el de 5° sin
        # ella, la invasión (≈ 5,4° a 9,6°, más estrecha que 5°) caería entre 5° y 10° y no se vería
        self.assertEqual(b["step_deg"], 1.2)
        self.assertGreater(b["max_radius_mm"], 45)
        [z] = rec["data"]["zones"]
        self.assertTrue(z["invaded"])
        [inv] = z["invasions"]
        self.assertEqual((inv["body"], inv["where"], inv["joint"], inv["angle"]), ("poste", "sweep", "giro", 6))
        [bz] = z["sweep"]
        self.assertEqual((bz["joint"], bz["first_positive"], bz["first_negative"]), ("giro", 6, None))
        self.assertEqual((bz["free_from_deg"], bz["free_to_deg"]), (-30, 4.8))
        self.assertTrue(rec["message"].startswith("poste takes up zone acceso of modulo (meter el destornillador): "),
                        rec["message"])
        self.assertTrue(rec["message"].endswith(" mm³ when turning giro to 6° (free from -30° to 4.8°)."), rec["message"])
        self.assertEqual(rec["data"]["collisions"], [])
        self.assertEqual((z["min_air_gap_mm"], z["air_gap_against"], z["air_gap_joint"], z["air_gap_angle"]), (0, "poste", "giro", 6))

    def test_caso_d_sin_el_poste_en_su_camino_queda_libre_y_el_aire_minimo_lleva_su_angulo(self):
        c, _, fichas, _ = caso_d()
        poste = C.caja(41, -0.5, -8, 43, 0.5, -7).rotate((0, 0, 0), (0, 0, 1), POSTE_ANGULO)    # por debajo de z −6
        rec = self.encaja(c, {"parts/poste.step": poste.val()}, fichas)
        [z] = rec["data"]["zones"]
        self.assertFalse(z["invaded"])
        self.assertAlmostEqual(z["min_air_gap_mm"], 1.0, places=6)          # de z −7 a z −6, en todo el giro
        self.assertEqual(z["air_gap_against"], "poste")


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
                # The table of the fields that a datasheet can have does name them.
                text = re.sub(r"(?ms)^FIELDS = \{.*?^\}", "", ruta.read_text(encoding="utf-8"))
                self.assertIsNone(re.search(r"[\"']zones[\"']", text), ruta)


if __name__ == "__main__":
    unittest.main()
