"""Names that no contract checks by itself: the ones built from pieces and the ones the code looks for in a text.

A name that is changed on one side only does not fail: the code finds nothing and says so as if it were true. Each test
here reads both sides (the contract and the code that writes or looks for the name) and asks for the same name.

    python3 -m unittest discover -s contracts/pruebas -v
"""

import ast
import json
import re
import string
import unittest

from test_contratos import CONTRATOS, RAIZ


def folder(*names):
    """The first of these folders that exists: the first-level folders change their name in another branch."""
    return next((RAIZ / n for n in names if (RAIZ / n).is_dir()), RAIZ / names[0])


CORE = folder("core", "nucleo") / "talos-contrato" / "src"
WORKERS = folder("workers", "trabajadores") / "talos_trabajadores"
# The code that gives each command its codes. The other commands have them in a table, and their own tests compare it with the contract.
GIVES_CODES = {"measure": ("medir/operacion.py", "comun/malla.py", "comun/solido.py")}


def read(path):
    return path.read_text(encoding="utf-8")


def schema(*path):
    return json.loads(read(CONTRATOS.joinpath(*path)))


def rust(name):
    """The code of a Rust file, without its comments."""
    return re.sub(r"(?m)^\s*//.*$", "", read(CORE / name))


class NamesBuiltFromPieces(unittest.TestCase):
    def test_the_prefix_kept_for_the_core_is_the_one_the_core_refuses(self):
        pattern = schema("core", "request.schema.json")["properties"]["thresholds"]["propertyNames"]["not"]["pattern"]
        self.assertEqual(re.findall(r'k\.starts_with\("(\w+)"\)', rust("peticion.rs")), [pattern.removeprefix("^")])

    def test_what_someone_changed_is_said_inside_the_part_of_the_receipt_that_the_schema_asks_for(self):
        changed = schema("core", "short-receipt.schema.json")["properties"]["non_default"]
        pattern = changed["items"]["properties"]["at"]["pattern"]
        said = re.findall(r'\["at"\] = format!\("([^"{]*)\{', rust("corto.rs"))
        self.assertEqual([s for s in said if not re.match(pattern, s + "x")], [])
        self.assertTrue(said)

    def test_the_short_receipt_never_drops_a_verdict_that_is_not_the_good_one(self):
        verdicts = set(schema("receipt.schema.json")["properties"]["verdict"]["enum"])
        listed = re.search(r"const NO_ES_PASA: \[&str; \d+\] = \[([^\]]*)\]", rust("corto.rs"))[1]
        self.assertEqual(set(re.findall(r'"(\w+)"', listed)), verdicts - {"passes"})
        self.assertIn("passes", verdicts)


def said_by(path):
    """[(line, code, {names of its values})] of each `Parada("code", name=…)` and `_recibo(…, "code", {"name": …}, …)`."""
    for call in ast.walk(ast.parse(read(path))):
        if not isinstance(call, ast.Call):
            continue
        name = getattr(call.func, "id", None)
        if name == "Parada" and isinstance(call.args[0], ast.Constant):
            yield call.lineno, call.args[0].value, {k.arg for k in call.keywords}
        elif name == "_recibo" and isinstance(call.args[2], ast.Constant):
            yield call.lineno, call.args[2].value, {k.value for k in call.args[3].keys}


class FilesNamedInATextOrAComment(unittest.TestCase):
    def test_every_contract_file_that_is_named_exists(self):
        """Whoever reads «fix it according to contracts/core/….json» has to find that file: in the sentences of the codes, the
        schemas, the documents and the code."""
        looked_at, lost = 0, []
        for top in ("contracts", "core", "workers", "test_parts", "app", "skill", "scripts", "install"):
            for path in sorted((RAIZ / top).rglob("*")):
                inside = path.relative_to(RAIZ)
                if (path.suffix not in {".json", ".md", ".rs", ".py", ".ts", ".tsx", ".mjs", ".sh"} or path.is_symlink()
                        or {"node_modules", "target", ".venv", "salidas"} & set(inside.parts)
                        # what was done, with the names of then; and the made-up files of the test of old names
                        or path.name in {"AVANCE.md", "test_old_names.py"}):
                    continue
                for named in re.findall(r"(?<![\w/.])(?:contracts|contratos)/[\w./-]+\.json\b", read(path)):
                    looked_at += 1
                    if not (RAIZ / named).is_file():
                        lost.append(f"{inside}: {named}")
        self.assertEqual([], lost)
        self.assertGreater(looked_at, 100)


class CodesOfEachCommand(unittest.TestCase):
    def test_every_code_it_gives_is_declared_and_brings_the_values_its_sentence_needs(self):
        for command, files in GIVES_CODES.items():
            declared = {c["code"]: c for c in schema("commands", f"{command}.json")["codes"]}
            given = [(f, *one) for f in files for one in said_by(WORKERS / f)]
            for file, line, code, values in given:
                with self.subTest(command, place=f"{file}:{line}", code=code):
                    self.assertIn(code, declared)
                    texts = declared[code]["sentence"] + declared[code].get("what_would_work", "")
                    needed = {hole for _, hole, _, _ in string.Formatter().parse(texts) if hole}
                    # `file` («STL» or «STEP») is put by the operation in every code that stops it.
                    self.assertEqual(needed - values - {"file"}, set())
                    self.assertEqual(values - needed, set())
            with self.subTest(command):
                self.assertEqual(set(declared) - {code for _, _, code, _ in given}, set())


if __name__ == "__main__":
    unittest.main()
