"""Huella de lo mirado: cambia con la geometría, con las reglas que deciden y con los ajustes del laminado; no cambia
con lo que no decide (orden de los triángulos, traslado en la cama, textos de origen, nombres de perfil)."""

from __future__ import annotations

import unittest

import numpy as np

from talos_trabajadores.gcode_fino import huella as HU
from talos_trabajadores.gcode_fino import proceso as PR

from . import _comun as C

CAB = {**C.CABECERA, "_laminador": "BambuStudio 02.08.02.61"}
MODELO = '<metadata key="name" value="object"/><metadata key="layer_height" value="0.2"/>'


def huella(mallas=None, reglas=None, cab=None, modelo=MODELO, perfil=None):
    mallas = mallas if mallas is not None else [("cubo", *C.caja(100, 100, 110, 110, 1))]
    return HU.huella(mallas, reglas if reglas is not None else PR.generar(CAB),
                     {"header": cab or CAB, "model": modelo, "layer_profile": perfil})


class Huella(unittest.TestCase):
    def setUp(self):
        self.base = huella()

    def test_tres_partes_de_64_hex(self):
        for k in ("geometry", "process", "settings"):
            self.assertRegex(self.base[k], r"^[0-9a-f]{64}$")
        self.assertEqual(self.base["slicer"], "BambuStudio 02.08.02.61")

    def test_cambia_la_geometria_si_cambia_la_malla_o_se_gira(self):
        v, f = C.caja(100, 100, 110, 110.5, 1)
        self.assertNotEqual(huella([("cubo", v, f)])["geometry"], self.base["geometry"])
        v, f = C.caja(100, 100, 110, 110, 1)
        girada = np.c_[v[:, 1], -v[:, 0], v[:, 2]]
        self.assertNotEqual(huella([("cubo", girada, f)])["geometry"], self.base["geometry"])

    def test_no_cambia_la_geometria_al_trasladar_en_la_cama_ni_al_reordenar_triangulos(self):
        v, f = C.caja(100, 100, 110, 110, 1)
        self.assertEqual(huella([("cubo", v + [30.0, -20.0, 0.0], f)])["geometry"], self.base["geometry"])
        self.assertEqual(huella([("cubo", v, np.roll(f, 1, axis=1)[::-1])])["geometry"], self.base["geometry"])

    def test_cambia_el_proceso_con_un_valor_y_no_con_el_texto_de_origen_o_el_estado(self):
        reglas = PR.generar(CAB)
        otra = [dict(r, value=0.5) if r["rule"] == "min_gap" else r for r in reglas]
        self.assertNotEqual(huella(reglas=otra)["process"], self.base["process"])
        texto = [dict(r, origin="otro texto", status="measured") for r in reglas]
        self.assertEqual(huella(reglas=texto)["process"], self.base["process"])

    def test_cambian_los_ajustes_con_una_clave_del_g_code_del_modelo_o_del_perfil_de_capas(self):
        self.assertNotEqual(huella(cab={**CAB, "wall_loops": "3"})["settings"], self.base["settings"])
        self.assertNotEqual(huella(modelo=MODELO.replace("0.2", "0.1"))["settings"], self.base["settings"])
        self.assertNotEqual(huella(perfil="0|0.2")["settings"], self.base["settings"])

    def test_no_cambian_los_ajustes_con_nombres_de_perfil_ni_con_el_nombre_del_objeto(self):
        self.assertEqual(huella(cab={**CAB, "print_settings_id": "otro nombre"})["settings"], self.base["settings"])
        self.assertEqual(huella(modelo=MODELO.replace("object", "otro"))["settings"], self.base["settings"])


if __name__ == "__main__":
    unittest.main()
