"""Con Bambu Studio de verdad (solo con BAMBU_APPIMAGE): las sondas de la revisión adversarial de se_imprime 0.6.0
(C7-R, 30-11-2026) que dieron un recibo falso, con la pieza generada aquí mismo y el proyecto neutro. Cada prueba dice
la sonda de la revisión y lo que salía antes del arreglo."""

from __future__ import annotations

import json
import shutil
import sys
import unittest

from puerta import _comun as PC

from . import _comun as C
from .test_bambu_real import ConNeutro
from .test_contrato import PROYECTO

NORMAL = {"enable_support": "1", "support_type": "normal(auto)"}
ARBOL = {"enable_support": "1", "support_type": "tree(auto)"}
BALSA = {"enable_support": "1", "raft_layers": "3"}
SIN_TAPA = {"top_shell_layers": "0", "top_shell_thickness": "0"}


def _piezas():
    """{sonda: (partes, cambios)}: las mallas de los guiones de la revisión (perfil en xz extruido 10 mm en y)."""
    import shapely
    from shapely.geometry import box

    from test_parts import _malla

    def xz(*cajas, largo=10.0):
        return _malla.perfil_xz(shapely.union_all([box(*c) for c in cajas]), largo)

    # S12: placa flotante z 5–6 con una aleta de 0,09 (z 5,00–5,09) en su primera capa, sobre soporte; debajo, un
    # bloque de z 0 a 2 (hueco de solo soporte de z 2 a 5)
    placa_aleta = xz((15, 5, 25, 6), (24.99, 5, 28, 5.09))
    bloque2 = xz((0, 0, 10, 2))
    # S13: placa z 5–8 sobre soporte, con un solo suelo macizo
    placa58 = xz((15, 5, 25, 8))
    suelo1 = {"bottom_shell_layers": "1", "bottom_shell_thickness": "0"}
    # S1: placa abajo, pared de 0,09 de z 1 a 5 (lo único de la pieza en esas capas), placa arriba z 5–6
    puente = {"puente_pared": xz((0, 0, 20, 1), (10, 0.99, 10.09, 5.01), (0, 5, 20, 6))}
    # S3: pie fino (0,09 × 1) bajo un bloque z 1–3: con balsa, el pie no sale y la pieza empieza más arriba
    pie = {"pie_fino": xz((10, 0, 10.09, 1.01), (0, 1, 20, 3))}
    import numpy as np
    import trimesh
    from shapely.geometry import Polygon

    def rampa(grados):
        r = 30 * np.tan(np.radians(grados))
        return _malla.perfil_xz(Polygon([(0, 0), (30, 0), (30, 1), (0, 1 + r)]), 20.0)

    chaflan = _malla.perfil_xz(Polygon([(0, 0), (20, 0), (20, 8), (18, 10), (2, 10), (0, 8)]), 20.0)
    t, ph = np.linspace(0, 2 * np.pi, 64, endpoint=False), np.linspace(0, np.pi / 2, 16)
    cu = trimesh.convex.convex_hull(np.array([[10 + 10 * np.cos(p) * np.cos(a), 10 + 10 * np.cos(p) * np.sin(a),
                                               10 * np.sin(p)] for p in ph for a in t] + [[10, 10, 10]]))
    cupula = (np.asarray(cu.vertices), np.asarray(cu.faces))
    dos = {"bloque": xz((0, 0, 10, 5)), "flotante": xz((15, 3, 25, 4))}
    return {
        "s12_normal": ({"bloque": bloque2, "plate": placa_aleta}, NORMAL),
        "s12_arbol": ({"bloque": bloque2, "plate": placa_aleta}, ARBOL),
        "s13_normal": ({"bloque": bloque2, "plate": placa58}, {**NORMAL, **suelo1}),
        "s13_arbol": ({"bloque": bloque2, "plate": placa58}, {**ARBOL, **suelo1}),
        "s1_normal": (puente, NORMAL),
        "s1_arbol": (puente, ARBOL),
        "s1_balsa": (puente, BALSA),
        "s3_balsa_c02": (pie, {**BALSA, "raft_contact_distance": "0.2"}),
        # S4: el objeto del proyecto anula wall_loops y el relleno (clic derecho → añadir ajuste); y lo mismo global
        "s4_objeto": ({"bloque": xz((0, 0, 20, 10), largo=20.0)}, {},
                      {"wall_loops": "6", "sparse_infill_density": "0%"}),
        "s4_global": ({"bloque": xz((0, 0, 20, 10), largo=20.0)}, {"wall_loops": "6", "sparse_infill_density": "0%"}),
        # S8: caras inclinadas y curvas con top_shell_layers 0 (Bambu Studio no pone ninguna capa maciza arriba,
        # tampoco con top_shell_thickness); y la cúpula de serie, que no puede dar missing_skin
        "s8_cupula_sin_tapa": ({"cupula": cupula}, SIN_TAPA),
        "s8_rampa10_sin_tapa": ({"rampa10": rampa(10)}, SIN_TAPA),
        "s8_rampa6_sin_tapa": ({"rampa6": rampa(6)}, SIN_TAPA),
        "s8_chaflan_sin_tapa": ({"chaflan": chaflan}, SIN_TAPA),
        "s8_cupula_de_serie": ({"cupula": cupula}, {}),
        # S13 (hallazgo 8): capas macizas cuando manda el grosor, y con 0 capas y grosor
        "s13_lh008": ({"bloque": xz((0, 0, 20, 10), largo=20.0)}, {"layer_height": "0.08", "bottom_shell_thickness": "1"}),
        "s13_lh012": ({"bloque": xz((0, 0, 20, 10), largo=20.0)},
                      {"layer_height": "0.12", "initial_layer_print_height": "0.3", "bottom_shell_thickness": "0.5",
                       "top_shell_thickness": "0.7"}),
        "s13_suelo0_grosor1": ({"bloque": xz((0, 0, 20, 10), largo=20.0)},
                               {"bottom_shell_layers": "0", "bottom_shell_thickness": "1"}),
        # S2 (hallazgo 10): una parte entera en el aire sostenida solo por soporte; y un voladizo de un solo cuerpo
        "s2_normal": (dos, NORMAL),
        "s2_arbol": (dos, ARBOL),
        "s2_balsa": (dos, BALSA),
        "voladizo_soporte": ({"voladizo": xz((0, 0, 5, 6), (5, 5, 15, 6))}, NORMAL),
        # S14 (fuera de C7): una cara horizontal justo en el plano medio de una capa (5,1 con capas de 0,2), de arriba
        # (escalón) o de abajo (mesa con soporte), frente a la misma a 5,0999
        **{f"s14_escalon_{h}": ({"escalon": _malla.unir(_malla.extruir(box(0, 0, 30, 30), float(h)),
                                                       _malla.extruir(box(10, 10, 20, 20), 10.0 - float(h), float(h)))},
                                {}) for h in ("5.1", "5.0999")},
        **{f"s14_mesa_{h}": ({"mesa": _malla.unir(_malla.extruir(box(10, 10, 20, 20), float(h)),
                                                 _malla.extruir(box(0, 0, 30, 30), 10.0 - float(h), float(h)))},
                             {"enable_support": "1"}) for h in ("5.1", "5.0999")},
        # S9: relleno combinado (cada dos capas, a doble altura)
        "s9_combinado": ({"bloque": xz((0, 0, 20, 10), largo=20.0)}, {"infill_combination": "1"}),
    }


def _con_objeto(origen, destino, ajustes: dict):
    """El proyecto `origen` con `ajustes` puestos en su objeto (Metadata/model_settings.config), como los deja Bambu
    Studio al añadir un ajuste al objeto."""
    import zipfile

    with zipfile.ZipFile(origen) as zi, zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zo:
        for it in zi.infolist():
            b = zi.read(it.filename)
            if it.filename == "Metadata/model_settings.config":
                t = b.decode()
                i = t.index('<metadata key="name"', t.index("<object "))
                i = t.index("\n", i) + 1
                t = t[:i] + "".join(f'    <metadata key="{k}" value="{v}"/>\n' for k, v in ajustes.items()) + t[i:]
                b = t.encode()
            zo.writestr(it, b)


@C.requiere_bambu
@PC.requiere_corte
class SondasDeLaRevision(ConNeutro):
    @classmethod
    def setUpClass(cls):
        from test_parts import _malla

        super().setUpClass()
        cls.x = {}
        for nombre, (partes, cambios, *objeto) in _piezas().items():
            lanzar = cls.t / nombre / "lanzar"
            lanzar.mkdir(parents=True)
            if objeto:
                _con_objeto(cls.neutro, lanzar / PROYECTO, objeto[0])
            else:
                shutil.copyfile(cls.neutro, lanzar / PROYECTO)
            stls = [p.name for p in _malla.escribir_partes(lanzar, partes)]
            x = cls.correr(f"{nombre}/trabajo", [*(("part", s) for s in stls), ("project", PROYECTO)],
                           {"overrides": cambios} if cambios else {}, lanzar)
            pu = x["rec"]["data"].get("gate") or {}
            x["gate"] = (json.loads((x["output"].parent / pu["receipt"]).read_text()) if pu.get("receipt") else None)
            cls.x[nombre] = x
            rec = x["rec"]
            print(f"\n[sonda] {nombre:<14} da {rec['verdict']}/{rec['code']} en {x['seconds']} s — "
                  f"{rec['message'][:200]}", file=sys.stderr)

    def zonas(self, nombre):
        return self.x[nombre]["rec"]["data"]["gate"]["zones"]

    def test_cada_recibo_cumple_el_contrato(self):
        for nombre, x in self.x.items():
            with self.subTest(nombre):
                self.assertEqual([], C.errores_de_contrato(x["rec"], x["trabajo"], x["output"]))

    def test_s12_la_aleta_en_la_primera_capa_de_una_placa_tras_un_hueco_de_solo_soporte_falla(self):
        # antes: to_review/ready_with_items_to_review («se imprime»): esa capa salía con alto 3,2 y plano medio 3,6
        for nombre in ("s12_normal", "s12_arbol"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "failures_in_gcode"), rec["message"])
                z = [zo["box"]["z"] for zo in self.zonas(nombre) if "detail_z" in zo["checks"]]
                self.assertIn([5.0, 5.2], z, self.zonas(nombre))

    def test_s12_cada_capa_de_pieza_tras_el_hueco_mide_lo_que_dice_el_g_code(self):
        for nombre in ("s12_normal", "s12_arbol"):
            with self.subTest(nombre):
                cap = self.x[nombre]["gate"]["layers"]
                self.assertTrue(cap["not_part"]["support_only"], cap)

    def test_s13_un_solo_suelo_macizo_tras_un_hueco_de_solo_soporte_no_es_falta_tapa(self):
        # antes: fails/missing_skin «la de abajo en la capa 29» (el CAD se cortaba en z 3,6, vacío)
        for nombre in ("s13_normal", "s13_arbol"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertNotEqual(rec["code"], "missing_skin", rec["message"])
                self.assertEqual(rec["data"]["skins"]["n_faces_without_skin"], 0, rec["data"]["skins"])

    def test_s1_la_pared_fina_falla_en_sus_capas_y_la_placa_de_arriba_no_sobra(self):
        # antes: «sobra» y la pared en la capa 24 con z 3,0–3,2, que es la primera de la placa (z 5,0–5,2)
        for nombre in ("s1_normal", "s1_arbol", "s1_balsa"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "failures_in_gcode"), rec["message"])
                zs = self.zonas(nombre)
                self.assertFalse([z for z in zs if "excess" in z["checks"]], zs)
                pared = [z["box"]["z"] for z in zs if "walls" in z["checks"]]
                self.assertTrue(pared, zs)
                self.assertTrue(all(1.0 - 1e-6 <= a and b <= 5.0 + 1e-6 for a, b in pared), pared)
                self.assertIn("in a gap between part layers of the G-code", rec["message"])

    def test_s3_con_balsa_el_suelo_sale_de_la_balsa_no_de_una_capa_de_soporte(self):
        # antes: suelo 2,0 (casaba con el soporte de z 1,8): «sobra» de 9,9 mm y «capas 19–23 no están en el G-code»
        rec = self.x["s3_balsa_c02"]["rec"]
        self.assertNotIn("(z 2–3 mm) are not in the G-code", rec["message"])
        if rec["verdict"] != "not_evaluable":
            self.assertEqual((rec["verdict"], rec["code"]), ("fails", "failures_in_gcode"), rec["message"])
            self.assertEqual(self.x["s3_balsa_c02"]["gate"]["layers"]["not_part"]["part_floor_gcode_mm"], 1.0)
            self.assertFalse([z for z in self.zonas("s3_balsa_c02") if "excess" in z["checks"]])
            self.assertIn("(z 0–1 mm) are not in the G-code", rec["message"])      # el pie fino, que no se lamina

    def test_s4_lo_que_el_objeto_anula_es_lo_que_se_aplica_y_da_lo_mismo_que_el_global(self):
        # antes: passes/ready con perimetros 2 y infill_pct 15 (la cabecera); el G-code es el de 6 paredes y 0 %
        obj, glob = self.x["s4_objeto"]["rec"], self.x["s4_global"]["rec"]
        self.assertEqual((glob["verdict"], glob["code"]), ("to_review", "empty_infill"), glob["message"])
        self.assertEqual((obj["verdict"], obj["code"]), (glob["verdict"], glob["code"]), obj["message"])
        i = obj["data"]["print_settings"]
        self.assertEqual((i["perimeters"], i["infill_pct"]), (6, 0.0))
        self.assertEqual((i["sources"]["perimeters"], i["sources"]["infill_pct"]), ("object", "object"))
        self.assertEqual(glob["data"]["print_settings"]["sources"]["perimeters"], "header")

    def test_s9_relleno_combinado_no_es_pieza_vacia(self):
        # antes: to_review/empty_infill «vacía por dentro en 21 de 50 capas»
        rec = self.x["s9_combinado"]["rec"]
        self.assertNotEqual(rec["code"], "empty_infill", rec["message"])
        self.assertEqual(rec["data"]["skins"]["n_empty_layers"], 0)
        self.assertEqual(rec["verdict"], "passes", rec["message"])

    def test_s8_caras_inclinadas_o_curvas_sin_capas_macizas_arriba_no_pasan(self):
        # antes: la cúpula passes/ready y la rampa de 10° sin missing_skin (las tiras de cada capa son más estrechas que
        # las paredes y no se miraban)
        for nombre in ("s8_cupula_sin_tapa", "s8_rampa10_sin_tapa", "s8_rampa6_sin_tapa", "s8_chaflan_sin_tapa"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "missing_skin"), rec["message"])
        rec = self.x["s8_cupula_sin_tapa"]["rec"]
        [m] = rec["data"]["skins"]["no_solid_layers"]
        self.assertEqual((m["side"], m["lines"]), ("top", 0))
        self.assertGreater(m["mesh_area_mm2"], 100)
        self.assertIn("top_shell_layers 0", rec["message"])

    def test_s8_la_cupula_de_serie_no_da_falta_tapa(self):
        rec = self.x["s8_cupula_de_serie"]["rec"]
        self.assertNotEqual(rec["code"], "missing_skin", rec["message"])
        self.assertEqual(rec["data"]["skins"]["no_solid_layers"], [])

    def test_s13_las_capas_macizas_del_recibo_son_las_del_g_code(self):
        # antes: top_solid_layers 5 con capa de 0,08 (el G-code lleva 13: manda top_shell_thickness 1)
        for nombre in ("s13_lh008", "s13_lh012", "s13_suelo0_grosor1", "s4_global", "s9_combinado"):
            with self.subTest(nombre):
                x = self.x[nombre]
                i = x["rec"]["data"]["print_settings"]
                abajo, arriba = _macizas_en_gcode(x["output"].parent / x["rec"]["data"]["slicing"]["3mf"])
                self.assertEqual((i["bottom_solid_layers"], i["top_solid_layers"]), (abajo, arriba))
        i = self.x["s13_lh008"]["rec"]["data"]["print_settings"]
        self.assertEqual((i["bottom_solid_layers"], i["top_solid_layers"]), (11, 13))
        self.assertIn("top_shell_thickness", i["derived"]["top_solid_layers"])


    def test_s2_una_parte_entera_sobre_soporte_queda_a_mirar_y_un_voladizo_no(self):
        # antes: passes/ready sin ningún aviso (con soporte normal, de árbol y con balsa)
        for nombre in ("s2_normal", "s2_arbol", "s2_balsa"):
            with self.subTest(nombre):
                rec = self.x[nombre]["rec"]
                self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "body_only_on_support"), rec["message"])
                self.assertIn("“flotante”", rec["message"])
                self.assertIn("sits entirely on support", rec["message"])
        rec = self.x["voladizo_soporte"]["rec"]
        self.assertNotEqual(rec["code"], "body_only_on_support", rec["message"])
        self.assertIn(rec["verdict"], ("passes", "to_review"), rec["message"])

    def test_s14_una_cara_en_el_plano_medio_de_una_capa_da_lo_mismo_que_a_una_decima_de_micra(self):
        # antes: el escalón a 5,1 daba «sobra» de 14 mm y la mesa a 5,1 «detalle» (el corte del CAD justo en la cara
        # cogía el otro lado del que imprime Bambu Studio, que en los dos casos es el de debajo)
        for forma in ("escalon", "mesa"):
            with self.subTest(forma):
                a, b = self.x[f"s14_{forma}_5.1"]["rec"], self.x[f"s14_{forma}_5.0999"]["rec"]
                self.assertEqual((a["verdict"], a["code"]), (b["verdict"], b["code"]), a["message"])
                self.assertNotEqual(a["verdict"], "fails", a["message"])
                self.assertNotEqual(a["code"], "body_only_on_support", a["message"])

def _macizas_en_gcode(lam3mf) -> tuple:
    """(abajo, arriba): capas de la pieza seguidas desde el suelo y desde el techo sin relleno ralo y con algo macizo
    (Internal solid infill, Top/Bottom surface, Solid infill, puentes), en el G-code del 3MF laminado."""
    import re
    import zipfile

    g = zipfile.ZipFile(lam3mf).read("Metadata/plate_1.gcode").decode()
    capas = [set(re.findall(r"^; FEATURE: (.*)$", t, re.M)) for t in g.split("; CHANGE_LAYER")[1:]]
    pieza = [t for t in capas if t & {"Outer wall", "Inner wall"}]
    macizo = {"Internal solid infill", "Top surface", "Bottom surface", "Solid infill", "Bridge", "Internal Bridge"}

    def seguidas(lista):
        return next((k for k, t in enumerate(lista) if "Sparse infill" in t or not t & macizo), len(lista))
    return seguidas(pieza), seguidas(pieza[::-1])


if __name__ == "__main__":
    unittest.main()
