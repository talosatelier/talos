"""`talos exportar`, la orden de terminal (nucleo/talos/src/exportar.rs), con este programa de verdad: lo mismo que deja él, en
llano y con su código de salida; y parada a medias. Lo que hace con cada respuesta rara, con un programa de mentira, está en
nucleo/talos/tests/exportar.rs. Necesita el binario `talos`, como se_imprime/test_ejecutor.py."""

from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import time
import unittest

from se_imprime._comun import RAIZ
from se_imprime.test_ejecutor import EJEMPLO, bin_del_entorno, binario, procesos_que_nombran, requiere_talos

from generar._comun import huella

from ._comun import SIMULA, ConProyecto
from ._comun import proyecto as ficheros


@requiere_talos
class Terminal(ConProyecto):
    def setUp(self):
        super().setUp()
        self.poner(ficheros("rodilla"))
        self.todas, self.tmp = self.p / "exportado", self.t / "tmp"
        self.tmp.mkdir()

    def lanzar(self, *mas, **entorno) -> subprocess.Popen:
        """Desde la carpeta del proyecto, como quien está trabajando en él."""
        return subprocess.Popen([str(binario()), "exportar", ".", "conjunto", *mas], cwd=self.p, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env={**os.environ, "PATH": f"{bin_del_entorno()}:{os.environ['PATH']}",
                                     "TALOS_EJECUTORES": str(EJEMPLO), "TMPDIR": str(self.tmp), **entorno})

    def correr(self, *mas, **entorno) -> tuple:
        p = self.lanzar(*mas, **entorno)
        out, err = p.communicate(timeout=300)
        return p.returncode, out, err

    def bytes_de(self, carpeta) -> dict:
        return {str(f.relative_to(carpeta)): huella(f.read_bytes()) for f in sorted(carpeta.rglob("*")) if f.is_file()}

    def test_deja_lo_mismo_que_el_programa_y_lo_que_dice_para_abrirlo_vale(self):
        rc, out, err = self.correr()
        self.assertEqual(0, rc, err)
        self.assertIn(str(self.todas / "conjunto_mjcf"), out)
        self.assertIn("Cargas: Dentro, como en «Se sostiene»: pie (100 g)", out)
        self.assertIn("no es una prueba", out)
        self.assertEqual(5, len(err.splitlines()), err)                 # una línea por fase, y nada del ruido de las bibliotecas
        de_la_orden = self.bytes_de(self.todas)
        self.assertEqual("conjunto_mjcf", self.exportar().carpeta.name)
        self.assertEqual(self.bytes_de(self.todas), de_la_orden)
        # la línea que dice para abrirlo: su Python tiene el visor de MuJoCo, y ese fichero está
        [linea] = [x for x in out.splitlines() if "mujoco.viewer" in x]
        *python, _, visor, fichero = map(os.path.expanduser, shlex.split(linea.split(":", 1)[1]))
        self.assertTrue(os.path.isfile(fichero.removeprefix("--mjcf=")), fichero)
        mirar = [*python, "-c", f"import importlib.util as u; assert u.find_spec({visor!r})"]
        subprocess.run(mirar, check=True, cwd=RAIZ, env={**os.environ, "PATH": f"{bin_del_entorno()}:{os.environ['PATH']}"})

    def test_the_line_that_opens_it_runs_nothing_from_the_project(self):
        """Pasted where the person is, in the project's folder, with programs planted there."""
        rc, out, err = self.correr()
        self.assertEqual(0, rc, err)
        ran = self.t / "ran"
        ran.mkdir()
        (self.p / "mujoco").mkdir()
        # `ctypes`: to load its library glfw launches another Python, which does not inherit the options of the first one
        for name in ("mujoco/__init__.py", "mujoco/viewer.py", "glfw.py", "ctypes.py"):
            (self.p / name).write_text(f"open({str(ran / name.replace('/', '.'))!r}, 'w')\n", encoding="utf-8")
        [line] = [x for x in out.splitlines() if "mujoco.viewer" in x]
        no_screen = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        p = subprocess.run(line.split(":", 1)[1], shell=True, cwd=self.p, text=True, capture_output=True, timeout=120,
                           env={**no_screen, "PATH": f"{bin_del_entorno()}:{os.environ['PATH']}"})
        self.assertEqual([], os.listdir(ran), p.stderr)
        self.assertIn("could not initialize GLFW", p.stdout + p.stderr)            # it reached the viewer; only the screen is missing

    def test_en_usd_y_sin_cargas(self):
        rc, out, err = self.correr("--formato", "usd", "--sin-cargas")
        self.assertEqual(0, rc, err)
        self.assertIn("Isaac Sim", out)
        x = json.loads((self.todas / "conjunto_usd" / "exportado.json").read_text(encoding="utf-8"))
        self.assertEqual(("robot.usdc", False), (x["fichero"], x["cargas"]["dentro"]))

    def test_sin_el_recibo_de_simula_sale_con_2_y_dice_que_pasar(self):
        (self.p / SIMULA).unlink()
        rc, out, err = self.correr()
        self.assertEqual((2, ""), (rc, out))
        self.assertIn("Primero pasa «Se sostiene»", err)
        self.assertIn("talos simula", err)
        self.assertFalse(self.todas.exists())

    def test_un_formato_que_no_hay_es_mal_uso(self):
        rc, out, _ = self.correr("--formato", "urdf", "--json")
        self.assertEqual((3, "peticion_mala"), (rc, json.loads(out)["fallo"]["codigo"]))

    def test_parada_a_medias_no_deja_ni_ficheros_ni_procesos(self):
        for senal, en in ((signal.SIGINT, "leyendo"), (signal.SIGINT, "mallando"), (signal.SIGTERM, "comprobando")):
            with self.subTest(en):
                p = self.lanzar("--json")
                for linea in p.stdout:
                    if json.loads(linea).get("fase") == en:
                        p.send_signal(senal)
                        break
                out, err = p.communicate(timeout=60)
                self.assertEqual(-senal, p.returncode, out + err)               # it dies of the signal, like any command
                self.assertFalse(self.todas.exists())
                self.assertEqual([], os.listdir(self.tmp))
                limite = time.monotonic() + 5
                while (vivos := procesos_que_nombran(self.p)) and time.monotonic() < limite:
                    time.sleep(0.05)
                self.assertEqual([], vivos)


if __name__ == "__main__":
    unittest.main()
