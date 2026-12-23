"""Lo que va en el paquete y lo que baja `talos setup` (install/), sin red ni binarios."""

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ENTORNO = json.loads((RAIZ / "install" / "environment.json").read_text(encoding="utf-8"))


def modulo(nombre):
    spec = importlib.util.spec_from_file_location(nombre, RAIZ / "install" / f"{nombre}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Entorno(unittest.TestCase):
    def test_las_ruedas_son_las_de_requirements_lock(self):
        lock = (RAIZ / "workers" / "requirements.lock").read_text(encoding="utf-8")
        fijadas = re.findall(r"^([a-z0-9][a-z0-9.-]*)==(\S+)$", lock, re.MULTILINE)
        self.assertGreater(len(fijadas), 50)
        self.assertEqual([(r["name"], r["version"]) for r in ENTORNO["wheels"]], fijadas,
                         "run install/fijar_entorno.py")

    def test_cada_descarga_es_por_https_y_de_un_sitio_conocido(self):
        for d in [ENTORNO["python"], *ENTORNO["wheels"]]:
            self.assertRegex(d["url"], r"^https://(files\.pythonhosted\.org|github\.com/astral-sh/python-build-standalone)/")
            self.assertRegex(d["sha256"], r"^[0-9a-f]{64}$")
            self.assertGreater(d["bytes"], 0)
        self.assertEqual(ENTORNO["python"]["version"].rsplit(".", 1)[0], "3.10")


class Programa(unittest.TestCase):
    M = modulo("montar_programa")

    def test_entra_lo_que_hace_falta_y_nada_de_desarrollo(self):
        f = self.M.ficheros()
        for hace_falta in ("workers/correr.py", "workers/talos_trabajadores/aguanta/materials.json",
                           "workers/talos_trabajadores/convert/data.json",
                           "install/ejemplo/hacer.py", "skill/SKILL.md", "skill/template/PROJECT.md",
                           "datasheets/xl330-m288-t.json", "contracts/assembly.schema.json"):
            self.assertIn(hace_falta, f)
        self.assertEqual([x for x in f if "/pruebas/" in x or x.startswith(("contracts/app", "contracts/cases"))], [])

    def test_ningun_fichero_nombra_una_ruta_de_persona(self):
        self.assertEqual({f: r for f in self.M.ficheros() if (r := self.M.rutas_de_aqui((RAIZ / f).read_bytes()))}, {})

    def test_las_probetas_que_entran_no_piden_otra_que_no_entra(self):
        dentro = {Path(f).stem for f in self.M.ficheros() if f.startswith("test_parts/")}
        for f in sorted(dentro - {"__init__"}):
            texto = (RAIZ / "test_parts" / f"{f}.py").read_text(encoding="utf-8")
            pide = {n for linea in re.findall(r"^    from \. import (.+)$", texto, re.MULTILINE)
                    for n in re.findall(r"\b[_a-z]\w*", re.sub(r" as \w+", "", linea))}
            self.assertLessEqual(pide, dentro, f)

    def test_correr_py_conoce_las_ordenes_de_la_plantilla_de_ejecutores(self):
        texto = (RAIZ / "workers" / "correr.py").read_text(encoding="utf-8")
        ordenes = re.findall(r'"(\w+)"', re.search(r"^ORDENES = \((.*)\)$", texto, re.MULTILINE).group(1))
        plantilla = json.loads((RAIZ / "workers" / "ejecutores.ejemplo.json").read_text(encoding="utf-8"))
        self.assertEqual(set(ordenes), plantilla["commands"].keys())


if __name__ == "__main__":
    sys.exit(unittest.main())
