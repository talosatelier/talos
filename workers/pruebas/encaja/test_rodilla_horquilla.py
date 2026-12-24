"""Encargo D1, casos A y B: la rodilla en horquilla que diseñó un agente ajeno el 1-12-2026, rehecha con sus
parámetros en test_parts/_rodilla_horquilla.py, con la ficha del XL330 que ya lleva sus dos zonas de cable.

- A (su diseño: 0,25 mm de aire entre cada placa o brazo y su cara): doce `connection_with_gap` de 0,25 mm y las dos zonas
  de cable invadidas por el brazo de la rueda loca montado (z = −26,25 a −22,75: 0,75 mm dentro de la zona, que
  empieza en z = −23,5); con el chaflán |x| − y ≤ 14,6, el área común por zona es ∫(10,6 − x) dx de 6,1 a 9,9 =
  9,88 mm² y el volumen 7,41 mm³. El muslo no entra (su placa trasera acaba en y = −16; la zona empieza en y = −14).
- B (las placas y los brazos a tope): hueco 0 en las doce, ninguna `connection_with_gap`, y los dos pasos que deslizan
  salen justos (`tight_step`, contra la cara que luego aprieta un tornillo). El brazo de la rueda loca, ahora de
  z = −26 a −22,5, se mete 1 mm en las zonas: 9,88 mm³."""

from __future__ import annotations

import unittest

from . import _comun as C
from test_parts import _rodilla_horquilla as H  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path

AREA = (10.6 * 9.9 - 9.9 ** 2 / 2) - (10.6 * 6.1 - 6.1 ** 2 / 2)          # ∫(10,6 − x) dx de 6,1 a 9,9


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


class RodillaHorquilla(C.ConCarpeta):
    def recibo(self, h) -> dict:
        lanzar = self.lanzar / "horquilla"
        for ruta, datos in H.ficheros(h).items():
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(datos)
        entradas = [("assembly", H.PETICION["assembly"]), *(("solid", s) for s in H.PETICION["solids"]),
                    *(("datasheet", f) for f in H.PETICION["datasheets"])]
        return self.correr(entradas, lanzar=lanzar)[0]

    def test_caso_a_doce_uniones_con_hueco_de_0_25_y_las_dos_zonas_de_cable_invadidas_por_la_tibia(self):
        self.assertAlmostEqual(AREA, 9.88, places=9)
        rec = self.recibo(H.SERIE)
        d = rec["data"]
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "fits_with_items_to_review"), rec["message"])
        self.assertEqual(d["collisions"], [])
        self.assertEqual(len(d["connections"]), 12)
        for u in d["connections"]:
            self.assertAlmostEqual(u["gap_mm"], 0.25, delta=0.01, msg=u["connection"])
            self.assertTrue(u["clamped"], u["connection"])
            self.assertAlmostEqual(u["length"]["goes_through_mm"], 3.75, places=6)        # 3,5 + 0,25: no cambia
        huecos = [x for x in d["to_review"] if x["type"] == "connection_with_gap"]
        self.assertEqual(sorted(x["connection"] for x in huecos), sorted(u["connection"] for u in d["connections"]))
        self.assertIn("muslo_frente_3 closes a gap of 0.25 mm between muslo and servo_rodilla", huecos[0]["text"])
        for zona in ("cable_1", "cable_2"):
            z = una(d["zones"], zone=zona)
            self.assertTrue(z["invaded"])
            [inv] = z["invasions"]
            self.assertEqual((inv["body"], inv["where"]), ("tibia", "assembled"))
            self.assertAlmostEqual(inv["volume_mm3"], AREA * 0.75, places=3)
            self.assertEqual(z["min_air_gap_mm"], 0)
            mirar = una(d["to_review"], type="assumed_zone_invaded", zone=zona)
            self.assertEqual((mirar["body"], mirar["where"]), ("tibia", "as assembled"))
            self.assertIn("ASSUMED with no source", mirar["text"])
        self.assertFalse(any(i["body"] == "muslo" for z in d["zones"] for i in z["invasions"]))
        self.assertEqual(sum(x["type"] == "assumed_zone_invaded" for x in d["to_review"]), 2)
        self.assertNotIn("tight_step", [x["type"] for x in d["to_review"]])        # 0,25 de aire al deslizar

    def test_caso_b_a_tope_sin_hueco_con_dos_pasos_justos_contra_la_cara_que_luego_se_aprieta(self):
        rec = self.recibo(H.A_TOPE)
        d = rec["data"]
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "fits_with_items_to_review"), rec["message"])
        self.assertEqual(d["collisions"], [])
        self.assertEqual([u["gap_mm"] for u in d["connections"]], [0] * 12)
        tipos = [x["type"] for x in d["to_review"]]
        self.assertNotIn("connection_with_gap", tipos)
        justos = [x for x in d["to_review"] if x["type"] == "tight_step"]
        self.assertEqual([(x["step"], x["a"], x["b"], x["air_gap_mm"]) for x in justos],
                         [("servo_al_muslo", "servo_rodilla", "muslo", 0.0),
                          ("tibia_al_servo", "tibia", "servo_rodilla", 0.0)])
        for x in justos:
            self.assertIn("it is the face that a screw clamps later", x["text"])
        self.assertEqual([x["tightens_later"] for x in justos], ["muslo_frente_3", "plato_1"])
        for zona in ("cable_1", "cable_2"):
            [inv] = una(d["zones"], zone=zona)["invasions"]
            self.assertAlmostEqual(inv["volume_mm3"], AREA * 1.0, places=3)


if __name__ == "__main__":
    unittest.main()
