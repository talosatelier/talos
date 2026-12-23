"""Leer y validar lo que llega: la petición (sin código: PeticionMal), el conjunto (`invalid_assembly` con el motivo
llano), las rutas que nombra y no han llegado (`reference_without_input`), las fichas (`invalid_datasheet`), los STEP
(`unreadable_solid`) y los datos de ficha sin valor que hacen falta (`incomplete_datasheet`). Cada recibo, validado contra
contracts/."""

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
        for parametros, palabra in (({"step_deg": 0}, "step_deg"), ({"step_deg": "5"}, "step_deg"),
                                    ({"otro": 1}, "otro")):
            with self.subTest(parametros=parametros):
                base = self.t / f"p{len(list(self.t.iterdir()))}"
                base.mkdir()
                trabajo = C.montar(self.lanzar, base, entradas, parametros)
                with self.assertRaisesRegex(PeticionMal, palabra):
                    encaja(trabajo, base, self.t / "output")

    def test_sin_conjunto_o_con_dos_no_hay_recibo(self):
        c, solidos = C.dos_piezas()
        entradas = self.escribir(c, solidos)
        (self.lanzar / "otro.json").write_text(json.dumps(c))
        for nombre, ents in (("sin", entradas[1:]), ("dos", entradas + [("assembly", "otro.json")])):
            with self.subTest(nombre):
                base = self.t / nombre
                base.mkdir()
                with self.assertRaisesRegex(PeticionMal, "assembly"):
                    encaja(C.montar(self.lanzar, base, ents), base, self.t / "output")


class ConjuntoInvalido(C.ConCarpeta):
    def invalido(self, c: dict, palabras, solidos=None, fichas=None) -> dict:
        solidos = solidos if solidos is not None else C.dos_piezas()[1]
        rec = self.encaja(c, solidos, fichas, validar=False, nombre=f"t{len(list(self.t.iterdir()))}")
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("rejected", "invalid_assembly", False),
                         rec["message"])
        for p in palabras:
            self.assertIn(p, rec["message"])
        self.assertTrue(rec["message"].startswith("The assembly is not valid: "))
        return rec

    def test_un_fichero_que_no_es_json_o_no_es_un_conjunto_se_rechaza(self):
        c, solidos = C.dos_piezas()
        entradas = self.escribir(c, solidos)
        for contenido, palabra in (("{roto", "JSON"), (json.dumps({"format": "otro/1"}), "talos-assembly/1"),
                                   (json.dumps([1, 2]), "talos-assembly/1")):
            with self.subTest(palabra=palabra):
                (self.lanzar / "assembly.json").write_text(contenido)
                rec = self.correr(entradas, nombre=f"t{len(list(self.t.iterdir()))}")[0]
                self.assertEqual(rec["code"], "invalid_assembly")
                self.assertIn(palabra, rec["message"])

    def test_an_integer_too_large_for_a_float_is_not_a_number_and_does_not_blow_up(self):
        """JSON allows integers of any length. `numero` is also used by simula, aguanta, generar and exportar; the rest stays as it was."""
        for x, is_one in ((10 ** 400, False), (-10 ** 400, False), (10 ** 300, True), (0, True), (-2.5, True), (float("inf"), False),
                          (float("nan"), False), (True, False), ("1", False), (None, False), ([1], False)):
            with self.subTest(f"{x!s:.12}"):
                self.assertIs(is_one, numero(x))
        c, _ = C.dos_piezas()
        c["parts"][0]["placement"]["position_mm"][0] = 10 ** 400
        self.invalido(c, ["position_mm is not three numbers"])

    def test_identificadores_repetidos_entre_cuerpos_uniones_juntas_holguras_o_pasos(self):
        c, _ = C.dos_piezas()
        casos = []
        d = copy.deepcopy(c)
        d["parts"][1]["id"] = "abajo"
        casos.append((d, ["abajo", "repeated"]))
        d = copy.deepcopy(c)
        d["connections"][0]["id"] = "arriba"
        casos.append((d, ["arriba", "repeated"]))
        d = copy.deepcopy(c)
        d["assembly_steps"][1]["step"] = "placa_de_arriba"
        casos.append((d, ["placa_de_arriba", "repeated"]))
        d = copy.deepcopy(c)
        d["clearances"][0]["name"] = "t1"
        casos.append((d, ["t1", "repeated"]))
        for d, palabras in casos:
            with self.subTest(palabras=palabras):
                self.invalido(d, palabras)

    def test_referencias_a_lo_que_no_existe(self):
        c, _ = C.dos_piezas()
        casos = []
        d = copy.deepcopy(c)
        d["connections"][0]["joins"] = ["arriba", "fantasma"]
        casos.append((d, ["fantasma"]))
        d = copy.deepcopy(c)
        d["clearances"][0]["between"] = ["arriba", "fantasma"]
        casos.append((d, ["fantasma"]))
        d = copy.deepcopy(c)
        d["assembly_steps"][0]["moves"] = ["fantasma"]
        casos.append((d, ["fantasma"]))
        d = copy.deepcopy(c)
        d["base"] = "fantasma"
        casos.append((d, ["fantasma", "base"]))
        d = copy.deepcopy(c)
        d["joints"] = [{"id": "j", "type": "revolute", "parent": "abajo", "child": "fantasma",
                        "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}, "limits_deg": [-10, 10]}]
        casos.append((d, ["fantasma", "j"]))
        for d, palabras in casos:
            with self.subTest(palabras=palabras):
                self.invalido(d, palabras)

    def test_junta_de_un_cuerpo_con_el_mismo_actuador_que_no_es_componente_y_vectores_nulos(self):
        c, _ = C.dos_piezas()
        junta = {"id": "j", "type": "revolute", "parent": "abajo", "child": "arriba",
                 "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}, "limits_deg": [-10, 10]}
        casos = []
        d = copy.deepcopy(c)
        d["joints"] = [{**junta, "child": "abajo"}]
        casos.append((d, ["j", "abajo", "to itself"]))
        d = copy.deepcopy(c)
        d["joints"] = [{**junta, "actuator": "arriba"}]
        casos.append((d, ["arriba", "component"]))
        d = copy.deepcopy(c)
        d["joints"] = [{**junta, "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 0]}}]
        casos.append((d, ["j", "zero vector"]))
        d = copy.deepcopy(c)
        d["connections"][0]["axis"] = [0, 0, 0]
        casos.append((d, ["t1", "zero vector"]))
        d = copy.deepcopy(c)
        d["assembly_steps"][0]["direction"] = [0, 0, 0]
        casos.append((d, ["placa_de_arriba", "zero vector"]))
        d = copy.deepcopy(c)
        d["joints"] = [{**junta, "limits_deg": [10, 20]}]
        casos.append((d, ["j", "zero"]))
        for d, palabras in casos:
            with self.subTest(palabras=palabras):
                self.invalido(d, palabras)

    def test_a_type_that_does_not_exist_is_refused_naming_the_one_that_does(self):
        c, _ = C.dos_piezas()
        joint = {"id": "j", "type": "revolute", "parent": "abajo", "child": "arriba",
                 "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]}, "limits_deg": [-10, 10]}
        for kind, row, schema in (("joints", joint, "joint"), ("connections", c["connections"][0], "connection")):
            with self.subTest(kind):
                says = C.ESQUEMA_CONJUNTO["$defs"][schema]["properties"]["type"]
                [admitted] = says.get("enum") or [says["const"]]
                self.invalido({**copy.deepcopy(c), kind: [{**row, "type": "welded"}]}, ["welded", f"is not `{admitted}`"])

    def test_una_designacion_que_no_es_metrica_por_largo_se_rechaza(self):
        c, _ = C.dos_piezas()
        for designacion in ("M2", "screw", "Mx6", "M2x0"):
            with self.subTest(designacion=designacion):
                d = copy.deepcopy(c)
                d["connections"][0]["screw"]["designation"] = designacion
                self.invalido(d, ["t1", designacion])

    def test_una_fijacion_que_no_esta_en_la_ficha_o_no_rosca_en_un_componente(self):
        c, solidos = C.dos_piezas()
        ficha = C.ficha_bloque(fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 3}])
        d = copy.deepcopy(c)
        d["components"] = [{"id": "bloque", "datasheet": "datasheets/bloque.json", "placement": {"position_mm": [0, 0, 0]}}]
        d["connections"][0]["joins"] = ["arriba", "abajo", "bloque"]
        d["connections"][0]["mounting_hole"] = "f9"
        self.invalido(d, ["f9", "bloque"], solidos, {"datasheets/bloque.json": ficha})
        d["connections"][0]["joins"] = ["arriba", "abajo"]
        d["connections"][0]["mounting_hole"] = "f1"
        self.invalido(d, ["t1", "abajo", "component"], solidos, {"datasheets/bloque.json": ficha})

    def test_un_campo_que_el_esquema_no_admite_se_rechaza_nombrandolo(self):
        c, _ = C.dos_piezas()
        d = copy.deepcopy(c)
        d["parts"][0]["mass_g"] = 3
        self.invalido(d, ["mass_g"])


class OtrosRechazos(C.ConCarpeta):
    def test_un_step_que_nombra_el_conjunto_y_no_llega_es_referencia_sin_entrada(self):
        c, solidos = C.dos_piezas()
        entradas = [e for e in self.escribir(c, solidos) if e[1] != "parts/arriba.step"]
        rec = self.correr(entradas)[0]
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "reference_without_input"))
        self.assertEqual(rec["message"], "The assembly names parts/arriba.step and that file has not come in as an "
                                         "input.")

    def test_una_ficha_que_llega_como_solido_tampoco_vale(self):
        c, solidos = C.dos_piezas()
        c["components"] = [{"id": "bloque", "datasheet": "datasheets/bloque.json", "placement": {"position_mm": [20, 0, 0]}}]
        entradas = self.escribir(c, solidos, {"datasheets/bloque.json": C.ficha_bloque()})
        entradas = [("solid", r) if r == "datasheets/bloque.json" else (p, r) for p, r in entradas]
        rec = self.correr(entradas)[0]
        self.assertEqual(rec["code"], "reference_without_input")
        self.assertIn("datasheets/bloque.json", rec["message"])

    def test_una_ficha_rota_es_ficha_invalida(self):
        c, solidos = C.dos_piezas()
        c["components"] = [{"id": "bloque", "datasheet": "datasheets/bloque.json", "placement": {"position_mm": [20, 0, 0]}}]
        rota = C.ficha_bloque()
        rota["shapes"][0]["max"] = [-5, 5, 0]
        sin_eje = C.ficha_bloque(fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 3}])
        sin_eje["mounting_holes"][0]["axis"] = [0, 0, 0]
        for ficha, palabra in ((rota, "min < max"), (sin_eje, "axis")):
            with self.subTest(palabra=palabra):
                rec = self.encaja(c, solidos, {"datasheets/bloque.json": ficha}, validar=False,
                                  nombre=f"t{len(list(self.t.iterdir()))}")
                self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_datasheet"))
                self.assertIn("datasheets/bloque.json", rec["message"])
                self.assertIn(palabra, rec["message"])

    def test_un_step_cortado_o_con_dos_solidos_es_solido_ilegible(self):
        c, solidos = C.dos_piezas()
        entradas = self.escribir(c, solidos)
        datos = (self.lanzar / "parts/arriba.step").read_bytes()
        (self.lanzar / "parts/arriba.step").write_bytes(datos[: len(datos) // 2])
        rec = self.correr(entradas, nombre="cut_short")[0]
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "unreadable_solid"))
        self.assertIn("parts/arriba.step", rec["message"])
        self.assertIn("cut short", rec["message"])
        dos = C.caja(0, 0, 0, 1, 1, 1).union(C.caja(5, 5, 0, 6, 6, 1)).val()
        C.step(dos, self.lanzar / "parts/arriba.step")
        rec = self.correr(entradas, nombre="dos")[0]
        self.assertEqual(rec["code"], "unreadable_solid")
        self.assertIn("2 solids", rec["message"])

    def test_un_dato_de_ficha_sin_valor_que_hace_falta_es_ficha_incompleta(self):
        c, solidos = C.dos_piezas()
        c["components"] = [{"id": "bloque", "datasheet": "datasheets/bloque.json",
                             "placement": {"position_mm": [0, 0, 0]}}]
        c["connections"][0]["joins"] = ["arriba", "abajo", "bloque"]
        c["connections"][0]["mounting_hole"] = "f1"
        c["assembly_steps"][0]["moves"] = ["arriba", "bloque"]
        ficha = C.ficha_bloque(fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 3}])
        ficha["mounting_holes"][0]["position_mm"] = {"value": None, "status": "not_read"}
        rec = self.encaja(c, solidos, {"datasheets/bloque.json": ficha})
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]),
                         ("not_evaluable", "incomplete_datasheet", False))
        self.assertEqual(rec["message"], "The datasheet of bloque is missing a value this command needs: the position "
                                         "of fixing f1 (not_read).")

    def test_la_ficha_del_xl330_sin_eje_del_actuador_es_ficha_incompleta(self):
        ficha = copy.deepcopy(C.FICHA_XL330)
        ficha["actuator"]["axis"]["point_mm"] = {"value": None, "status": "not_published"}
        rec = self.rodilla(fichas={C.FICHA_XL330_RUTA: ficha})
        self.assertEqual(rec["code"], "incomplete_datasheet")
        self.assertIn("the actuator's axis", rec["message"])


if __name__ == "__main__":
    unittest.main()
