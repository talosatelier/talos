"""El trabajador ensamblado, como proceso y con el entorno limpio que le da el núcleo (PATH, HOME, LANG, TZ, TMPDIR y
BAMBU_APPIMAGE): petición + salida → recibo.json y progreso.jsonl y código 0 (también con falla o rechazado); sin
recibo y código ≠ 0 si la petición no vale, si no hay laminador o si falla algo nuestro; con SIGTERM a mitad, Bambu
Studio parado, sin procesos vivos, sin carpetas .bambu_* y sin nada a medias. Laminadores falsos: no hace falta Bambu
Studio."""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import unittest
from pathlib import Path

from laminado import _comun as LC
from puerta import _comun as PC

from . import _comun as C


@PC.requiere_corte
class Trabajador(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        d = self.t / "cubo"
        d.mkdir()
        self.hecho, stl = PC.cubo_3mf(d)
        (self.lanzar / stl.name).write_bytes(stl.read_bytes())
        self.entradas = [("pieza", stl.name), ("proyecto", self.proyecto())]
        self.dir = self.t / "trabajo"
        self.base, self.salida = self.dir / "entradas", self.dir / "salida"
        self.base.mkdir(parents=True)
        (self.dir / "tmp").mkdir()
        (self.t / "home").mkdir()

    def orden(self, trabajo: dict | str | None = None, falso: Path | None = None) -> list:
        peticion = self.dir / "peticion.json"
        if trabajo is None:
            trabajo = C.montar(self.lanzar, self.base, self.entradas)
        peticion.write_text(trabajo if isinstance(trabajo, str) else json.dumps(trabajo))
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.t / "home"), "LANG": "C.UTF-8", "TZ": "Europe/Madrid",
               "TMPDIR": str(self.dir / "tmp")}
        if falso is not None:
            env["BAMBU_APPIMAGE"] = str(falso)
        return [sys.executable, "-m", "talos_trabajadores.se_imprime", str(peticion), str(self.salida)], env

    def correr_proceso(self, trabajo=None, falso=None) -> subprocess.CompletedProcess:
        args, env = self.orden(trabajo, falso)
        return subprocess.run(args, env=env, capture_output=True, text=True, timeout=300, cwd=str(self.dir))

    def progreso(self) -> list:
        return [json.loads(x) for x in (self.salida / "progreso.jsonl").read_text().splitlines()]

    def test_peticion_y_salida_dan_recibo_valido_progreso_por_etapas_y_codigo_0(self):
        trabajo = C.montar(self.lanzar, self.base, self.entradas)
        r = self.correr_proceso(trabajo, C.falso_que_deja(self.t, self.hecho))
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.salida / "recibo.json").read_text())
        self.assertEqual([], C.errores_de_contrato(rec, trabajo, self.salida))
        self.assertEqual(rec["codigo"], "listo")
        lineas = self.progreso()
        self.assertTrue(all(set(x) == {"etapa", "de", "texto"} for x in lineas), lineas)
        self.assertEqual([(x["etapa"], x["de"]) for x in lineas], [(1, 4), (2, 4), (3, 4), (4, 4)])
        self.assertEqual([p.name for p in self.salida.iterdir() if p.name.startswith(".")], [])
        self.assertEqual(list((self.t / "home").iterdir()), [])

    def test_falla_y_rechazado_tambien_salen_con_0_y_su_recibo(self):
        trabajo = C.montar(self.lanzar, self.base, self.entradas, {"capas": [5, 2]})
        r = self.correr_proceso(trabajo, LC.falso_que_lamina(self.t))
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.salida / "recibo.json").read_text())
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "capas_invalidas"))
        self.assertEqual([(x["etapa"], x["de"]) for x in self.progreso()], [(1, 4), (4, 4)])

    def test_una_entrada_sin_copia_en_la_carpeta_de_entradas_no_deja_recibo_y_sale_con_2_y_una_linea(self):
        # pieza_no_existe está retirado: por el núcleo no pasa (entrada_ilegible antes de arrancar); llamado a mano, es
        # un fallo interno
        self.entradas = [("pieza", "no/existe.stl"), ("proyecto", "proyecto.3mf")]
        trabajo = C.montar(self.lanzar, self.base, self.entradas)
        r = self.correr_proceso(trabajo, LC.falso_que_lamina(self.t))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn("fallo interno: falta la copia de la entrada no/existe.stl", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((self.salida / "recibo.json").exists())

    def test_peticion_rota_u_otra_orden_no_dejan_recibo_y_salen_con_2(self):
        otra = {**C.montar(self.lanzar, self.base, self.entradas), "orden": "otra_orden"}
        for trabajo, palabra in (('{"formato": "talos-trabajo/1", ', "no se lee"), (otra, "otra_orden")):
            with self.subTest(palabra=palabra):
                r = self.correr_proceso(trabajo, LC.falso_que_lamina(self.t))
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(palabra, r.stderr)
                self.assertFalse((self.salida / "recibo.json").exists())

    def test_sin_laminador_no_hay_recibo_y_sale_con_2(self):
        r = self.correr_proceso(None, None)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("BAMBU_APPIMAGE", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)        # lo que queda en registro.log
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((self.salida / "recibo.json").exists())

    def test_bambu_muerto_por_una_senal_no_deja_recibo_y_sale_con_2_y_una_linea(self):
        trabajo = C.montar(self.lanzar, self.base, self.entradas)
        (self.t / "segv").mkdir()
        r = self.correr_proceso(trabajo, LC.falso(self.t / "segv", "kill -SEGV $$"))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("fallo pasajero del laminador", r.stderr)
        self.assertIn("SIGSEGV", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertFalse((self.salida / "recibo.json").exists())

    def test_un_fallo_nuestro_no_deja_recibo_sale_con_1_y_deja_la_traza_en_stderr(self):
        trabajo = C.montar(self.lanzar, self.base, self.entradas)
        solo_lectura = self.t / "solo_lectura"
        solo_lectura.mkdir(mode=0o500)                      # no se puede crear la carpeta de salida
        self.salida = solo_lectura / "salida"
        try:
            r = self.correr_proceso(trabajo, C.falso_que_deja(self.t, self.hecho))
        finally:
            solo_lectura.chmod(0o700)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("Traceback", r.stderr)
        self.assertFalse((self.salida / "recibo.json").exists())

    def test_sigterm_a_mitad_para_bambu_y_no_deja_recibo_procesos_ni_carpetas(self):
        f = self.t / "falso"
        f.mkdir()
        args, env = self.orden(None, LC.falso_que_tarda(f))
        p = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             cwd=str(self.dir))
        try:
            bambu, hijo = LC.leer_pid(f / "pid", 60), LC.leer_pid(f / "pid_hijo", 60)
            self.assertTrue(LC.vivo(bambu) and LC.vivo(hijo))
            p.send_signal(signal.SIGTERM)
            _, err = p.communicate(timeout=60)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        self.assertEqual(p.returncode, 128 + signal.SIGTERM, err)
        self.assertIn("interrumpido", err)
        self.assertTrue(LC.esperar(lambda: not LC.vivo(bambu) and not LC.vivo(hijo), 10), (bambu, hijo))
        self.assertFalse((self.salida / "recibo.json").exists())
        self.assertEqual([str(x) for x in self.salida.rglob(".bambu_*")], [])
        self.assertEqual([x.name for x in self.salida.rglob("*.3mf")], [])
        self.assertEqual([x.name for x in self.salida.rglob(".*.tmp")], [])
        self.assertFalse((f / "acabo").exists())
        self.assertEqual([(x["etapa"], x["de"]) for x in self.progreso()], [(1, 4), (2, 4)])


if __name__ == "__main__":
    unittest.main()
