"""Pruebas del proyecto 3MF neutro. Lanzan Bambu Studio de verdad: solo corren si BAMBU_APPIMAGE apunta a un
ejecutable; si no, se saltan diciéndolo."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_parts import proyecto_neutro

RAIZ = Path(__file__).resolve().parents[2]
GUION = RAIZ / "test_parts" / "proyecto_neutro.py"
# sha256 del neutro por defecto (X1C · 0.20mm Standard · Bambu PLA Basic · Textured PEI) con Bambu Studio 02.08.02.61,
# medido en el experimento del proyecto neutro (6 pasadas iguales)
SHA_X1C_02_08_02_61 = "cfcca27c553805ad"


def appimage() -> str | None:
    ruta = os.environ.get("BAMBU_APPIMAGE")
    if ruta and Path(ruta).is_file() and os.access(ruta, os.X_OK):
        return ruta
    return None


def procesos_que_nombran(texto: str) -> list[str]:
    vivos = []
    for d in Path("/proc").glob("[0-9]*"):
        try:
            cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if texto in cmd:
            vivos.append(f"{d.name}: {cmd[:200]}")
    return vivos


@unittest.skipUnless(appimage(), "falta la variable BAMBU_APPIMAGE con la ruta del AppImage de Bambu Studio")
class ProyectoNeutro(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="neutro_prueba_")
        cls.tmp = Path(cls._tmp.name)
        cls.salida_orden = cls.tmp / "orden.3mf"
        cls.r_orden = subprocess.run(
            [sys.executable, str(GUION), "--appimage", appimage(), "--salida", str(cls.salida_orden),
             "--trabajo", str(cls.tmp / "trabajo_orden")],
            capture_output=True, text=True, timeout=600)
        cls.salida_funcion = cls.tmp / "funcion.3mf"
        cls.res_funcion = proyecto_neutro.generar(None, cls.salida_funcion, trabajo=str(cls.tmp / "trabajo_funcion"))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_la_orden_sale_con_0_e_imprime_el_json(self):
        self.assertEqual(self.r_orden.returncode, 0, self.r_orden.stderr[-2000:])
        res = json.loads(self.r_orden.stdout)
        self.assertTrue(res["ok"])
        self.assertEqual(Path(res["salida"]), self.salida_orden.resolve())

    def test_dos_pasadas_dan_el_mismo_sha256(self):
        res = json.loads(self.r_orden.stdout)
        self.assertEqual(res["sha256"], self.res_funcion["sha256"])
        self.assertEqual(self.salida_orden.read_bytes(), self.salida_funcion.read_bytes())

    def test_con_bambu_02_08_02_61_el_neutro_por_defecto_es_el_del_experimento(self):
        if self.res_funcion["bambu_studio"] != "02.08.02.61":
            self.skipTest(f"Bambu Studio {self.res_funcion['bambu_studio']}: el sha de referencia es de 02.08.02.61")
        self.assertTrue(self.res_funcion["sha256"].startswith(SHA_X1C_02_08_02_61), self.res_funcion["sha256"])

    def test_el_zip_no_trae_ningun_png(self):
        with zipfile.ZipFile(self.salida_funcion) as z:
            nombres = z.namelist()
        self.assertTrue(nombres)
        self.assertEqual([n for n in nombres if n.lower().endswith(".png")], [])

    def test_el_objeto_se_llama_probeta(self):
        self.assertEqual(self.res_funcion["objeto"], "probeta")
        with zipfile.ZipFile(self.salida_funcion) as z:
            ms = z.read("Metadata/model_settings.config").decode("utf-8")
        self.assertIn('<metadata key="name" value="probeta"', ms)
        self.assertEqual(ms.count("<object id="), 1)

    def test_las_carpetas_de_trabajo_se_borran_y_no_queda_ningun_proceso_vivo(self):
        self.assertFalse((self.tmp / "trabajo_orden").exists())
        self.assertFalse((self.tmp / "trabajo_funcion").exists())
        self.assertEqual(procesos_que_nombran(str(self.tmp)), [])

    def test_un_perfil_inexistente_sale_con_2_y_mensaje_llano(self):
        r = subprocess.run(
            [sys.executable, str(GUION), "--appimage", appimage(), "--salida", str(self.tmp / "no.3mf"),
             "--impresora", "Impresora que no existe", "--trabajo", str(self.tmp / "trabajo_malo")],
            capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 2)
        self.assertIn("no hay perfil de serie", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((self.tmp / "no.3mf").exists())

    def test_la_funcion_rechaza_una_opcion_que_no_existe(self):
        with self.assertRaises(TypeError):
            proyecto_neutro.generar(None, self.tmp / "x.3mf", opcion_que_no_existe=1)


class SinBambu(unittest.TestCase):
    def test_sin_appimage_la_orden_sale_con_2_y_dice_que_falta(self):
        env = {k: v for k, v in os.environ.items() if k != "BAMBU_APPIMAGE"}
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, str(GUION), "--salida", str(Path(d) / "x.3mf"),
                                "--trabajo", str(Path(d) / "t")], capture_output=True, text=True, env=env,
                               timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("BAMBU_APPIMAGE", r.stderr)

    def test_cero_filamentos_sale_con_2_y_mensaje_llano_sin_lanzar_nada(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, str(GUION), "--salida", str(Path(d) / "x.3mf"), "--filamentos", "0",
                                "--appimage", str(Path(d) / "no_hace_falta")], capture_output=True, text=True,
                               timeout=60)
            self.assertEqual(os.listdir(d), [])
        self.assertEqual(r.returncode, 2)
        self.assertIn("--filamentos tiene que ser 1 o más", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
