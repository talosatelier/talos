"""Pruebas de test_parts/ficheros_de_casos.py: deja cada fichero en la ruta que le da la tabla de casos, con los bytes de
su guion; sin Bambu Studio dice qué no generó y por qué, con código 0; con un error, mensaje llano, código 2 y la
base como estaba; dos pasadas dan lo mismo; y su JSON no lleva más ruta del equipo que la base. Las que lanzan Bambu
Studio solo corren con BAMBU_APPIMAGE (si no, se saltan diciéndolo). Que los casos den lo que espera la tabla con esta
base lo comprueban workers/pruebas/se_imprime (test_contrato sin Bambu Studio, test_bambu_real con él)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_parts import AUXILIARES, PROPUESTOS, _malla, ficheros_de_casos
from test_parts.pruebas.test_probetas import RAIZ, ConCarpeta, cargar, sha
from test_parts.pruebas.test_proyecto_neutro import appimage

GUION = RAIZ / "test_parts" / "ficheros_de_casos.py"
CON_BAMBU = {"proyecto.3mf", "aceptados/uno.json", "proyectos/dos_filamentos.3mf"}
TODOS = {**AUXILIARES, **PROPUESTOS}
requiere_bambu = unittest.skipUnless(appimage(), "falta la variable BAMBU_APPIMAGE con la ruta del AppImage de Bambu "
                                                 "Studio")


def arbol(carpeta: Path) -> dict:
    """{ruta relativa: sha256} de todo fichero bajo `carpeta`, ocultos incluidos."""
    return {str(p.relative_to(carpeta)): sha(p) for p in sorted(carpeta.rglob("*")) if p.is_file()}


class FicherosDeCasos(ConCarpeta):
    def orden(self, base: Path, bambu: str | None = None, *extra) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k != "BAMBU_APPIMAGE"}
        if bambu is not None:
            env["BAMBU_APPIMAGE"] = bambu
        return subprocess.run([sys.executable, str(GUION), "--salida", str(base), *extra], cwd=RAIZ, env=env,
                              capture_output=True, text=True, timeout=900)

    def base(self) -> Path:
        return Path(tempfile.mkdtemp(dir=self.tmp))

    def test_sin_bambu_deja_los_auxiliares_con_los_bytes_de_su_guion_y_dice_que_no_genero(self):
        base = self.base()
        r = self.orden(base)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        sin = set(TODOS) - CON_BAMBU
        self.assertEqual(set(res["ficheros"]), sin)
        self.assertEqual(res["ficheros"], arbol(base), "it leaves something more (or less) than what it lists")
        self.assertEqual(set(res["no_generados"]), CON_BAMBU)
        for motivo in res["no_generados"].values():
            self.assertIn("Bambu Studio is missing", motivo)
        self.assertEqual((res["bambu_studio"], res["perfiles"]), (None, None))
        for ruta in sin:
            with self.subTest(ruta=ruta):
                solo = cargar(TODOS[ruta]).generar(self.base())
                self.assertEqual(sha(solo[0]), res["ficheros"][ruta])

    def test_el_json_no_lleva_mas_ruta_del_equipo_que_la_base(self):
        base = self.base()
        r = self.orden(base)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["base"], str(base))
        resto = r.stdout.replace(str(base), "")
        for ruta in (str(Path.home()), tempfile.gettempdir(), str(RAIZ)):
            self.assertNotIn(ruta, resto)

    def test_dos_pasadas_sin_bambu_dan_lo_mismo(self):
        base = self.base()
        uno = self.orden(base)
        dos = self.orden(base)
        self.assertEqual((uno.returncode, dos.returncode), (0, 0), dos.stderr)
        self.assertEqual(json.loads(uno.stdout)["ficheros"], json.loads(dos.stdout)["ficheros"])

    def test_sin_bambu_no_toca_el_proyecto_ni_los_aceptados_que_ya_habia(self):
        base = self.base()
        (base / "aceptados").mkdir()
        (base / "proyectos").mkdir()
        (base / "proyecto.3mf").write_bytes(b"de antes")
        (base / "aceptados" / "uno.json").write_bytes(b"{}")
        (base / "proyectos" / "dos_filamentos.3mf").write_bytes(b"dos de antes")
        r = self.orden(base)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(((base / "proyecto.3mf").read_bytes(), (base / "aceptados" / "uno.json").read_bytes(),
                          (base / "proyectos" / "dos_filamentos.3mf").read_bytes()),
                         (b"de antes", b"{}", b"dos de antes"))
        for motivo in json.loads(r.stdout)["no_generados"].values():
            self.assertIn("the one already there is kept", motivo)

    def test_una_base_que_no_existe_es_un_error_llano_con_codigo_2(self):
        base = self.tmp / "no_existe"
        r = self.orden(base)
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("The files of the cases were not generated", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse(base.exists())

    def test_un_bambu_appimage_que_no_es_un_ejecutable_es_un_error_y_no_deja_nada(self):
        base = self.base()
        r = self.orden(base, str(self.tmp / "no_hay_bambu.AppImage"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("is not an executable file", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(list(base.iterdir()), [])

    def test_un_error_a_medias_deja_la_base_como_estaba_y_sin_temporales(self):
        base = self.base()
        (base / "reglas").mkdir()
        (base / "reglas" / "incoherentes.json").write_bytes(b"de antes")
        antes = arbol(base)
        falla = mock.patch.object(cargar("pieza_step"), "generar", side_effect=_malla.ErrorProbeta("broken test part"))
        with mock.patch.dict(os.environ, {"BAMBU_APPIMAGE": ""}), falla:
            with self.assertRaisesRegex(_malla.ErrorProbeta, "broken test part"):
                ficheros_de_casos.generar(base)
        self.assertEqual(arbol(base), antes)
        self.assertEqual(sorted(p.name for p in base.iterdir()), ["reglas"])

    def test_una_base_sin_permiso_de_escritura_es_un_error_con_codigo_2(self):
        base = self.base()
        base.chmod(0o500)
        try:
            r = self.orden(base)
        finally:
            base.chmod(0o700)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(list(base.iterdir()), [])

    @requiere_bambu
    def test_con_bambu_deja_tambien_el_neutro_y_el_aceptado_y_otra_pasada_rehace_igual_el_neutro(self):
        base = self.base()
        r = self.orden(base, appimage())
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        self.assertEqual(set(res["ficheros"]), set(TODOS) | {"proyecto.3mf"})
        self.assertEqual(res["no_generados"], {})
        self.assertEqual(res["ficheros"], arbol(base))
        self.assertTrue(res["bambu_studio"] and res["perfiles"])
        aceptados = json.loads((base / "aceptados" / "uno.json").read_text(encoding="utf-8"))
        self.assertEqual([a["pieza"] for a in aceptados["aceptados"]], ["hueco_0_38"])
        dos = self.orden(base, appimage())
        self.assertEqual(dos.returncode, 0, dos.stderr)
        res2 = json.loads(dos.stdout)
        # El neutro y lo que no lamina, mismos bytes; aceptados/uno.json se vuelve a laminar (puede cambiar de bytes)
        self.assertEqual({k: v for k, v in res2["ficheros"].items() if k != "aceptados/uno.json"},
                         {k: v for k, v in res["ficheros"].items() if k != "aceptados/uno.json"})
        self.assertEqual(res2["ficheros"], arbol(base))


if __name__ == "__main__":
    unittest.main()
