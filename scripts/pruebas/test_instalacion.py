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
                           "datasheets/xl330-m288-t.json", "contracts/assembly.schema.json",
                           # What skill/electronics.md sends an agent to: the library of parts comes in with the workers.
                           "skill/electronics.md", "contracts/electronics/design.schema.json", "contracts/electronics/part.schema.json",
                           "workers/talos_trabajadores/electronics/library/raspberry-pi-zero-2-w.json"):
            self.assertIn(hace_falta, f)
        # It is about the electrical rules, and this version goes without them (D-508).
        self.assertNotIn("contracts/electronics/README.md", f)
        self.assertNotIn("contracts/electronics/opened.schema.json", f)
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

    def test_the_clean_machine_script_only_uses_names_that_exist(self):
        """install/probar-en-limpio.sh is run by hand, with administrator rights and hours after the change: a name it no longer
        finds would look like a broken installation. Its folders and files are the ones of core/talos-instalacion/src/datos.rs."""
        script = (RAIZ / "install" / "probar-en-limpio.sh").read_text(encoding="utf-8")
        doctor = json.loads((RAIZ / "contracts" / "core" / "doctor.schema.json").read_text(encoding="utf-8"))
        asked = re.findall(r"json\.load\(.*?\)\)?\['(\w+)'\]", script)
        self.assertTrue(asked)
        self.assertLessEqual(set(asked), set(doctor["required"]))
        folder = (RAIZ / "core" / "talos-instalacion" / "src" / "datos.rs").read_text(encoding="utf-8")
        used = set(re.findall(r'(?:\$DATOS"?|/tmp/chico/talos)/([\w.-]+)', script))
        self.assertGreaterEqual(used, {"installed.json", "executors.json", "downloads", "program", "python", "bin"})
        self.assertEqual({u for u in used if f'join("{u}")' not in folder}, set())
        with open(RAIZ / "core" / "talos" / "src" / "main.rs", encoding="utf-8") as f:
            usage = f.read()
        orders = set(re.findall(r'"\$TALOS" (\w+)', script))
        self.assertGreaterEqual(orders, {"setup", "doctor", "uninstall", "example", "measure"})
        self.assertEqual({o for o in orders - {"measure"} if f'"{o}"' not in usage}, set())

    def test_correr_py_conoce_las_ordenes_de_la_plantilla_de_ejecutores(self):
        texto = (RAIZ / "workers" / "correr.py").read_text(encoding="utf-8")
        ordenes = re.findall(r'"(\w+)"', re.search(r"^ORDENES = \((.*)\)$", texto, re.MULTILINE).group(1))
        plantilla = json.loads((RAIZ / "workers" / "ejecutores.ejemplo.json").read_text(encoding="utf-8"))
        self.assertEqual(set(ordenes), plantilla["commands"].keys())


if __name__ == "__main__":
    sys.exit(unittest.main())
