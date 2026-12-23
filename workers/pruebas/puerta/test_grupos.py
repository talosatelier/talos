"""Grupos, familias y zonas con identificador estable (la misma entrada da los mismos ids, en cualquier orden), sobre
recibos crudos sintéticos."""

from __future__ import annotations

import re
import unittest

from talos_trabajadores.puerta import resumen as RS

from . import _comun as C


def surtido():
    """Un poco de todo: pared a mirar en 4 capas, hueco no imprimible en 3, detalle en 2, sobra en 1, línea fina."""
    return ([C.pared(c, 2, 1) for c in range(1, 5)] + [C.hueco(c, 6, 6, ancho=0.2) for c in range(1, 4)] +
            [C.detalle(c, 1, 8, ancho_trozo=1.0, area=1.0) for c in (5, 6)] + [C.sobra(7, 9, 2), C.ancho(8, 9, 9)])


@C.requiere_corte
class Identificadores(unittest.TestCase):
    def test_identificador_estable_entre_ejecuciones_y_con_los_hallazgos_en_otro_orden(self):
        hs = surtido()
        a, b, c = C.ids(C.puerta(*hs)), C.ids(C.puerta(*hs)), C.ids(C.puerta(*reversed(hs)))
        self.assertEqual(a, b)
        self.assertEqual({k: sorted(v) for k, v in a.items()}, {k: sorted(v) for k, v in c.items()})
        self.assertTrue(all(re.fullmatch(r"G-[a-z]{2}-[0-9a-f]{10}", g) for g in a["grupos"]), a["grupos"])
        self.assertTrue(all(re.fullmatch(r"F-[a-z]{2}-[0-9a-f]{10}", f) for f in a["familias"]), a["familias"])
        self.assertTrue(all(re.fullmatch(r"Z-[0-9a-f]{10}", z) for z in a["zonas"]), a["zonas"])
        self.assertEqual({g[2:4] for g in a["grupos"]}, {"pa", "hu", "de", "so", "an"})

    def test_trasladar_la_pieza_en_la_cama_no_cambia_ids(self):
        hs = surtido()
        movidos = []
        for h in hs:
            h = dict(h, xy_cama=[h["xy_cama"][0] + 7.31, h["xy_cama"][1] + 3.07])
            movidos.append(h)
        self.assertEqual(C.ids(C.puerta(*hs)), C.ids(C.puerta(*movidos)))

    def test_el_id_de_grupo_no_salta_si_el_punto_del_eje_medio_se_mueve_unas_centesimas(self):
        a = C.puerta(*[C.hueco(c, 6.0, 6.0, ancho=0.2) for c in range(1, 4)])
        b = C.puerta(*[C.hueco(c, 6.04, 5.96, ancho=0.2) for c in range(1, 4)])
        self.assertEqual(C.ids(a)["grupos"], C.ids(b)["grupos"])


@C.requiere_corte
class Familias(unittest.TestCase):
    def test_familias_juntan_rasgos_repetidos_y_el_resumen_lo_dice_en_una_linea(self):
        hs = [C.hueco(c, 10.0 + 3 * i, 5.0, ancho=0.3) for i in range(500) for c in (3, 4)]
        r = C.puerta(*hs)
        f = r["comprobaciones"]["huecos"]["familias"]
        self.assertEqual([(x["n_grupos"], x["n_hallazgos"]) for x in f], [(500, 1000)])
        self.assertIn(f[0]["representante"], f[0]["grupos"])
        txt = C.PU.resumen_texto(r)
        self.assertIn("× 500", txt)
        self.assertLess(len(txt), 8000)

    def test_familia_por_medida_y_tramo_de_capas_y_vista_con_capas_y_posicion(self):
        hs = ([C.hueco(c, 2 + 4 * i, 5, ancho=0.3) for i in range(4) for c in range(1, 10)] +
              [C.hueco(c, 2, 9, ancho=0.35) for c in range(1, 10)] + [C.hueco(2, 18, 9, ancho=0.3)])
        r = C.puerta(*hs)
        fam = r["comprobaciones"]["huecos"]["familias"]
        self.assertEqual(sorted((f["firma"]["medida"], f["firma"]["dura_capas"], f["n_grupos"]) for f in fam),
                         [(0.3, "1", 1), (0.3, "más de 5", 4), (0.35, "más de 5", 1)])
        self.assertEqual(sum(f["n_grupos"] for f in fam), len(r["comprobaciones"]["huecos"]["grupos"]))
        self.assertTrue(all("dura_capas" in f["firma"] and "capas" not in f["firma"] for f in fam))
        q = C.PU.consultar(r, "familias")
        self.assertTrue(all("capas" in x and "xy" in x for x in q["filas"]), q["filas"][0])


@C.requiere_corte
class Zonas(unittest.TestCase):
    def sembradas(self):
        """Paredes en capas 3–7 en P; detalle en 6–9 a 1,5 mm de P (misma zona); paredes a 5 mm de P (otra);
        detalle en 13–15 en P (salto de 6 capas > 1 + 2: otra)."""
        P = (5.0, 5.0)
        return ([C.pared(c, *P, perimetros=0, forma="rasgo", grosor=0.3) for c in range(3, 8)] +
                [C.pared(c, P[0] + 5, P[1], perimetros=0, forma="rasgo", grosor=0.3) for c in range(3, 8)] +
                [C.detalle(c, P[0] + 1.5, P[1], ancho_trozo=1.0, area=1.0) for c in range(6, 10)] +
                [C.detalle(c, *P, ancho_trozo=1.0, area=1.0) for c in range(13, 16)])

    def test_zonas_juntan_grupos_cercanos_de_cualquier_comprobacion_con_id_por_posicion(self):
        a, b = C.puerta(*self.sembradas()), C.puerta(*reversed(self.sembradas()))
        za = {z["id"]: z for z in a["zonas"]}
        self.assertEqual(len(za), 3)
        self.assertEqual(set(za), {z["id"] for z in b["zonas"]})
        mix = next(z for z in za.values() if set(z["comprobaciones"]) == {"paredes", "detalle"})
        self.assertEqual((mix["capas"], mix["n_capas"], len(mix["grupos"])), ("3–9", 7, 2))
        cc, cm = mix["caja_cama"], mix["caja_cad"]
        self.assertEqual((cc["x"], cc["y"]), ([105.0, 106.5], [105.0, 105.0]))
        self.assertEqual((cm["x"], cm["y"]), ([5.0, 6.5], [5.0, 5.0]))
        self.assertAlmostEqual(cc["z"][1] - cc["z"][0], cm["z"][1] - cm["z"][0], delta=1e-6)
        self.assertEqual(mix["tamano_mm"]["largo"], 1.5)
        self.assertEqual(set(mix["hallazgos"]), {"falla", "a_mirar"})
        self.assertEqual(sum(mix["hallazgos"].values()), 9)
        gz = {g["id"]: g["zona"] for c in a["comprobaciones"].values() for g in c["grupos"]}
        self.assertTrue(all(gz[g] == mix["id"] for g in mix["grupos"]))
        self.assertTrue(all(h["zona"] == gz[h["grupo"]] for c in a["comprobaciones"].values() for h in c["hallazgos"]))

    def test_rasgos_repetidos_se_leen_como_filas_de_islas_con_su_paso_y_el_resumen_cuenta_zonas(self):
        # dos filas de 10 dientes a 1 mm, a 6 mm una de otra (dos zonas), en 10 capas
        hs = [C.detalle(c, 1.0 + i, y, ancho_trozo=0.3, area=0.06) for y in (2.0, 8.0) for i in range(10)
              for c in range(1, 11)]
        r = C.puerta(*hs)
        zf = [z for z in r["zonas"] if z["hallazgos"]["falla"]]
        self.assertEqual(len(zf), 2)
        for z in zf:
            rp = z["repeticion"]
            self.assertEqual((rp["islas"], rp["filas"], rp["islas_por_fila"]), (10, 1, [10]))
            self.assertAlmostEqual(rp["paso_mm"], 1.0, delta=0.05)
            self.assertEqual(rp["texto"], "10 islands in a row, pitch 1 mm")
        self.assertIn("; zones with failures: 2", r["puerta"]["linea"])
        txt = C.PU.resumen_texto(r)
        i = txt.index("Zones with failures")
        self.assertLess(txt.index("check         level"), i)
        self.assertIn("10 islands in a row", txt[i:])
        j = C.json.loads(C.PU.resumen_json(r))
        self.assertEqual((len(j["zonas"]), j["n_zonas_falla"]), (2, 2))

    def test_peores_empiezan_por_el_peor_de_cada_comprobacion_con_fallas(self):
        hs = ([C.sobra(c, 2 + 3 * i, 2) for i in range(4) for c in range(1, 4)] +
              [C.detalle(c, 2, 9, ancho_trozo=1.0, area=1.0) for c in (1, 2)])
        r = C.puerta(*hs)
        fs = r["comprobaciones"]["sobra"]["familias"]
        fs += [{**fs[0], "id": f"{fs[0]['id']}{k}", "n_hallazgos": 1000 + k} for k in range(3)]
        self.assertEqual({x["comprobacion"] for x in RS._peores(r, 2)}, {"sobra", "detalle"})
