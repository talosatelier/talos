"""Huella de lo mirado: cambia con la geometría, con las reglas que deciden y con los ajustes del laminado; no cambia
con lo que no decide (orden de los triángulos, traslado en la cama, textos de origen, nombres de perfil)."""

from __future__ import annotations

import unittest

import numpy as np

from talos_trabajadores.gcode_fino import huella as HU
from talos_trabajadores.gcode_fino import proceso as PR

from . import _comun as C

CAB = {**C.CABECERA, "_laminador": "BambuStudio 02.08.02.61"}
MODELO = '<metadata key="name" value="objeto"/><metadata key="layer_height" value="0.2"/>'


def huella(mallas=None, reglas=None, cab=None, modelo=MODELO, perfil=None):
    mallas = mallas if mallas is not None else [("cubo", *C.caja(100, 100, 110, 110, 1))]
    return HU.huella(mallas, reglas if reglas is not None else PR.generar(CAB),
                     {"cabecera": cab or CAB, "modelo": modelo, "perfil_capas": perfil})


class Huella(unittest.TestCase):
    def setUp(self):
        self.base = huella()

    def test_tres_partes_de_64_hex(self):
        for k in ("geometria", "proceso", "ajustes"):
            self.assertRegex(self.base[k], r"^[0-9a-f]{64}$")
        self.assertEqual(self.base["laminador"], "BambuStudio 02.08.02.61")

    def test_cambia_la_geometria_si_cambia_la_malla_o_se_gira(self):
        v, f = C.caja(100, 100, 110, 110.5, 1)
        self.assertNotEqual(huella([("cubo", v, f)])["geometria"], self.base["geometria"])
        v, f = C.caja(100, 100, 110, 110, 1)
        girada = np.c_[v[:, 1], -v[:, 0], v[:, 2]]
        self.assertNotEqual(huella([("cubo", girada, f)])["geometria"], self.base["geometria"])

    def test_no_cambia_la_geometria_al_trasladar_en_la_cama_ni_al_reordenar_triangulos(self):
        v, f = C.caja(100, 100, 110, 110, 1)
        self.assertEqual(huella([("cubo", v + [30.0, -20.0, 0.0], f)])["geometria"], self.base["geometria"])
        self.assertEqual(huella([("cubo", v, np.roll(f, 1, axis=1)[::-1])])["geometria"], self.base["geometria"])

    def test_cambia_el_proceso_con_un_valor_y_no_con_el_texto_de_origen_o_el_estado(self):
        reglas = PR.generar(CAB)
        otra = [dict(r, valor=0.5) if r["regla"] == "hueco_min" else r for r in reglas]
        self.assertNotEqual(huella(reglas=otra)["proceso"], self.base["proceso"])
        texto = [dict(r, origen="otro texto", estado="medido") for r in reglas]
        self.assertEqual(huella(reglas=texto)["proceso"], self.base["proceso"])

    def test_cambian_los_ajustes_con_una_clave_del_g_code_del_modelo_o_del_perfil_de_capas(self):
        self.assertNotEqual(huella(cab={**CAB, "wall_loops": "3"})["ajustes"], self.base["ajustes"])
        self.assertNotEqual(huella(modelo=MODELO.replace("0.2", "0.1"))["ajustes"], self.base["ajustes"])
        self.assertNotEqual(huella(perfil="0|0.2")["ajustes"], self.base["ajustes"])

    def test_no_cambian_los_ajustes_con_nombres_de_perfil_ni_con_el_nombre_del_objeto(self):
        self.assertEqual(huella(cab={**CAB, "print_settings_id": "otro nombre"})["ajustes"], self.base["ajustes"])
        self.assertEqual(huella(modelo=MODELO.replace("objeto", "otro"))["ajustes"], self.base["ajustes"])


if __name__ == "__main__":
    unittest.main()
