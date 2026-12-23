"""El validador propio de aguanta (esquema.py, sin jsonschema en el trabajador) dice lo mismo que jsonschema sobre
cargas.schema.json y materiales.schema.json: el ejemplo de cargas y la tabla de serie valen, y cada mutación que
jsonschema rechaza la rechaza también (y al revés)."""

from __future__ import annotations

import copy
import json
import unittest

from jsonschema import Draft202012Validator

from talos_trabajadores.aguanta import esquema
from talos_trabajadores.aguanta import materiales as MA

from . import _comun as C


def mutaciones(objeto) -> list:
    """Cambios de una en una: quitar cada clave, poner cada hoja a None, a texto, a número negativo, a lista vacía y
    añadir una clave extraña a cada objeto."""
    out = []

    def rec(x, camino):
        if isinstance(x, dict):
            out.append(("extra", camino, None))
            for k, v in x.items():
                out.append(("quitar", camino + [k], None))
                rec(v, camino + [k])
        elif isinstance(x, list):
            out.append(("vaciar", camino, None))
            for i, v in enumerate(x[:2]):
                rec(v, camino + [i])
        else:
            for nuevo in (None, "x", -1, 1.5, True):
                out.append(("poner", camino, nuevo))
    rec(objeto, [])
    return out


def aplicar(objeto, m):
    tipo, camino, nuevo = m
    o = copy.deepcopy(objeto)
    x = o
    for k in camino[:-1]:
        x = x[k]
    if tipo == "extra":
        dest = o
        for k in camino:
            dest = dest[k]
        dest["clave_extrana"] = 1
    elif tipo == "quitar":
        del x[camino[-1]]
    elif tipo == "vaciar":
        dest = o
        for k in camino:
            dest = dest[k]
        dest.clear()
    else:
        x[camino[-1]] = nuevo
    return o


class Validador(unittest.TestCase):
    def comparar(self, objeto, nombre):
        e = esquema.cargar(nombre)
        js = Draft202012Validator(e)
        self.assertEqual(esquema.errores(objeto, e), [])
        self.assertTrue(js.is_valid(objeto))
        n = 0
        for m in mutaciones(objeto):
            o = aplicar(objeto, m)
            with self.subTest(mutacion=str(m)[:120]):
                self.assertEqual(bool(esquema.errores(o, e)), not js.is_valid(o))
            n += 1
        return n

    def test_an_integer_of_400_digits_is_not_a_number_and_does_not_break_it(self):
        # JSON allows it and jsonschema too, but it does not fit in a float
        self.assertEqual(1, len(esquema.errores(10 ** 400, {"type": "number"})))

    def test_cargas_igual_que_jsonschema(self):
        ejemplo = json.loads((C.CONTRATOS / "ejemplos" / "cargas_rodilla.json").read_text(encoding="utf-8"))
        ejemplo["juntas"][0]["par_por_angulo"] = ejemplo["juntas"][0]["par_por_angulo"][:3]
        self.assertGreater(self.comparar(ejemplo, "cargas.schema.json"), 300)

    def test_materiales_igual_que_jsonschema(self):
        _, tabla = MA.leer(None)
        self.assertGreater(self.comparar(tabla, "materiales.schema.json"), 100)

    def test_una_palabra_clave_que_no_conoce_no_se_valida_a_medias(self):
        with self.assertRaises(ValueError):
            esquema.errores(1, {"type": "number", "multipleOf": 2})


if __name__ == "__main__":
    unittest.main()
