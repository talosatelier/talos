"""Pruebas de scripts/ci_que_correr.py: qué trabajos del CI hacen falta según lo que cambia."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
GUION = RAIZ / "scripts" / "ci_que_correr.py"
sys.path.insert(0, str(RAIZ / "scripts"))

import ci_que_correr as C  # noqa: E402

TODO = {"motor", "ventana"}


class Decidir(unittest.TestCase):
    def test_solo_documentos_no_corre_nada_largo(self):
        self.assertEqual(C.decidir(["docs/esquema.md", "DECISIONS.md", "README.md", "contracts/app/AGENTES.md"]), set())

    def test_portada_y_plantillas_de_github_no_corren_nada_largo(self):
        self.assertEqual(C.decidir(["README.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md", "ROADMAP.md",
                                    "docs/media/demo-poster.jpg", ".github/pull_request_template.md",
                                    ".github/CODEOWNERS", ".github/labels.yml", ".github/ISSUE_TEMPLATE/bug.yml",
                                    ".github/ISSUE_TEMPLATE/feature_request.yml",
                                    ".github/ISSUE_TEMPLATE/config.yml"]), set())

    def test_una_plantilla_de_github_no_tapa_un_cambio_del_flujo(self):
        self.assertEqual(C.decidir([".github/ISSUE_TEMPLATE/bug.yml", ".github/workflows/ci.yml"]), TODO)

    def test_las_plantillas_de_github_del_repo_estan_clasificadas(self):
        salida = subprocess.run(["git", "-C", str(RAIZ), "ls-files", ".github"], capture_output=True, text=True,
                                check=True).stdout
        plantillas = {f for f in salida.splitlines() if not f.startswith(".github/workflows/")}
        sin_clasificar = {f for f in plantillas - C.SUELTOS.keys() if not f.startswith(tuple(C.PREFIJOS))}
        self.assertEqual(sin_clasificar, set())

    def test_la_ventana_no_arrastra_al_motor(self):
        self.assertEqual(C.decidir(["app/src/App.tsx", "brand/talos-icono.jpeg", "app/LICENCIAS.md"]), {"ventana"})

    def test_el_motor_no_arrastra_a_la_ventana(self):
        for f in ("test_parts/solido_ele.py", "scripts/check.sh", "scripts/dibujar_conjunto.py", "scripts/rasterizar.py"):
            with self.subTest(f):
                self.assertEqual(C.decidir([f]), {"motor"})

    def test_lo_que_usan_los_dos_toca_a_los_dos(self):
        # core/ y workers/: el `talos` y el .venv con los que trabaja el agente encerrado en las pruebas de la ventana.
        for f in ("contracts/commands/measure.json", "datasheets/xl330-m288-t.json", "core/talos/src/main.rs",
                  "rust-toolchain.toml", "workers/probar.sh", "workers/requirements.lock"):
            with self.subTest(f):
                self.assertEqual(C.decidir([f]), TODO)

    def test_lo_que_no_conoce_y_el_propio_ci_lo_corren_todo(self):
        for f in (".github/workflows/ci.yml", "scripts/ci_que_correr.py", "carpeta_nueva/x.py", ".gitignore", "Makefile"):
            with self.subTest(f):
                self.assertEqual(C.decidir([f]), TODO)

    def test_the_tests_one_job_leaves_out_are_run_by_another(self):
        """Those of machining and of electronics have each a job of their own. If only one side were changed, nobody would run them, and nothing would be red."""
        ci = (RAIZ / ".github/workflows/ci.yml").read_text(encoding="utf-8").partition("\njobs:\n")[2]
        parts = re.split(r"^  (\w+):$", ci, flags=re.M)
        jobs = {name: body for name, body in zip(parts[1::2], parts[2::2])}
        runs = {name: re.findall(r"^ +run: bash workers/probar\.sh(.*)$", body, re.M) for name, body in jobs.items()}
        self.assertEqual({k: v for k, v in runs.items() if v},
                         {"motor": [" --setup-only", " --without-apart"], "machining": [" --only-machining"], "electronics": [" --only-electronics"]})
        when = {name: re.findall(r"^    if: (.*)$", jobs[name], re.M) for name in ("motor", "machining", "electronics")}
        self.assertEqual(when["motor"], when["machining"])
        self.assertEqual(when["motor"], when["electronics"])
        script = (RAIZ / "workers/probar.sh").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^apart=\((.*)\)$", script, re.M), ["machining electronics"])
        self.assertEqual(re.findall(r"workers/tests_without\.py (.*?) 2>&1", script), ['"${apart[@]}"'])
        for folder in ("machining", "electronics"):
            self.assertTrue(list((RAIZ / "workers/pruebas" / folder).glob("test_*.py")), folder)

    def test_sin_ficheros_lo_corre_todo(self):
        self.assertEqual(C.decidir([]), TODO)

    def test_un_documento_no_tapa_un_cambio_de_codigo(self):
        self.assertEqual(C.decidir(["docs/plan.md", "test_parts/solido_ele.py"]), {"motor"})

    def test_toda_carpeta_del_repo_esta_clasificada(self):
        salida = subprocess.run(["git", "-C", str(RAIZ), "ls-files"], capture_output=True, text=True, check=True).stdout
        carpetas = {f.split("/")[0] for f in salida.splitlines() if "/" in f} - {".github"}
        self.assertEqual(carpetas - C.CARPETAS.keys(), set())


class Orden(unittest.TestCase):
    """La orden entera, con un repo git de verdad."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.repo = Path(t.name)
        self.git("init", "-q")
        self.escribir("README.md", "a")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *a):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for k in ("GIT_DIR", "GIT_INDEX_FILE"):
            env.pop(k, None)
        return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@x", *a], cwd=self.repo, env=env,
                              capture_output=True, text=True, check=True).stdout.strip()

    def escribir(self, ruta, texto):
        p = self.repo / ruta
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(texto)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", ruta)

    def correr(self, *a):
        return subprocess.run([sys.executable, str(GUION), *a], cwd=self.repo, capture_output=True, text=True)

    def test_da_las_dos_salidas_del_flujo(self):
        self.escribir("docs/ñandú con espacio.md", "b")
        r = self.correr(self.base)
        self.assertEqual((r.returncode, r.stdout), (0, "motor=no\nventana=no\n"))
        self.escribir("app/x.ts", "c")
        self.assertEqual(self.correr(self.base).stdout, "motor=no\nventana=si\n")

    def test_un_fichero_movido_cuenta_en_su_sitio_viejo(self):
        self.escribir("test_parts/a.py", "a = 1\n" * 30)
        base = self.git("rev-parse", "HEAD")
        (self.repo / "docs").mkdir()
        self.git("mv", "test_parts/a.py", "docs/a.md")
        self.git("commit", "-q", "-m", "mover")
        self.assertEqual(self.correr(base).stdout, "motor=si\nventana=no\n")

    def test_una_base_que_no_existe_lo_corre_todo(self):
        for base in ("0" * 40, "", "--output=/tmp/x"):
            with self.subTest(base):
                r = self.correr(base)
                self.assertEqual((r.returncode, r.stdout), (0, "motor=si\nventana=si\n"))
                self.assertTrue(r.stderr)


if __name__ == "__main__":
    unittest.main()
