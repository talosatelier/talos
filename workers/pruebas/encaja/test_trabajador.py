"""El trabajador ensamblado, como proceso y con el entorno limpio que le da el núcleo (PATH, HOME, LANG, TZ y TMPDIR):
petición + salida → receipt.json, progress.jsonl y código 0 (también con rechazado); sin recibo y código 2 si la
petición no vale o falta cadquery, con una línea en stderr."""

from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest

from . import _comun as C

# Sin cadquery: el mismo trabajador con la importación de cadquery y OCP rota (sys.modules[...] = None)
SIN_CADQUERY = ("import runpy, sys; sys.modules['cadquery'] = None; sys.modules['OCP'] = None; "
                "sys.argv = ['fits'] + sys.argv[1:]; runpy.run_module('talos_trabajadores.encaja', "
                "run_name='__main__')")


class Trabajador(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        self.dir = self.t / "trabajo"
        self.base, self.salida = self.dir / "inputs", self.dir / "output"
        self.base.mkdir(parents=True)
        (self.dir / "tmp").mkdir()
        (self.t / "home").mkdir()

    def correr_proceso(self, trabajo, previo=("-m", "talos_trabajadores.encaja")) -> subprocess.CompletedProcess:
        peticion = self.dir / "request.json"
        peticion.write_text(trabajo if isinstance(trabajo, str) else json.dumps(trabajo))
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.t / "home"), "LANG": "C.UTF-8", "TZ": "Europe/Madrid",
               "TMPDIR": str(self.dir / "tmp")}
        return subprocess.run([sys.executable, *previo, str(peticion), str(self.salida)], env=env,
                              capture_output=True, text=True, timeout=300, cwd=str(self.dir))

    def progreso(self) -> list:
        return [json.loads(x) for x in (self.salida / "progress.jsonl").read_text().splitlines()]

    def test_la_rodilla_en_disco_da_recibo_valido_progreso_por_etapas_y_codigo_0(self):
        c = C.rodilla()
        solidos = {"parts/muslo.step": C.a_su_sistema(C.muslo(), C.posicion_de(c, "muslo")),
                   "parts/tibia.step": C.a_su_sistema(C.tibia(), C.posicion_de(c, "tibia"))}
        trabajo = C.montar(self.lanzar, self.base, self.escribir(c, solidos, {C.FICHA_XL330_RUTA: C.FICHA_XL330}))
        t0 = time.monotonic()
        r = self.correr_proceso(trabajo)
        segundos = time.monotonic() - t0
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.salida / "receipt.json").read_text())
        self.assertEqual([], C.errores_de_contrato(rec, trabajo, self.salida))
        self.assertEqual(rec["code"], "fits_with_items_to_review")
        lineas = self.progreso()
        self.assertTrue(all(set(x) == {"stage", "total", "text"} for x in lineas), lineas)
        self.assertEqual([(x["stage"], x["total"]) for x in lineas], [(i, 6) for i in range(1, 7)])
        self.assertEqual(sorted(p.name for p in self.salida.iterdir()), ["progress.jsonl", "receipt.json"])
        self.assertEqual(list((self.t / "home").iterdir()), [])
        print(f"\n[encaja] rodilla mínima como proceso (arranque de cadquery incluido): {segundos:.1f} s",
              file=sys.stderr)

    def test_un_rechazo_tambien_sale_con_0_y_su_recibo(self):
        c, solidos = C.dos_piezas()
        entradas = [e for e in self.escribir(c, solidos) if e[1] != "parts/arriba.step"]
        r = self.correr_proceso(C.montar(self.lanzar, self.base, entradas))
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.salida / "receipt.json").read_text())
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "reference_without_input"))
        self.assertEqual([(x["stage"], x["total"]) for x in self.progreso()], [(1, 6), (2, 6), (6, 6)])

    def test_una_peticion_rota_u_otra_orden_no_dejan_recibo_y_salen_con_2(self):
        c, solidos = C.dos_piezas()
        otra = {**C.montar(self.lanzar, self.base, self.escribir(c, solidos)), "command": "measure"}
        for trabajo, palabra in (('{"format": "talos-job/1", ', "cannot be read"), (otra, "measure")):
            with self.subTest(palabra=palabra):
                r = self.correr_proceso(trabajo)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(palabra, r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertFalse((self.salida / "receipt.json").exists())

    def test_sin_cadquery_no_hay_recibo_y_sale_con_2_y_una_linea(self):
        c, solidos = C.dos_piezas()
        r = self.correr_proceso(C.montar(self.lanzar, self.base, self.escribir(c, solidos)),
                                previo=("-c", SIN_CADQUERY))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn("cadquery is missing", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((self.salida / "receipt.json").exists())


if __name__ == "__main__":
    unittest.main()
