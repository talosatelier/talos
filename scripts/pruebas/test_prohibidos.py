"""Pruebas de scripts/prohibidos.py.

Cada prueba monta un repo git temporal de verdad y ejecuta el guion como
proceso, igual que lo hará el CI.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
GUION = RAIZ / "scripts" / "prohibidos.py"
DECISIONES = RAIZ / "DECISIONS.md"
LIMITE = 1024 * 1024
VARIABLE = "TALOS_PRIVATE_TERMS"
VARIABLE_OF_BEFORE = "TALOS_TERMINOS_PRIVADOS"
# Partidas en dos para que este fichero no contenga las rutas que las reglas prohíben (el CI lo mira como a los demás).
CASA_DE_ALGUIEN = "/home/" + "mariana"
TILDE = "~" + "/"
# Una lista privada de pega: los términos de verdad no están en el repo (D-298).
LISTA_DE_PEGA = "# comentario\n\nZarzaparrilla\n\\bPepa\\b\n"


def entorno_git_aislado(techo):
    entorno = dict(os.environ)
    entorno["GIT_CONFIG_GLOBAL"] = os.devnull
    entorno["GIT_CONFIG_NOSYSTEM"] = "1"
    entorno["GIT_CEILING_DIRECTORIES"] = str(techo)
    entorno.pop("GIT_DIR", None)
    entorno.pop("GIT_INDEX_FILE", None)
    entorno.pop("GIT_WORK_TREE", None)
    entorno.pop(VARIABLE, None)
    entorno.pop(VARIABLE_OF_BEFORE, None)
    return entorno


class RepoTemporal(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="talos-prohibidos-"))
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.entorno = entorno_git_aislado(self.tmp)
        self.git("init", "-q", "-b", "main")
        shutil.copyfile(DECISIONES, self.repo / "DECISIONS.md")
        self.escribir("README.md", "# Repo de prueba\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=Prueba", "-c", "user.email=prueba@ejemplo.invalid", *args],
            cwd=self.repo, env=self.entorno, check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )

    def escribir(self, ruta, contenido):
        destino = self.repo / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(contenido, str):
            contenido = contenido.encode("utf-8")
        destino.write_bytes(contenido)

    def registrar(self, *rutas):
        self.git("add", "--", "DECISIONS.md", "README.md", *rutas)
        self.git("commit", "-q", "--no-verify", "-m", "prueba")

    def correr(self, *args, cwd=None, entorno=None):
        return subprocess.run(
            [sys.executable, str(GUION), *args],
            cwd=cwd or self.repo, env=entorno or self.entorno,
            capture_output=True, text=True, encoding="utf-8",
        )

    def correr_json(self, *args):
        r = self.correr("--json", *args)
        return r, json.loads(r.stdout)

    def con_lista(self, contenido=LISTA_DE_PEGA):
        lista = self.tmp / "fuera-del-repo" / "terminos.txt"
        lista.parent.mkdir(exist_ok=True)
        lista.write_text(contenido, encoding="utf-8")
        return dict(self.entorno, **{VARIABLE: str(lista)})

    def assert_hallazgo(self, r, fichero, decision):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lineas = [l for l in r.stdout.splitlines() if fichero in l]
        self.assertTrue(lineas, f"it does not name {fichero!r}:\n{r.stdout}")
        self.assertTrue(any(decision in l for l in lineas),
                        f"it does not cite {decision} next to {fichero!r}:\n{r.stdout}")


class RepoLimpio(RepoTemporal):
    def test_repo_limpio_sale_con_0(self):
        self.escribir("core/src/main.rs", "fn main() {}\n")
        self.registrar("core/src/main.rs")
        r = self.correr()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_sin_lista_privada_un_nombre_en_el_texto_no_es_hallazgo_y_lo_dice(self):
        self.escribir("docs/notas.md", "Zarzaparrilla queda fuera; ref-visual/ tampoco.\n")
        self.registrar("docs/notas.md")
        r = self.correr()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Private list: not set up", r.stdout)
        r, datos = self.correr_json()
        self.assertIsNone(datos["private_list"])

    def test_nombre_limpio_con_espacios_y_no_ascii_sale_con_0(self):
        self.escribir("docs/año diseño ñandú.md", "texto\n")
        self.registrar("docs/año diseño ñandú.md")
        r = self.correr()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Extensiones(RepoTemporal):
    def test_cada_extension_prohibida_falla_y_cita_la_decision(self):
        for ext in (".3mf", ".gcode", ".step", ".stp", ".brep", ".stl"):
            with self.subTest(ext=ext):
                ruta = f"test_parts/pieza{ext}"
                self.escribir(ruta, "solido\n")
                self.registrar(ruta)
                self.assert_hallazgo(self.correr(), ruta, "D-004")
                self.git("rm", "-q", "--", ruta)
                self.git("commit", "-q", "--no-verify", "-m", "quita")

    def test_extension_en_mayusculas_tambien_falla(self):
        self.escribir("test_parts/PIEZA.STL", "solid x\n")
        self.registrar("test_parts/PIEZA.STL")
        self.assert_hallazgo(self.correr(), "test_parts/PIEZA.STL", "D-004")

    def test_gcode_3mf_se_nombra_como_gcode_3mf(self):
        self.escribir("output/placa.gcode.3mf", "x\n")
        self.git("add", "-f", "--", "output/placa.gcode.3mf")
        self.registrar()
        r, datos = self.correr_json()
        self.assertEqual(r.returncode, 1)
        (h,) = datos["findings"]
        self.assertEqual(h["file"], "output/placa.gcode.3mf")
        self.assertIn(".gcode.3mf", h["rule"])


class Nombres(RepoTemporal):
    def test_cada_nombre_prohibido_en_la_ruta_falla(self):
        casos = {
            "ref-visual/notas.md": "D-004",
            "capturas/REF-VISUAL-1.md": "D-004",
            "config/BambuStudio.conf": "D-004",
            "config/bambu_studio.json": "D-004",
        }
        for ruta, decision in casos.items():
            with self.subTest(ruta=ruta):
                self.escribir(ruta, "texto\n")
                self.registrar(ruta)
                self.assert_hallazgo(self.correr(), ruta, decision)
                self.git("rm", "-q", "--", ruta)
                self.git("commit", "-q", "--no-verify", "-m", "quita")

    def test_nombre_prohibido_con_espacios_y_no_ascii_se_nombra_entero(self):
        ruta = "parts/año ñandú/mi ref-visual v2.txt"
        self.escribir(ruta, "texto\n")
        self.registrar(ruta)
        self.assert_hallazgo(self.correr(), ruta, "D-004")


class ListaPrivada(RepoTemporal):
    """D-298: los nombres privados llegan de una lista fuera del repo y nunca salen por pantalla."""

    def sin_el_termino(self, r):
        salida = (r.stdout + r.stderr).lower()
        self.assertNotIn("zarzaparrilla", salida, "the output writes the term of the list")
        self.assertNotIn("pepa", salida, "the output writes the term of the list")

    def test_un_termino_en_el_texto_de_cada_extension_falla_sin_escribir_el_termino(self):
        entorno = self.con_lista()
        for ext in (".md", ".ts", ".tsx", ".rs", ".py", ".yml", ".json", ".txt"):
            with self.subTest(ext=ext):
                ruta = f"docs/notas{ext}"
                self.escribir(ruta, "primera línea\nla ZARZAPARRILLA de siempre\n")
                self.registrar(ruta)
                r = self.correr(entorno=entorno)
                self.assert_hallazgo(r, ruta, "D-003")
                self.assertIn("line 3 of the private list", r.stdout)
                self.assertIn("first time on line 2", r.stdout)
                self.sin_el_termino(r)
                self.git("rm", "-q", "--", ruta)
                self.git("commit", "-q", "--no-verify", "-m", "quita")

    def test_un_termino_en_la_ruta_falla_y_la_ruta_sale_tapada(self):
        ruta = "bancos/mi zarzaparrilla v2/medidas.txt"
        self.escribir(ruta, "texto\n")
        self.registrar(ruta)
        r = self.correr(entorno=self.con_lista())
        self.assert_hallazgo(r, "bancos/mi *** v2/medidas.txt", "D-004")
        self.assertIn("the path contains the term on line 3", r.stdout)
        self.sin_el_termino(r)
        r = self.correr("--json", entorno=self.con_lista())
        self.sin_el_termino(r)
        self.assertEqual(json.loads(r.stdout)["private_list"], 2)

    def test_with_only_the_variable_of_before_it_is_not_checked(self):
        """Whoever still has it set believes that the private list is looked at."""
        self.escribir("docs/a.md", "zarzaparrilla\n")
        self.registrar("docs/a.md")
        with_list = self.con_lista()
        before = {**self.entorno, VARIABLE_OF_BEFORE: with_list[VARIABLE]}
        for args in ((), ("--index",), ("--require-private",)):
            with self.subTest(args=args):
                r = self.correr(*args, entorno=before)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(VARIABLE_OF_BEFORE, r.stderr)
                self.assertIn(VARIABLE, r.stderr)
                self.assertNotIn("Clean", r.stdout)
                self.sin_el_termino(r)
        r = self.correr("--json", entorno=before)
        self.assertEqual((r.returncode, json.loads(r.stdout)["code"]), (2, 2))
        # With the new one, it looks at the list; the other does not matter.
        self.assert_hallazgo(self.correr(entorno={**before, **with_list}), "docs/a.md", "D-003")
        self.assertEqual(self.correr(entorno={**self.entorno, VARIABLE_OF_BEFORE: ""}).returncode, 0)

    def test_la_lista_respeta_los_limites_de_palabra_y_no_distingue_mayusculas(self):
        entorno = self.con_lista()
        self.escribir("docs/a.md", "las pepas y el pepino\n")
        self.registrar("docs/a.md")
        r = self.correr(entorno=entorno)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Private list: 2 term(s)", r.stdout)
        self.escribir("docs/a.md", "dijo PEPA ayer\n")
        self.registrar("docs/a.md")
        r = self.correr(entorno=entorno)
        self.assert_hallazgo(r, "docs/a.md", "D-003")
        self.assertIn("line 4 of the private list", r.stdout)
        self.sin_el_termino(r)

    def test_lista_ilegible_vacia_o_mal_escrita_sale_con_2_sin_escribirla(self):
        self.registrar()
        casos = {
            "no existe": dict(self.entorno, **{VARIABLE: str(self.tmp / "no-existe.txt")}),
            "solo comentarios": self.con_lista("# nada\n\n"),
            "expresión rota": self.con_lista("Zarzaparrilla(\n"),
        }
        for caso, entorno in casos.items():
            with self.subTest(caso=caso):
                r = self.correr(entorno=entorno)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(VARIABLE, r.stdout + r.stderr)
                self.sin_el_termino(r)

    def test_exigir_la_lista_sin_ella_sale_con_2_y_con_ella_mira(self):
        self.registrar()
        r = self.correr("--require-private")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = self.correr("--require-private", entorno=self.con_lista())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_un_binario_de_la_lista_de_permitidos_no_se_mira_por_dentro(self):
        self.escribir("brand/icono.jpeg", b"\xff\xd8\x00 zarzaparrilla pepa")
        self.escribir("scripts/prohibidos-permitidos.txt", "brand/icono.jpeg  # D-014\n")
        self.registrar("brand/icono.jpeg", "scripts/prohibidos-permitidos.txt")
        r = self.correr(entorno=self.con_lista())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Binarios(RepoTemporal):
    def test_binario_con_extension_txt_falla(self):
        # UTF-8 válido: solo lo delata el byte 0.
        self.escribir("datos/tabla.txt", b"cabecera\x00\x01\x02 resto")
        self.registrar("datos/tabla.txt")
        self.assert_hallazgo(self.correr(), "datos/tabla.txt", "D-004")

    def test_imagen_fuera_de_la_lista_falla_aunque_su_contenido_sea_texto(self):
        self.escribir("docs/captura.png", "no es png\n")
        self.registrar("docs/captura.png")
        self.assert_hallazgo(self.correr(), "docs/captura.png", "D-004")

    def test_un_video_falla_por_su_extension_aunque_sea_pequeno(self):
        # D-297: el vídeo nunca va en git; se sube a GitHub y se ve en la portada.
        self.escribir("docs/media/demo.mp4", "no es mp4\n")
        self.registrar("docs/media/demo.mp4")
        self.assert_hallazgo(self.correr(), "docs/media/demo.mp4", "D-004")

    def test_texto_que_no_es_utf8_cuenta_como_binario(self):
        self.escribir("datos/latin1.txt", "año".encode("latin-1"))
        self.registrar("datos/latin1.txt")
        self.assert_hallazgo(self.correr(), "datos/latin1.txt", "D-004")

    def test_imagen_en_la_lista_de_permitidos_pasa(self):
        self.escribir("brand/icono.jpeg", b"\xff\xd8\xff\xe0\x00\x10JFIF\x00")
        self.escribir("scripts/prohibidos-permitidos.txt", "brand/icono.jpeg  # D-014\n")
        self.registrar("brand/icono.jpeg", "scripts/prohibidos-permitidos.txt")
        r = self.correr()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Tamano(RepoTemporal):
    def test_fichero_permitido_de_mas_de_1_mb_pasa(self):
        self.escribir("brand/ilustracion.jpeg", b"\xff\xd8\xff\x00" * (LIMITE // 4 + 50_000))
        self.escribir("scripts/prohibidos-permitidos.txt", "brand/ilustracion.jpeg  # D-014\n")
        self.registrar("brand/ilustracion.jpeg", "scripts/prohibidos-permitidos.txt")
        r = self.correr()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_fichero_de_texto_de_1_mb_mas_1_byte_falla(self):
        self.escribir("datos/grande.txt", b"a" * (LIMITE + 1))
        self.registrar("datos/grande.txt")
        self.assert_hallazgo(self.correr(), "datos/grande.txt", "D-004")

    def test_fichero_de_texto_de_justo_1_mb_pasa(self):
        self.escribir("datos/justo.txt", b"a" * LIMITE)
        self.registrar("datos/justo.txt")
        self.assertEqual(self.correr().returncode, 0)


class RutasPersonales(RepoTemporal):
    """D-020: ninguna ruta de la máquina de nadie, tampoco en documentos y pruebas."""

    def uno_a_uno(self, casos, entorno=None, esperado=1):
        for ruta, contenido in casos:
            with self.subTest(ruta=ruta, contenido=contenido):
                self.escribir(ruta, contenido)
                self.registrar(ruta)
                r = self.correr(entorno=entorno)
                if esperado == 1:
                    self.assert_hallazgo(r, ruta, "D-020")
                    self.assertIn("on line 2", r.stdout)
                else:
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.git("rm", "-q", "--", ruta)
                self.git("commit", "-q", "--no-verify", "-m", "quita")

    def test_la_carpeta_de_un_usuario_en_cada_extension_de_texto_falla(self):
        self.uno_a_uno([
            (f"conf/ajuste{ext}", f"primera\nx = '{CASA_DE_ALGUIEN}/pieza.step'\n")
            for ext in (".md", ".ts", ".tsx", ".rs", ".py", ".yml", ".yaml", ".sh", ".toml", ".json", ".mjs", ".css")
        ])

    def test_la_carpeta_de_un_usuario_de_macos_o_en_una_url_de_fichero_falla(self):
        self.uno_a_uno([
            ("docs/a.md", "primera\nen /Users/" + "mariana/x\n"),
            ("docs/b.md", "primera\nfile://" + CASA_DE_ALGUIEN + "/x\n"),
        ])

    def test_los_usuarios_de_ejemplo_y_otras_carpetas_pasan(self):
        self.uno_a_uno([
            ("docs/a.md", "primera\n/home/ana/pieza.step /home/quien/talos-d3/proyecto /home/user/x /home/runner/work\n"),
            ("docs/b.md", "primera\n/tmp/x /var/home/ y /homeless/x\n"),
            ("pruebas/c.ts", "const r = '/home/' + usuario\n"),
        ], esperado=0)

    def test_una_carpeta_personal_con_virgulilla_falla(self):
        self.uno_a_uno([
            ("docs/a.md", f"primera\nver {TILDE}talos-copia/notas/REPORT.md\n"),
            ("docs/b.ts", "primera\nconst d = '$HOME/" + "talos_d3/proyecto'\n"),
            ("docs/c.rs", "primera\n// ${HOME}/" + "backups/2026-12-01/\n"),
            ("docs/d.md", f"primera\nregla de {TILDE}.claude/rules/apps.md\n"),
            ("docs/e.py", f"primera\nM = '{TILDE}.claude/projects/x/memory/'\n"),
            ("docs/f.yml", f"primera\nnota: {TILDE}obsidian/talos.md\n"),
            ("docs/g.md", f"primera\nen {TILDE}Documentos/notas\n"),
        ])

    def test_los_sitios_de_serie_con_virgulilla_pasan(self):
        self.uno_a_uno([
            ("docs/a.md", f"primera\n{TILDE}.config/talos {TILDE}.local/state/talos {TILDE}.cargo/bin\n"),
            ("docs/b.md", f"primera\n{TILDE}Downloads/Bambu.AppImage {TILDE}Descargas/x {TILDE}rodilla/probar.sh\n"),
            ("docs/c.md", f"primera\n{TILDE}.claude/skills/talos/ {TILDE}.claude/CLAUDE.md {TILDE}talos y {TILDE}proyecto\n"),
        ], esperado=0)


class Excepciones(RepoTemporal):
    def test_excepcion_sin_decision_es_error_de_configuracion(self):
        self.escribir("brand/icono.jpeg", b"\xff\xd8\x00")
        self.escribir("scripts/prohibidos-permitidos.txt", "brand/icono.jpeg\n")
        self.registrar("brand/icono.jpeg", "scripts/prohibidos-permitidos.txt")
        r = self.correr()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("prohibidos-permitidos.txt", r.stdout + r.stderr)

    def test_excepcion_con_una_decision_que_no_existe_es_error_de_configuracion(self):
        self.escribir("brand/icono.jpeg", b"\xff\xd8\x00")
        self.escribir("scripts/prohibidos-permitidos.txt", "brand/icono.jpeg  # D-999\n")
        self.registrar("brand/icono.jpeg", "scripts/prohibidos-permitidos.txt")
        r = self.correr()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("D-999", r.stdout + r.stderr)

    def test_excepcion_huerfana_avisa_y_sale_con_0(self):
        self.escribir("scripts/prohibidos-permitidos.txt",
                      "# comentario\n\nbrand/ya-no-existe.jpeg  # D-014\n")
        self.registrar("scripts/prohibidos-permitidos.txt")
        r, datos = self.correr_json()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(any("brand/ya-no-existe.jpeg" in a for a in datos["warnings"]), datos)
        r = self.correr()
        self.assertIn("brand/ya-no-existe.jpeg", r.stdout + r.stderr)


class FuentesDeFicheros(RepoTemporal):
    def test_fuera_de_un_repo_sale_con_2(self):
        fuera = self.tmp / "fuera"
        fuera.mkdir()
        r = self.correr(cwd=fuera)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_sin_git_en_el_path_sale_con_2(self):
        self.registrar()
        vacio = self.tmp / "bin-vacio"
        vacio.mkdir()
        entorno = dict(self.entorno, PATH=str(vacio))
        r = self.correr(entorno=entorno)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_repo_sin_commits_sale_con_2_salvo_con_la_opcion_de_indice(self):
        self.git("add", "--", "DECISIONS.md", "README.md")
        self.assertEqual(self.correr().returncode, 2)
        self.assertEqual(self.correr("--index").returncode, 0)

    def test_fichero_prohibido_solo_en_el_indice(self):
        self.registrar()
        self.escribir("test_parts/nueva.stl", "solid\n")
        self.git("add", "--", "test_parts/nueva.stl")
        self.assertEqual(self.correr().returncode, 0, "without the option it checks what is in HEAD")
        self.assert_hallazgo(self.correr("--index"), "test_parts/nueva.stl", "D-004")

    def test_fichero_borrado_del_arbol_pero_aun_registrado_sigue_contando(self):
        self.escribir("test_parts/vieja.stl", "solid\n")
        self.registrar("test_parts/vieja.stl")
        (self.repo / "test_parts/vieja.stl").unlink()
        self.assert_hallazgo(self.correr(), "test_parts/vieja.stl", "D-004")
        self.assert_hallazgo(self.correr("--index"), "test_parts/vieja.stl", "D-004")

    def test_submodulo_registrado_falla_sin_romper_la_lectura(self):
        self.git("update-index", "--add", "--cacheinfo",
                 "160000,1111111111111111111111111111111111111111,terceros/repo-clonado")
        self.registrar()
        self.assert_hallazgo(self.correr(), "terceros/repo-clonado", "D-004")

    def test_se_puede_lanzar_desde_una_subcarpeta(self):
        self.escribir("test_parts/x.stl", "solid\n")
        self.registrar("test_parts/x.stl")
        self.assert_hallazgo(self.correr(cwd=self.repo / "test_parts"), "test_parts/x.stl", "D-004")

    def test_json_lista_cada_hallazgo_con_fichero_regla_y_decision(self):
        self.escribir("a.stl", "x\n")
        self.escribir("b/ref-visual.txt", "x\n")
        self.registrar("a.stl", "b/ref-visual.txt")
        r, datos = self.correr_json()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(datos["code"], 1)
        ficheros = sorted(h["file"] for h in datos["findings"])
        self.assertEqual(ficheros, ["a.stl", "b/ref-visual.txt"])
        for h in datos["findings"]:
            self.assertTrue(h["rule"])
            self.assertRegex(h["decision"], r"D-\d{3}")


class RepoReal(unittest.TestCase):
    def test_el_repo_real_esta_limpio(self):
        r = subprocess.run([sys.executable, str(GUION)], cwd=RAIZ,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
