"""El entorno de los trabajadores es el que dice el fichero de versiones: el que instala el CI."""

from __future__ import annotations

import importlib.metadata as md
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import talos_trabajadores

TRABAJADORES = Path(__file__).resolve().parents[1]
BLOQUEO = TRABAJADORES / "requirements.lock"
BLOQUEO_PRUEBAS = TRABAJADORES / "requirements-pruebas.lock"
CARPETAS_DE_PRUEBAS = (TRABAJADORES / "pruebas", TRABAJADORES.parent / "probetas" / "pruebas")      # las de probar.sh


def carpetas_sin_init(raiz: Path) -> list:
    """Carpetas bajo `raiz` (sin contarla) sin __init__.py en el camino hasta un test_*.py: `unittest discover` (3.10)
    se las salta en silencio y probar.sh saldría con 0 sin correrlas."""
    faltan = set()
    for prueba in raiz.rglob("test_*.py"):
        d = prueba.parent
        while d != raiz:
            if not (d / "__init__.py").is_file():
                faltan.add(d.relative_to(raiz).as_posix())
            d = d.parent
    return sorted(faltan)


def versiones_fijadas(bloqueo: Path = BLOQUEO) -> dict:
    fijadas = {}
    for linea in bloqueo.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.-]+)==([^\s;]+)", linea)
        if m:
            fijadas[m.group(1).lower().replace("_", "-")] = m.group(2)
    return fijadas


class Entorno(unittest.TestCase):
    def test_corre_en_python_3_10_o_mas(self):
        self.assertGreaterEqual(sys.version_info[:2], (3, 10))

    def test_cada_dependencia_instalada_tiene_la_version_del_fichero_de_versiones(self):
        fijadas = versiones_fijadas()
        self.assertTrue({"numpy", "shapely", "scipy", "trimesh"} <= set(fijadas), fijadas)
        for nombre, version in fijadas.items():
            with self.subTest(paquete=nombre):
                self.assertEqual(md.version(nombre), version)

    def test_las_dependencias_de_las_pruebas_tienen_la_version_de_su_fichero_y_no_son_del_paquete(self):
        fijadas = versiones_fijadas(BLOQUEO_PRUEBAS)
        self.assertIn("jsonschema", fijadas)
        self.assertFalse(set(fijadas) & set(versiones_fijadas()), "una dependencia del paquete repetida")
        for nombre, version in fijadas.items():
            with self.subTest(paquete=nombre):
                self.assertEqual(md.version(nombre), version)

    def test_cada_carpeta_de_pruebas_tiene_su_init_y_unittest_la_corre(self):
        for raiz in CARPETAS_DE_PRUEBAS:
            with self.subTest(raiz=raiz.name):
                self.assertTrue(raiz.is_dir())
                self.assertEqual(carpetas_sin_init(raiz), [], f"{raiz}: unittest no correría sus pruebas")
        with tempfile.TemporaryDirectory() as t:           # y la comprobación ve una carpeta sin __init__.py
            for f in ("a/__init__.py", "a/test_a.py", "b/test_b.py", "c/d/__init__.py", "c/d/test_d.py"):
                (Path(t) / f).parent.mkdir(parents=True, exist_ok=True)
                (Path(t) / f).write_text("")
            self.assertEqual(carpetas_sin_init(Path(t)), ["b", "c"])

    def test_el_paquete_instalado_tiene_la_version_del_codigo(self):
        self.assertEqual(md.version("talos_trabajadores"), talos_trabajadores.__version__)

    def test_shapely_trae_la_triangulacion_que_usan_las_probetas(self):
        import shapely

        self.assertTrue(hasattr(shapely, "constrained_delaunay_triangles"))

    def test_el_paquete_se_importa_desde_un_proceso_aparte(self):
        r = subprocess.run([sys.executable, "-I", "-c", "import talos_trabajadores as t; print(t.__version__)"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), talos_trabajadores.__version__)


class ProbarSh(unittest.TestCase):
    """probar.sh en un repo de mentira con el .venv de verdad (enlace) y las mismas versiones: no monta nada."""

    def correr(self, con_una_prueba: bool) -> subprocess.CompletedProcess:
        import os
        import shutil
        import tempfile

        d = Path(tempfile.mkdtemp(prefix="probar_"))
        self.addCleanup(shutil.rmtree, d, True)
        (d / "trabajadores" / "pruebas").mkdir(parents=True)
        (d / "probetas" / "pruebas").mkdir(parents=True)
        for f in (d / "probetas" / "__init__.py", d / "probetas" / "pruebas" / "__init__.py"):
            f.write_text("")
        for f in ("probar.sh", "requirements.lock", "requirements-pruebas.lock"):
            shutil.copy2(TRABAJADORES / f, d / "trabajadores" / f)
        os.symlink(TRABAJADORES.parent / ".venv", d / ".venv")
        if con_una_prueba:
            (d / "trabajadores" / "pruebas" / "test_una.py").write_text(
                "import unittest\n\n\nclass Una(unittest.TestCase):\n    def test_pasa(self):\n        pass\n")
        return subprocess.run(["bash", str(d / "trabajadores" / "probar.sh")], capture_output=True, text=True,
                              timeout=120, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})

    def test_un_grupo_que_no_corre_ninguna_prueba_hace_fallar_probar_sh(self):
        for una in (False, True):
            with self.subTest(con_una_prueba_en_trabajadores=una):
                r = self.correr(una)
                self.assertEqual(r.returncode, 5, r.stdout[-2000:] + r.stderr[-2000:])
                self.assertIn("probetas/pruebas no corrió ninguna prueba", r.stdout)
                self.assertEqual("trabajadores/pruebas no corrió ninguna prueba" in r.stdout, not una)


if __name__ == "__main__":
    unittest.main()
