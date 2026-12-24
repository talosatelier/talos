"""Las probetas de contracts/casos/aguanta.json (AGUANTA): una por caso (rodilla-pieza-sin-impresion y
solido-sin-pasar usan la sintética), con su ficha; dejan lo que nombra la petición de su caso y nada más, con los
mismos bytes en cada pasada (sin Bambu Studio) y nada a medias; sin Bambu Studio, las de AGUANTA_LAMINAN dicen sus
impresiones, sus medidas y sus cargas en `no_generados`. Los conjuntos cumplen su esquema, cada recibo de impresión y
de medida es de su STEP (su huella) y el fichero de cargas cumple el suyo y es del conjunto que dejan."""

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

from test_parts import AGUANTA, AGUANTA_LAMINAN, ENCAJA, LAMINAN, MEDIR, PROBETAS, SIMULA, SOLIDOS
from test_parts import _aguanta as PA
from test_parts import _rodilla as R
from test_parts import _pata_dos_servos as P2
from test_parts.pruebas.test_probetas import RAIZ, ConCarpeta, arbol, cargar

CASOS = RAIZ / "contracts" / "casos" / "aguanta.json"
ESQUEMA_CONJUNTO = json.loads((RAIZ / "contracts" / "conjunto.schema.json").read_text(encoding="utf-8"))
ESQUEMA_CARGAS = json.loads((RAIZ / "contracts" / "cargas.schema.json").read_text(encoding="utf-8"))
SIN_BAMBU = {k: v for k, v in os.environ.items() if k != "BAMBU_APPIMAGE"}


def casos() -> dict:
    return {c["id"]: c for c in json.loads(CASOS.read_text(encoding="utf-8"))["casos"]}


def nombrados(caso: dict) -> set:
    pet = {**PA.PETICION, **caso["peticion"]}
    out = {pet["conjunto"], *pet["solidos"], *pet.get("fichas", []), *pet["medidas"], *pet["impresiones"],
           pet["cargas"], pet["simulacion"]}
    if "materiales" in pet:
        out.add(pet["materiales"])
    return out


def errores(objeto, esquema) -> list:
    from jsonschema import Draft202012Validator
    return [e.message for e in Draft202012Validator(esquema).iter_errors(objeto)]


class ProbetasDeAguanta(ConCarpeta):
    def test_cada_caso_de_la_tabla_nombra_una_de_ellas_y_cada_una_tiene_su_ficha_y_su_caso(self):
        cs = casos()
        self.assertEqual(sorted({c["probeta"] for c in cs.values()}), sorted(f"test_parts/{n}.py" for n in AGUANTA))
        otras = set(PROBETAS) | set(SOLIDOS) | set(MEDIR) | set(LAMINAN) | set(ENCAJA) | set(SIMULA)
        self.assertEqual(set(AGUANTA) & otras, set())
        self.assertLessEqual(set(AGUANTA_LAMINAN), set(AGUANTA))
        for nombre in AGUANTA:
            with self.subTest(probeta=nombre):
                ficha = cargar(nombre).FICHA
                self.assertEqual(ficha["nombre"], nombre)
                self.assertTrue(ficha["que_prueba"])
                self.assertIsInstance(ficha["cotas"], dict)
                primero = next(i for i, c in cs.items() if c["probeta"] == f"test_parts/{nombre}.py")
                self.assertEqual(ficha["caso"], primero)

    @mock.patch.dict(os.environ, SIN_BAMBU, clear=True)
    def test_cada_una_deja_lo_que_nombra_su_caso_con_los_mismos_bytes_en_dos_pasadas_y_sin_parciales(self):
        cs = casos()
        for nombre in AGUANTA:
            with self.subTest(probeta=nombre):
                mod = cargar(nombre)
                todos = {i for i, c in cs.items() if c["probeta"] == f"test_parts/{nombre}.py"}
                a, b = Path(tempfile.mkdtemp(dir=self.tmp)), Path(tempfile.mkdtemp(dir=self.tmp))
                escritos = mod.generar(a)
                mod.generar(b)
                self.assertEqual(arbol(a), arbol(b))
                self.assertEqual(sorted(str(p.relative_to(a)) for p in escritos), sorted(arbol(a)))
                self.assertEqual([p for p in a.rglob("*") if p.name.startswith(".")], [])
                no = mod.no_generados() if nombre in AGUANTA_LAMINAN else {}
                if nombre in AGUANTA_LAMINAN:
                    self.assertEqual(set(no), {*PA.IMPRESIONES.values(), "medidas/muslo.medir.json",
                                               "medidas/tibia.medir.json", PA.CARGAS, PA.SIMULACION})
                for i in todos:
                    self.assertLessEqual(nombrados(cs[i]), set(arbol(a)) | set(no))
                extra = set() if nombre == "aguanta_pata_dos_servos" else {*PA.IMPRESIONES.values(),
                                                                           *PA.PETICION["solidos"]}
                self.assertEqual(set(arbol(a)) | set(no), set().union(*(nombrados(cs[i]) for i in todos)) | extra)

    @mock.patch.dict(os.environ, SIN_BAMBU, clear=True)
    def test_conjunto_impresiones_medidas_y_cargas_son_de_sus_steps_y_cumplen_su_esquema(self):
        for nombre in AGUANTA:
            if nombre in AGUANTA_LAMINAN:
                continue
            with self.subTest(probeta=nombre):
                d = Path(tempfile.mkdtemp(dir=self.tmp))
                cargar(nombre).generar(d)
                conjunto = (d / R.CONJUNTO).read_bytes()
                self.assertEqual(errores(json.loads(conjunto), ESQUEMA_CONJUNTO), [])
                impresiones = PA.IMPRESIONES if nombre != "aguanta_pata_dos_servos" else \
                    {P2.STEPS[k]: P2.IMPRESIONES[k] for k in P2.PIEZAS}
                for step, imp in impresiones.items():
                    medida = "medidas/" + Path(step).stem + ".medir.json"
                    huella = hashlib.sha256((d / step).read_bytes()).hexdigest()
                    for r, papel in ((imp, "pieza"), (medida, "solido")):
                        rec = json.loads((d / r).read_text(encoding="utf-8"))
                        [e] = [x for x in rec["entradas"] if x["papel"] == papel]
                        self.assertEqual(e["sha256"], huella, r)
                texto = (d / PA.CARGAS).read_bytes()
                if nombre == "aguanta_rodilla_cargas_rotas":
                    with self.assertRaises(ValueError):
                        json.loads(texto)
                    continue
                cargas = json.loads(texto)
                self.assertEqual(errores(cargas, ESQUEMA_CARGAS), [])
                propia = cargas["conjunto"]["sha256"] == hashlib.sha256(conjunto).hexdigest()
                self.assertEqual(propia, nombre != "aguanta_rodilla_cargas_ajenas")
                # y son las que publicó su recibo de simula, salvo las que se cambian a mano
                simula = json.loads((d / PA.SIMULACION).read_text(encoding="utf-8"))
                suyas = simula["datos"]["cargas"]["sha256"] == hashlib.sha256(texto).hexdigest()
                self.assertEqual(suyas, nombre not in ("aguanta_rodilla_cargas_movidas", "aguanta_rodilla_cargas_retocadas"))

    def test_la_impresion_sintetica_lo_dice_y_trae_los_ajustes(self):
        rec = json.loads(PA.impresion_sintetica(R.TIBIA, R.ficheros()[R.TIBIA]))
        imp = rec["datos"]["impresion"]
        self.assertIn("SYNTHETIC", imp["origen"])
        self.assertEqual((imp["material"]["tipo"], imp["perimetros"], imp["relleno_pct"]), ("PLA", 2, 15.0))
        self.assertNotIn("material.tipo", imp["faltan"])

    @mock.patch.dict(os.environ, SIN_BAMBU, clear=True)
    def test_el_ejecutable_imprime_json_y_sale_con_0_y_sin_bambu_dice_lo_que_no_hizo(self):
        nombre = "aguanta_rodilla_sana"
        d = Path(tempfile.mkdtemp(dir=self.tmp))
        r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / f"{nombre}.py"), "--salida", str(d)],
                           capture_output=True, text=True, timeout=300, env=SIN_BAMBU)
        self.assertEqual(r.returncode, 0, r.stderr)
        salida = json.loads(r.stdout)
        self.assertEqual(salida["ficha"]["nombre"], nombre)
        self.assertIn(PA.CARGAS, salida["no_generados"])
        r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / f"{nombre}.py"), "--salida", str(d / "no")],
                           capture_output=True, text=True, timeout=300, env=SIN_BAMBU)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
