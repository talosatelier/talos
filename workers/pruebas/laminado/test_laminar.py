"""laminar_proyecto con laminadores falsos (guiones de bash que imitan a Bambu Studio): resultado, aislamiento por
llamada, errores del laminador, entrada mala sin llamarlo y piezas metidas como partes de un objeto."""

from __future__ import annotations

import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from talos_trabajadores import __version__
from talos_trabajadores.laminado import AjusteDesconocido, LaminadoFallido, LaminadorCaido, LaminadorNoDisponible, \
    PiezaNoCabe, PiezaNoExiste, ProyectoInvalido, laminar_proyecto
from talos_trabajadores.laminado.proyecto import MODEL_SETTINGS

from . import _comun as C


class ConCarpeta(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="laminado_")
        self.t = Path(self._tmp.name)
        self.trabajo = self.t / "trabajo"
        self.proy = C.proyecto(self.t / "proyecto.3mf")

    def tearDown(self):
        self._tmp.cleanup()

    def laminar(self, falso, cambios=None, piezas=None, **kw):
        return laminar_proyecto(self.proy if "proyecto" not in kw else kw.pop("proyecto"),
                                self.trabajo / "proyecto__laminado.3mf", self.trabajo, cambios, piezas,
                                appimage=falso, **kw)

    def restos(self) -> list:
        return sorted(p.name for p in self.trabajo.iterdir() if p.name.startswith(".bambu_"))


class Resultado(ConCarpeta):
    def test_lamina_y_trae_herramienta_version_del_laminador_capas_tiempo_y_gramos(self):
        r = self.laminar(C.falso_que_lamina(self.t))
        self.assertEqual(r["herramienta"], {"nombre": "talos_trabajadores.laminado", "version": __version__})
        self.assertEqual(r["version_laminador"], "02.08.02.61")
        self.assertEqual((r["capas"], r["tiempo_s"], r["gramos_total"]), (20, 600.0, 1.5))
        self.assertEqual(r["origen_ajustes"], "proyecto")
        self.assertEqual(r["perfil"], {"proceso": "proceso de prueba", "impresora": "impresora de prueba",
                                       "filamento": ["filamento de prueba"]})
        self.assertEqual(r["ajustes"]["diferencias"], {})
        self.assertGreater(r["ajustes"]["iguales"], 10)

    def test_las_rutas_del_resultado_son_relativas_al_trabajo_o_solo_el_nombre(self):
        falso = C.falso_que_lamina(self.t, antes='echo "[warning] can not find file: $PWD/perfil.json"\n')
        r = self.laminar(falso)
        self.assertEqual(r["3mf"], "proyecto__laminado.3mf")
        self.assertEqual(r["log"], "logs/proyecto__laminado.log")
        self.assertEqual((r["proyecto"], r["entrada"], r["appimage"]), ("proyecto.3mf", "proyecto.3mf", "falso.sh"))
        self.assertIn("[warning] can not find file: perfil.json", r["avisos"])
        self.assertNotIn(str(self.t), repr(r))

    def test_un_cambio_llega_al_g_code_y_se_dice_que_valia_en_el_proyecto(self):
        r = self.laminar(C.falso_que_lamina(self.t), {"layer_height": "0.16"})
        self.assertEqual(r["capas"], 25)
        self.assertEqual(r["cambios"], {"layer_height": {"proyecto": "0.2", "nuevo": "0.16"}})
        self.assertEqual(r["ajustes"]["diferencias"], {})
        self.assertEqual(r["entrada"], "proyecto__laminado__entrada.3mf")

    def test_un_ajuste_del_objeto_que_anula_al_global_tambien_se_cambia(self):
        proy = C.proyecto(self.t / "objeto.3mf", objeto_meta='\n    <metadata key="enable_support" value="0"/>')
        for piezas in (None, [C.stl_caja(self.t / "caja.stl", 0, 0, 0, 20, 10, 2)]):
            with self.subTest(piezas=bool(piezas)):
                r = self.laminar(C.falso_que_lamina(self.t), {"enable_support": "1"}, piezas, proyecto=proy)
                ms = zipfile.ZipFile(self.trabajo / r["3mf"]).read(MODEL_SETTINGS).decode()
                self.assertIn('<metadata key="enable_support" value="1"/>', ms.split("<part ", 1)[0])
                c = r["cambios"]["enable_support"]
                self.assertEqual(c["objeto"], {"proyecto": "0", "nuevo": "1"})
                self.assertEqual(c["proyecto_efectivo"], "0")
                self.assertEqual(r["ajustes_objeto"]["objeto"], {"enable_support": "0"})

    def test_dos_piezas_se_laminan_como_dos_partes_de_un_objeto_donde_estaba_el_del_proyecto(self):
        a = C.stl_caja(self.t / "parte_a.stl", 0, 0, 0, 10, 10, 3)
        b = C.stl_caja(self.t / "parte_b.stl", 10.38, 0, 0, 10, 10, 3)
        r = self.laminar(C.falso_que_lamina(self.t), piezas=[a, b])
        self.assertEqual(r["piezas"], ["parte_a.stl", "parte_b.stl"])
        self.assertEqual(r["desplazamiento"], [95.0, 95.0, 0.0])
        self.assertEqual(r["caja_en_cama"], [[95.0, 95.0, 0.0], [115.38, 105.0, 3.0]])
        ms = zipfile.ZipFile(self.trabajo / r["3mf"]).read(MODEL_SETTINGS).decode()
        self.assertEqual(len(re.findall(r"<object id=", ms)), 1)
        self.assertEqual(re.findall(r'<part id="\d+" subtype="normal_part"><metadata key="name" value="([^"]+)"', ms),
                         ["parte_a", "parte_b"])


class AisladoPorLlamada(ConCarpeta):
    def test_home_xdg_tmpdir_y_datadir_nuevos_dentro_del_trabajo_y_borrados_al_acabar(self):
        falso = C.falso_que_lamina(self.t)
        with mock.patch.dict(os.environ, {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}):
            for _ in range(2):
                self.laminar(falso)
        trabajo = self.trabajo.resolve()
        envs = C.entornos(self.t)
        datadirs = [ln.split()[ln.split().index("--datadir") + 1] for ln in C.llamadas(self.t)]
        self.assertEqual(len(envs), 2)
        self.assertEqual(len({e["HOME"] for e in envs}), 2)
        self.assertEqual(len({e["TMPDIR"] for e in envs}), 2)
        self.assertEqual(len(set(datadirs)), 2)
        for e in envs:
            self.assertEqual((e["DISPLAY"], e["WAYLAND_DISPLAY"]), ("", ""))
            self.assertEqual(e["XDG_CONFIG_HOME"], e["HOME"] + "/.config")
            self.assertEqual(e["XDG_CACHE_HOME"], e["HOME"] + "/.cache")
            self.assertEqual(e["XDG_DATA_HOME"], e["HOME"] + "/.local/share")
            self.assertEqual(e["PWD"], str(trabajo))
            for d in (e["HOME"], e["TMPDIR"]):
                self.assertEqual(Path(d).parent, trabajo)
                self.assertFalse(Path(d).exists(), d)
        for d in datadirs:
            self.assertEqual(Path(d).parent, trabajo)
            self.assertFalse(Path(d).exists(), d)
        self.assertEqual(self.restos(), [])

    def test_no_borra_lo_que_ya_habia_en_la_carpeta_de_trabajo(self):
        previos = [self.trabajo / "home" / "fichero", self.trabajo / "datadir" / "otro" / "fichero",
                   self.trabajo / "tmp" / "bamboo_model" / "fichero", self.trabajo / "proyecto__laminado" / "fichero"]
        for f in previos:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("no tocar")
        antes = {p.name for p in self.trabajo.iterdir()}
        falso = C.falso_que_lamina(self.t)
        for _ in range(2):
            self.laminar(falso)
        self.assertTrue(all(f.read_text() == "no tocar" for f in previos))
        self.assertEqual({p.name for p in self.trabajo.iterdir()} - antes, {"logs", "proyecto__laminado.3mf"})


class LaminadorQueFalla(ConCarpeta):
    def test_bambu_muerto_por_una_senal_o_sin_sitio_en_disco_es_laminador_caido_y_un_codigo_propio_no(self):
        for nombre, cuerpo, texto in (
                ("segv", "kill -SEGV $$", r"murió por la señal SIGSEGV \(código -11\)"),
                ("xfsz", "kill -XFSZ $$", r"murió por la señal SIGXFSZ \(código -25\)"),
                ("disco", 'echo "write: No space left on device" >&2; exit 1', r"sin sitio en disco \(código 1\)")):
            with self.subTest(nombre):
                d = self.t / nombre
                d.mkdir()
                with self.assertRaisesRegex(LaminadorCaido, texto) as e:
                    self.laminar(C.falso(d, cuerpo))
                self.assertIsInstance(e.exception, LaminadoFallido)
                self.assertEqual(self.restos(), [])
        with self.assertRaises(LaminadoFallido) as e:
            self.laminar(C.falso_que_falla(self.t))
        self.assertNotIsInstance(e.exception, LaminadorCaido)

    def test_una_ruta_con_enospc_o_file_too_large_en_lo_que_dice_bambu_no_es_sin_sitio(self):
        for carpeta in ("ENOSPC", "x-EFBIG-y", "File too large"):
            with self.subTest(carpeta=carpeta):
                d = self.t / carpeta
                d.mkdir()
                proy = C.proyecto(d / "proyecto.3mf")
                trabajo = d / "trabajo"
                falso = C.falso(d, 'echo "[error] no se lamina $PWD/proyecto__laminado.3mf ni $ent"; exit 156')
                with self.assertRaisesRegex(LaminadoFallido, r"salió con código 156") as e:
                    laminar_proyecto(proy, trabajo / "proyecto__laminado.3mf", trabajo, appimage=falso)
                self.assertNotIsInstance(e.exception, LaminadorCaido)
                self.assertIn(carpeta, e.exception.log.read_text())

    def test_codigo_distinto_de_cero_es_laminado_fallido_con_su_log(self):
        with self.assertRaisesRegex(LaminadoFallido, r"salió con código 3") as e:
            self.laminar(C.falso_que_falla(self.t))
        self.assertIn("fallo inventado", e.exception.log.read_text())
        self.assertEqual(len(C.llamadas(self.t)), 1)
        self.assertEqual(self.restos(), [])

    def test_un_valor_que_bambu_rechaza_dice_cual_en_el_motivo(self):
        # C7-R: relleno al 100 % con el patrón grid; Bambu Studio 02.08.02.61 sale con 238 y lo dice en su salida
        falso = C.falso(self.t, 'echo "Param values in 3mf/config error: "; echo "sparse_infill_pattern: grid '
                                'doesn\'t work at 100%% density "; echo "run found error, return -18, exit..."; exit 238')
        with self.assertRaisesRegex(LaminadoFallido, r"salió con código 238: el laminador rechaza un ajuste: "
                                                     r"sparse_infill_pattern: grid doesn't work at 100% density"):
            self.laminar(falso)

    def test_sin_g_code_es_laminado_fallido(self):
        with self.assertRaisesRegex(LaminadoFallido, r"sin G-code"):
            self.laminar(C.falso_sin_gcode(self.t))

    def test_salir_con_cero_sin_dejar_el_3mf_es_laminado_fallido(self):
        with self.assertRaisesRegex(LaminadoFallido, r"sin dejar el 3MF"):
            self.laminar(C.falso(self.t, "exit 0"))

    def test_se_pasa_de_tiempo_mata_el_grupo_aunque_ignore_sigterm_y_borra_sus_carpetas(self):
        with self.assertRaisesRegex(LaminadoFallido, r"tiempo agotado"):
            self.laminar(C.falso_que_tarda(self.t), tiempo_max=1)
        for f in ("pid", "pid_hijo"):
            pid = C.leer_pid(self.t / f)
            self.assertTrue(C.esperar(lambda: not C.vivo(pid), 10), f"{f} {pid} sigue vivo")
        self.assertEqual(self.restos(), [])
        self.assertFalse((self.t / "acabo").exists())

    def test_bambu_que_no_arranca_con_126_o_127_es_laminador_no_disponible_con_su_log(self):
        for codigo, texto in ((127, "no encuentra su programa o sus bibliotecas"), (126, "no se puede ejecutar")):
            with self.subTest(codigo=codigo):
                d = self.t / str(codigo)
                d.mkdir()
                with self.assertRaisesRegex(LaminadorNoDisponible, f"no arrancó: código {codigo} \\({texto}\\); su "
                                                                   "salida, en logs/proyecto__laminado.log") as e:
                    self.laminar(C.falso(d, f'echo "AppRun: line 9: bin/bambu-studio: No such file or directory"; '
                                            f"exit {codigo}"))
                self.assertNotIsInstance(e.exception, LaminadoFallido)
                self.assertIn("No such file", (self.trabajo / "logs" / "proyecto__laminado.log").read_text())
                self.assertEqual(self.restos(), [])

    def test_un_appimage_en_una_carpeta_de_trabajo_que_su_apprun_no_aguanta_no_se_lanza(self):
        app = self.t / "Bambu.AppImage"           # solo su cabecera: «AI\x02» en el byte 8
        app.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\x00" * 64)
        app.chmod(0o755)
        for nombre, que in (("a b", "espacios"), ("a\tb", "espacios"), ("a'b", "comillas"), ('a"b', "comillas"),
                            ("a\\b", "barras invertidas"), ("a:b", "«:» o «;»"), ("a;b", "«:» o «;»"),
                            ("añb", "letras fuera de ASCII"),
                            ("a b:ñ", "espacios y «:» o «;» y letras fuera de ASCII")):
            with self.subTest(nombre=nombre):
                trabajo = self.t / nombre / "trabajo"
                with self.assertRaisesRegex(LaminadorNoDisponible, f"^la carpeta de trabajo tiene {que} y el AppImage "
                                                                   "de Bambu Studio no arranca desde ahí"):
                    laminar_proyecto(self.proy, trabajo / "l.3mf", trabajo, appimage=app)
                self.assertFalse(trabajo.exists())
        # lo que sí aguanta pasa la comprobación (y aquí no se lanza: la cabecera sola no es un programa)
        trabajo = self.t / "a$b*c&(d)#e%f=g" / "trabajo"
        with self.assertRaisesRegex(LaminadoFallido, "no se puede lanzar Bambu Studio"):
            laminar_proyecto(self.proy, trabajo / "l.3mf", trabajo, appimage=app)

    def test_programa_que_no_se_puede_lanzar_es_laminado_fallido(self):
        malo = self.t / "malo.AppImage"
        malo.write_text("no es un ejecutable de verdad\n")
        malo.chmod(0o755)
        with self.assertRaisesRegex(LaminadoFallido, r"no se puede lanzar Bambu Studio \(malo\.AppImage\)"):
            self.laminar(malo)
        self.assertEqual(self.restos(), [])


class EntradaMalaNoLlamaAlLaminador(ConCarpeta):
    def setUp(self):
        super().setUp()
        self.falso = C.falso(self.t, "echo no debería llamarse; exit 0")

    def tearDown(self):
        self.assertEqual(C.llamadas(self.t), [], "llamó al laminador con una entrada mala")
        super().tearDown()

    def test_proyecto_que_no_existe(self):
        with self.assertRaises(ProyectoInvalido):
            self.laminar(self.falso, proyecto=self.t / "no-esta.3mf")

    def test_pieza_que_no_existe_nombra_la_pieza(self):
        with self.assertRaisesRegex(PiezaNoExiste, r"no existe la pieza falta\.stl"):
            self.laminar(self.falso, piezas=[self.t / "falta.stl"])

    def test_pieza_que_no_cabe_en_la_cama(self):
        grande = C.stl_caja(self.t / "grande.stl", 0, 0, 0, 400, 400, 2)
        with self.assertRaises(PiezaNoCabe):
            self.laminar(self.falso, piezas=[grande])

    def test_cambio_de_una_clave_que_no_esta(self):
        with self.assertRaises(AjusteDesconocido):
            self.laminar(self.falso, {"pared_inventada": "3"})


class SinPrograma(ConCarpeta):
    def test_sin_ruta_ni_variable_no_crea_nada_y_dice_la_variable(self):
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("BAMBU_APPIMAGE", None)
            with self.assertRaisesRegex(LaminadorNoDisponible, r"BAMBU_APPIMAGE"):
                self.laminar(None)
        self.assertFalse(self.trabajo.exists())

    def test_la_variable_vale_como_ruta_del_programa(self):
        falso = C.falso_que_lamina(self.t)
        with mock.patch.dict(os.environ, {"BAMBU_APPIMAGE": str(falso)}):
            r = self.laminar(None)
        self.assertEqual(r["appimage"], "falso.sh")
        self.assertEqual(len(C.llamadas(self.t)), 1)


if __name__ == "__main__":
    unittest.main()
