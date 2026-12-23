"""Lanzar Bambu Studio aislado (sin Bambu Studio: procesos de prueba): de dónde sale la ruta del programa, las
carpetas de cada llamada, la marca del grupo de procesos y la limpieza de restos sin matar procesos ajenos."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from talos_trabajadores.laminado import LaminadorNoDisponible, bambu

from . import _comun as C


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="laminado_")
        self.t = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class RutaDelPrograma(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.a = C.falso(self.t, "exit 0", "a.AppImage")
        self.b = C.falso(self.t, "exit 0", "b.AppImage")

    def test_el_argumento_manda_sobre_la_variable(self):
        with mock.patch.dict(os.environ, {"BAMBU_APPIMAGE": str(self.b)}):
            self.assertEqual(bambu.ruta_programa(self.a), self.a)

    def test_sin_argumento_sale_de_la_variable(self):
        with mock.patch.dict(os.environ, {"BAMBU_APPIMAGE": str(self.b)}):
            self.assertEqual(bambu.ruta_programa(), self.b)

    def test_sin_argumento_ni_variable_error_claro_que_nombra_la_variable(self):
        with mock.patch.dict(os.environ, {"HOME": str(self.t)}):
            os.environ.pop("BAMBU_APPIMAGE", None)
            with self.assertRaisesRegex(LaminadorNoDisponible, r"BAMBU_APPIMAGE"):
                bambu.ruta_programa()

    def test_programa_que_no_existe_o_no_se_puede_ejecutar(self):
        with self.assertRaisesRegex(LaminadorNoDisponible, r"no existe el programa laminador nada\.AppImage"):
            bambu.ruta_programa(self.t / "nada.AppImage")
        quieto = self.t / "quieto.AppImage"
        quieto.write_text("#!/bin/bash\n")
        quieto.chmod(0o644)
        if os.geteuid() != 0:
            with self.assertRaisesRegex(LaminadorNoDisponible, r"no se puede ejecutar"):
                bambu.ruta_programa(quieto)


class Aislamiento(ConCarpeta):
    def test_home_xdg_tmpdir_y_datadir_son_carpetas_nuevas_dentro_del_trabajo_sin_pantalla(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}):
            a = bambu.Aislamiento(self.t, "x")
            b = bambu.Aislamiento(self.t, "x")
            env = a.entorno()
        self.assertNotIn("DISPLAY", env)
        self.assertNotIn("WAYLAND_DISPLAY", env)
        self.assertEqual(Path(env["HOME"]), a.home)
        self.assertEqual(Path(env["TMPDIR"]), a.tmp)
        for k, sub in (("XDG_CONFIG_HOME", ".config"), ("XDG_CACHE_HOME", ".cache"), ("XDG_DATA_HOME", ".local/share")):
            self.assertEqual(env[k], str(a.home / sub))
        for d in (a.home, a.tmp, a.datadir):
            self.assertEqual(d.parent, self.t.resolve())
        self.assertEqual(len({a.home, a.tmp, a.datadir, b.home, b.tmp, b.datadir}), 6)
        a.borrar()
        b.borrar()
        self.assertEqual(list(self.t.iterdir()), [])

    def test_el_entorno_se_hace_desde_cero_con_lista_blanca_y_xdg_runtime_dir_dentro_del_aislamiento(self):
        de_fuera = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus", "SSH_AUTH_SOCK": "/tmp/ssh-x/agent",
                    "XAUTHORITY": "/home/x/.Xauthority", "LD_LIBRARY_PATH": "/opt/raro", "PYTHONPATH": "/opt/py",
                    "XDG_RUNTIME_DIR": "/run/user/1000", "GH_TOKEN": "x", "AWS_SECRET_ACCESS_KEY": "x",
                    "MI_API_KEY": "x", "PATH": "/usr/bin:/bin", "LANG": "es_ES.UTF-8", "LC_NUMERIC": "C",
                    "TZ": "Europe/Madrid"}
        with mock.patch.dict(os.environ, de_fuera, clear=True):
            a = bambu.Aislamiento(self.t, "x")
            env = a.entorno()
        self.assertEqual({k: env[k] for k in ("PATH", "LANG", "LC_NUMERIC", "TZ")},
                         {k: de_fuera[k] for k in ("PATH", "LANG", "LC_NUMERIC", "TZ")})
        self.assertEqual(set(env), {"PATH", "LANG", "LC_NUMERIC", "TZ", "HOME", "TMPDIR", "XDG_CONFIG_HOME",
                                    "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR"})
        run = Path(env["XDG_RUNTIME_DIR"])
        self.assertEqual(run.parent, a.home)
        self.assertTrue(run.is_dir())
        self.assertEqual(run.stat().st_mode & 0o777, 0o700)
        a.borrar()

    def test_borrar_espera_a_que_se_desmonte_la_imagen_del_appimage(self):
        a = bambu.Aislamiento(self.t, "x")
        montaje = a.tmp / ".mount_Prueba"
        montaje.mkdir()

        def desmontar():
            time.sleep(0.3)
            montaje.rmdir()
            (a.tmp / "visto_al_desmontar").write_text("x")

        hilo = threading.Thread(target=desmontar)
        hilo.start()
        t0 = time.monotonic()
        a.borrar()
        hilo.join()
        self.assertGreaterEqual(time.monotonic() - t0, 0.25)
        self.assertEqual(list(self.t.iterdir()), [])


class Marcas(ConCarpeta):
    def test_ejecutar_apunta_pid_arranque_y_ejecutable_en_la_marca_y_la_quita(self):
        falso = self.t / "falso.sh"
        # la marca se escribe con el programa ya arrancado: con el equipo cargado, él llega antes. Si no sale, el plazo lo para
        falso.write_text(f'#!/bin/bash\nuntil cat "{self.t}"/.bambu_grupo_* > "{self.t}/visto" 2>/dev/null && '
                         f'[ -s "{self.t}/visto" ]; do sleep 0.02; done\n')
        falso.chmod(0o755)
        rc, _ = bambu.ejecutar([str(falso)], dict(os.environ), self.t, 30)
        marca = json.loads((self.t / "visto").read_text())
        self.assertEqual(rc, 0)
        self.assertEqual(marca["ejecutable"], str(falso))
        self.assertIsInstance(marca["arranque"], int)
        self.assertEqual(list(self.t.glob(".bambu_grupo_*")), [])

    def test_ejecutar_mata_el_grupo_entero_si_se_pasa_de_tiempo(self):
        falso = C.falso_que_tarda(self.t)
        rc, _ = bambu.ejecutar([str(falso)], dict(os.environ), self.t, 1)
        self.assertEqual(rc, "timeout")
        for f in ("pid", "pid_hijo"):
            pid = C.leer_pid(self.t / f)
            self.assertTrue(C.esperar(lambda: not C.vivo(pid), 10), f"{f} {pid} sigue vivo")
        self.assertFalse((self.t / "acabo").exists())

    def test_limpiar_restos_no_mata_un_grupo_ajeno_con_el_pid_de_una_marca_vieja(self):
        ajeno = subprocess.Popen(["sleep", "60"], start_new_session=True)
        try:
            arranque = bambu._arranque(ajeno.pid)
            self.assertIsNotNone(arranque)
            (self.t / f".bambu_grupo_{ajeno.pid}").write_text(json.dumps(
                {"pid": ajeno.pid, "arranque": arranque + 1, "ejecutable": "BambuStudio.AppImage"}))
            (self.t / ".bambu_grupo_viejo").write_text(str(ajeno.pid))          # marca sin hora de arranque
            hecho = bambu.limpiar_restos(self.t)
            self.assertIsNone(ajeno.poll(), "mató un proceso cuya hora de arranque no es la de la marca")
            self.assertEqual(hecho.count("marca caducada: no se toca"), 2)
            self.assertEqual(list(self.t.glob(".bambu_grupo_*")), [])
        finally:
            ajeno.kill()
            ajeno.wait()

    def test_limpiar_restos_mata_el_grupo_de_su_marca_borra_sus_carpetas_y_no_revienta_sin_proceso(self):
        propio = subprocess.Popen(["sleep", "60"], start_new_session=True)
        try:
            bambu._escribir_marca(self.t / f".bambu_grupo_{propio.pid}", propio.pid, "sleep")
            for d in (".bambu_home_x", ".bambu_tmp_x", ".bambu_datadir_x", "home"):
                (self.t / d).mkdir()
            hecho = bambu.limpiar_restos(self.t)
            self.assertEqual(propio.wait(timeout=10), -9)
            self.assertEqual(hecho[0], f"grupo {propio.pid} parado")
            self.assertEqual(sorted(p.name for p in self.t.iterdir()), ["home"])
        finally:
            if propio.poll() is None:
                propio.kill()
                propio.wait()
        muerto = subprocess.Popen(["true"])
        muerto.wait()
        (self.t / f".bambu_grupo_{muerto.pid}").write_text(json.dumps({"pid": muerto.pid, "arranque": 1,
                                                                        "ejecutable": "true"}))
        (self.t / ".bambu_grupo_roto").write_text("{no es json")
        self.assertEqual(bambu.limpiar_restos(self.t), ["marca caducada: no se toca"] * 2)
        self.assertEqual(list(self.t.glob(".bambu_grupo_*")), [])


class Avisos(unittest.TestCase):
    def test_avisos_literales_sin_repetir_sin_traza_ni_depuracion(self):
        texto = ("[2026] [warning] run:1, algo flota sobre el vacío (floating)\n"
                 "[2026] [warning] run:1, algo flota sobre el vacío (floating)\n"
                 "[2026] [trace] support: nada\n"
                 "[2026] [error] Wayland: Failed to connect to display\n"
                 "línea normal\n")
        avisos = bambu.avisos_de_salida(texto)
        self.assertEqual(avisos, ["run:1, algo flota sobre el vacío (floating)",
                                  "Wayland: Failed to connect to display"])
        self.assertEqual([a for a in avisos if not bambu.RUIDO.search(a)], avisos[:1])

    def test_las_lineas_del_socket_de_wayland_y_de_xdg_runtime_dir_son_ruido(self):
        # Bambu Studio 02.08.02.61: la primera lleva el nombre al azar de la carpeta del aislamiento (cambia en cada
        # pasada); la segunda sale sin XDG_RUNTIME_DIR
        for linea in ('error: socket path "/t/trabajo/.bambu_home_eieyzbta/.run/wayland-0" plus null terminator '
                      'exceeds 108 bytes', "error: XDG_RUNTIME_DIR not set in the environment."):
            with self.subTest(linea=linea):
                self.assertEqual(bambu.avisos_de_salida(linea), [linea])
                self.assertTrue(bambu.RUIDO.search(linea))


if __name__ == "__main__":
    unittest.main()
