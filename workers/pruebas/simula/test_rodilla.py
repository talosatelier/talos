"""La rodilla de test_parts/_rodilla.py por la operación, con los recibos de `medir` de verdad sobre sus STEP y el
laminado sintético (muslo 2,41 g, tibia 4,64 g). Cada número esperado sale de la estática escrita aquí: el centro de
masas de cada pieza con CadQuery sobre la pieza dibujada en el conjunto, los tornillos con su cilindro de acero y la
carga del pie a 42 mm del eje.

Sistema del conjunto: eje de la rodilla = Z por el origen; gravedad +Y; a 0° la tibia cuelga hacia +Y. Girada 90°
alrededor de Z, un punto (x, y) pasa a (−y, x): el par de la gravedad (+Y) alrededor de Z es −Σ m·g·x' = Σ m·g·y,
así que a ±90° el par que pide la rodilla vale g·Σ m·y de lo que cuelga."""

from __future__ import annotations

import copy
import json
import math
import unittest

import numpy as np
from unittest import mock

from . import _comun as C
from ._comun import G, PS, R

ACERO = 7.85e-3                                   # g/mm³
# M2x6 alomado: vástago Ø2 × 6 y cabeza Ø4 × 1,6 (2·d y 0,8·d, las supuestas de encaja)
M_PLATO = ACERO * (math.pi * 1 ** 2 * 6 + math.pi * 2 ** 2 * 1.6)
M_MUSLO_T = ACERO * (math.pi * 1 ** 2 * 10 + math.pi * 2 ** 2 * 1.6)     # M2x10


def centro_cq(forma) -> tuple:
    c = forma.Center() if hasattr(forma, "Center") else forma.val().Center()
    return c.x, c.y, c.z


def por_id(lista: list) -> dict:
    return {x["id"]: x for x in lista}


class Rodilla(C.ConCarpeta):
    def test_masas_centros_par_maximo_a_90_y_margen_con_la_ficha_de_verdad(self):
        rec, salida = self.rodilla()
        masas = por_id(rec["datos"]["masas"])
        # las masas de los recibos de medir: las del laminado sintético
        self.assertAlmostEqual(masas["muslo"]["masa_g"], 2.41, delta=0.005)
        self.assertAlmostEqual(masas["tibia"]["masa_g"], 4.64, delta=0.005)
        # el centro de cada pieza en el conjunto: el de CadQuery de la pieza dibujada en el conjunto
        for ident, forma in (("muslo", R.muslo()), ("tibia", R.tibia())):
            for a, b in zip(masas[ident]["centro_mm"], centro_cq(forma)):
                self.assertAlmostEqual(a, b, delta=1e-4, msg=ident)
        self.assertAlmostEqual(masas["plato_1"]["masa_g"], M_PLATO, delta=1e-6)
        self.assertEqual(masas["plato_1"]["masa_estado"], "supuesto")
        self.assertEqual(masas["pie"]["masa_g"], 100)
        self.assertEqual(masas["servo_rodilla"]["masa_g"], 18)
        total = sum(m["masa_g"] for m in rec["datos"]["masas"])
        self.assertAlmostEqual(rec["datos"]["masa_total_g"], total, delta=1e-5)
        self.assertAlmostEqual(total, masas["muslo"]["masa_g"] + masas["tibia"]["masa_g"] + 18 + 100
                               + 4 * M_MUSLO_T + 8 * M_PLATO, delta=1e-5)
        # lo que cuelga de la rodilla: tibia, sus 8 tornillos (y = 0, 6, 0, −6 en el plato y en la rueda loca) y el pie
        cuelga = masas["tibia"]["masa_g"] * centro_cq(R.tibia())[1] + 100 * 42 + 2 * M_PLATO * (0 + 6 + 0 - 6)
        esperado = G * cuelga * 1e-6
        [j] = rec["datos"]["juntas"]
        self.assertAlmostEqual(j["par_max_nm"], esperado, delta=1e-6)
        self.assertIn(j["angulo_grados"], (-90.0, 90.0))
        self.assertEqual((j["par_bloqueo_nm"], j["tension_v"], j["bloqueo_estado"]), (0.52, 5.0, "fuente"))
        self.assertAlmostEqual(j["margen"], 0.52 / esperado, delta=1e-4)
        # con la ficha de verdad (par de bloqueo y masa «fuente»): no pasa
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "sostiene_sin_contrastar"))
        self.assertIn("rodilla", rec["mensaje"])
        tipos = [(x["tipo"], x.get("dato")) for x in rec["datos"]["a_mirar"]]
        self.assertEqual(tipos[:3], [("ficha_sin_medir", "par_bloqueo"), ("ficha_sin_medir", "masa_g"),
                                     ("ficha_sin_medir", "centro_de_masas_mm")])
        self.assertEqual(sorted(x["masa"] for x in rec["datos"]["a_mirar"][3:]),
                         sorted([f"plato_{i}" for i in range(1, 5)] + [f"apoyo_{i}" for i in range(1, 5)]))
        self.assertEqual(rec["umbrales"]["margen_minimo"]["origen"], "propuesta")
        self.assertTrue(rec["completo"])

    def test_a_3_7_v_usa_0_42_y_a_4_5_v_la_fila_de_3_7_y_lo_dice_y_a_3_v_ficha_incompleta(self):
        rec37, _ = self.rodilla(parametros={"tension_v": 3.7}, nombre="t37")
        [j] = rec37["datos"]["juntas"]
        self.assertEqual((j["par_bloqueo_nm"], j["tension_v"]), (0.42, 3.7))
        self.assertAlmostEqual(j["margen"], 0.42 / j["par_max_nm"], delta=1e-4)
        rec45, _ = self.rodilla(parametros={"tension_v": 4.5}, nombre="t45")
        [j] = rec45["datos"]["juntas"]
        self.assertEqual((j["par_bloqueo_nm"], j["tension_v"]), (0.42, 4.5))
        self.assertIn("there is no row for 4.5 V: the lower torque of the two rows around it (3.7 and 5 V), that of "
                      "3.7 V",
                      j["bloqueo_origen"])
        rec3, _ = self.rodilla(parametros={"tension_v": 3.0}, nombre="t3")
        self.assertEqual((rec3["veredicto"], rec3["codigo"]), ("no_evaluable", "ficha_incompleta"))
        self.assertIn("3 V", rec3["mensaje"])
        self.assertIn("3.7 V", rec3["mensaje"])
        self.assertIsNone(rec3["datos"]["mjcf"])

    def test_los_cortes_a_90_llevan_el_peso_de_lo_que_cuelga_y_el_par_de_mj_inverse(self):
        rec, salida = self.rodilla()
        masas = por_id(rec["datos"]["masas"])
        k = C.cargas_de(rec, salida)
        [j] = k["juntas"]
        caso = next(x for x in k["casos"] if x["id"] == "sostener_rodilla")
        self.assertEqual(caso["tipo"], "mantenida")
        angulo = caso["postura"]["rodilla"]
        self.assertIn(angulo, (-90.0, 90.0))
        cortes = {tuple(c["entre"]): c for c in caso["cortes"]}
        tibia = cortes[("tibia", "servo_rodilla")]
        self.assertEqual((tibia["sobre"], tibia["de"], tibia["junta"]), ("tibia", "servo_rodilla", "rodilla"))
        self.assertEqual(tibia["interfaces"], [{"parte": "salida", "uniones": [f"plato_{i}" for i in range(1, 5)]},
                                               {"parte": "apoyo", "uniones": [f"apoyo_{i}" for i in range(1, 5)]}])
        peso = G * (masas["tibia"]["masa_g"] + 8 * M_PLATO + 100) / 1000
        for a, b in zip(tibia["fuerza_n"], (0, -peso, 0)):      # recibe del servo lo que equilibra el peso (+Y)
            self.assertAlmostEqual(a, b, delta=1e-6)
        par = next(p["par_nm"] for p in j["par_por_angulo"] if p["angulo_grados"] == angulo)
        self.assertAlmostEqual(tibia["momento_eje_nm"], par, delta=1e-6)
        self.assertAlmostEqual(abs(par), rec["datos"]["juntas"][0]["par_max_nm"], delta=1e-6)
        self.assertEqual(sorted(tibia["cuelgan"]), sorted(["tibia", "pie"] + [f"plato_{i}" for i in range(1, 5)]
                                                          + [f"apoyo_{i}" for i in range(1, 5)]))
        muslo = cortes[("muslo", "servo_rodilla")]
        self.assertEqual((muslo["sobre"], muslo["junta"], muslo["momento_eje_nm"]), ("muslo", None, None))
        peso_muslo = G * (masas["muslo"]["masa_g"] + 4 * M_MUSLO_T) / 1000
        for a, b in zip(muslo["fuerza_n"], (0, -peso_muslo, 0)):
            self.assertAlmostEqual(a, b, delta=1e-6)
        # el bloqueo: el mismo corte, y a lo largo del eje solo el par de bloqueo en el sentido en que sostiene (el
        # del peso lo toma el tope): ±0,52 exacto, también el vector momento llevado a la recta del eje (Z por el origen)
        bloqueo = next(x for x in k["casos"] if x["id"] == "bloqueo_rodilla")
        self.assertEqual((bloqueo["tipo"], bloqueo["postura"]), ("breve", caso["postura"]))
        [b] = bloqueo["cortes"]
        self.assertEqual(b["entre"], ["tibia", "servo_rodilla"])
        self.assertEqual(b["momento_eje_nm"], math.copysign(0.52, par))
        p0, F = np.asarray(b["punto_mm"]) / 1000, np.asarray(b["fuerza_n"])
        self.assertAlmostEqual(float(np.asarray(b["momento_nm"]) @ (0, 0, 1) + np.cross(p0, F)[2]),
                               math.copysign(0.52, par), delta=1e-9)
        # fuera del eje, el momento es el del peso, como en sostener
        for i in (0, 1):
            self.assertAlmostEqual(b["momento_nm"][i], tibia["momento_nm"][i], delta=1e-12)
        self.assertEqual(b["fuerza_n"], tibia["fuerza_n"])
        self.assertIn("The reaction of the stop is MISSING", bloqueo["nota"])
        self.assertEqual(k["uso"], {"temperatura_c": None, "horas_sosteniendo": None, "ciclos": None,
                                    "sin_declarar": ["temperatura_c", "horas_sosteniendo", "ciclos"]})
        self.assertEqual(k["conjunto"]["ruta"], "conjunto.json")

    def test_la_misma_peticion_da_los_mismos_bytes_de_modelo_y_cargas(self):
        a, sa = self.rodilla(nombre="a")
        b, sb = self.rodilla(nombre="b")
        for clave in ("mjcf", "cargas"):
            self.assertEqual(a["datos"][clave], b["datos"][clave])
            self.assertEqual((sa.parent / a["datos"][clave]["ruta"]).read_bytes(),
                             (sb.parent / b["datos"][clave]["ruta"]).read_bytes())

    def test_el_uso_pedido_va_al_fichero_de_cargas(self):
        rec, salida = self.rodilla(parametros={"temperatura_c": 35, "ciclos": 1000})
        self.assertEqual(C.cargas_de(rec, salida)["uso"], {"temperatura_c": 35.0, "horas_sosteniendo": None,
                                                           "ciclos": 1000, "sin_declarar": ["horas_sosteniendo"]})


class TodoMedido(C.ConCarpeta):
    def test_con_la_ficha_toda_medida_y_la_masa_de_cada_tornillo_pasa(self):
        c = PS.con_masa_de_tornillos(R.conjunto())
        rec, _ = self.rodilla(c=c, ficha=PS.ficha_toda_medida())
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("pasa", "sostiene"), rec["mensaje"])
        self.assertEqual(rec["datos"]["a_mirar"], [])
        self.assertIn("rodilla", rec["mensaje"])

    def test_sin_la_masa_de_un_tornillo_que_se_mueve_no_pasa(self):
        c = PS.con_masa_de_tornillos(R.conjunto())
        del next(u for u in c["uniones"] if u["id"] == "plato_3")["tornillo"]["masa_g"]
        rec, _ = self.rodilla(c=c, ficha=PS.ficha_toda_medida())
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "sostiene_sin_contrastar"))
        self.assertEqual([(x["tipo"], x.get("masa")) for x in rec["datos"]["a_mirar"]], [("masa_supuesta", "plato_3")])

    def test_sin_la_masa_de_un_tornillo_fijo_pasa(self):
        # frente_1 rosca el muslo al servo, la base: su masa supuesta no entra en ningún par
        c = PS.con_masa_de_tornillos(R.conjunto())
        del next(u for u in c["uniones"] if u["id"] == "frente_1")["tornillo"]["masa_g"]
        rec, _ = self.rodilla(c=c, ficha=PS.ficha_toda_medida())
        self.assertEqual(rec["codigo"], "sostiene")

    def test_un_dato_de_ficha_fuente_impide_pasar(self):
        f = json.loads(PS.ficha_toda_medida())
        f["actuador"]["par_bloqueo"][1]["par_nm"] = {"valor": 0.52, "estado": "fuente", "fuente": "emanual"}
        c = PS.con_masa_de_tornillos(R.conjunto())
        rec, _ = self.rodilla(c=c, ficha=R.texto_json(f))
        self.assertEqual(rec["codigo"], "sostiene_sin_contrastar")
        self.assertEqual(rec["datos"]["a_mirar"][0]["dato"], "par_bloqueo")


class NoSostiene(C.ConCarpeta):
    def test_lo_que_dice_que_lo_arreglaria_sostiene_al_volver_a_correr(self):
        c = R.conjunto()
        c["cargas"][0].update(masa_g=500, posicion_mm=[0, 120, -8])
        rec, _ = self.rodilla(c=c, nombre="larga")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "no_sostiene"))
        [j] = rec["datos"]["juntas"]
        a = j["arreglo"]
        self.assertEqual((a["carga"], a["distancia_mm"]), ("pie", 120.0))
        # el par que pide con 500 g a 120 mm (tibia y tornillos aparte): g·0,5·0,12 = 0,588 N·m > 0,52
        self.assertGreater(j["par_max_nm"], G * 0.5 * 0.12)
        self.assertLess(j["margen"], 1)
        for palabra in ("The motor of rodilla cannot hold the pose", "0.52 N·m at 5 V", f"{a['masa_max_g']:g}", "pie"):
            self.assertIn(palabra, rec["mensaje"])
        con_menos = copy.deepcopy(c)
        con_menos["cargas"][0]["masa_g"] = a["masa_max_g"]
        rec_m, _ = self.rodilla(c=con_menos, nombre="menos")
        self.assertIn(rec_m["codigo"], ("sostiene_justo", "sostiene_sin_contrastar", "sostiene"), rec_m["mensaje"])
        self.assertGreaterEqual(rec_m["datos"]["juntas"][0]["margen"], 1)
        mas_cerca = copy.deepcopy(c)
        mas_cerca["cargas"][0]["posicion_mm"] = [0, a["distancia_max_mm"], -8]
        rec_c, _ = self.rodilla(c=mas_cerca, nombre="cerca")
        self.assertGreaterEqual(rec_c["datos"]["juntas"][0]["margen"], 1)
        self.assertNotEqual(rec_c["codigo"], "no_sostiene")
        # y una décima más que lo dicho ya no sostiene: el número es el justo, no uno cualquiera
        de_mas = copy.deepcopy(c)
        de_mas["cargas"][0]["masa_g"] = a["masa_max_g"] + 1
        rec_d, _ = self.rodilla(c=de_mas, nombre="de_mas")
        self.assertEqual(rec_d["codigo"], "no_sostiene")

    def test_con_un_contrapeso_corto_dice_cuanto_hace_falta_entre_dos_valores(self):
        # el pie (100 g a 42 mm) y un contrapeso de 50 g al otro lado, a −120 mm: g·(0,1·0,042 − 0,05·0,12) ≈ −0,018 N·m;
        # con 0,015 N·m de bloqueo (ficha de prueba) no sostiene, y el contrapeso que lo arregla está entre dos masas
        c = R.conjunto()
        c["cargas"].append({"id": "contrapeso", "masa_g": 50, "en": "tibia", "posicion_mm": [0, -120, -8]})
        f = json.loads(R.texto_ficha())
        for fila in f["actuador"]["par_bloqueo"]:
            fila["par_nm"]["valor"] = 0.015
        rec, _ = self.rodilla(c=c, ficha=R.texto_json(f), nombre="contrapeso")
        self.assertEqual(rec["codigo"], "no_sostiene")
        a = rec["datos"]["juntas"][0]["arreglo"]
        # pie: 100 g → hay que subirlo (o bajar el contrapeso); el intervalo no contiene la masa de hoy
        i = next(n for n, k in enumerate(c["cargas"]) if k["id"] == a["carga"])
        hoy = c["cargas"][i]["masa_g"]
        self.assertIn("between", rec["mensaje"])
        self.assertGreater(a["masa_min_g"], 0)
        self.assertFalse(a["masa_min_g"] <= hoy <= a["masa_max_g"], a)
        for masa in (a["masa_min_g"], a["masa_max_g"]):
            c2 = copy.deepcopy(c)
            c2["cargas"][i]["masa_g"] = masa
            r2, _ = self.rodilla(c=c2, ficha=R.texto_json(f), nombre=f"contrapeso_{masa}")
            self.assertNotEqual(r2["codigo"], "no_sostiene", (masa, r2["mensaje"]))

    def test_margen_entre_1_y_el_minimo_da_sostiene_justo_y_el_minimo_se_puede_pedir(self):
        c = R.conjunto()
        c["cargas"][0]["masa_g"] = 1100
        rec, _ = self.rodilla(c=c, nombre="justa")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "sostiene_justo"))
        m = rec["datos"]["juntas"][0]["margen"]
        self.assertTrue(1 <= m < 2, m)
        rec2, _ = self.rodilla(c=c, parametros={"margen_minimo": m * 0.99}, nombre="pedido")
        self.assertEqual(rec2["codigo"], "sostiene_sin_contrastar")
        self.assertEqual(rec2["umbrales"]["margen_minimo"]["origen"], "peticion")


class Rechazos(C.ConCarpeta):
    def test_una_medida_sin_laminado_da_pieza_sin_masa_y_no_se_estima(self):
        rec, _ = self.rodilla(modo="sin_masa")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "pieza_sin_masa"))
        self.assertIn("muslo", rec["mensaje"])
        self.assertEqual((rec["datos"]["masas"], rec["datos"]["mjcf"], rec["datos"]["cargas"]), ([], None, None))
        self.assertFalse(rec["completo"])

    def test_la_medida_de_otro_solido(self):
        otra = R.ficheros(R.replace(R.SERIE, tobillo_y=40.0))[R.TIBIA]
        rec, _ = self.rodilla(medidas_de={R.TIBIA: otra})
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "medida_de_otro_solido"))
        self.assertIn("medidas/tibia.medir.json", rec["mensaje"])

    def test_una_medida_que_no_es_un_recibo_de_medir(self):
        lanzar = self.t / "l"
        lanzar.mkdir()
        ficheros, _ = PS.ficheros(modo="sin_masa")
        ficheros["medidas/tibia.medir.json"] = b'{"formato": "talos-recibo/1", "orden": "se_imprime"}'
        self.dejar(ficheros, lanzar)
        entradas, _ = C.entradas_de(PS.PETICION)
        rec = self.correr(entradas, lanzar=lanzar)[0]
        self.assertEqual((rec["codigo"], rec["veredicto"]), ("medida_invalida", "rechazado"))
        self.assertIn("se_imprime", rec["mensaje"])

    def test_dos_medidas_del_mismo_solido(self):
        lanzar = self.t / "l"
        lanzar.mkdir()
        ficheros, _ = PS.ficheros(modo="sin_masa")
        ficheros["medidas/otra.medir.json"] = ficheros["medidas/tibia.medir.json"]
        self.dejar(ficheros, lanzar)
        entradas, _ = C.entradas_de({**PS.PETICION, "medidas": [*PS.PETICION["medidas"], "medidas/otra.medir.json"]})
        rec = self.correr(entradas, lanzar=lanzar)[0]
        self.assertEqual(rec["codigo"], "medida_invalida")
        self.assertIn("two measurements of the same solid", rec["mensaje"])

    def test_sin_base_sin_actuador_y_sin_juntas(self):
        c = R.conjunto()
        del c["base"]
        rec, _ = self.rodilla(c=c, nombre="sin_base")
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("base", rec["mensaje"])
        c = R.conjunto()
        del c["juntas"][0]["actuador"]
        rec, _ = self.rodilla(c=c, nombre="sin_actuador")
        self.assertEqual(rec["codigo"], "conjunto_invalido")
        self.assertIn("has no actuator", rec["mensaje"])
        c = R.conjunto()
        c["juntas"] = []
        rec, _ = self.rodilla(c=c, nombre="sin_juntas")
        self.assertEqual((rec["codigo"], rec["veredicto"]), ("sin_juntas", "rechazado"))

    def test_una_gravedad_nula_es_conjunto_invalido_y_no_un_trabajo_caido(self):
        c = R.conjunto()
        c["gravedad"] = [0, 0, 0]
        rec, _ = self.rodilla(c=c, nombre="sin_gravedad")
        self.assertEqual((rec["codigo"], rec["veredicto"]), ("conjunto_invalido", "rechazado"))
        self.assertIn("gravity", rec["mensaje"])

    def test_ficha_sin_bloque_actuador_y_sin_masa(self):
        f = json.loads(R.texto_ficha())
        f["tipo"] = "pasivo"
        del f["actuador"]
        rec, _ = self.rodilla(ficha=R.texto_json(f), nombre="pasivo")
        self.assertEqual((rec["codigo"], rec["veredicto"]), ("ficha_sin_actuador", "rechazado"))
        self.assertIn("servo_rodilla", rec["mensaje"])
        f = json.loads(R.texto_ficha())
        f["masa_g"] = {"valor": None, "estado": "no_publicado"}
        rec, _ = self.rodilla(ficha=R.texto_json(f), nombre="sin_masa")
        self.assertEqual((rec["codigo"], rec["veredicto"]), ("ficha_incompleta", "no_evaluable"))
        self.assertIn("the mass", rec["mensaje"])


class ModeloRoto(C.ConCarpeta):
    def test_un_mjcf_que_mujoco_no_carga_no_se_da_por_bueno(self):
        from talos_trabajadores.simula import modelo as MO
        real = MO.inercial

        def roto(lista):
            t = real(lista)
            return t.replace('mass="', 'mass="-') if t and any(m.tipo == "pieza" and m.id == "tibia" for m in lista) \
                else t
        with mock.patch.object(MO, "inercial", roto):
            rec, salida = self.rodilla()
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "modelo_no_carga"))
        self.assertTrue((salida.parent / rec["datos"]["mjcf"]["ruta"]).is_file())
        self.assertIsNone(rec["datos"]["cargas"])
        self.assertEqual(rec["datos"]["juntas"], [])

    def test_una_masa_del_modelo_que_no_es_la_suma_da_masa_no_cuadra(self):
        from talos_trabajadores.simula import modelo as MO
        real = MO.masa_g
        with mock.patch.object(MO, "masa_g", lambda model: real(model) * (1 + 1e-5)):
            rec, _ = self.rodilla()
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "masa_no_cuadra"))


if __name__ == "__main__":
    unittest.main()
