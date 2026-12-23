"""aguanta sobre la rodilla sana sintética (test_parts/_aguanta.py): cada código que no sale en la tabla, la cinemática
propia frente al fichero de cargas (prueba 10), el caso de bloqueo construido (prueba 11), el «pasa» con material
contrastado, el parámetro coeficiente_min y los rechazos de la tabla de materiales."""

from __future__ import annotations

import copy
import json
import unittest

import numpy as np

from talos_trabajadores.aguanta import CODIGOS, PeticionMal
from talos_trabajadores.aguanta import cinematica as CI
from talos_trabajadores.aguanta import operacion as O

from . import _comun as C
from ._comun import PA, R


class Rodilla(C.ConCarpeta):
    @classmethod
    def setUpClass(cls):
        cls.base, no = C.sana()
        assert no == {}

    def con_cambio(self, nombre: str, **cambios) -> dict:
        f = dict(self.base)
        f.update(cambios)
        return self.con(f, nombre=nombre)[0]

    def test_cada_codigo_que_no_sale_en_la_tabla_sale_aqui(self):
        from test_parts import _simula as PS
        vistos = {}
        c = json.loads(self.base[R.CONJUNTO])
        sin_juntas = copy.deepcopy(c)
        sin_juntas["juntas"] = []
        ficha = json.loads(self.base[R.FICHA])
        pasiva = copy.deepcopy(ficha)
        pasiva["tipo"] = "pasivo"
        del pasiva["actuador"]
        sin_masa = copy.deepcopy(ficha)
        sin_masa["masa_g"] = {"valor": None, "estado": "no_publicado"}
        otra_tibia = R.ficheros()[R.TIBIA]
        medidas = PA.PETICION["medidas"]
        casos = {
            "conjunto_invalido": {R.CONJUNTO: b"{"},
            "sin_juntas": {R.CONJUNTO: R.texto_json(sin_juntas)},
            "ficha_invalida": {R.FICHA: b"{"},
            "ficha_sin_actuador": {R.FICHA: R.texto_json(pasiva)},
            "ficha_incompleta": {R.FICHA: R.texto_json(sin_masa)},
            "solido_ilegible": {R.TIBIA: self.base[R.TIBIA][:2000]},
            "medida_invalida": {medidas[1]: b"{"},
            "medida_de_otro_solido": {medidas[1]: PS.recibo_de_medir(R.TIBIA, otra_tibia)},
            "pieza_sin_masa": {medidas[1]: PS.recibo_de_medir(R.TIBIA, self.base[R.TIBIA])},
            "impresion_invalida": {PA.IMPRESIONES[R.TIBIA]: self.base[medidas[1]]},
        }
        for codigo, cambio in casos.items():
            with self.subTest(codigo=codigo):
                rec = self.con_cambio(codigo, **cambio)
                self.assertEqual(rec["codigo"], codigo, rec["mensaje"])
                vistos[codigo] = rec
        self.assertIn("se_imprime", vistos["impresion_invalida"]["mensaje"])
        tabla = {x["espera"]["codigo"] for x in C.CASOS if "error" not in x["espera"]}
        # «aguanta» (pasa) lo da test_con_nada_a_mirar_y_material_contrastado_da_aguanta, y «recibo_demasiado_grande»,
        # test_recibo_grande.test_si_ni_asi_cabe_lo_dice_y_el_calculo_queda_publicado
        self.assertEqual(set(CODIGOS) - tabla - set(vistos), {"aguanta", "recibo_demasiado_grande"})

    def test_sin_el_recibo_de_simula_que_saco_las_cargas_no_hay_veredicto(self):
        simula = json.loads(self.base[PA.SIMULACION])
        sin_cargas = copy.deepcopy(simula)
        del sin_cargas["datos"]["cargas"]
        casos = {"b": (b"{", "it cannot be read as JSON"), "lista": (b"[]", "it is not a talos-recibo/1 receipt"),
                 "cargas": (self.base[PA.CARGAS], "it is not a talos-recibo/1 receipt"),
                 "impresion": (self.base[PA.IMPRESIONES[R.TIBIA]], "not of simula"),
                 "sin": (json.dumps(sin_cargas).encode(), "wrote no loads file")}
        for nombre, (dentro, dice) in casos.items():
            with self.subTest(simulacion=nombre):
                rec = self.con_cambio(f"simula_{nombre}", **{PA.SIMULACION: dentro})
                self.assertEqual(rec["codigo"], "simulacion_invalida", rec["mensaje"])
                self.assertIn(dice, rec["mensaje"])
        # las mismas cargas con otros bytes tampoco son las publicadas
        otras = json.dumps(json.loads(self.base[PA.CARGAS])).encode()
        rec = self.con_cambio("otras", **{PA.CARGAS: otras})
        self.assertEqual(rec["codigo"], "cargas_de_otra_simula", rec["mensaje"])
        self.assertIsNone(rec["datos"]["coeficiente_min"])

    def test_la_cinematica_propia_pone_cada_corte_en_su_punto_y_ve_un_punto_movido(self):
        cargas = json.loads(self.base[PA.CARGAS])
        c = json.loads(self.base[R.CONJUNTO])
        uniones = {u["id"]: u for u in c["uniones"]}
        rec = self.con(self.base, nombre="sana")[0]
        self.assertEqual(rec["codigo"], "aguanta_sin_contrastar")
        # la tibia y sus tornillos giran con la rodilla; el muslo y los suyos, con la base
        from talos_trabajadores.simula import modelo as MO
        cuerpos = {"servo_rodilla": MO.Cuerpo("servo_rodilla", "b"),
                   "tibia": MO.Cuerpo("tibia", "t", "servo_rodilla", c["juntas"][0])}
        for caso in cargas["casos"]:
            P = CI.Postura(cuerpos, caso["postura"])
            for k in caso["cortes"]:
                cu = "tibia" if "tibia" in k["entre"] else "servo_rodilla"
                us = [x for i in k["interfaces"] for x in i["uniones"]]
                centro = np.mean([P.punto(cu, uniones[x]["posicion_mm"]) for x in us], axis=0)
                self.assertLess(np.linalg.norm(centro - k["punto_mm"]), 1e-6)
        for movido, codigo in ((0.0005, "aguanta_sin_contrastar"), (0.01, "cargas_invalidas")):
            m = copy.deepcopy(cargas)
            m["casos"][0]["cortes"][1]["punto_mm"][1] += movido
            rec = self.con_cambio(f"movido_{movido}", **C.otras_cargas(self.base, json.dumps(m).encode()))
            self.assertEqual(rec["codigo"], codigo, rec["mensaje"])

    def test_el_bloqueo_construye_muslo_servo_con_sostener_mas_delta_y_la_tibia_lleva_el_par_en_cada_estacion(self):
        rec, salida = self.con(self.base, nombre="bloqueo")
        cargas = json.loads(self.base[PA.CARGAS])
        sost = next(x for x in cargas["casos"] if x["id"] == "sostener_rodilla")
        bloq = next(x for x in cargas["casos"] if x["id"] == "bloqueo_rodilla")
        eje_s = next(k for k in sost["cortes"] if k["junta"] == "rodilla")["momento_eje_nm"]
        eje_b = next(k for k in bloq["cortes"] if k["junta"] == "rodilla")["momento_eje_nm"]
        delta = eje_b - eje_s
        self.assertAlmostEqual(eje_b, 0.52)
        fila = next(x for x in rec["datos"]["casos"] if x["id"] == "bloqueo_rodilla")
        self.assertAlmostEqual(fila["delta_nm"], delta, places=6)
        [hecho] = [k for k in fila["cortes"] if k["construido"]]
        self.assertEqual(hecho["entre"], ["muslo", "servo_rodilla"])
        m_sost = next(k for k in sost["cortes"] if k["entre"] == ["muslo", "servo_rodilla"])["momento_nm"]
        e = np.array([0.0, 0.0, 1.0])                       # el eje de la rodilla, con su padre en la base
        np.testing.assert_allclose(hecho["momento_nm"], np.asarray(m_sost) + delta * e, atol=1e-6)
        # la tibia en bloqueo: en cada estación, la rama del plato lleva a lo largo del eje el par de sostener de esa
        # estación más Δ (con el signo que más carga): entre Δ y 0,52 N·m; junto al corte, casi 0,52
        est = [x for x in C.estaciones(rec, salida) if x["pieza"] == "tibia" and x["caso"] == "bloqueo_rodilla"]
        self.assertTrue(est)
        cercanas = [x for x in est if x["m_eje_nm"] is not None and abs(x["m_eje_nm"]) >= delta - 1e-6]
        por_s = {}
        for x in cercanas:
            por_s.setdefault(x["s_mm"], []).append(abs(x["m_eje_nm"]))
        # en todas las estaciones por delante de los tornillos del plato (a r = 6 del eje); entre ellos va entrando
        # (las que van a lo largo de la pieza: en el puente entre los dos brazos, de través, el par es otro)
        # y hasta el pie (42): más allá, en el ojo de su tornillo, el par ya ha salido
        self.assertLessEqual({x["s_mm"] for x in est if 6 < x["s_mm"] <= 42 and x["u"][1] > 0.99}, set(por_s))
        for s, v in por_s.items():
            self.assertLessEqual(max(v), 0.52 + 1e-6)
        primera = min(s for s in por_s if s > 6)
        self.assertGreater(max(por_s[primera]), 0.50)

    def test_con_nada_a_mirar_y_material_contrastado_da_aguanta(self):
        from talos_trabajadores.aguanta import materiales as MA
        _, tabla = MA.leer(None)
        for m in tabla["materiales"].values():
            m["contrastado_con_probeta"] = True
            for k in ("traccion_xy_mpa", "traccion_z_mpa", "alargamiento_rotura_z_pct"):
                m[k]["estado"] = "probeta"
        f = {**self.base, "materiales/contrastada.json": json.dumps(tabla).encode()}
        rec, salida = self.con(f, peticion={"materiales": "materiales/contrastada.json"}, nombre="contrastada")
        self.assertEqual(rec["codigo"], "aguanta_sin_contrastar")       # quedan cosas a mirar (borde, roscas…)
        self.assertNotIn("material_sin_contrastar", {a["tipo"] for a in rec["datos"]["a_mirar"]})
        self.assertTrue(rec["datos"]["contrastado_con_probeta"])
        # el veredicto con nada a mirar: «aguanta», y su recibo cumple el contrato
        datos = {**rec["datos"], "a_mirar": []}

        class Ctx:
            coef_min, a_mirar, zonas = 1.0, [], []
        codigo, valores = O._codigo(Ctx(), datos, {})
        self.assertEqual(codigo, "aguanta")
        self.assertEqual(datos["lo_calculado"], {"coeficiente": datos["coeficiente_min"], "donde": datos["donde"]})
        entradas, _ = C.entradas_de({**PA.PETICION, "materiales": "materiales/contrastada.json"})
        base = self.t / "pasa" / "entradas"
        base.mkdir(parents=True)
        trabajo = C.montar(self.t / "lanzar_contrastada", base, entradas)
        pet = O.peticion.leer(trabajo, base)
        r = O._recibo(trabajo, pet, codigo, valores, datos, None, {"casos": 2, "cortes": 3, "tornillos": 10,
                                                                     "piezas": 1, "estaciones": 30})
        self.assertEqual(r["veredicto"], "pasa")
        self.assertEqual(C.errores_de_contrato(r, trabajo, salida), [])

    def test_coeficiente_min_y_paso_de_seccion(self):
        rec = self.con(self.base, parametros={"coeficiente_min": 1.5}, nombre="min15")[0]
        self.assertEqual(rec["codigo"], "seccion_no_aguanta")
        self.assertIn("minimum 1.5", rec["mensaje"])
        self.assertEqual(rec["umbrales"]["coeficiente_min"]["origen"], "peticion")
        rec = self.con(self.base, parametros={"paso_seccion_mm": 2.0}, nombre="paso2")[0]
        self.assertEqual(rec["codigo"], "aguanta_sin_contrastar")
        for malo in (0, 6, True, "1"):
            with self.subTest(paso=malo), self.assertRaises(PeticionMal):
                self.con(self.base, parametros={"paso_seccion_mm": malo}, nombre=f"malo_{malo!s}")

    def test_tablas_de_materiales_que_no_valen(self):
        from talos_trabajadores.aguanta import materiales as MA
        _, tabla = MA.leer(None)
        cero = copy.deepcopy(tabla)
        cero["materiales"]["PLA"]["traccion_xy_mpa"]["valor"] = 0
        doble = copy.deepcopy(tabla)
        doble["materiales"]["pla"] = doble["materiales"]["PLA"]
        for nombre, contenido, palabra in (("cero", json.dumps(cero).encode(), "> 0"),
                                           ("doble", json.dumps(doble).encode(), "upper and lower case"),
                                           ("rota", b"[", "JSON")):
            with self.subTest(tabla=nombre):
                f = {**self.base, "materiales/m.json": contenido}
                rec = self.con(f, peticion={"materiales": "materiales/m.json"}, nombre=f"mat_{nombre}")[0]
                self.assertEqual(rec["codigo"], "materiales_invalidos")
                self.assertIn(palabra, rec["mensaje"])


if __name__ == "__main__":
    unittest.main()
