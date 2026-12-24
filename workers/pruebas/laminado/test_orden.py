"""La orden ensamblada `python -m talos_trabajadores.laminado`, lanzada como proceso con HOME vacío y laminadores
falsos: códigos 0 / 1 / 2, result.json (atómico, sin rutas del equipo) y stdout, señales a mitad."""

from __future__ import annotations

import json
import resource
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from talos_trabajadores import __version__

from . import _comun as C


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="laminado_")
        self.t = Path(self._tmp.name)
        self.proy = C.proyecto(self.t / "project.3mf",
                               ajustes={**C.AJUSTES, "filament_prime_volume": ["30"], "ironing_type": "no ironing"})

    def tearDown(self):
        self._tmp.cleanup()

    def restos(self) -> list:
        return sorted(p.name for p in (self.t / "output").iterdir() if p.name.startswith(".bambu_"))


class Lamina(ConCarpeta):
    def test_codigo_0_resultado_json_igual_que_stdout_y_sin_rutas_del_equipo(self):
        pieza = C.stl_caja(self.t / "caja.stl", 0, 0, 0, 20, 10, 2)
        rc, out, err, res = C.orden(["--project", self.proy, "--part", pieza,
                                     "--appimage", C.falso_que_lamina(self.t)], self.t)
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out), res)
        self.assertEqual((res["code"], res["ok"]), (0, True))
        self.assertEqual(res["tool"], {"name": "talos_trabajadores.laminado", "version": __version__})
        self.assertEqual((res["slicer_version"], res["layers"]), ("02.08.02.61", 20))
        self.assertEqual((res["project"], res["parts"], res["3mf"]),
                         ("project.3mf", ["caja.stl"], "project__sliced.3mf"))
        self.assertEqual((res["log"], res["command_log"]), ("logs/project__sliced.log", "slice.log"))
        self.assertEqual(res["input"], "project__sliced__input.3mf (deleted)")
        self.assertFalse((self.t / "output" / "project__sliced__input.3mf").exists())
        texto = (self.t / "output" / "result.json").read_text()
        self.assertNotIn(str(self.t), texto)
        self.assertNotIn(str(Path.home()), texto)
        self.assertEqual(self.restos(), [])
        self.assertEqual([p.name for p in (self.t / "output").glob(".result.json.*")], [])

    def test_sin_json_imprime_el_mensaje_y_una_clave_sin_causa_se_dice_en_stderr_sin_cambiar_el_codigo(self):
        # 50: con un filamento, 45 ya está explicado (ajustes.LA_IGNORA_LA_LINEA_DE_ORDENES)
        falso = C.falso_que_lamina(self.t, {"filament_prime_volume": "50"})
        rc, out, err, res = C.orden(["--project", self.proy, "--appimage", falso], self.t, json_salida=False)
        self.assertEqual(rc, 0, err)
        self.assertTrue(out.startswith("Sliced with the settings of the project (proceso de prueba)"), out)
        self.assertEqual(list(res["settings"]["unexplained"]), ["filament_prime_volume"])
        for texto in (res["message"], err):
            self.assertIn("filament_prime_volume", texto)
            self.assertIn("50", texto)

    def test_ajuste_que_no_llego_al_g_code_da_1_y_lo_nombra(self):
        casos = [("ironing_type", "top"), ("sparse_infill_speed", "270,600"),
                 ("machine_start_gcode", "G28\\nG1 Z5 F3000\\nM400")]
        for clave, valor in casos:
            with self.subTest(clave=clave), tempfile.TemporaryDirectory() as t:
                t = Path(t)
                falso = C.falso_que_lamina(t, {clave: valor})
                rc, _, err, res = C.orden(["--project", self.proy, "--appimage", falso], t)
                self.assertEqual(rc, 1, err)
                self.assertEqual((res["code"], res["ok"]), (1, False))
                self.assertEqual(list(res["settings"]["differences"]), [clave])
                self.assertIn(clave, err)

    def test_set_cambia_la_clave_y_el_numero_de_capas(self):
        rc, _, err, res = C.orden(["--project", self.proy, "--appimage", C.falso_que_lamina(self.t),
                                   "--set", "layer_height=0.16", "--set", "sparse_infill_speed=100"], self.t)
        self.assertEqual(rc, 0, err)
        self.assertEqual(res["layers"], 25)
        self.assertEqual(res["overrides"]["sparse_infill_speed"], {"project": ["270", "370"], "new": ["100", "100"]})
        self.assertEqual(res["requested_overrides"], {"layer_height": "0.16", "sparse_infill_speed": "100"})

    def test_la_ruta_del_programa_tambien_sale_de_la_variable(self):
        falso = C.falso_que_lamina(self.t)
        rc, _, err, res = C.orden(["--project", self.proy], self.t, {"BAMBU_APPIMAGE": str(falso)})
        self.assertEqual(rc, 0, err)
        self.assertEqual(res["appimage"], "falso.sh")

    def test_no_borra_lo_que_habia_en_la_salida(self):
        previo = self.t / "output" / "home" / "nota.txt"
        previo.parent.mkdir(parents=True)
        previo.write_text("no tocar")
        rc, _, err, _ = C.orden(["--project", self.proy, "--appimage", C.falso_que_lamina(self.t)], self.t)
        self.assertEqual(rc, 0, err)
        self.assertEqual(previo.read_text(), "no tocar")


class NoEvaluable(ConCarpeta):
    def sin_laminar(self, args: list, extra_env: dict | None = None) -> tuple:
        falso = C.falso(self.t, "echo no debería llamarse; exit 0")
        rc, out, err, res = C.orden(args + ["--appimage", falso], self.t, extra_env)
        self.assertEqual(C.llamadas(self.t), [], "llamó al laminador con una entrada mala")
        self.assertNotIn("Traceback", err)
        return rc, err, res

    def test_proyecto_inexistente(self):
        rc, err, res = self.sin_laminar(["--project", self.t / "no-esta.3mf"])
        self.assertEqual(rc, 2)
        self.assertIn("no-esta.3mf does not exist", err)
        self.assertEqual((res["code"], res["ok"], res["error"]), (2, False, "ProyectoInvalido"))

    def test_proyecto_sin_project_settings(self):
        f = C.proyecto(self.t / "sin_ajustes.3mf", quitar={"Metadata/project_settings.config"})
        rc, err, res = self.sin_laminar(["--project", f])
        self.assertEqual((rc, res["error"]), (2, "ProyectoInvalido"))
        self.assertIn("project_settings.config", err)

    def test_proyecto_truncado(self):
        f = self.t / "truncado.3mf"
        f.write_bytes(self.proy.read_bytes()[: self.proy.stat().st_size // 2])
        rc, err, _ = self.sin_laminar(["--project", f])
        self.assertEqual(rc, 2)
        self.assertIn("truncado.3mf is damaged", err)

    def test_proyecto_con_dos_objetos(self):
        f = C.proyecto(self.t / "dos.3mf", items=2)
        rc, err, res = self.sin_laminar(["--project", f])
        self.assertEqual((rc, res["error"]), (2, "ProyectoNoAdmitido"))
        self.assertIn("not supported yet", err)

    def test_set_de_una_clave_que_no_existe_solo_nombra_esa(self):
        rc, err, res = self.sin_laminar(["--project", self.proy, "--set", "wall_loops=3",
                                         "--set", "pared_inventada=3"])
        self.assertEqual((rc, res["error"]), (2, "AjusteDesconocido"))
        self.assertIn("pared_inventada", err)
        self.assertNotIn("wall_loops", err)

    def test_set_sin_igual_y_clave_repetida(self):
        rc, err, _ = self.sin_laminar(["--project", self.proy, "--set", "wall_loops"])
        self.assertEqual(rc, 2)
        self.assertIn("key=value", err)
        rc, err, res = self.sin_laminar(["--project", self.proy, "--set", "wall_loops=3", "--set", "wall_loops=4"])
        self.assertEqual((rc, res["error"]), (2, "CambioInvalido"))
        self.assertIn("twice", err)

    def test_pieza_que_no_existe_y_pieza_que_no_cabe(self):
        rc, err, res = self.sin_laminar(["--project", self.proy, "--part", self.t / "falta.stl"])
        self.assertEqual((rc, res["error"]), (2, "PiezaNoExiste"))
        self.assertIn("falta.stl", err)
        grande = C.stl_caja(self.t / "grande.stl", 0, 0, 0, 400, 400, 2)
        rc, err, res = self.sin_laminar(["--project", self.proy, "--part", grande])
        self.assertEqual((rc, res["error"]), (2, "PiezaNoCabe"))

    def test_sin_programa_laminador_error_claro(self):
        rc, _, err, res = C.orden(["--project", self.proy], self.t)
        self.assertEqual((rc, res["error"]), (2, "LaminadorNoDisponible"))
        self.assertIn("BAMBU_APPIMAGE", err)

    def test_laminador_que_falla_no_deja_g_code_o_se_pasa_de_tiempo(self):
        casos = [(C.falso_que_falla, [], "code 3"), (C.falso_sin_gcode, [], "has no G-code"),
                 (C.falso_que_tarda, ["--max-time", "1"], "time limit reached")]
        for hacer, extra, texto in casos:
            with self.subTest(texto=texto), tempfile.TemporaryDirectory() as t:
                t = Path(t)
                rc, _, err, res = C.orden(["--project", self.proy, "--appimage", hacer(t), *extra], t)
                self.assertEqual((rc, res["error"]), (2, "LaminadoFallido"))
                self.assertIn(texto, err)
                self.assertTrue((t / "output" / res["log"]).is_file())
                self.assertEqual([p.name for p in (t / "output").iterdir() if p.name.startswith(".bambu_")], [])
                if (t / "pid_hijo").exists():
                    pid = int((t / "pid_hijo").read_text())
                    self.assertTrue(C.esperar(lambda: not C.vivo(pid), 10))


class Senales(ConCarpeta):
    def test_sigint_o_sigterm_a_mitad_paran_el_laminador_y_borran_sus_carpetas(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(senal=sig.name), tempfile.TemporaryDirectory() as t:
                t = Path(t)
                falso = C.falso_que_tarda(t)
                salida = t / "output"
                p = subprocess.Popen([sys.executable, "-m", "talos_trabajadores.laminado", "--project", str(self.proy),
                                      "--appimage", str(falso), "--output", str(salida)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                     env=C.entorno_sin_bambu(t / "home"), cwd=str(t))
                try:
                    pids = [C.leer_pid(t / "pid"), C.leer_pid(t / "pid_hijo")]
                    p.send_signal(sig)
                    _, err = p.communicate(timeout=30)
                finally:
                    if p.poll() is None:
                        p.kill()
                        p.wait()
                res = json.loads((salida / "result.json").read_text())
                self.assertEqual((p.returncode, res["error"]), (2, "Interrumpido"), err)
                for pid in pids:
                    self.assertTrue(C.esperar(lambda: not C.vivo(pid), 10), f"{pid} sigue vivo tras {sig.name}")
                self.assertEqual([x.name for x in salida.iterdir() if x.name.startswith(".bambu_")], [])
                self.assertFalse((t / "acabo").exists())


class EscrituraAtomica(unittest.TestCase):
    def test_si_la_escritura_falla_el_fichero_anterior_queda_entero_y_sin_temporales(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            f = t / "result.json"
            f.write_text(json.dumps({"viejo": "x" * 1000}))
            antes = f.read_bytes()
            codigo = ("import sys, pathlib; from talos_trabajadores.laminado.orden import escribir_atomico; "
                      "escribir_atomico(pathlib.Path(sys.argv[1]), 'y' * 300000)")
            r = subprocess.run([sys.executable, "-c", codigo, str(f)], capture_output=True, text=True, timeout=60,
                               preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (100_000, 100_000)))
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("File too large", r.stderr)
            self.assertEqual(f.read_bytes(), antes)
            self.assertEqual([x.name for x in t.iterdir()], ["result.json"])
            from talos_trabajadores.laminado.orden import escribir_atomico
            escribir_atomico(f, "z")
            self.assertEqual(f.read_text(), "z")


if __name__ == "__main__":
    unittest.main()
