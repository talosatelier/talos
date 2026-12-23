"""Pruebas de las probetas: estancas, deterministas, con la cota crítica de la ficha medida sobre el STL escrito, y su
ejecutable."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from test_parts import LAMINAN, MEDIR, PROBETAS, SOLIDOS
from test_parts import _malla
from test_parts import _solido as PS
from test_parts.pruebas import _medidas as M
from test_parts.pruebas.test_proyecto_neutro import appimage

RAIZ = Path(__file__).resolve().parents[2]
CASOS = RAIZ / "contracts" / "cases" / "prints.json"
CASOS_MEDIR = RAIZ / "contracts" / "cases" / "measure.json"
TOL = 1e-6


def cargar(nombre: str):
    return importlib.import_module(f"test_parts.{nombre}")


def sha(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="probetas_")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        for raiz, dirs, _ficheros in os.walk(self.tmp):
            for d in dirs:
                os.chmod(os.path.join(raiz, d), 0o700)
        self._tmp.cleanup()

    def generar(self, nombre: str, **opciones) -> list[Path]:
        carpeta = Path(tempfile.mkdtemp(dir=self.tmp))
        return cargar(nombre).generar(carpeta, **opciones)


class TodasLasProbetas(ConCarpeta):
    def test_cada_probeta_escribe_stl_binarios_estancos_con_normales_unitarias(self):
        for nombre in PROBETAS:
            with self.subTest(probeta=nombre):
                rutas = self.generar(nombre)
                self.assertGreaterEqual(len(rutas), 1)
                for ruta in rutas:
                    self.assertEqual(ruta.suffix, ".stl")
                    datos = ruta.read_bytes()
                    (n,) = struct.unpack_from("<I", datos, 80)
                    self.assertEqual(len(datos), 84 + 50 * n)
                    tri = np.frombuffer(datos[84:], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)),
                                                                    ("a", "<u2")]))
                    self.assertTrue(np.allclose(np.linalg.norm(tri["n"], axis=1), 1.0, atol=1e-6))
                    self.assertTrue(_malla.es_estanca(ruta), f"{ruta.name} is not watertight")

    def test_cada_probeta_da_los_mismos_bytes_en_dos_pasadas(self):
        for nombre in PROBETAS:
            with self.subTest(probeta=nombre):
                a, b = self.generar(nombre), self.generar(nombre)
                self.assertEqual([r.name for r in a], [r.name for r in b])
                self.assertEqual([sha(r) for r in a], [sha(r) for r in b])

    def test_la_ficha_dice_nombre_frase_cotas_y_un_caso_del_contrato_que_la_nombra(self):
        casos = {c["id"]: c for c in json.loads(CASOS.read_text(encoding="utf-8"))["cases"]}
        for nombre in PROBETAS:
            with self.subTest(probeta=nombre):
                ficha = cargar(nombre).FICHA
                self.assertEqual(ficha["name"], nombre)
                self.assertIsInstance(ficha["what_it_tests"], str)
                self.assertTrue(ficha["what_it_tests"])
                self.assertIsInstance(ficha["upper_bounds"], dict)
                self.assertTrue(ficha["upper_bounds"])
                if ficha["case"] is not None:
                    self.assertIn(ficha["case"], casos)
                    self.assertEqual(casos[ficha["case"]]["test_part"], f"test_parts/{nombre}.py")
                # el primer caso de la tabla que la nombra, o null si no la nombra ninguno
                primero = next((i for i, c in casos.items() if c["test_part"] == f"test_parts/{nombre}.py"), None)
                self.assertEqual(ficha["case"], primero)

    def test_las_seis_probetas_de_los_casos_existen_con_su_nombre_de_fichero(self):
        for nombre in ("hueco_0_20", "hueco_0_38_tramo_0_20", "hueco_0_38", "aleta_0_09", "bloque_sano",
                       "bloque_mayor_que_la_cama"):
            with self.subTest(probeta=nombre):
                self.assertIn(nombre, PROBETAS)
                self.assertTrue((RAIZ / "test_parts" / f"{nombre}.py").is_file())

    def test_carpeta_de_salida_inexistente_es_error_de_probeta(self):
        with self.assertRaises(_malla.ErrorProbeta):
            cargar("cubo_20").generar(self.tmp / "no" / "existe")


class Ejecutable(ConCarpeta):
    def correr(self, *args):
        return subprocess.run([sys.executable, *args], capture_output=True, text=True, cwd=str(self.tmp),
                              timeout=120)

    def test_el_ejecutable_de_cada_probeta_imprime_json_con_rutas_y_ficha_y_sale_con_0(self):
        for nombre in PROBETAS:
            with self.subTest(probeta=nombre):
                salida = Path(tempfile.mkdtemp(dir=self.tmp))
                r = self.correr(str(RAIZ / "test_parts" / f"{nombre}.py"), "--output", str(salida))
                self.assertEqual(r.returncode, 0, r.stderr)
                res = json.loads(r.stdout)
                self.assertEqual(res["test_part"], nombre)
                self.assertEqual(res["datasheet"], json.loads(json.dumps(cargar(nombre).FICHA)))
                self.assertTrue(res["files"])
                for f in res["files"]:
                    ruta = Path(f)
                    self.assertTrue(ruta.is_file())
                    self.assertEqual(ruta.parent, salida)
                    self.assertEqual(res["sha256"][f], sha(ruta))

    def test_tambien_arranca_como_modulo_desde_la_raiz(self):
        salida = Path(tempfile.mkdtemp(dir=self.tmp))
        r = subprocess.run([sys.executable, "-m", "test_parts.hueco_0_20", "--output", str(salida)],
                           capture_output=True, text=True, cwd=str(RAIZ), timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["test_part"], "hueco_0_20")

    def test_salida_a_carpeta_inexistente_sale_con_2_y_mensaje_llano(self):
        r = self.correr(str(RAIZ / "test_parts" / "hueco_0_20.py"), "--output", str(self.tmp / "no_existe"))
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertIn("does not exist", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_salida_a_carpeta_no_escribible_sale_con_2_y_mensaje_llano_sin_dejar_nada(self):
        if os.geteuid() == 0:
            self.skipTest("as root everything can be written")
        carpeta = self.tmp / "solo_lectura"
        carpeta.mkdir()
        os.chmod(carpeta, 0o500)
        r = self.correr(str(RAIZ / "test_parts" / "hueco_0_38.py"), "--output", str(carpeta))
        self.assertEqual(r.returncode, 2)
        self.assertIn("cannot write", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(list(carpeta.iterdir()), [])

    def test_un_argumento_desconocido_sale_con_2(self):
        r = self.correr(str(RAIZ / "test_parts" / "cubo_20.py"), "--output", str(self.tmp), "--nada")
        self.assertEqual(r.returncode, 2)


class ProbetasEnStep(ConCarpeta):
    """Las de SOLIDOS: un STEP de un solo sólido cerrado, leído con el mismo código que medir y se_imprime."""

    correr = Ejecutable.correr

    def test_cada_una_es_un_solo_solido_cerrado_con_los_mismos_bytes_en_dos_pasadas_y_su_caso(self):
        from talos_trabajadores.comun import solido as S

        casos = {c["id"]: c for c in json.loads(CASOS.read_text(encoding="utf-8"))["cases"]}
        for nombre in SOLIDOS:
            with self.subTest(probeta=nombre):
                self.assertNotIn(nombre, PROBETAS)
                a, b = self.generar(nombre), self.generar(nombre)
                self.assertEqual([r.suffix for r in a], [".step"])
                self.assertEqual([sha(r) for r in a], [sha(r) for r in b])
                self.assertEqual([p.name for p in a[0].parent.iterdir()], [a[0].name])           # sin parciales
                forma = S.leer_step(a[0])
                self.assertEqual(S.contar(forma)["solids"], 1)
                S.un_solido(forma)
                ficha = cargar(nombre).FICHA
                self.assertEqual(ficha["name"], nombre)
                primero = next((i for i, c in casos.items() if c["test_part"] == f"test_parts/{nombre}.py"), None)
                self.assertEqual(ficha["case"], primero)

    def test_bloque_sano_step_es_el_bloque_de_bloque_sano(self):
        import trimesh

        from talos_trabajadores.comun import solido as S

        med = S.medidas(S.un_solido(S.leer_step(self.generar("bloque_sano_step")[0])))
        malla = trimesh.load(str(self.generar("bloque_sano")[0]), file_type="stl")
        cotas = cargar("bloque_sano_step").FICHA["upper_bounds"]
        self.assertEqual((cotas["lado_mm"], cotas["height_mm"]), (20.0, 4.0))
        self.assertAlmostEqual(med["volume_mm3"], 20 * 20 * 4, places=6)
        self.assertAlmostEqual(med["volume_mm3"], float(malla.volume), places=3)
        np.testing.assert_allclose([med["box_mm"]["min"], med["box_mm"]["max"]], malla.bounds, atol=1e-6)

    def test_el_ejecutable_imprime_json_y_sale_con_0_y_sin_carpeta_con_2(self):
        for nombre in SOLIDOS:
            with self.subTest(probeta=nombre):
                salida = Path(tempfile.mkdtemp(dir=self.tmp))
                r = self.correr(str(RAIZ / "test_parts" / f"{nombre}.py"), "--output", str(salida))
                self.assertEqual(r.returncode, 0, r.stderr)
                res = json.loads(r.stdout)
                self.assertEqual((res["test_part"], res["datasheet"]), (nombre, json.loads(json.dumps(cargar(nombre).FICHA))))
                [f] = res["files"]
                self.assertEqual((Path(f).parent, res["sha256"][f]), (salida, sha(Path(f))))
                r = self.correr(str(RAIZ / "test_parts" / f"{nombre}.py"), "--output", str(self.tmp / "no_existe"))
                self.assertEqual(r.returncode, 2)
                self.assertIn("does not exist", r.stderr)
                self.assertNotIn("Traceback", r.stderr)


def casos_medir() -> dict:
    return {c["id"]: c for c in json.loads(CASOS_MEDIR.read_text(encoding="utf-8"))["cases"]}


def sin_bambu():
    """El entorno sin BAMBU_APPIMAGE (las probetas que laminan dejan el recibo en no_generados)."""
    return mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "BAMBU_APPIMAGE"}, clear=True)


def arbol(carpeta: Path) -> dict:
    """{ruta relativa: sha256} de todo fichero bajo `carpeta`, ocultos incluidos."""
    return {str(p.relative_to(carpeta)): sha(p) for p in sorted(carpeta.rglob("*")) if p.is_file()}


class ProbetasDeMedir(ConCarpeta):
    """Las de MEDIR, una por caso de contracts/cases/measure.json (salvo el que solo cambia un argumento): dejan lo que nombra la petición de su caso, con los
    mismos bytes en cada pasada y nada a medias; sin Bambu Studio, las que laminan dicen su recibo en no_generados."""

    def correr(self, *args, env=None):
        return subprocess.run([sys.executable, *args], capture_output=True, text=True, cwd=str(self.tmp),
                              timeout=300, env=env)

    def entorno_sin_bambu(self) -> dict:
        return {k: v for k, v in os.environ.items() if k != "BAMBU_APPIMAGE"}

    def test_cada_caso_de_la_tabla_nombra_una_de_ellas_y_cada_una_tiene_su_ficha_y_su_caso(self):
        casos = casos_medir()
        # El de la tolerancia que pone quien pide es el del cubo con otro argumento, y los que retocan un recibo parten de
        # los ficheros de otro caso: no necesitan probeta propia.
        con_la_suya = {i: c for i, c in casos.items() if i != "tolerancia-de-quien-pide" and "edits" not in c}
        self.assertEqual(casos["tolerancia-de-quien-pide"]["test_part"], "test_parts/solido_cubo_20.py")
        self.assertEqual(sorted(c["test_part"] for c in con_la_suya.values()), sorted(f"test_parts/{n}.py" for n in MEDIR))
        self.assertEqual(set(MEDIR) & (set(PROBETAS) | set(SOLIDOS)), set())
        self.assertLessEqual(set(LAMINAN), set(MEDIR))
        for nombre in MEDIR:
            with self.subTest(probeta=nombre):
                ficha = cargar(nombre).FICHA
                self.assertEqual(ficha["name"], nombre)
                self.assertIsInstance(ficha["what_it_tests"], str)
                self.assertTrue(ficha["what_it_tests"])
                self.assertIsInstance(ficha["upper_bounds"], dict)
                self.assertTrue(ficha["upper_bounds"])
                primero = next((i for i, c in casos.items() if c["test_part"] == f"test_parts/{nombre}.py"), None)
                self.assertEqual(ficha["case"], primero)

    def test_cada_una_deja_lo_que_nombra_su_caso_con_los_mismos_bytes_en_dos_pasadas_y_sin_parciales(self):
        casos = casos_medir()
        with sin_bambu():
            for nombre in MEDIR:
                with self.subTest(probeta=nombre):
                    mod = cargar(nombre)
                    caso = casos[mod.FICHA["case"]]
                    a, b = Path(tempfile.mkdtemp(dir=self.tmp)), Path(tempfile.mkdtemp(dir=self.tmp))
                    escritos = mod.generar(a)
                    mod.generar(b)
                    self.assertEqual(arbol(a), arbol(b))
                    self.assertEqual(sorted(str(p.relative_to(a)) for p in escritos), sorted(arbol(a)))
                    self.assertEqual([p for p in a.rglob("*") if p.name.startswith(".")], [])
                    no = mod.no_generados() if nombre in LAMINAN else {}
                    self.assertEqual(no, {PS.IMPRESION: PS.SIN_BAMBU} if nombre in LAMINAN else {})
                    nombrados = {caso["request"].get("solid", PS.SOLIDO), *caso["request"].values()}
                    self.assertEqual(nombrados - set(arbol(a)), set(no))
                    self.assertLessEqual(set(arbol(a)) - nombrados, {PS.MALLA})

    def test_los_solidos_son_los_de_su_ficha_leidos_con_el_codigo_de_medir(self):
        from talos_trabajadores.comun import solido as S
        from talos_trabajadores.comun.codigos import Parada

        def leer(nombre):
            with sin_bambu():
                d = Path(tempfile.mkdtemp(dir=self.tmp))
                cargar(nombre).generar(d)
            return d

        for nombre in ("solido_cubo_20", "solido_ele", *(n for n in LAMINAN if n != "solido_malla_laminado"),
                       "solido_cubo_20_recibo_gordo",
                       "solido_cubo_20_malla_ajena", "solido_cubo_20_recibo_de_malla", "solido_cubo_20_recibo_ajeno",
                       "solido_cubo_20_recibo_de_medir"):
            with self.subTest(probeta=nombre):
                cotas = cargar(nombre).FICHA["upper_bounds"]
                med = S.medidas(S.un_solido(S.leer_step(leer(nombre) / PS.SOLIDO)))
                self.assertAlmostEqual(med["volume_mm3"], cotas.get("volume_mm3", cotas.get("lado_mm", 0) ** 3),
                                       places=6)
                if "center_mm" in cotas:
                    np.testing.assert_allclose(med["center_mm"], cotas["center_mm"], atol=1e-6)
        caja = S.medidas(S.un_solido(S.leer_step(leer("solido_ele") / PS.SOLIDO)))["box_mm"]
        np.testing.assert_allclose(np.add(caja["min"], caja["max"]) / 2,
                                   cargar("solido_ele").FICHA["upper_bounds"]["centro_caja_mm"], atol=1e-6)
        entero = (leer("solido_cubo_20") / PS.SOLIDO).read_bytes()
        cortado = (leer("solido_truncado") / PS.SOLIDO).read_bytes()
        self.assertEqual(cortado, entero[:len(entero) // 2])
        for nombre, solidos in (("solido_cascara_abierta", 0), ("solido_dos_cuerpos", 2)):
            with self.subTest(probeta=nombre):
                forma = S.leer_step(leer(nombre) / PS.SOLIDO)
                self.assertEqual(S.contar(forma)["solids"], solidos)
                self.assertEqual(S.contar(forma)["solids"], cargar(nombre).FICHA["upper_bounds"]["solids"])
                with self.assertRaises(Parada):
                    S.un_solido(forma)
        with self.assertRaises(Parada):
            S.leer_step(leer("solido_truncado") / PS.SOLIDO)
        stl = (leer("solido_stl") / PS.SOLIDO).read_bytes()
        self.assertFalse(stl.startswith(b"ISO-10303-21"))
        self.assertEqual(stl, (leer("solido_cubo_20_recibo_gordo") / PS.MALLA).read_bytes())
        texto = leer("solido_sin_formato") / PS.SOLIDO
        self.assertEqual(texto.stat().st_size, cargar("solido_sin_formato").FICHA["upper_bounds"]["bytes"])
        self.assertFalse(texto.read_bytes().startswith(b"ISO-10303-21"))
        from talos_trabajadores.comun import malla as M
        with self.assertRaises(Parada):
            M.leer_stl(texto)

    def test_las_piezas_en_stl_son_las_de_su_ficha_leidas_con_el_codigo_de_medir(self):
        from talos_trabajadores.comun import malla as M
        from talos_trabajadores.comun.codigos import Parada

        def leer(nombre):
            with sin_bambu():
                d = Path(tempfile.mkdtemp(dir=self.tmp))
                cargar(nombre).generar(d)
            return d / PS.PIEZA_STL

        for nombre in ("solido_malla_caja", "solido_malla_laminado"):
            with self.subTest(probeta=nombre):
                med = M.medidas(M.leer(leer(nombre)))
                self.assertAlmostEqual(med["volume_mm3"], cargar(nombre).FICHA["upper_bounds"]["volume_mm3"], places=3)
                np.testing.assert_allclose(med["center_mm"], [0, 0, 5], atol=1e-5)
        self.assertEqual(leer("solido_malla_caja").read_bytes(), leer("solido_malla_laminado").read_bytes())
        with self.assertRaises(Parada) as cm:
            M.leer(leer("solido_malla_abierta"))
        self.assertEqual(cm.exception.codigo, "solid_not_closed")
        self.assertIn("3 edges with only one triangle", cm.exception.valores["reason"])
        with self.assertRaises(Parada) as cm:
            M.leer(leer("solido_malla_dos_cuerpos"))
        self.assertEqual((cm.exception.codigo, cm.exception.valores["n"]), ("several_solids", 2))

    def test_la_malla_es_la_que_saca_medir_y_la_ajena_es_la_del_cubo_de_21(self):
        import trimesh

        from talos_trabajadores.medir import medir

        mc = PS._pruebas_de_medir()
        with sin_bambu():
            d = Path(tempfile.mkdtemp(dir=self.tmp))
            cargar("solido_cubo_20_recibo_gordo").generar(d)
            ajena = Path(tempfile.mkdtemp(dir=self.tmp))
            cargar("solido_cubo_20_malla_ajena").generar(ajena)
        base, salida = self.tmp / "medir" / "inputs", self.tmp / "medir" / "output"
        base.mkdir(parents=True)
        rec = medir(mc.montar(d, base, [("solid", PS.SOLIDO)]), base, salida)
        self.assertEqual(rec["code"], "measured_without_mass", rec["message"])
        self.assertEqual((salida.parent / rec["data"]["mesh"]["path"]).read_bytes(), (d / PS.MALLA).read_bytes())
        self.assertEqual((ajena / PS.SOLIDO).read_bytes(), (d / PS.SOLIDO).read_bytes())
        lado = cargar("solido_cubo_20_malla_ajena").FICHA["upper_bounds"]["lado_malla_mm"]
        np.testing.assert_allclose(trimesh.load(str(ajena / PS.MALLA), file_type="stl").extents, [lado] * 3,
                                   atol=1e-6)

    def test_los_recibos_son_de_lo_que_dice_su_ficha_sin_rutas_del_equipo(self):
        def recibo(nombre):
            with sin_bambu():
                d = Path(tempfile.mkdtemp(dir=self.tmp))
                cargar(nombre).generar(d)
            return d, json.loads((d / PS.IMPRESION).read_text(encoding="utf-8"))

        for nombre in ("solido_cubo_20_recibo_gordo", "solido_cubo_20_recibo_de_malla", "solido_cubo_20_recibo_ajeno"):
            with self.subTest(probeta=nombre):
                d, rec = recibo(nombre)
                cotas = cargar(nombre).FICHA["upper_bounds"]
                self.assertEqual((rec["format"], rec["command"]), ("talos-receipt/1", "prints"))
                [pieza] = [e for e in rec["inputs"] if e["role"] == "part"]
                malla = sha(d / PS.MALLA)
                if "lado_laminado_mm" in cotas:
                    otra = PS.malla_de_medir(PS.texto_step(PS.cubo(cotas["lado_laminado_mm"])))
                    self.assertEqual(pieza["sha256"], hashlib.sha256(otra).hexdigest())
                    self.assertNotEqual(pieza["sha256"], malla)
                else:
                    self.assertEqual(pieza["sha256"], malla)
                self.assertAlmostEqual(rec["data"]["slicing"]["part_g"], cotas["part_g"], delta=0.01)
                self.assertEqual({k: rec["context"][k] for k in PS.CONTEXTO}, PS.CONTEXTO)
                texto = (d / PS.IMPRESION).read_text(encoding="utf-8")
                for ruta in (str(self.tmp), tempfile.gettempdir() + os.sep, str(Path.home()), str(RAIZ)):
                    self.assertNotIn(ruta, texto)
        d, rec = recibo("solido_cubo_20_recibo_de_medir")
        self.assertEqual((rec["format"], rec["command"]), ("talos-receipt/1", "measure"))
        self.assertEqual([(e["role"], e["sha256"]) for e in rec["inputs"]], [("solid", sha(d / PS.SOLIDO))])

    def test_el_ejecutable_imprime_json_y_sale_con_0_y_sin_carpeta_o_sin_permiso_con_2_sin_dejar_nada(self):
        env = self.entorno_sin_bambu()
        for nombre in MEDIR:
            with self.subTest(probeta=nombre):
                guion = str(RAIZ / "test_parts" / f"{nombre}.py")
                salida = Path(tempfile.mkdtemp(dir=self.tmp))
                r = self.correr(guion, "--output", str(salida), env=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                res = json.loads(r.stdout)
                self.assertEqual((res["test_part"], res["datasheet"]), (nombre, json.loads(json.dumps(cargar(nombre).FICHA))))
                self.assertEqual(sorted(str(Path(f).relative_to(salida)) for f in res["files"]), sorted(arbol(salida)))
                self.assertEqual({f: sha(Path(f)) for f in res["files"]}, res["sha256"])
                self.assertEqual(res.get("not_generated"), {PS.IMPRESION: PS.SIN_BAMBU} if nombre in LAMINAN else None)
                r = self.correr(guion, "--output", str(self.tmp / "no_existe"), env=env)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertIn("does not exist", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                if os.geteuid() != 0:
                    carpeta = Path(tempfile.mkdtemp(dir=self.tmp))
                    os.chmod(carpeta, 0o500)
                    r = self.correr(guion, "--output", str(carpeta), env=env)
                    self.assertEqual(r.returncode, 2)
                    self.assertIn("cannot write", r.stderr)
                    self.assertNotIn("Traceback", r.stderr)
                    self.assertEqual(list(carpeta.iterdir()), [])

    def test_las_que_laminan_con_un_bambu_que_no_es_ejecutable_salen_con_2_sin_dejar_nada(self):
        falso = self.tmp / "no_ejecutable.AppImage"
        falso.write_text("")
        for nombre in LAMINAN:
            with self.subTest(probeta=nombre):
                salida = Path(tempfile.mkdtemp(dir=self.tmp))
                r = self.correr(str(RAIZ / "test_parts" / f"{nombre}.py"), "--output", str(salida),
                                env={**self.entorno_sin_bambu(), "BAMBU_APPIMAGE": str(falso)})
                self.assertEqual(r.returncode, 2)
                self.assertIn("is not an executable file", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(list(salida.iterdir()), [])


@unittest.skipUnless(appimage(), "falta la variable BAMBU_APPIMAGE con la ruta del AppImage de Bambu Studio")
class ProbetasDeMedirConBambu(ConCarpeta):
    """Las que laminan, con Bambu Studio de verdad: el recibo es de se_imprime, laminó lo que nombra su caso (por su
    huella) y trae los gramos; al 100 %, los de una pieza casi maciza."""

    def test_cada_una_deja_el_recibo_de_verdad_de_lo_que_lamina(self):
        casos = casos_medir()
        for nombre in LAMINAN:
            with self.subTest(probeta=nombre):
                mod = cargar(nombre)
                d = Path(tempfile.mkdtemp(dir=self.tmp))
                escritos = mod.generar(d)
                self.assertEqual(mod.no_generados(), {})
                self.assertIn(d / PS.IMPRESION, escritos)
                self.assertEqual([p for p in d.rglob("*") if p.name.startswith(".")], [])
                rec = json.loads((d / PS.IMPRESION).read_text(encoding="utf-8"))
                lam = rec["data"]["slicing"]
                self.assertEqual(rec["command"], "prints")
                self.assertNotIn("error", lam)
                peticion = casos[mod.FICHA["case"]]["request"]          # la pieza en STL la nombra «solido»
                laminada = PS.MALLA if "mesh" in peticion else peticion.get("solid", PS.SOLIDO)
                [pieza] = [e for e in rec["inputs"] if e["role"] == "part"]
                self.assertEqual((pieza["path"], pieza["sha256"]), (laminada, sha(d / laminada)))
                self.assertGreater(lam["part_g"], 0)
                print(f"\n[test part] {nombre}: {laminada} sliced, {lam['part_g']} g of the part",
                      file=sys.stderr)
                if mod.FICHA["upper_bounds"].get("infill_pct") == 100:
                    macizo = mod.FICHA["upper_bounds"]["volume_mm3"] / 1000 * lam["filament_density_g_cm3"]
                    self.assertGreater(lam["part_g"], 0.9 * macizo)


class CotasMedidas(ConCarpeta):
    """La cota crítica de cada probeta, medida en el corte a media altura del STL escrito."""

    def corte(self, nombre: str, **opciones):
        mod = cargar(nombre)
        rutas = self.generar(nombre, **opciones)
        return mod, M.seccion(rutas, mod.FICHA["upper_bounds"]["height_mm"] / 2)

    def test_hueco_0_20_es_uniforme_de_0_20_entre_dos_cuerpos(self):
        mod, mat = self.corte("hueco_0_20")
        cotas = mod.FICHA["upper_bounds"]
        self.assertEqual(cotas["min_gap_mm"], 0.20)
        self.assertEqual(len(mat.geoms), 2)
        tramos = M.perfil_hueco(mat)
        self.assertEqual(len(tramos), 1)
        y0, y1, ancho = tramos[0]
        self.assertAlmostEqual(ancho, cotas["min_gap_mm"], delta=TOL)
        self.assertAlmostEqual(y1 - y0, cotas["largo_hueco_mm"], delta=TOL)

    def test_hueco_0_38_es_uniforme_de_0_38(self):
        mod, mat = self.corte("hueco_0_38")
        cotas = mod.FICHA["upper_bounds"]
        self.assertEqual(cotas["min_gap_mm"], 0.38)
        self.assertEqual(len(mat.geoms), 2)
        tramos = M.perfil_hueco(mat)
        self.assertEqual(len(tramos), 1)
        y0, y1, ancho = tramos[0]
        self.assertAlmostEqual(ancho, cotas["min_gap_mm"], delta=TOL)
        self.assertAlmostEqual(y1 - y0, cotas["largo_hueco_mm"], delta=TOL)

    def test_hueco_0_38_con_tramo_tiene_minimo_0_20_en_3_mm_y_0_38_en_el_resto(self):
        mod, mat = self.corte("hueco_0_38_tramo_0_20")
        cotas = mod.FICHA["upper_bounds"]
        self.assertEqual((cotas["min_gap_mm"], cotas["ancho_resto_mm"]), (0.20, 0.38))
        self.assertEqual(len(mat.geoms), 2)
        tramos = M.perfil_hueco(mat)
        self.assertEqual(len(tramos), 2)
        anchos = [t[2] for t in tramos]
        self.assertAlmostEqual(min(anchos), cotas["min_gap_mm"], delta=TOL)
        self.assertAlmostEqual(max(anchos), cotas["ancho_resto_mm"], delta=TOL)
        estrecho = min(tramos, key=lambda t: t[2])
        ancho_tramos = max(tramos, key=lambda t: t[2])
        self.assertAlmostEqual(estrecho[1] - estrecho[0], cotas["largo_tramo_mm"], delta=TOL)
        self.assertAlmostEqual(ancho_tramos[1] - ancho_tramos[0], cotas["largo_hueco_mm"] - cotas["largo_tramo_mm"],
                               delta=TOL)
        # el ancho medio no llega al mínimo: lo que lo hace falla es el mínimo
        medio = sum((t[1] - t[0]) * t[2] for t in tramos) / cotas["largo_hueco_mm"]
        self.assertGreater(medio, 0.3)

    def test_aleta_0_09_es_un_unico_rasgo_de_0_09_que_sale_0_3_del_bloque(self):
        mod, mat = self.corte("aleta_0_09")
        cotas = mod.FICHA["upper_bounds"]
        self.assertEqual(cotas["grosor_aleta_mm"], 0.09)
        finas = M.partes_finas(mat, 0.1)
        self.assertEqual(len(finas), 1)
        corto, largo = M.lados(finas[0])
        self.assertAlmostEqual(corto, cotas["grosor_aleta_mm"], delta=TOL)
        self.assertAlmostEqual(largo, cotas["saliente_aleta_mm"], delta=TOL)
        self.assertEqual(M.partes_finas(mat, 0.04), [])

    def test_pared_1_0_tiene_1_0_de_grosor(self):
        mod, mat = self.corte("pared_1_0")
        cotas = mod.FICHA["upper_bounds"]
        self.assertEqual(cotas["grosor_pared_mm"], 1.0)
        self.assertEqual(mat.geom_type, "Polygon")
        self.assertEqual(len(mat.interiors), 0)
        corto, largo = M.lados(mat)
        self.assertAlmostEqual(corto, cotas["grosor_pared_mm"], delta=TOL)
        self.assertAlmostEqual(largo, cotas["largo_pared_mm"], delta=TOL)
        self.assertAlmostEqual(mat.area, corto * largo, delta=TOL)

    def test_cubo_20_y_bloque_sano_son_macizos_sin_nada_fino(self):
        for nombre in ("cubo_20", "bloque_sano"):
            with self.subTest(probeta=nombre):
                mod, mat = self.corte(nombre)
                cotas = mod.FICHA["upper_bounds"]
                self.assertEqual(mat.geom_type, "Polygon")
                self.assertEqual(len(mat.interiors), 0)
                self.assertEqual(M.partes_finas(mat, 1.0), [])
                corto, largo = M.lados(mat)
                self.assertAlmostEqual(corto, cotas["lado_mm"], delta=TOL)
                self.assertAlmostEqual(largo, cotas["lado_mm"], delta=TOL)
                self.assertAlmostEqual(mat.area, corto * largo, delta=TOL)

    def test_bloque_mayor_que_la_cama_pasa_de_256_mm_y_pesa_poco(self):
        mod = cargar("bloque_mayor_que_la_cama")
        rutas = self.generar("bloque_mayor_que_la_cama")
        malla = M.leer(rutas[0])
        dx, dy, _dz = malla.extents
        self.assertGreater(max(dx, dy), 256)
        self.assertAlmostEqual(dx, mod.FICHA["upper_bounds"]["lado_mm"], delta=TOL)
        self.assertLess(rutas[0].stat().st_size, 4096)

    def test_lamina_0_05_tiene_0_05_de_alto_menos_que_una_capa_de_0_2(self):
        mod, mat = self.corte("lamina_0_05")
        cotas = mod.FICHA["upper_bounds"]
        self.assertEqual(cotas["height_mm"], 0.05)
        malla = M.leer(self.generar("lamina_0_05")[0])
        self.assertAlmostEqual(malla.extents[2], cotas["height_mm"], delta=TOL)
        self.assertLess(malla.extents[2], 0.2)
        self.assertEqual(mat.geom_type, "Polygon")
        self.assertAlmostEqual(mat.area, cotas["lado_mm"] ** 2, delta=TOL)

    def test_bloque_hundido_es_el_bloque_de_20_por_4_con_z_de_menos_2_a_2(self):
        mod = cargar("bloque_hundido")
        cotas = mod.FICHA["upper_bounds"]
        self.assertEqual(cotas["z_min_mm"], -2.0)
        malla = M.leer(self.generar("bloque_hundido")[0])
        self.assertAlmostEqual(float(malla.bounds[0][2]), cotas["z_min_mm"], delta=TOL)
        self.assertAlmostEqual(float(malla.bounds[1][2]), cotas["z_min_mm"] + cotas["height_mm"], delta=TOL)
        self.assertAlmostEqual(malla.volume, cotas["lado_mm"] ** 2 * cotas["height_mm"], delta=1e-3)
        mat = M.seccion(self.generar("bloque_hundido"), 0.0)
        self.assertAlmostEqual(mat.area, cotas["lado_mm"] ** 2, delta=TOL)

    def test_pasador_arriba_es_un_pasador_de_0_25_de_z_4_a_7_sobre_el_bloque_en_un_solo_cuerpo(self):
        mod = cargar("pasador_arriba")
        cotas = mod.FICHA["upper_bounds"]
        rutas = self.generar("pasador_arriba")
        malla = M.leer(rutas[0])
        self.assertEqual(len(malla.split(only_watertight=False)), 1)
        self.assertAlmostEqual(float(malla.bounds[1][2]), cotas["height_mm"], delta=TOL)
        pasador = M.seccion(rutas, cotas["alto_base_mm"] + cotas["alto_pasador_mm"] / 2)
        self.assertEqual(pasador.geom_type, "Polygon")
        corto, largo = M.lados(pasador)
        self.assertAlmostEqual(corto, cotas["pasador_mm"], delta=TOL)
        self.assertAlmostEqual(largo, cotas["pasador_mm"], delta=TOL)
        self.assertAlmostEqual(M.seccion(rutas, cotas["alto_base_mm"] / 2).area, cotas["lado_mm"] ** 2, delta=TOL)

    def test_voladizo_10_sale_10_mm_de_su_columna_sin_nada_debajo(self):
        mod = cargar("voladizo_10")
        cotas = mod.FICHA["upper_bounds"]
        rutas = self.generar("voladizo_10")
        abajo = M.seccion(rutas, cotas["alto_bajo_voladizo_mm"] / 2)
        arriba = M.seccion(rutas, (cotas["alto_bajo_voladizo_mm"] + cotas["height_mm"]) / 2)
        self.assertEqual((abajo.geom_type, arriba.geom_type), ("Polygon", "Polygon"))
        # a media altura de la columna, solo la columna; en el techo, columna + voladizo
        self.assertAlmostEqual(arriba.area - abajo.area, cotas["voladizo_mm"] * cotas["length_mm"], delta=TOL)
        self.assertAlmostEqual(arriba.bounds[2] - abajo.bounds[2], cotas["voladizo_mm"], delta=TOL)
        self.assertAlmostEqual(M.leer(rutas[0]).extents[2], cotas["height_mm"], delta=TOL)

    def test_voladizo_aleta_es_el_voladizo_con_una_pared_de_0_09_debajo_del_techo(self):
        cotas = cargar("voladizo_aleta").FICHA["upper_bounds"]
        rutas = self.generar("voladizo_aleta")
        abajo = M.seccion(rutas, 2.5)
        self.assertEqual(abajo.geom_type, "MultiPolygon")             # columna y pared, separadas
        pared = min(abajo.geoms, key=lambda g: g.area)
        self.assertAlmostEqual(M.lados(pared)[0], cotas["grosor_aleta_mm"], delta=TOL)
        self.assertAlmostEqual(pared.bounds[0], 10.0, delta=TOL)
        arriba = M.seccion(rutas, 5.5)
        self.assertEqual(arriba.geom_type, "Polygon")                 # el techo las une: un solo cuerpo
        self.assertAlmostEqual(arriba.bounds[2] - arriba.bounds[0], 5.0 + cotas["voladizo_mm"], delta=TOL)
        self.assertAlmostEqual(M.leer(rutas[0]).extents[2], cotas["height_mm"], delta=TOL)

    def test_las_probetas_de_las_pruebas_migradas_no_se_solapan_entre_si(self):
        cajas = []
        for nombre in ("cubo_20", "pared_1_0", "hueco_0_20"):
            for ruta in self.generar(nombre):
                cajas.append(M.leer(ruta).bounds)
        for i in range(len(cajas)):
            for j in range(i + 1, len(cajas)):
                (a0, a1), (b0, b1) = cajas[i], cajas[j]
                se_cortan = all(a0[k] < b1[k] and b0[k] < a1[k] for k in range(2))
                self.assertFalse(se_cortan, f"boxes {i} and {j} overlap")


class PlacaMuchosRasgos(ConCarpeta):
    TOL_PLACA = 1e-5   # float32 a 80 mm del origen: medio paso de 3,8e-6 por coordenada

    def contar(self, n: int, m: int):
        mod = cargar("placa_muchos_rasgos")
        rutas = self.generar("placa_muchos_rasgos", n=n, m=m)
        ficha = mod.ficha(n, m)
        mat = M.seccion(rutas, ficha["upper_bounds"]["height_mm"] / 2)
        huecos = M.huecos_interiores(mat)
        ranuras = [h for h in huecos if abs(M.lados(h)[0] - ficha["upper_bounds"]["ancho_ranura_mm"]) < self.TOL_PLACA]
        aletas = M.partes_finas(mat, 0.1)
        return ficha, rutas, huecos, ranuras, aletas

    def test_con_n_por_m_dados_salen_n_por_m_ranuras_y_n_por_m_aletas(self):
        for n, m in ((1, 1), (3, 4), (7, 2)):
            with self.subTest(n=n, m=m):
                ficha, _rutas, huecos, ranuras, aletas = self.contar(n, m)
                self.assertEqual(ficha["upper_bounds"]["ranuras"], n * m)
                self.assertEqual(ficha["upper_bounds"]["aletas"], n * m)
                self.assertEqual(len(huecos), 2 * n * m)
                self.assertEqual(len(ranuras), n * m)
                self.assertEqual(len(aletas), n * m)
                for a in aletas:
                    self.assertAlmostEqual(M.lados(a)[0], ficha["upper_bounds"]["grosor_aleta_mm"], delta=self.TOL_PLACA)

    def test_por_defecto_da_cientos_de_rasgos_en_menos_de_5_mb(self):
        mod = cargar("placa_muchos_rasgos")
        rutas = self.generar("placa_muchos_rasgos")
        cotas = mod.FICHA["upper_bounds"]
        self.assertGreaterEqual(cotas["ranuras"] + cotas["aletas"], 500)
        self.assertLess(sum(r.stat().st_size for r in rutas), 5 * 1024 * 1024)

    def test_n_o_m_menor_que_1_es_error_de_probeta(self):
        with self.assertRaises(_malla.ErrorProbeta):
            self.generar("placa_muchos_rasgos", n=0, m=3)

    def test_el_ejecutable_acepta_n_y_m(self):
        salida = Path(tempfile.mkdtemp(dir=self.tmp))
        r = subprocess.run([sys.executable, str(RAIZ / "test_parts" / "placa_muchos_rasgos.py"), "--output",
                            str(salida), "--n", "2", "--m", "3"], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        self.assertEqual(res["datasheet"]["upper_bounds"]["ranuras"], 6)


class BancosDelGcode(ConCarpeta):
    """Cotas de los bancos de las pruebas del análisis del G-code, medidas sobre los STL escritos."""

    TOL_BANCO = 1e-5   # float32 a 50 mm del origen

    def partes(self, nombre: str, **opciones) -> dict:
        return {r.stem: r for r in self.generar(nombre, **opciones)}

    def test_banco_rasgos_tiene_los_huecos_paredes_y_la_muesca_de_la_ficha(self):
        p = self.partes("banco_rasgos")
        for n, w in (("hueco_0_1", 0.1), ("hueco_0_2", 0.2), ("hueco_0_6", 0.6)):
            ((_y0, _y1, ancho),) = M.perfil_hueco(M.seccion([p[n]], 1.5))
            self.assertAlmostEqual(ancho, w, delta=TOL)
        for n, g in (("pared_0_6", 0.6), ("pared_1_0", 1.0), ("pared_2_0", 2.0)):
            self.assertAlmostEqual(M.lados(M.seccion([p[n]], 2.5))[0], g, delta=TOL)
        muesca = M.seccion([p["muesca_ruido"]], 1.5)
        self.assertAlmostEqual(50.0 - muesca.area, 0.01 * 0.1, delta=self.TOL_BANCO)
        self.assertAlmostEqual(M.leer(p["puente_20"]).volume, 280.0, delta=1e-3)
        self.assertAlmostEqual(M.leer(p["voladizo_10"]).volume, 200.0, delta=1e-3)

    def test_banco_huecos_tiene_la_holgura_de_0_02_y_los_cinco_huecos_de_la_placa(self):
        p = self.partes("banco_huecos")
        ((_y0, _y1, ancho),) = M.perfil_hueco(M.seccion([p["clearance"]], 0.6))
        self.assertAlmostEqual(ancho, 0.02, delta=self.TOL_BANCO)
        self.assertEqual(len(M.huecos_interiores(M.seccion([p["holes"]], 1.0))), 5)

    def test_banco_paredes_tiene_el_volumen_de_sus_formas(self):
        p = self.partes("banco_paredes")
        self.assertAlmostEqual(M.leer(p["aletas"]).volume, 240 + 16 * (0.08 + 0.06 + 0.10), delta=1e-3)
        self.assertAlmostEqual(M.lados(M.seccion([p["paredes_1_2"]], 1.5).geoms[0])[0], 1.1, delta=self.TOL_BANCO)

    def test_las_versiones_de_otra_version_tienen_la_misma_caja_y_otra_forma(self):
        cajas, areas = {}, {}
        for v in ("rendija_0_1", "rendija_0_5", "sin_rendija", "ranura_0_1", "ranura_0_5"):
            (r,) = self.generar("otra_version", version=v)
            cajas[v] = np.round(M.leer(r).bounds[:, :2], 2).tolist()
            areas[v] = M.seccion([r], 1.5).area
        self.assertEqual(len({json.dumps(c) for c in cajas.values()}), 1, cajas)
        self.assertAlmostEqual(areas["ranura_0_1"] - areas["ranura_0_5"], 0.4 * 3.0, delta=1e-3)
        self.assertAlmostEqual(areas["sin_rendija"] - areas["ranura_0_1"], 0.1 * 3.0, delta=1e-3)
        with self.assertRaises(_malla.ErrorProbeta):
            cargar("otra_version").ficha("rendija_9")

    def test_las_copias_iguales_son_la_misma_malla_trasladada(self):
        p = self.partes("copias_iguales")
        a, b = M.leer(p["copia_1"]), M.leer(p["copia_2"])
        self.assertAlmostEqual(a.volume, b.volume, delta=TOL)
        self.assertTrue(np.allclose(b.bounds - a.bounds, [[0, 15, 0], [0, 15, 0]]))


if __name__ == "__main__":
    unittest.main()
