"""`docs/licencias-python.md` tiene una fila por cada cosa de Python que TALOS baja, con la versión fijada. Sin red."""

import json
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
FILA = re.compile(r"^\| `([^`]+)` \| ([^| ]+) \|", re.MULTILINE)


def fijadas(ruta: str) -> set:
    texto = (RAIZ / ruta).read_text(encoding="utf-8")
    return set(re.findall(r"^([A-Za-z0-9][\w.-]*)==([^\s;]+)", texto, re.MULTILINE))


class LicenciasPython(unittest.TestCase):
    def test_hay_una_fila_por_cada_paquete_fijado_y_ninguna_de_mas(self):
        python = json.loads((RAIZ / "instalacion" / "entorno.json").read_text(encoding="utf-8"))["python"]
        quiere = {(python["nombre"], python["version"])}
        for ruta in (*(f"trabajadores/requirements{x}.lock" for x in ("", "-pruebas", "-gmsh")),
                     "contratos/pruebas/requisitos.txt"):
            suyas = fijadas(ruta)
            self.assertTrue(suyas, ruta)
            quiere |= suyas
        filas = FILA.findall((RAIZ / "docs" / "licencias-python.md").read_text(encoding="utf-8"))
        self.assertEqual(sorted(filas), sorted(quiere),
                         "read the licence in the file of each package (D-016) and add its row to docs/licencias-python.md")


if __name__ == "__main__":
    unittest.main()
