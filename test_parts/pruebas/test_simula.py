"""Las probetas de contracts/cases/simulate.json (SIMULA): una por caso (rodilla-justa y rodilla-a-menos-tension
comparten la suya), con su ficha; dejan lo que nombra la petición de su caso y nada más, con los mismos bytes en cada
pasada (sin Bambu Studio: el laminado de verdad no es determinista) y nada a medias; sin Bambu Studio, las de
SIMULA_LAMINAN dicen sus dos medidas en `not_generated`. Los conjuntos y las fichas cumplen su esquema, y cada medida
es de su STEP (su huella) y cumple el contrato de `measure`."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_parts import ENCAJA, LAMINAN, MEDIR, PROBETAS, SIMULA, SIMULA_LAMINAN, SOLIDOS
from test_parts import _rodilla as R
from test_parts import _simula as PS
from test_parts.pruebas.test_probetas import RAIZ, ConCarpeta, arbol, cargar

CASOS = RAIZ / "contracts" / "cases" / "simulate.json"
ESQUEMA_CONJUNTO = json.loads((RAIZ / "contracts" / "assembly.schema.json").read_text(encoding="utf-8"))
ESQUEMA_FICHA = json.loads((RAIZ / "contracts" / "datasheet.schema.json").read_text(encoding="utf-8"))
DECLARACION_MEDIR = json.loads((RAIZ / "contracts" / "commands" / "measure.json").read_text(encoding="utf-8"))
LAMINADO = {*PS.IMPRESIONES.values(), *PS.MEDIDAS.values()}      # lo que no hacen sin Bambu Studio las que laminan
SIN_BAMBU = {k: v for k, v in os.environ.items() if k != "BAMBU_APPIMAGE"}


def casos() -> dict:
    return {c["id"]: c for c in json.loads(CASOS.read_text(encoding="utf-8"))["cases"]}


def nombrados(caso: dict) -> set:
    pet = {**PS.PETICION, **caso["request"]}
    return {pet["assembly"], *pet["solids"], *pet.get("datasheets", []), *pet["measure_receipts"]}


def errores(objeto, esquema) -> list:
    from jsonschema import Draft202012Validator
    return [e.message for e in Draft202012Validator(esquema).iter_errors(objeto)]


class ProbetasDeSimula(ConCarpeta):
    def test_cada_caso_de_la_tabla_nombra_una_de_ellas_y_cada_una_tiene_su_ficha_y_su_caso(self):
        cs = casos()
        self.assertEqual(sorted({c["test_part"] for c in cs.values()}), sorted(f"test_parts/{n}.py" for n in SIMULA))
        self.assertEqual(set(SIMULA) & (set(PROBETAS) | set(SOLIDOS) | set(MEDIR) | set(LAMINAN) | set(ENCAJA)), set())
        self.assertLessEqual(set(SIMULA_LAMINAN), set(SIMULA))
        for nombre in SIMULA:
            with self.subTest(probeta=nombre):
                ficha = cargar(nombre).FICHA
                self.assertEqual(ficha["name"], nombre)
                self.assertTrue(ficha["what_it_tests"])
                self.assertIsInstance(ficha["upper_bounds"], dict)
                primero = next(i for i, c in cs.items() if c["test_part"] == f"test_parts/{nombre}.py")
                self.assertEqual(ficha["case"], primero)

    @mock.patch.dict(os.environ, SIN_BAMBU, clear=True)
    def test_cada_una_deja_lo_que_nombra_su_caso_con_los_mismos_bytes_en_dos_pasadas_y_sin_parciales(self):
        cs = casos()
        for nombre in SIMULA:
            with self.subTest(probeta=nombre):
                mod = cargar(nombre)
                caso = cs[mod.FICHA["case"]]
                a, b = Path(tempfile.mkdtemp(dir=self.tmp)), Path(tempfile.mkdtemp(dir=self.tmp))
                escritos = mod.generar(a)
                mod.generar(b)
                self.assertEqual(arbol(a), arbol(b))
                self.assertEqual(sorted(str(p.relative_to(a)) for p in escritos), sorted(arbol(a)))
                self.assertEqual([p for p in a.rglob("*") if p.name.startswith(".")], [])
                no = mod.no_generados() if nombre in SIMULA_LAMINAN else {}
                self.assertEqual(set(no), LAMINADO if nombre in SIMULA_LAMINAN else set())
                # además, la impresión con la que se hizo cada medida: sin ella no se puede publicar (D-143)
                con_impresion = {p for p in (*arbol(a), *no) if p.endswith(".prints.json")}
                self.assertEqual(set(arbol(a)) | set(no), nombrados(caso) | con_impresion)
                huellas = {hashlib.sha256((a / p).read_bytes()).hexdigest() for p in con_impresion if p not in no}
                usadas = {e["sha256"] for m in a.glob("medidas/*.json")
                          for e in json.loads(m.read_text(encoding="utf-8"))["inputs"] if e["role"] == "print_receipt"}
                self.assertEqual(huellas, usadas)

    @mock.patch.dict(os.environ, SIN_BAMBU, clear=True)
    def test_conjuntos_y_fichas_cumplen_su_esquema_y_cada_medida_es_de_su_step_y_cumple_su_contrato(self):
        for nombre in SIMULA:
            with self.subTest(probeta=nombre):
                d = Path(tempfile.mkdtemp(dir=self.tmp))
                cargar(nombre).generar(d)
                c = json.loads((d / R.CONJUNTO).read_text(encoding="utf-8"))
                self.assertEqual(errores(c, ESQUEMA_CONJUNTO), [])
                for ficha in d.glob("datasheets/*.json"):
                    self.assertEqual(errores(json.loads(ficha.read_text(encoding="utf-8")), ESQUEMA_FICHA), [])
                for medida in d.glob("medidas/*.json"):
                    r = json.loads(medida.read_text(encoding="utf-8"))
                    # sin Bambu Studio, las medidas son sin laminado (a mirar), salvo las de las dos patas, que
                    # llevan el laminado sintético a propósito (medido)
                    esperado = "passes" if nombre in ("simula_pata_cadena", "simula_pata_dos_servos") else "to_review"
                    self.assertEqual((r["command"], r["verdict"]), ("measure", esperado))
                    self.assertEqual(errores(r["data"], DECLARACION_MEDIR["data"]), [])
                    [solido] = [e for e in r["inputs"] if e["role"] == "solid"]
                    step = d / solido["path"]
                    if nombre == "simula_rodilla_medida_ajena" and solido["path"] == R.TIBIA:
                        self.assertNotEqual(hashlib.sha256(step.read_bytes()).hexdigest(), solido["sha256"])
                    elif step.exists():
                        self.assertEqual(hashlib.sha256(step.read_bytes()).hexdigest(), solido["sha256"])

    def test_la_ficha_toda_medida_es_sintetica_lo_dice_y_cumple_el_esquema(self):
        f = json.loads(PS.ficha_toda_medida())
        self.assertEqual(errores(f, ESQUEMA_FICHA), [])
        self.assertEqual(f["actuator"]["stall_torque"][1]["torque_nm"]["status"], "measured")
        self.assertIn("SYNTHETIC", f["actuator"]["stall_torque"][1]["torque_nm"]["note"])
        self.assertEqual(f["center_of_mass_mm"]["status"], "measured")

    @mock.patch.dict(os.environ, SIN_BAMBU, clear=True)
    def test_el_ejecutable_imprime_json_y_sale_con_0_y_sin_bambu_dice_lo_que_no_hizo(self):
        for nombre in ("simula_rodilla", "simula_rodilla_sin_base"):
            with self.subTest(probeta=nombre):
                d = Path(tempfile.mkdtemp(dir=self.tmp))
                r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / f"{nombre}.py"), "--output", str(d)],
                                   capture_output=True, text=True, timeout=300, env=SIN_BAMBU)
                self.assertEqual(r.returncode, 0, r.stderr)
                salida = json.loads(r.stdout)
                self.assertEqual(salida["datasheet"]["name"], nombre)
                self.assertEqual(set(salida.get("not_generated", {})),
                                 LAMINADO if nombre in SIMULA_LAMINAN else set())
                r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / f"{nombre}.py"), "--output",
                                    str(d / "no_existe")], capture_output=True, text=True, timeout=300, env=SIN_BAMBU)
                self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
