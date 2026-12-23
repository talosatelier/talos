"""El trabajador ensamblado, como proceso y con el entorno limpio que le da el núcleo (PATH, HOME, LANG, TZ y TMPDIR):
petición + salida → recibo.json, progreso.jsonl, la malla y código 0 (también con rechazado); sin recibo y código 2
si la petición no vale o falta cadquery, con una línea en stderr."""

from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest

from . import _comun as C

# Sin cadquery: el mismo trabajador con la importación de cadquery y OCP rota (sys.modules[...] = None)
SIN_CADQUERY = ("import runpy, sys; sys.modules['cadquery'] = None; sys.modules['OCP'] = None; "
                "sys.argv = ['medir'] + sys.argv[1:]; runpy.run_module('talos_trabajadores.medir', run_name='__main__')")


class Trabajador(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        self.dir = self.t / "trabajo"
        self.base, self.salida = self.dir / "entradas", self.dir / "salida"
        self.base.mkdir(parents=True)
        (self.dir / "tmp").mkdir()
        (self.t / "home").mkdir()

    def correr_proceso(self, trabajo, previo=("-m", "talos_trabajadores.medir")) -> subprocess.CompletedProcess:
        peticion = self.dir / "peticion.json"
        peticion.write_text(trabajo if isinstance(trabajo, str) else json.dumps(trabajo))
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.t / "home"), "LANG": "C.UTF-8", "TZ": "Europe/Madrid",
               "TMPDIR": str(self.dir / "tmp")}
        return subprocess.run([sys.executable, *previo, str(peticion), str(self.salida)], env=env,
                              capture_output=True, text=True, timeout=300, cwd=str(self.dir))

    def progreso(self) -> list:
        return [json.loads(x) for x in (self.salida / "progreso.jsonl").read_text().splitlines()]

    def test_un_trabajo_en_disco_da_recibo_valido_malla_progreso_por_etapas_y_codigo_0(self):
        trabajo = C.montar(self.lanzar, self.base, [("solido", self.solido(C.cubo()))])
        t0 = time.monotonic()
        r = self.correr_proceso(trabajo)
        segundos = time.monotonic() - t0
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.salida / "recibo.json").read_text())
        self.assertEqual([], C.errores_de_contrato(rec, trabajo, self.salida))
        self.assertEqual(rec["codigo"], "medido_sin_masa")
        self.assertTrue((self.dir / rec["datos"]["malla"]["ruta"]).is_file())          # dir = contexto.ruta_detalle
        lineas = self.progreso()
        self.assertTrue(all(set(x) == {"etapa", "de", "texto"} for x in lineas), lineas)
        self.assertEqual([(x["etapa"], x["de"]) for x in lineas], [(1, 4), (2, 4), (3, 4), (4, 4)])
        self.assertEqual([p.name for p in self.salida.rglob(".*")], [])
        self.assertEqual(list((self.t / "home").iterdir()), [])
        print(f"\n[medir] cubo de 20 como proceso (arranque de cadquery incluido): {segundos:.2f} s", file=sys.stderr)

    def test_un_rechazo_tambien_sale_con_0_y_su_recibo(self):
        C.stl(C.cubo(), self.lanzar / "pieza.step")
        trabajo = C.montar(self.lanzar, self.base, [("solido", "pieza.step")])
        r = self.correr_proceso(trabajo)
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.salida / "recibo.json").read_text())
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_ilegible"))   # M4 de F2b-R
        self.assertEqual([(x["etapa"], x["de"]) for x in self.progreso()], [(1, 4), (4, 4)])

    def test_una_peticion_rota_u_otra_orden_no_dejan_recibo_y_salen_con_2(self):
        otra = {**C.montar(self.lanzar, self.base, [("solido", self.solido(C.cubo()))]), "orden": "se_imprime"}
        for trabajo, palabra in (('{"formato": "talos-trabajo/1", ', "cannot be read"), (otra, "se_imprime")):
            with self.subTest(palabra=palabra):
                r = self.correr_proceso(trabajo)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(palabra, r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertFalse((self.salida / "recibo.json").exists())

    def test_sin_cadquery_no_hay_recibo_y_sale_con_2_y_una_linea(self):
        trabajo = C.montar(self.lanzar, self.base, [("solido", self.solido(C.cubo()))])
        r = self.correr_proceso(trabajo, previo=("-c", SIN_CADQUERY))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn("cadquery is missing", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((self.salida / "recibo.json").exists())

    def test_se_imprime_no_importa_cadquery(self):
        r = subprocess.run([sys.executable, "-I", "-c", "import sys, talos_trabajadores.se_imprime.trabajador, "
                            "talos_trabajadores.medir; print(sorted(m for m in sys.modules if m.split('.')[0] in "
                            "('cadquery', 'OCP')))"], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
