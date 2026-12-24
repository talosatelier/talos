"""Las probetas de contracts/cases/fits.json (ENCAJA): una por caso, con su ficha; dejan lo que nombra la petición de
su caso y nada más, con los mismos bytes en cada pasada y nada a medias; los conjuntos cumplen su esquema, los STEP son
un sólido cerrado (salvo el cortado a propósito) y la ficha es la del repo (salvo la rota a propósito). Y la geometría
de la rodilla de serie comprobada a mano: la caja de cada pieza ya colocada y su volumen contra la cuenta por fórmula."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_parts import ENCAJA, LAMINAN, MEDIR, PROBETAS, SOLIDOS
from test_parts import _rodilla as R
from test_parts.pruebas.test_probetas import RAIZ, ConCarpeta, arbol, cargar, sha

CASOS = RAIZ / "contracts" / "cases" / "fits.json"
ESQUEMA_CONJUNTO = RAIZ / "contracts" / "assembly.schema.json"


def casos() -> dict:
    return {c["id"]: c for c in json.loads(CASOS.read_text(encoding="utf-8"))["cases"]}


def nombrados(caso: dict) -> set:
    pet = {**R.PETICION, **caso["request"]}
    return {pet["assembly"], *pet["solids"], *pet.get("datasheets", [])}


class ProbetasDeEncaja(ConCarpeta):
    def correr(self, *args):
        return subprocess.run([sys.executable, *args], capture_output=True, text=True, cwd=str(self.tmp), timeout=300)

    def test_cada_caso_de_la_tabla_nombra_una_de_ellas_y_cada_una_tiene_su_ficha_y_su_caso(self):
        cs = casos()
        # El del paso que pone quien pide es el de la rodilla con otro argumento: no necesita probeta propia.
        con_la_suya = {i: c for i, c in cs.items() if i != "paso-de-quien-pide"}
        self.assertEqual(cs["paso-de-quien-pide"]["test_part"], "test_parts/conjunto_rodilla.py")
        self.assertEqual(sorted(c["test_part"] for c in con_la_suya.values()), sorted(f"test_parts/{n}.py" for n in ENCAJA))
        self.assertEqual(set(ENCAJA) & (set(PROBETAS) | set(SOLIDOS) | set(MEDIR) | set(LAMINAN)), set())
        for nombre in ENCAJA:
            with self.subTest(probeta=nombre):
                ficha = cargar(nombre).FICHA
                self.assertEqual(ficha["name"], nombre)
                self.assertIsInstance(ficha["what_it_tests"], str)
                self.assertTrue(ficha["what_it_tests"])
                self.assertIsInstance(ficha["upper_bounds"], dict)
                self.assertTrue(ficha["upper_bounds"])
                primero = next((i for i, c in cs.items() if c["test_part"] == f"test_parts/{nombre}.py"), None)
                self.assertEqual(ficha["case"], primero)

    def test_cada_una_deja_lo_que_nombra_su_caso_con_los_mismos_bytes_en_dos_pasadas_y_sin_parciales(self):
        cs = casos()
        for nombre in ENCAJA:
            with self.subTest(probeta=nombre):
                mod = cargar(nombre)
                caso = cs[mod.FICHA["case"]]
                a, b = Path(tempfile.mkdtemp(dir=self.tmp)), Path(tempfile.mkdtemp(dir=self.tmp))
                escritos = mod.generar(a)
                mod.generar(b)
                self.assertEqual(arbol(a), arbol(b))
                self.assertEqual(sorted(str(p.relative_to(a)) for p in escritos), sorted(arbol(a)))
                self.assertEqual([p for p in a.rglob("*") if p.name.startswith(".")], [])
                self.assertEqual(set(arbol(a)), nombrados(caso))

    def test_los_conjuntos_cumplen_su_esquema_los_step_y_stl_son_un_solido_y_la_ficha_es_la_del_repo(self):
        from jsonschema import Draft202012Validator

        from talos_trabajadores.comun import malla as M
        from talos_trabajadores.comun import solido as S
        from talos_trabajadores.comun.codigos import Parada

        validar = Draft202012Validator(json.loads(ESQUEMA_CONJUNTO.read_text(encoding="utf-8")))
        ficha_repo = (RAIZ / "datasheets" / Path(R.FICHA).name).read_bytes()
        for nombre in ENCAJA:
            with self.subTest(probeta=nombre):
                d = Path(tempfile.mkdtemp(dir=self.tmp))
                cargar(nombre).generar(d)
                c = json.loads((d / R.CONJUNTO).read_text(encoding="utf-8"))
                self.assertEqual([e.message for e in validar.iter_errors(c)], [])
                for p in c["parts"]:
                    ruta = d / p["solid"]
                    if not ruta.exists():
                        self.assertEqual((nombre, p["solid"]), ("conjunto_rodilla_falta_solido", R.TIBIA))
                    elif nombre == "conjunto_rodilla_step_truncado" and p["solid"] == R.TIBIA:
                        with self.assertRaises(Parada):
                            S.leer_step(ruta)
                    elif nombre == "conjunto_rodilla_stl_abierto" and p["solid"] == "parts/muslo.stl":
                        with self.assertRaises(Parada) as e:
                            M.leer(ruta)
                        self.assertEqual(e.exception.codigo, "solid_not_closed")
                    elif ruta.suffix == ".stl":       # encaja 0.5.0 (F2b): la malla que saca medir del STEP
                        P = M.leer(ruta)
                        self.assertGreater(M.propiedades(P.vertices, P.caras)["volume"], 0)
                    else:
                        S.un_solido(S.leer_step(ruta))
                if (d / R.FICHA).exists():
                    igual = (d / R.FICHA).read_bytes() == ficha_repo
                    self.assertEqual(igual, nombre not in ("conjunto_rodilla_ficha_rota",
                                                           "conjunto_rodilla_zona_invadida"))
        entero = (lambda d: (cargar("conjunto_rodilla").generar(d), (d / R.TIBIA).read_bytes())[1])(
            Path(tempfile.mkdtemp(dir=self.tmp)))
        d = Path(tempfile.mkdtemp(dir=self.tmp))
        cargar("conjunto_rodilla_step_truncado").generar(d)
        self.assertEqual((d / R.TIBIA).read_bytes(), entero[:len(entero) // 2])

    def test_el_ejecutable_imprime_json_y_sale_con_0_y_sin_carpeta_o_sin_permiso_con_2_sin_dejar_nada(self):
        for nombre in ENCAJA:
            with self.subTest(probeta=nombre):
                guion = str(RAIZ / "test_parts" / f"{nombre}.py")
                salida = Path(tempfile.mkdtemp(dir=self.tmp))
                r = self.correr(guion, "--output", str(salida))
                self.assertEqual(r.returncode, 0, r.stderr)
                res = json.loads(r.stdout)
                self.assertEqual((res["test_part"], res["datasheet"]), (nombre, json.loads(json.dumps(cargar(nombre).FICHA))))
                self.assertEqual(sorted(str(Path(f).relative_to(salida)) for f in res["files"]),
                                 sorted(arbol(salida)))
                self.assertEqual({f: sha(Path(f)) for f in res["files"]}, res["sha256"])
                self.assertNotIn("not_generated", res)
                r = self.correr(guion, "--output", str(self.tmp / "no_existe"))
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("does not exist", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                if os.geteuid() != 0:
                    carpeta = Path(tempfile.mkdtemp(dir=self.tmp))
                    os.chmod(carpeta, 0o500)
                    r = self.correr(guion, "--output", str(carpeta))
                    self.assertEqual(r.returncode, 2)
                    self.assertIn("cannot write", r.stderr)
                    self.assertNotIn("Traceback", r.stderr)
                    self.assertEqual(list(carpeta.iterdir()), [])


# ----------------------------------------------------------------------------------------------------------------------
# La rodilla de serie, por fórmula
# ----------------------------------------------------------------------------------------------------------------------
def _primitiva(r: float, x: float) -> float:
    """∫ √(r² − x²) dx."""
    return (x * math.sqrt(r * r - x * x) + r * r * math.asin(x / r)) / 2


def _disco_y_barra(r: float, ancho: float = 12.0, largo: float = 46.0) -> float:
    """Área de un disco de radio r centrado en el origen unido a la barra |x| ≤ ancho/2, 0 ≤ y ≤ largo (r > ancho/2):
    la barra, el medio disco de y < 0 y los dos casquetes de y > 0 con |x| > ancho/2."""
    a = ancho / 2
    return ancho * largo + math.pi * r * r / 2 + 2 * (_primitiva(r, r) - _primitiva(r, a))


def _barra_dentro_de(r: float, ancho: float = 12.0) -> float:
    """Área de la barra |x| ≤ ancho/2, y ≥ 0 dentro del círculo de radio r (r ≥ ancho/2)."""
    return 2 * _primitiva(r, ancho / 2)


AGUJERO = math.pi * 1.2 ** 2
# Muslo: placa 20 × 37 × 2,5 menos el paso de Ø17 y cuatro agujeros de Ø2,4, más el ala 20 × 2,5 × 25,5 menos lo que
# comparte con la placa (20 × 2,5 × 2,5)
VOLUMEN_MUSLO = 20 * 37 * 2.5 - math.pi * 8.5 ** 2 * 2.5 - 4 * AGUJERO * 2.5 + 20 * 2.5 * 25.5 - 20 * 2.5 * 2.5
# Tibia: cada brazo, disco (Ø17 delante, Ø18 detrás) y barra de 12 × 46, menos cuatro agujeros de Ø2,4, el paso de Ø6
# y el tobillo de Ø3, por 3 mm; menos el rebaje (la barra entre r = 8,5 y 13,5, 1,6 mm de alto); más el puente
# 12 × 4 × 35 menos lo que comparte con los dos brazos (2 × 12 × 4 × 3)
HUECOS_BRAZO = 4 * AGUJERO + math.pi * 3 ** 2 + math.pi * 1.5 ** 2
VOLUMEN_TIBIA = (3 * (_disco_y_barra(8.5) - HUECOS_BRAZO) + 3 * (_disco_y_barra(9.0) - HUECOS_BRAZO)
                 - 1.6 * (_barra_dentro_de(13.5) - _barra_dentro_de(8.5)) + 12 * 4 * 35 - 2 * 12 * 4 * 3)


class GeometriaDeLaRodilla(ConCarpeta):
    def colocadas(self) -> dict:
        from talos_trabajadores.comun import solido as S
        from talos_trabajadores.comun.ficha import colocar

        d = Path(tempfile.mkdtemp(dir=self.tmp))
        cargar("conjunto_rodilla").generar(d)
        c = json.loads((d / R.CONJUNTO).read_text(encoding="utf-8"))
        out = {}
        for p in c["parts"]:
            propio = S.un_solido(S.leer_step(d / p["solid"]))
            out[p["id"]] = (propio, colocar(propio, p["placement"]))
        return out

    def test_la_caja_de_cada_pieza_colocada_es_la_del_diseno_y_en_su_sistema_apoya_en_z_0(self):
        from talos_trabajadores.encaja import geometria as G

        esperadas = {"muslo": (-10, -27.5, -19.5, 10, 9.5, 6.0), "tibia": (-9, -9, -25.5, 9, 46, 9.5)}
        for nombre, (propio, colocada) in self.colocadas().items():
            with self.subTest(pieza=nombre):
                for got, want in zip(G.caja_exacta(colocada), esperadas[nombre]):
                    self.assertAlmostEqual(got, want, places=6)
                self.assertAlmostEqual(G.caja_exacta(propio)[2], 0.0, places=6)

    def test_el_volumen_de_cada_pieza_es_el_de_la_cuenta(self):
        from talos_trabajadores.encaja import geometria as G

        piezas = self.colocadas()
        # 2 387,31 mm³ y 5 149,41 mm³ (las cuentas de arriba)
        self.assertAlmostEqual(G.volumen(piezas["muslo"][1]), VOLUMEN_MUSLO, places=3)
        self.assertAlmostEqual(G.volumen(piezas["tibia"][1]), VOLUMEN_TIBIA, places=3)
        self.assertAlmostEqual(G.volumen(piezas["muslo"][0]), VOLUMEN_MUSLO, places=3)

    def test_la_holgura_entre_la_placa_del_muslo_y_el_brazo_de_la_tibia_es_0_5(self):
        from talos_trabajadores.encaja import geometria as G

        piezas = self.colocadas()
        self.assertAlmostEqual(G.distancia(piezas["muslo"][1], piezas["tibia"][1]), 0.5, places=6)


if __name__ == "__main__":
    unittest.main()
