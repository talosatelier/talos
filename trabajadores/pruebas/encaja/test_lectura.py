"""Leer y validar lo que llega: la petición (sin código: PeticionMal), el conjunto (`conjunto_invalido` con el motivo
llano), las rutas que nombra y no han llegado (`referencia_sin_entrada`), las fichas (`ficha_invalida`), los STEP
(`solido_ilegible`) y los datos de ficha sin valor que hacen falta (`ficha_incompleta`). Cada recibo, validado contra
contratos/."""

from __future__ import annotations

import copy
import json
import unittest

from talos_trabajadores.encaja import PeticionMal, encaja
from talos_trabajadores.encaja.conjunto import numero

from . import _comun as C


class Peticion(C.ConCarpeta):
    def test_paso_grados_que_no_es_un_numero_mayor_que_cero_o_un_parametro_desconocido_no_dan_recibo(self):
        c, solidos = C.dos_piezas()
        entradas = self.escribir(c, solidos)
        for parametros, palabra in (({"paso_grados": 0}, "paso_grados"), ({"paso_grados": "5"}, "paso_grados"),
                                    ({"otro": 1}, "otro")):
            with self.subTest(parametros=parametros):
                base = self.t / f"p{len(list(self.t.iterdir()))}"
                base.mkdir()
                trabajo = C.montar(self.lanzar, base, entradas, parametros)
                with self.assertRaisesRegex(PeticionMal, palabra):
                    encaja(trabajo, base, self.t / "salida")

    def test_sin_conjunto_o_con_dos_no_hay_recibo(self):
        c, solidos = C.dos_piezas()
        entradas = self.escribir(c, solidos)
        (self.lanzar / "otro.json").write_text(json.dumps(c))
        for nombre, ents in (("sin", entradas[1:]), ("dos", entradas + [("conjunto", "otro.json")])):
            with self.subTest(nombre):
                base = self.t / nombre
                base.mkdir()
                with self.assertRaisesRegex(PeticionMal, "conjunto"):
                    encaja(C.montar(self.lanzar, base, ents), base, self.t / "salida")


class ConjuntoInvalido(C.ConCarpeta):
    def invalido(self, c: dict, palabras, solidos=None, fichas=None) -> dict:
        solidos = solidos if solidos is not None else C.dos_piezas()[1]
        rec = self.encaja(c, solidos, fichas, validar=False, nombre=f"t{len(list(self.t.iterdir()))}")
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("rechazado", "conjunto_invalido", False),
                         rec["mensaje"])
        for p in palabras:
            self.assertIn(p, rec["mensaje"])
        self.assertTrue(rec["mensaje"].startswith("The assembly is not valid: "))
        return rec

    def test_un_fichero_que_no_es_json_o_no_es_un_conjunto_se_rechaza(self):
        c, solidos = C.dos_piezas()
        entradas = self.escribir(c, solidos)
        for contenido, palabra in (("{roto", "JSON"), (json.dumps({"formato": "otro/1"}), "talos-conjunto/1"),
                                   (json.dumps([1, 2]), "talos-conjunto/1")):
            with self.subTest(palabra=palabra):
                (self.lanzar / "conjunto.json").write_text(contenido)
                rec = self.correr(entradas, nombre=f"t{len(list(self.t.iterdir()))}")[0]
                self.assertEqual(rec["codigo"], "conjunto_invalido")
                self.assertIn(palabra, rec["mensaje"])

    def test_an_integer_too_large_for_a_float_is_not_a_number_and_does_not_blow_up(self):
        """JSON allows integers of any length. `numero` is also used by simula, aguanta, generar and exportar; the rest stays as it was."""
        for x, is_one in ((10 ** 400, False), (-10 ** 400, False), (10 ** 300, True), (0, True), (-2.5, True), (float("inf"), False),
                          (float("nan"), False), (True, False), ("1", False), (None, False), ([1], False)):
            with self.subTest(f"{x!s:.12}"):
                self.assertIs(is_one, numero(x))
        c, _ = C.dos_piezas()
        c["piezas"][0]["colocacion"]["posicion_mm"][0] = 10 ** 400
        self.invalido(c, ["posicion_mm is not three numbers"])

    def test_identificadores_repetidos_entre_cuerpos_uniones_juntas_holguras_o_pasos(self):
        c, _ = C.dos_piezas()
        casos = []
        d = copy.deepcopy(c)
        d["piezas"][1]["id"] = "abajo"
        casos.append((d, ["abajo", "repeated"]))
        d = copy.deepcopy(c)
        d["uniones"][0]["id"] = "arriba"
        casos.append((d, ["arriba", "repeated"]))
        d = copy.deepcopy(c)
        d["montaje"][1]["paso"] = "placa_de_arriba"
        casos.append((d, ["placa_de_arriba", "repeated"]))
        d = copy.deepcopy(c)
        d["holguras"][0]["nombre"] = "t1"
        casos.append((d, ["t1", "repeated"]))
        for d, palabras in casos:
            with self.subTest(palabras=palabras):
                self.invalido(d, palabras)

    def test_referencias_a_lo_que_no_existe(self):
        c, _ = C.dos_piezas()
        casos = []
        d = copy.deepcopy(c)
        d["uniones"][0]["une"] = ["arriba", "fantasma"]
        casos.append((d, ["fantasma"]))
        d = copy.deepcopy(c)
        d["holguras"][0]["entre"] = ["arriba", "fantasma"]
        casos.append((d, ["fantasma"]))
        d = copy.deepcopy(c)
        d["montaje"][0]["mueve"] = ["fantasma"]
        casos.append((d, ["fantasma"]))
        d = copy.deepcopy(c)
        d["base"] = "fantasma"
        casos.append((d, ["fantasma", "base"]))
        d = copy.deepcopy(c)
        d["juntas"] = [{"id": "j", "tipo": "giro", "padre": "abajo", "hijo": "fantasma",
                        "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}, "limites_grados": [-10, 10]}]
        casos.append((d, ["fantasma", "j"]))
        for d, palabras in casos:
            with self.subTest(palabras=palabras):
                self.invalido(d, palabras)

    def test_junta_de_un_cuerpo_con_el_mismo_actuador_que_no_es_componente_y_vectores_nulos(self):
        c, _ = C.dos_piezas()
        junta = {"id": "j", "tipo": "giro", "padre": "abajo", "hijo": "arriba",
                 "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}, "limites_grados": [-10, 10]}
        casos = []
        d = copy.deepcopy(c)
        d["juntas"] = [{**junta, "hijo": "abajo"}]
        casos.append((d, ["j", "abajo", "to itself"]))
        d = copy.deepcopy(c)
        d["juntas"] = [{**junta, "actuador": "arriba"}]
        casos.append((d, ["arriba", "component"]))
        d = copy.deepcopy(c)
        d["juntas"] = [{**junta, "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 0]}}]
        casos.append((d, ["j", "zero vector"]))
        d = copy.deepcopy(c)
        d["uniones"][0]["eje"] = [0, 0, 0]
        casos.append((d, ["t1", "zero vector"]))
        d = copy.deepcopy(c)
        d["montaje"][0]["direccion"] = [0, 0, 0]
        casos.append((d, ["placa_de_arriba", "zero vector"]))
        d = copy.deepcopy(c)
        d["juntas"] = [{**junta, "limites_grados": [10, 20]}]
        casos.append((d, ["j", "zero"]))
        for d, palabras in casos:
            with self.subTest(palabras=palabras):
                self.invalido(d, palabras)

    def test_una_designacion_que_no_es_metrica_por_largo_se_rechaza(self):
        c, _ = C.dos_piezas()
        for designacion in ("M2", "tornillo", "Mx6", "M2x0"):
            with self.subTest(designacion=designacion):
                d = copy.deepcopy(c)
                d["uniones"][0]["tornillo"]["designacion"] = designacion
                self.invalido(d, ["t1", designacion])

    def test_una_fijacion_que_no_esta_en_la_ficha_o_no_rosca_en_un_componente(self):
        c, solidos = C.dos_piezas()
        ficha = C.ficha_bloque(fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 3}])
        d = copy.deepcopy(c)
        d["componentes"] = [{"id": "bloque", "ficha": "fichas/bloque.json", "colocacion": {"posicion_mm": [0, 0, 0]}}]
        d["uniones"][0]["une"] = ["arriba", "abajo", "bloque"]
        d["uniones"][0]["fijacion"] = "f9"
        self.invalido(d, ["f9", "bloque"], solidos, {"fichas/bloque.json": ficha})
        d["uniones"][0]["une"] = ["arriba", "abajo"]
        d["uniones"][0]["fijacion"] = "f1"
        self.invalido(d, ["t1", "abajo", "component"], solidos, {"fichas/bloque.json": ficha})

    def test_un_campo_que_el_esquema_no_admite_se_rechaza_nombrandolo(self):
        c, _ = C.dos_piezas()
        d = copy.deepcopy(c)
        d["piezas"][0]["masa_g"] = 3
        self.invalido(d, ["masa_g"])


class OtrosRechazos(C.ConCarpeta):
    def test_un_step_que_nombra_el_conjunto_y_no_llega_es_referencia_sin_entrada(self):
        c, solidos = C.dos_piezas()
        entradas = [e for e in self.escribir(c, solidos) if e[1] != "piezas/arriba.step"]
        rec = self.correr(entradas)[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "referencia_sin_entrada"))
        self.assertEqual(rec["mensaje"], "The assembly names piezas/arriba.step and that file has not come in as an "
                                         "input.")

    def test_una_ficha_que_llega_como_solido_tampoco_vale(self):
        c, solidos = C.dos_piezas()
        c["componentes"] = [{"id": "bloque", "ficha": "fichas/bloque.json", "colocacion": {"posicion_mm": [20, 0, 0]}}]
        entradas = self.escribir(c, solidos, {"fichas/bloque.json": C.ficha_bloque()})
        entradas = [("solido", r) if r == "fichas/bloque.json" else (p, r) for p, r in entradas]
        rec = self.correr(entradas)[0]
        self.assertEqual(rec["codigo"], "referencia_sin_entrada")
        self.assertIn("fichas/bloque.json", rec["mensaje"])

    def test_una_ficha_rota_es_ficha_invalida(self):
        c, solidos = C.dos_piezas()
        c["componentes"] = [{"id": "bloque", "ficha": "fichas/bloque.json", "colocacion": {"posicion_mm": [20, 0, 0]}}]
        rota = C.ficha_bloque()
        rota["formas"][0]["max"] = [-5, 5, 0]
        sin_eje = C.ficha_bloque(fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 3}])
        sin_eje["fijaciones"][0]["eje"] = [0, 0, 0]
        for ficha, palabra in ((rota, "min < max"), (sin_eje, "eje")):
            with self.subTest(palabra=palabra):
                rec = self.encaja(c, solidos, {"fichas/bloque.json": ficha}, validar=False,
                                  nombre=f"t{len(list(self.t.iterdir()))}")
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "ficha_invalida"))
                self.assertIn("fichas/bloque.json", rec["mensaje"])
                self.assertIn(palabra, rec["mensaje"])

    def test_un_step_cortado_o_con_dos_solidos_es_solido_ilegible(self):
        c, solidos = C.dos_piezas()
        entradas = self.escribir(c, solidos)
        datos = (self.lanzar / "piezas/arriba.step").read_bytes()
        (self.lanzar / "piezas/arriba.step").write_bytes(datos[: len(datos) // 2])
        rec = self.correr(entradas, nombre="cortado")[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_ilegible"))
        self.assertIn("piezas/arriba.step", rec["mensaje"])
        self.assertIn("cut short", rec["mensaje"])
        dos = C.caja(0, 0, 0, 1, 1, 1).union(C.caja(5, 5, 0, 6, 6, 1)).val()
        C.step(dos, self.lanzar / "piezas/arriba.step")
        rec = self.correr(entradas, nombre="dos")[0]
        self.assertEqual(rec["codigo"], "solido_ilegible")
        self.assertIn("2 solids", rec["mensaje"])

    def test_un_dato_de_ficha_sin_valor_que_hace_falta_es_ficha_incompleta(self):
        c, solidos = C.dos_piezas()
        c["componentes"] = [{"id": "bloque", "ficha": "fichas/bloque.json",
                             "colocacion": {"posicion_mm": [0, 0, 0]}}]
        c["uniones"][0]["une"] = ["arriba", "abajo", "bloque"]
        c["uniones"][0]["fijacion"] = "f1"
        c["montaje"][0]["mueve"] = ["arriba", "bloque"]
        ficha = C.ficha_bloque(fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 3}])
        ficha["fijaciones"][0]["posicion_mm"] = {"valor": None, "estado": "sin_leer"}
        rec = self.encaja(c, solidos, {"fichas/bloque.json": ficha})
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                         ("no_evaluable", "ficha_incompleta", False))
        self.assertEqual(rec["mensaje"], "The datasheet of bloque is missing a value this command needs: the position "
                                         "of fixing f1 (sin_leer).")

    def test_la_ficha_del_xl330_sin_eje_del_actuador_es_ficha_incompleta(self):
        ficha = copy.deepcopy(C.FICHA_XL330)
        ficha["actuador"]["eje"]["punto_mm"] = {"valor": None, "estado": "no_publicado"}
        rec = self.rodilla(fichas={C.FICHA_XL330_RUTA: ficha})
        self.assertEqual(rec["codigo"], "ficha_incompleta")
        self.assertIn("the actuator's axis", rec["mensaje"])


if __name__ == "__main__":
    unittest.main()
