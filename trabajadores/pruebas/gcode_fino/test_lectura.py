"""Lectura del G-code con un G-code corto escrito a mano: cabecera, capas, tramos (rectas, arcos, coordenadas
relativas) y etiquetas de objeto."""

from __future__ import annotations

import math
import unittest

from talos_trabajadores.gcode_fino import NoEvaluable
from talos_trabajadores.gcode_fino import lectura as L

from . import _comun as C


class Cabecera(unittest.TestCase):
    def test_lee_las_claves_del_bloque_el_numero_de_capas_y_el_laminador(self):
        cab = L.cabecera(C.gcode([[], []], {"line_width": "0.45"}))
        self.assertEqual(cab["line_width"], "0.45")
        self.assertEqual(cab["_total_layer_number"], "2")
        self.assertEqual(cab["_laminador"], "BambuStudio 02.08.02.61")

    def test_un_valor_en_porcentaje_va_en_mm_de_la_boquilla_y_nil_o_vacio_es_none(self):
        cab = {"a": "85%", "b": "nil", "c": "", "d": "0.42,0.45", "e": "xx"}
        self.assertAlmostEqual(L._mm(cab, "a", 0.4), 0.34)
        self.assertIsNone(L._mm(cab, "a", None))
        self.assertIsNone(L._mm(cab, "b", 0.4))
        self.assertIsNone(L._mm(cab, "c", 0.4))
        self.assertEqual(L._mm(cab, "d", 0.4), 0.42)
        self.assertIsNone(L._mm(cab, "e", 0.4))
        self.assertIsNone(L._mm(cab, "no_esta", 0.4))

    def test_extruder_offset_es_x_e_y_en_mm_y_sin_la_clave_es_none(self):
        self.assertEqual(L.desplazamiento_extrusor({"extruder_offset": "0x2"}), (0.0, 2.0))
        self.assertEqual(L.desplazamiento_extrusor({"extruder_offset": "-1.5x0.25, -1.5x0.25"}), (-1.5, 0.25))
        for cab in ({}, {"extruder_offset": "nil"}, {"extruder_offset": " "}):
            self.assertIsNone(L.desplazamiento_extrusor(cab), cab)

    def test_extruder_offset_distinto_por_extrusor_o_ilegible_es_no_evaluable(self):
        with self.assertRaisesRegex(NoEvaluable, "different extruder_offset"):
            L.desplazamiento_extrusor({"extruder_offset": "0x0,0x2"})
        for v in ("0x2x3", "dos", "0;2"):
            with self.assertRaisesRegex(NoEvaluable, "unreadable extruder_offset"):
                L.desplazamiento_extrusor({"extruder_offset": v})


class Capas(unittest.TestCase):
    def test_cada_change_layer_da_una_capa_con_z_alto_y_plano_medio(self):
        g = C.gcode([[], [], []])
        capas = L.leer_capas(g, L.cabecera(g))
        self.assertEqual([c["n"] for c in capas], [1, 2, 3])
        self.assertEqual([c["z"] for c in capas], [0.2, 0.4, 0.6])
        self.assertAlmostEqual(capas[1]["zmid"], 0.3)

    def test_sin_change_layer_o_con_dos_capas_a_la_misma_z_es_no_evaluable(self):
        with self.assertRaisesRegex(NoEvaluable, "CHANGE_LAYER"):
            L.leer_capas("; nada\n", {})
        g = C.gcode([[], []], alto=0.0001)
        with self.assertRaisesRegex(NoEvaluable, "same “; Z_HEIGHT:”"):
            L.leer_capas(g, {})


def _capas(zs: list) -> list:
    """Capas como las da leer_capas: LAYER_HEIGHT = z menos la z de la capa anterior del G-code (sea de lo que sea)."""
    out, z0 = [], 0.0
    for n, z in enumerate(zs, 1):
        out.append({"n": n, "z": round(z, 3), "h": round(z - z0, 6), "zmid": z - (z - z0) / 2})
        z0 = z
    return out


PIEZA = {"Outer wall", "Inner wall", "Sparse infill"}


def _altos(cps: list, tipos: dict, pieza: float = 0.2, **otros) -> dict:
    """{z: {tipo: alto}} como los da `altos_por_capa` de un G-code de Bambu Studio 02.08.02.61: la pieza con su alto de
    capa (`pieza`) y el soporte con el de la cabecera de su capa; `otros` = {"z_<z sin punto>": {tipo: alto}} cambia
    una capa."""
    out = {c["z"]: {t: (c["h"] if t in {"Support", "Support interface"} else pieza) for t in tipos.get(c["z"], ())}
           for c in cps}
    for k, v in otros.items():
        out[float(k[2:].replace("_", "."))].update(v)
    return out


class CapasDePieza(unittest.TestCase):
    """C7 (B14): las capas del G-code que no son de la pieza (balsa, capas de solo soporte) no se comparan con el CAD,
    y las de la pieza se miden en el sistema del CAD (z = 0 en el suelo de la pieza). Formas de Bambu Studio
    02.08.02.61 medidas el 29-11-2026 con el proyecto neutro."""

    def test_sin_balsa_ni_soporte_las_capas_quedan_igual(self):
        cps = _capas([0.2, 0.4, 0.6])
        out, info = L.capas_de_pieza(cps, {0.2: PIEZA, 0.4: PIEZA, 0.6: PIEZA}, {"raft_layers": "0"})
        self.assertEqual(out, cps)
        self.assertEqual(info, {"balsa": [], "solo_soporte": [], "suelo_pieza_gcode_mm": 0.0})

    def test_capas_de_solo_soporte_entre_las_de_la_pieza_se_quitan_y_la_siguiente_mide_desde_la_de_pieza(self):
        # soporte normal con independent_support_layer_height = 1: 0,47 solo soporte; la de 0,6 traía LAYER_HEIGHT 0,13
        cps = _capas([0.2, 0.4, 0.470588, 0.6, 0.8])
        tipos = {0.2: PIEZA | {"Support"}, 0.4: PIEZA, 0.471: {"Support"}, 0.6: PIEZA, 0.8: PIEZA}
        out, info = L.capas_de_pieza(cps, tipos, {"raft_layers": "0", "layer_height": "0.2"}, _altos(cps, tipos))
        self.assertEqual([c["n"] for c in out], [1, 2, 4, 5])
        self.assertEqual(info["solo_soporte"], [3])
        c4 = out[2]
        self.assertAlmostEqual(c4["h"], 0.2)
        self.assertAlmostEqual(c4["zmid"], 0.5)
        self.assertEqual((c4["z"], c4["z_gcode"]), (0.6, 0.6))
        self.assertEqual(out[0], cps[0])                     # las de antes de la quitada no cambian

    def test_con_balsa_la_pieza_baja_a_z_0_y_la_balsa_y_el_soporte_de_debajo_se_quitan(self):
        # raft_layers 3 y soporte normal: balsa 0,2 / 0,5 / 0,8 con una de solo soporte en medio (0,774) y otra encima
        # (1,047); la pieza empieza en 1,1 con layer_height 0,2 → su suelo está en 0,9 = 0,8 + raft_contact_distance
        cps = _capas([0.2, 0.5, 0.773684, 0.8, 1.04737, 1.1, 1.3])
        tipos = {0.2: {"Support"}, 0.5: {"Support", "Support interface"}, 0.774: {"Support"},
                 0.8: {"Support interface"}, 1.047: {"Support"}, 1.1: PIEZA, 1.3: PIEZA | {"Support"}}
        cab = {"raft_layers": "3", "raft_contact_distance": "0.1", "layer_height": "0.2"}
        # dentro de la balsa, la de 0,8 extruye con 0,3 (desde la de 0,5) y la de soporte de 0,774 con 0,274
        out, info = L.capas_de_pieza(cps, tipos, cab, _altos(cps, tipos, z_0_8={"Support interface": 0.3}))
        self.assertEqual([c["n"] for c in out], [6, 7])
        self.assertEqual(info, {"balsa": [1, 2, 3, 4, 5], "solo_soporte": [], "suelo_pieza_gcode_mm": 0.9})
        self.assertEqual([(c["z"], c["z_gcode"]) for c in out], [(0.2, 1.1), (0.4, 1.3)])
        self.assertAlmostEqual(out[0]["h"], 0.2)
        self.assertAlmostEqual(out[0]["zmid"], 0.1)
        self.assertAlmostEqual(out[1]["zmid"], 0.3)

    def test_balsa_con_otra_distancia_y_otra_primera_capa(self):
        for zs, contacto, suelo in (([0.2, 0.5, 0.95, 1.15], "0.25", 0.75), ([0.3, 0.6, 0.9, 1.2, 1.4], "0.1", 1.0)):
            cps = _capas(zs)
            n_balsa = len(zs) - (2 if len(zs) == 4 else 2)
            tipos = {round(z, 3): ({"Support"} if i < n_balsa else PIEZA) for i, z in enumerate(zs)}
            out, info = L.capas_de_pieza(cps, tipos, {"raft_layers": str(n_balsa), "raft_contact_distance": contacto,
                                                       "layer_height": "0.2"}, _altos(cps, tipos))
            self.assertEqual(info["suelo_pieza_gcode_mm"], suelo)
            self.assertAlmostEqual(out[0]["z"], 0.2)
            self.assertAlmostEqual(out[0]["zmid"], 0.1)

    def test_balsa_cuyo_suelo_no_cuadra_con_ninguna_capa_de_balsa_es_no_evaluable(self):
        cps = _capas([0.2, 0.5, 0.8, 1.15])
        tipos = {0.2: {"Support"}, 0.5: {"Support"}, 0.8: {"Support"}, 1.15: PIEZA}
        with self.assertRaisesRegex(NoEvaluable, "raft"):
            L.capas_de_pieza(cps, tipos, {"raft_layers": "3", "raft_contact_distance": "0.1", "layer_height": "0.2"})

    def test_balsa_sin_raft_contact_distance_o_ilegible_es_no_evaluable(self):
        cps = _capas([0.2, 0.5, 0.8, 1.1])
        tipos = {0.2: {"Support"}, 0.5: {"Support"}, 0.8: {"Support"}, 1.1: PIEZA}
        for cab in ({"raft_layers": "3", "layer_height": "0.2"}, {"raft_layers": "x"},
                    {"raft_layers": "3", "raft_contact_distance": "0.1"}):
            with self.assertRaises(NoEvaluable, msg=cab):
                L.capas_de_pieza(cps, tipos, cab)

    def test_sin_balsa_una_capa_de_solo_soporte_debajo_de_la_pieza_no_se_quita(self):
        # la pieza tiene que apoyar en z = 0: sin balsa no se inventa un suelo; esa capa se mira como antes
        cps = _capas([0.2, 0.4])
        out, info = L.capas_de_pieza(cps, {0.2: {"Support"}, 0.4: PIEZA}, {"raft_layers": "0"})
        self.assertEqual(out, cps)
        self.assertEqual(info["solo_soporte"], [])

    def test_una_capa_vacia_o_con_algo_que_no_es_soporte_no_se_quita(self):
        cps = _capas([0.2, 0.4, 0.6, 0.8])
        tipos = {0.2: PIEZA, 0.6: {"Custom"}, 0.8: PIEZA}            # 0,4 sin extrusión; 0,6 solo Custom
        out, info = L.capas_de_pieza(cps, tipos, {"raft_layers": "0"})
        self.assertEqual(out, cps)

    def test_sin_ninguna_capa_de_pieza_las_capas_quedan_igual(self):
        cps = _capas([0.2, 0.4])
        out, info = L.capas_de_pieza(cps, {0.2: {"Support"}, 0.4: {"Support"}}, {"raft_layers": "0"})
        self.assertEqual(out, cps)

    def test_tras_un_hueco_de_solo_soporte_la_capa_de_pieza_mide_el_alto_con_que_se_extruye(self):
        # C7-R S12: bloque hasta z 2, soporte de 2 a 4,8, placa desde 5,2; la cabecera de la de 5,2 dice 0,4 (desde el
        # soporte) y antes salía con alto 3,2 (desde la pieza de z 2) y plano medio 3,6, fuera de todo el CAD
        zs = [1.8, 2.0, 2.4, 2.8, 3.2, 3.6, 4.0, 4.4, 4.8, 5.2, 5.4]
        cps = _capas(zs)
        tipos = {round(z, 3): ({"Support"} if 2.0 < z < 5.0 else PIEZA) for z in zs}
        tipos[5.2] = {"Overhang wall", "Bridge"}
        altos = _altos(cps, tipos, z_5_2={"Bridge": 0.4})
        out, info = L.capas_de_pieza(cps, tipos, {"raft_layers": "0", "layer_height": "0.2"}, altos)
        self.assertEqual(info["solo_soporte"], [3, 4, 5, 6, 7, 8, 9])
        c = next(c for c in out if c.get("z_gcode") == 5.2)
        self.assertEqual((c["z"], c["h"]), (5.2, 0.2))
        self.assertAlmostEqual(c["zmid"], 5.1)
        self.assertEqual(out[-1], cps[-1])

    def test_tras_un_hueco_una_capa_de_pieza_sin_alto_propio_o_mas_alta_que_el_hueco_es_no_evaluable(self):
        cps = _capas([0.2, 0.4, 0.8])
        tipos = {0.2: PIEZA, 0.4: {"Support"}, 0.8: {"Bridge"}}
        with self.assertRaisesRegex(NoEvaluable, "layer 3.*height"):
            L.capas_de_pieza(cps, tipos, {"raft_layers": "0"}, _altos(cps, tipos, pieza=0.4))
        tipos[0.8] = PIEZA
        with self.assertRaisesRegex(NoEvaluable, "layer 3.*height 0.7"):
            L.capas_de_pieza(cps, tipos, {"raft_layers": "0"}, _altos(cps, tipos, pieza=0.7))

    def test_con_balsa_el_suelo_solo_casa_con_la_capa_de_arriba_de_la_balsa(self):
        # C7-R S3 (raft_contact_distance 0,2): balsa 0,2 / 0,5 / 0,8, soporte de 1,0 a 1,8 y la pieza desde 2,2 (el pie
        # fino de z 0–1 del CAD no se lamina). Antes el suelo casaba con el soporte de 1,8 (2,0) y todo salía corrido
        zs = [0.2, 0.5, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.2, 2.4]
        cps = _capas(zs)
        tipos = {round(z, 3): ({"Support"} if z < 2 else PIEZA) for z in zs}
        cab = {"raft_layers": "3", "raft_contact_distance": "0.2", "layer_height": "0.2"}
        out, info = L.capas_de_pieza(cps, tipos, cab, _altos(cps, tipos))
        self.assertEqual(info["suelo_pieza_gcode_mm"], 1.0)
        self.assertEqual([(c["z"], c["h"]) for c in out], [(1.2, 0.2), (1.4, 0.2)])
        # fuera de la rejilla de layer_height por encima de la balsa: no se adivina
        cps = _capas([0.2, 0.5, 0.8, 1.0, 2.25])
        tipos = {0.2: {"Support"}, 0.5: {"Support"}, 0.8: {"Support"}, 1.0: {"Support"}, 2.25: PIEZA}
        with self.assertRaisesRegex(NoEvaluable, "raft"):
            L.capas_de_pieza(cps, tipos, cab, _altos(cps, tipos))

    def test_con_balsa_y_soporte_metido_en_ella_si_hay_dos_cimas_posibles_el_suelo_tiene_que_casar_con_una(self):
        # C7-R S3 con soporte normal y balsa de 2: 0,2 (balsa) / 0,44 (soporte, alto 0,24) / 0,5 (balsa, alto 0,3)
        zs = [0.2, 0.44, 0.5, 0.68, 0.8, 1.8]
        cps = _capas(zs)
        tipos = {round(z, 3): ({"Support"} if z < 1 else PIEZA) for z in zs}
        cab = {"raft_layers": "2", "raft_contact_distance": "0.1", "layer_height": "0.2"}
        altos = _altos(cps, tipos, z_0_5={"Support": 0.3}, z_0_68={"Support": 0.24}, z_0_8={"Support": 0.12})
        self.assertEqual(L._cimas_de_balsa(cps[:5], altos, 2), {0.44, 0.5})
        with self.assertRaisesRegex(NoEvaluable, "0.44, 0.5"):
            L.capas_de_pieza(cps, tipos, cab, altos)
        cps = _capas([0.2, 0.44, 0.5, 0.68, 0.8])
        tipos = {0.2: {"Support"}, 0.44: {"Support"}, 0.5: {"Support"}, 0.68: {"Support"}, 0.8: PIEZA}
        out, info = L.capas_de_pieza(cps, tipos, cab, _altos(cps, tipos, z_0_5={"Support": 0.3},
                                                             z_0_68={"Support": 0.24}))
        self.assertEqual(info["suelo_pieza_gcode_mm"], 0.6)
        self.assertEqual([(c["z"], c["h"]) for c in out], [(0.2, 0.2)])

    def test_altos_por_capa_sigue_la_cabecera_y_los_cambios_dentro_de_la_capa(self):
        g = "\n".join(["; CHANGE_LAYER", "; Z_HEIGHT: 4.8", "; LAYER_HEIGHT: 0.27", "; FEATURE: Support",
                       "G1 X1 Y1 E.1", "; CHANGE_LAYER", "; Z_HEIGHT: 5.2", "; LAYER_HEIGHT: 0.4",
                       "; FEATURE: Overhang wall", "; LAYER_HEIGHT: 0.2", "G1 X2 Y2 E.1", "; FEATURE: Bridge",
                       "; LAYER_HEIGHT: 0.4", "G1 X3 Y3 E.1", "; CHANGE_LAYER", "; Z_HEIGHT: 5.4",
                       "; LAYER_HEIGHT: 0.2", "; FEATURE: Inner wall", "G1 X1 Y1 E.1", "G1 X5 Y5 E-.1", ""])
        self.assertEqual(L.altos_por_capa(g), {4.8: {"Support": 0.27}, 5.2: {"Overhang wall": 0.2, "Bridge": 0.4},
                                               5.4: {"Inner wall": 0.2}})

    def test_tipos_con_extrusion_por_capa_salen_del_g_code(self):
        g = C.gcode([C.loop(0, 0, 10, 10), C.loop(0, 0, 10, 10, tipo="Support"), []])
        self.assertEqual(L.tipos_con_extrusion(g), {0.2: {"Outer wall"}, 0.4: {"Support"}})


class Tramos(unittest.TestCase):
    def test_solo_los_movimientos_con_extrusion_y_con_su_ancho_y_tipo(self):
        g = C.gcode([C.loop(0, 0, 10, 10, 0.45, "Inner wall")])
        t = L.tramos(g)
        self.assertEqual(list(t), [0.2])
        self.assertEqual(len(t[0.2]), 4)
        self.assertTrue(all(x[4] == 0.45 and x[5] == "Inner wall" for x in t[0.2]))
        self.assertEqual(t[0.2][0][:4], (0.225, 0.225, 9.775, 0.225))

    def test_las_capas_pedidas_filtran_por_z(self):
        g = C.gcode([C.loop(0, 0, 10, 10)] * 3)
        self.assertEqual(sorted(L.tramos(g, {0.4})), [0.4])

    def test_un_arco_g3_se_parte_en_tramos_de_5_grados_que_acaban_en_su_punto(self):
        g = C.gcode([["; FEATURE: Outer wall", "; LINE_WIDTH: 0.4", "G1 X10 Y0 F30000", "G3 X0 Y10 I-10 J0 E1"]])
        t = L.tramos(g)[0.2]
        self.assertEqual(len(t), 19)
        self.assertEqual(t[-1][2:4], (0.0, 10.0))
        self.assertTrue(all(abs(math.hypot(x[2], x[3]) - 10) < 1e-9 for x in t))

    def test_g91_suma_las_coordenadas_a_la_posicion(self):
        g = C.gcode([["; FEATURE: Outer wall", "; LINE_WIDTH: 0.4", "G1 X5 Y5", "G91", "G1 X1 Y0 E0.1", "G90",
                      "G1 X0 Y0 E0.1"]])
        t = L.tramos(g)[0.2]
        self.assertEqual([x[:4] for x in t], [(5.0, 5.0, 6.0, 5.0), (6.0, 5.0, 0.0, 0.0)])


class Objetos(unittest.TestCase):
    def test_anotar_objetos_pone_la_etiqueta_en_cada_feature_y_la_repite_al_cambiar_de_objeto(self):
        g = "\n".join(["; FEATURE: Outer wall", "; start printing object, unique label id: 7", "G1 X1 E1",
                       "; stop printing object, unique label id: 7", "; FEATURE: Skirt", "G1 X2 E1"])
        out, ids = L.anotar_objetos(g)
        self.assertEqual(ids, {"7"})
        self.assertEqual(out.split("\n"), [
            "; FEATURE: Outer wall@obj:", "; start printing object, unique label id: 7", "; FEATURE: Outer wall@obj:7",
            "G1 X1 E1", "; stop printing object, unique label id: 7", "; FEATURE: Outer wall@obj:",
            "; FEATURE: Skirt@obj:", "G1 X2 E1"])

    def test_sin_etiquetas_de_objeto_el_g_code_queda_igual(self):
        g = C.gcode([C.loop(0, 0, 10, 10)])
        self.assertEqual(L.anotar_objetos(g), (g, set()))

    def test_objetos_placa_da_la_etiqueta_y_la_altura_de_capa_de_cada_objeto(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as t:
            f = C.tmf(Path(t) / "dos.3mf", [{"partes": [("a", C.caja(0, 0, 1, 1, 1))], "etiqueta": 55},
                                             {"partes": [("b", C.caja(5, 0, 6, 1, 1))], "etiqueta": 66}], C.gcode([[]]))
            lam = L.leer_laminado(f)
        objs = L.objetos_placa(lam, {"layer_height": "0.2"})
        self.assertEqual(sorted(v["etiqueta"] for v in objs.values()), ["55", "66"])
        self.assertTrue(all(v["altura_capa"] == 0.2 for v in objs.values()))



def _ms(*objetos, placa: str = "") -> str:
    """model_settings.config con un <object> por elemento de `objetos` (texto de sus metadatos, y sus partes)."""
    return ("<config>\n" + "".join(f'  <object id="{i}">\n    <metadata key="name" value="o{i}"/>\n{o}  </object>\n'
                                   for i, o in enumerate(objetos, 2)) +
            f"  <plate>\n{placa}    <model_instance>\n      <metadata key=\"object_id\" value=\"2\"/>\n"
            "    </model_instance>\n  </plate>\n</config>\n")


def _meta(**kv) -> str:
    return "".join(f'    <metadata key="{k}" value="{v}"/>\n' for k, v in kv.items())


class AjustesDeLaPieza(unittest.TestCase):
    """C7-R hallazgo 4: el objeto del 3MF laminado anula ajustes globales (clic derecho → añadir ajuste) y la cabecera
    del G-code trae los globales: lo que se aplicó a la pieza es el del objeto (después, el de la placa; si no, la
    cabecera). Forma medida en el 3MF que deja Bambu Studio 02.08.02.61 (30-11-2026)."""

    CAB = {"wall_loops": "2", "sparse_infill_density": "15%", "top_shell_layers": "5", "layer_height": "0.2"}

    def test_sin_nada_en_el_objeto_es_la_cabecera(self):
        cab, info = L.ajustes_de_la_pieza(self.CAB, _ms(_meta(extruder="1")))
        self.assertEqual(cab, self.CAB)
        self.assertEqual(info, {"fuentes": {}, "dudosas": {}})

    def test_lo_que_pone_el_objeto_manda_sobre_la_placa_y_la_cabecera(self):
        ms = _ms(_meta(extruder="1", sparse_infill_density="0%", wall_loops="6"),
                 placa=_meta(wall_loops="4", top_shell_layers="0", plater_id="1"))
        cab, info = L.ajustes_de_la_pieza(self.CAB, ms)
        self.assertEqual({k: cab[k] for k in ("wall_loops", "sparse_infill_density", "top_shell_layers")},
                         {"wall_loops": "6", "sparse_infill_density": "0%", "top_shell_layers": "0"})
        self.assertEqual(info["fuentes"], {"wall_loops": "objeto", "sparse_infill_density": "objeto",
                                           "top_shell_layers": "placa"})
        self.assertEqual(info["dudosas"], {})

    def test_un_ajuste_por_parte_o_distinto_entre_objetos_no_se_resuelve(self):
        parte = '    <part id="1" subtype="normal_part">\n' + _meta(name="p", wall_loops="3") + "    </part>\n"
        cab, info = L.ajustes_de_la_pieza(self.CAB, _ms(_meta(extruder="1") + parte))
        self.assertEqual(cab["wall_loops"], "")
        self.assertIn("wall_loops", info["dudosas"])
        self.assertIn("piece", info["dudosas"]["wall_loops"])
        cab, info = L.ajustes_de_la_pieza(self.CAB, _ms(_meta(wall_loops="6"), _meta(extruder="1")))
        self.assertEqual(cab["wall_loops"], "")
        self.assertIn("objects", info["dudosas"]["wall_loops"])
        cab, info = L.ajustes_de_la_pieza(self.CAB, _ms(_meta(wall_loops="6"), _meta(wall_loops="6")))
        self.assertEqual((cab["wall_loops"], info["fuentes"], info["dudosas"]), ("6", {"wall_loops": "objeto"}, {}))

if __name__ == "__main__":
    unittest.main()
