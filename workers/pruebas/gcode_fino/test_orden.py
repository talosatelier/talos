"""La orden `python -m talos_trabajadores.gcode_fino` lanzada como proceso: códigos 0 / 1 / 2, JSON válido por stdout y
en --salida, mensaje en stderr cuando no se puede evaluar, y ninguna ruta del equipo en el recibo."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from . import _comun as C


class Orden(C.ConCarpeta):
    def correr(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-m", "talos_trabajadores.gcode_fino", *map(str, args)],
                              capture_output=True, text=True, timeout=300, cwd=str(cwd or self.t))

    def test_3mf_que_no_existe_sale_con_2_y_el_motivo_en_stderr(self):
        r = self.correr("--3mf", "no.3mf", "--json")
        self.assertEqual(r.returncode, 2)
        self.assertIn("Not evaluable: the 3MF no.3mf does not exist.", r.stderr)
        self.assertEqual(json.loads(r.stdout)["codigo"], 2)
        self.assertNotIn("Traceback", r.stderr)

    def test_argumento_desconocido_o_rango_de_capas_malo_sale_con_2_y_ayuda_con_0(self):
        self.assertEqual(self.correr("--3mf", "x.3mf", "--nada").returncode, 2)
        self.assertEqual(self.correr("--3mf", "x.3mf", "--capas", "5-2").returncode, 2)
        r = self.correr("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("python -m talos_trabajadores.gcode_fino", r.stdout)

    @C.requiere_corte
    def test_sin_hallazgos_sale_con_0_y_con_hallazgos_con_1(self):
        f, s = self.cubo()
        self.assertEqual(self.correr("--3mf", f, "--stl", s).returncode, 0)
        f, s = self.cubo(nombre="b", lineas_capa=lambda n: [] if n == 2 else C.loop(100, 100, 110, 110))
        r = self.correr("--3mf", f, "--stl", s)
        self.assertEqual(r.returncode, 1)
        self.assertIn("[detalle] falla — 1 findings in 3 layers", r.stdout)

    @C.requiere_corte
    def test_con_salida_deja_json_y_texto_sin_rutas_del_equipo_relativas_a_la_salida(self):
        (self.t / "salida").mkdir()
        f, s = self.cubo(nombre="b", lineas_capa=lambda n: [] if n == 2 else C.loop(100, 100, 110, 110))
        r = self.correr("--3mf", f, "--stl", s, "--salida", self.t / "salida", "--json", cwd=Path.home())
        self.assertEqual(r.returncode, 1, r.stderr)
        j = json.loads((self.t / "salida" / "gcode_fino.json").read_text(encoding="utf-8"))
        self.assertEqual(j, json.loads(r.stdout))
        self.assertEqual(j["codigo"], 1)
        self.assertTrue((self.t / "salida" / "gcode_fino.txt").read_text(encoding="utf-8").count("detalle"))
        self.assertEqual((j["entradas"]["3mf"]["ruta"], j["entradas"]["stl"][0]["ruta"]), ("b.3mf", "b.stl"))
        self.assertEqual(C.rutas_absolutas(j, (str(self.t), str(Path.home()))), [])

    @C.requiere_corte
    def test_base_da_las_rutas_relativas_a_ella(self):
        (self.t / "p").mkdir()
        f, s = self.cubo()
        f.rename(self.t / "p" / "cubo.3mf")
        r = self.correr("--3mf", self.t / "p" / "cubo.3mf", "--stl", s, "--base", self.t, "--json", cwd=Path.home())
        j = json.loads(r.stdout)
        self.assertEqual((j["entradas"]["3mf"]["ruta"], j["entradas"]["stl"][0]["ruta"]), ("p/cubo.3mf", "cubo.stl"))

    def test_extraer_stl_escribe_las_mallas_del_3mf_en_la_cama(self):
        f, _ = self.cubo()
        r = self.correr("--3mf", f, "--extraer-stl", self.t / "mallas")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.t / "mallas" / "cubo.stl").is_file())
        r = self.correr("--3mf", self.t / "no.3mf", "--extraer-stl", self.t / "mallas")
        self.assertEqual(r.returncode, 2)
        self.assertIn("the 3MF no.3mf does not exist", r.stderr)


if __name__ == "__main__":
    unittest.main()
