"""Con Bambu Studio de verdad: solo corren si BAMBU_APPIMAGE apunta a un ejecutable; si no, se saltan diciéndolo.

El proyecto es el neutro (`test_parts/proyecto_neutro.py`, perfiles de serie del propio AppImage) y las piezas, probetas
generadas en el momento. Cada orden corre como proceso con HOME vacío. El laminado no es determinista (hasta 3 G-code
distintos con la misma entrada, INFORME del proyecto neutro §6): tiempo y gramos se comparan con margen."""

from __future__ import annotations

import importlib
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from . import _comun as C

RAIZ = Path(__file__).resolve().parents[3]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

# Referencia del trío cubo_20 + pared_1_0 + hueco_0_20 en el neutro por defecto (X1C · 0.20mm Standard · Bambu PLA
# Basic · Textured PEI) con Bambu Studio 02.08.02.61: 640 s y 1,92 g en el experimento del proyecto neutro y en las 3
# pasadas de esta migración. Márgenes: ±5 s y ±2 %.
VERSION_REFERENCIA = "02.08.02.61"
TIEMPO_S, GRAMOS = 640.0, 1.92


def appimage() -> str | None:
    ruta = os.environ.get("BAMBU_APPIMAGE")
    if ruta and Path(ruta).is_file() and os.access(ruta, os.X_OK):
        return ruta
    return None


def procesos_con(texto: str) -> list:
    """Procesos (propios) cuya orden o entorno nombra `texto`."""
    vivos = []
    for d in Path("/proc").glob("[0-9]*"):
        try:
            datos = (d / "cmdline").read_bytes() + b"\0" + (d / "environ").read_bytes()
        except OSError:
            continue
        if texto.encode() in datos and C.vivo(int(d.name)):
            vivos.append(d.name)
    return vivos


@unittest.skipUnless(appimage(), "falta la variable BAMBU_APPIMAGE con la ruta del AppImage de Bambu Studio")
class ConBambuStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_parts import proyecto_neutro

        cls._tmp = tempfile.TemporaryDirectory(prefix="laminado_real_")
        cls.tmp = Path(cls._tmp.name)
        cls.neutro = cls.tmp / "neutro.3mf"
        cls.info = proyecto_neutro.generar(appimage(), cls.neutro, trabajo=str(cls.tmp / "trabajo_neutro"))
        cls.piezas = {}
        for nombre in ("cubo_20", "pared_1_0", "hueco_0_20", "bloque_mayor_que_la_cama", "dos_partes"):
            carpeta = cls.tmp / "probetas" / nombre
            carpeta.mkdir(parents=True)
            cls.piezas[nombre] = importlib.import_module(f"test_parts.{nombre}").generar(carpeta)
        cls.trio = cls.laminar("trio", cls.piezas["cubo_20"] + cls.piezas["pared_1_0"] + cls.piezas["hueco_0_20"])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @classmethod
    def laminar(cls, nombre: str, piezas: list, extra: tuple = ()) -> dict:
        t = cls.tmp / nombre
        t.mkdir()
        args = ["--proyecto", cls.neutro, *[a for p in piezas for a in ("--pieza", p)], "--appimage", appimage(),
                "--tiempo-max", "300", *extra]
        rc, out, err, res = C.orden(args, t, tiempo=600)
        return {"t": t, "rc": rc, "out": out, "err": err, "res": res, "salida": t / "salida"}

    def cifras_comparables(self):
        if self.info["bambu_studio"] != VERSION_REFERENCIA:
            self.skipTest(f"Bambu Studio {self.info['bambu_studio']}: cifras de referencia medidas con "
                          f"{VERSION_REFERENCIA}, no comparables")

    def test_el_trio_lamina_con_codigo_0_y_g_code_dentro(self):
        r = self.trio
        self.assertEqual(r["rc"], 0, (r["err"], r["res"] and r["res"].get("ajustes", {}).get("diferencias")))
        res = r["res"]
        self.assertEqual(res["ajustes"]["diferencias"], {})
        self.assertEqual(res["ajustes"]["sin_causa"], {})
        self.assertEqual(res["ajustes"]["explicadas"]["filament_prime_volume"], "la_ignora_la_linea_de_ordenes")
        with zipfile.ZipFile(r["salida"] / res["3mf"]) as z:
            self.assertIn("Metadata/plate_1.gcode", z.namelist())
        self.assertEqual(res["version_laminador"], self.info["bambu_studio"])
        self.assertEqual(res["piezas"], ["cubo_20.stl", "pared_1_0.stl", "hueco_0_20.stl"])

    def test_el_trio_da_20_capas_y_tiempo_y_gramos_dentro_del_margen(self):
        self.cifras_comparables()
        res = self.trio["res"]
        self.assertEqual(res["capas"], 20)
        self.assertLessEqual(abs(res["tiempo_s"] - TIEMPO_S), 5, res["tiempo_s"])
        self.assertLessEqual(abs(res["gramos_total"] - GRAMOS), 0.02 * GRAMOS, res["gramos_total"])

    def test_las_tres_reglas_nuevas_explican_lo_que_antes_daba_codigo_1(self):
        self.cifras_comparables()
        exp = self.trio["res"]["ajustes"]["explicadas"]
        self.assertEqual(exp.get("filament_retraction_length"), "nil_en_la_variante")
        self.assertEqual(exp.get("filament_z_hop"), "nil_en_la_variante")
        self.assertEqual(exp.get("extruder_printable_height"), "lista_vacia")
        self.assertEqual(exp.get("filament_map_2"), "la_pone_el_laminador")

    def test_con_home_vacio_funciona_no_escribe_en_el_y_no_deja_carpetas_ni_procesos(self):
        r = self.trio
        self.assertEqual(r["rc"], 0, r["err"])
        self.assertEqual([str(p) for p in (r["t"] / "home").rglob("*")], [])
        self.assertEqual([p.name for p in r["salida"].iterdir() if p.name.startswith(".bambu_")], [])
        self.assertTrue(C.esperar(lambda: not procesos_con(str(r["salida"])), 10), procesos_con(str(r["salida"])))
        texto = (r["salida"] / "resultado.json").read_text()
        self.assertNotIn(str(self.tmp), texto)
        self.assertNotIn(str(Path.home()), texto)

    def test_set_layer_height_0_16_cambia_el_numero_de_capas(self):
        r = self.laminar("capa_016", self.piezas["cubo_20"], ("--set", "layer_height=0.16"))
        self.assertEqual(r["rc"], 0, r["err"])
        self.assertEqual(r["res"]["cambios"]["layer_height"], {"proyecto": "0.2", "nuevo": "0.16"})
        self.assertNotEqual(r["res"]["capas"], 20)
        self.cifras_comparables()
        self.assertEqual(r["res"]["capas"], 25)

    def test_bloque_mayor_que_la_cama_no_cabe(self):
        r = self.laminar("no_cabe", self.piezas["bloque_mayor_que_la_cama"])
        self.assertEqual((r["rc"], r["res"]["error"]), (2, "PiezaNoCabe"), r["err"])
        self.assertIn("does not fit on the bed", r["err"])

    def test_dos_partes_se_laminan_como_un_objeto(self):
        r = self.laminar("dos_partes", self.piezas["dos_partes"])
        self.assertEqual(r["rc"], 0, r["err"])
        self.assertEqual(r["res"]["piezas"], ["parte_a.stl", "parte_b.stl"])
        with zipfile.ZipFile(r["salida"] / r["res"]["3mf"]) as z:
            self.assertIn("Metadata/plate_1.gcode", z.namelist())
            ms = z.read("Metadata/model_settings.config").decode()
        self.assertEqual(len(re.findall(r"<object id=", ms)), 1)
        partes = re.findall(r'<part id="\d+"[^>]*>\s*<metadata key="name" value="([^"]+)"', ms)
        self.assertEqual(partes, ["parte_a", "parte_b"])
        self.cifras_comparables()
        self.assertEqual(r["res"]["capas"], 15)


if __name__ == "__main__":
    unittest.main()
