"""Tests of scripts/old_names.py: in a temporary git repo, the script run as a process, as the CI does.

The old names here are breaks on purpose, so this file is in `old_names_allowed.txt`.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "old_names.py"
ALLOWED = "scripts/old_names_allowed.txt"

# An old name in a file of each kind: what someone could write again without noticing.
BREAKS = [
    ("workers/a.py", 'receipt = {"veredicto": "passes"}\n', "veredicto"),
    ("workers/a.py", 'path = receipt["ruta"]\n', "ruta"),
    ("workers/a.py", 'path = receipt.get("ruta", "")\n', "ruta"),
    ("workers/a.py", 'if receipt["verdict"] == "pasa":\n    pass\n', "pasa"),
    ("workers/a.py", 'if "umbrales" in receipt:\n    pass\n', "umbrales"),
    ("workers/a.py", 'raise Stop("conjunto_invalido", reason="x")\n', "conjunto_invalido"),
    ("workers/a.py", 'parser.add_argument("--salida", dest="output")\n', "--salida"),
    ("workers/a.py", 'said = f"it is a receipt of {receipt[\'orden\']}"\n', "orden"),
    ("workers/a.py", 'raise Wrong("the field `umbrales` is missing")\n', "umbrales"),
    ("workers/a.py", 'found = data("datos.impresion.capas")\n', "impresion"),
    ("workers/a.py", 'where = project / "recibos" / "a.json"\n', "recibos"),
    ("workers/a.py", 'files = [\n    """conjunto.json""",\n]\n', "conjunto.json"),
    ("workers/a.py", 'said = (\n    """one\n    talos-recibo/1"""\n)\n', "talos-recibo"),
    ("core/a.rs", 'let r = json!({ "formato": "talos-receipt/1" });\n', "formato"),
    ("core/a.rs", 'let r = json!({ "format": "talos-recibo/1" });\n', "talos-recibo"),
    ("core/a.rs", 'let v = r["codigo"].as_str();\n', "codigo"),
    ("core/a.rs", 'match v { "falla" => 1, _ => 0 }\n', "falla"),
    ("core/a.rs", 'let p = dir.join("trabajos").join(id);\n', "trabajos"),
    ("core/a.rs", 'command.args(["lanzar", "-"]);\n', "lanzar"),
    ("core/a.rs", 'let text = "{\\"piezas\\": 3}";\n', "piezas"),
    ("core/a.rs", "#[derive(Debug, Serialize)]\npub struct Job {\n    /// Its state.\n    pub estado: String,\n}\n", "estado"),
    ("core/a.rs", '#[derive(Deserialize)]\nstruct Job {\n    #[serde(default)]\n    entradas: Vec<String>,\n}\n', "entradas"),
    ("app/a.ts", "const state = process.env.TALOS_ESTADO\n", "TALOS_ESTADO"),
    ("app/a.ts", "const env = { TALOS_CONTRATOS: folder }\n", "TALOS_CONTRATOS"),
    ("app/a.ts", "if (x.format !== 'talos-exportado/1') stop()\n", "talos-exportado"),
    ("app/a.ts", "const page = join(folder, 'PROYECTO.md')\n", "PROYECTO.md"),
    ("app/a.ts", "if (receipt.verdict === 'a_mirar') review()\n", "a_mirar"),
    ("app/a.ts", "get(`/api/v1/recibos?assembly=${id}`)\n", "recibos"),
    ("app/a.tsx", "run(['fits', '--hasta-acabar'])\n", "--hasta-acabar"),
    ("app/a.mjs", "write('conjunto.json', text)\n", "conjunto.json"),
    ("contracts/a.json", '{"properties": {"holguras": {}}}\n', "holguras"),
    ("contracts/a.json", '{"en": "body"}\n', "en"),
    ("contracts/a.json", '{"enum": ["passes", "falla"]}\n', "falla"),
    ("contracts/a.json", '{"required": ["format", "nombre"]}\n', "nombre"),
    ("contracts/a.json", '{"$ref": "#/$defs/pieza"}\n', "pieza"),
    ("contracts/a.json", '{"head": "avellanada"}\n', "avellanada"),
    ("a.sh", 'talos fits args.json --esperar 30\n', "--esperar"),
    ("a.sh", 'export TALOS_EJECUTORES="$PWD/executors.json"\n', "TALOS_EJECUTORES"),
    ("a.sh", '"$TALOS" revisar\n', "revisar"),
    (".github/workflows/a.yml", "      - run: talos se_imprime part.json\n", "se_imprime"),
    (".github/workflows/a.yml", "          TERMS: ${{ secrets.TALOS_TERMINOS_PRIVADOS }}\n", "TALOS_TERMINOS_PRIVADOS"),
    ("a.toml", 'include = ["fichas/xl330.json"]\n', "fichas"),
    ("a.txt", "simulacion.json\n", "simulacion.json"),
    ("a.css", ".x::after { content: 'conjunto.json' }\n", "conjunto.json"),
    ("a.tpl", "rm -rf fichas/\n", "fichas"),
    ("a.lock", "# talos medir\nnumpy  --salida\n", "--salida"),
    ("a.desktop", "Exec=talos revisar\n", "revisar"),
    ("a.env", "TALOS_ESTADO=/x\n", "TALOS_ESTADO"),
    ("a.svg", "<text>se_imprime</text>\n", "se_imprime"),
    ("a.kind_from_tomorrow", "conjunto.json\n", "conjunto.json"),
    ("docs/a.md", "Run `talos etapas .` in the project.\n", "etapas"),
    ("docs/a.md", "The verdict `rechazado` says that the request is wrong.\n", "rechazado"),
    ("docs/a.md", "It comes in `datos.pieza`, with its fingerprint.\n", "pieza"),
    ("docs/a.md", "```json\n{\"juntas\": []}\n```\n", "juntas"),
    ("docs/a.md", "## Vales\n", "## Vales"),
    ("docs/a.md", "to review (`…_sin_decidir`)\n", "_sin_decidir"),
]

# What is not an old name although it looks like one.
CLEAN = [
    ("workers/a.py", 'parser.add_argument("--output", dest="salida")\n'),
    ("workers/a.py", '# the old "veredicto": a_mirar, conjunto.json\n'),
    ("workers/a.py", 'def f():\n    """It gave `a_mirar` in conjunto.json."""\n'),
    ("workers/a.py", '"""conjunto.json."""\n\n\nclass A:\n    r"""`a_mirar`."""\n\n    @staticmethod\n    def f(a=("x",\n             "y")):\n        \'\'\'ñ\n        conjunto.json\'\'\'\n'),
    ("a.css", "/* conjunto.json,\n   a_mirar */\n.a-regla::before, #fff { color: #fff }\n"),
    ("workers/a.py", '__all__ = ["medir",\n           "carpeta_base"]\n'),
    ("workers/a.py", 'text = f"{pieza.nombre} has {len(a_mirar)} zones"\n'),
    ("workers/a.py", 'joints = ["pieza", "base"]\n'),
    ("workers/a.py", 'if receipt["verdict"] == "passes":\n    pass\n'),
    ("core/a.rs", '// "formato": "talos-recibo/1"\nlet formato = r["format"].as_str();\n'),
    ("core/a.rs", '#[derive(Serialize)]\nstruct Job {\n    /// Su `estado`.\n    #[serde(rename = "status")]\n    pub estado: String,\n}\n'),
    ("core/a.rs", "struct Inside {\n    estado: String,\n}\n"),
    ("app/a.ts", "const x = { tipo: 'agente', 'texto': t('datos.falta') } // a_mirar\n"),
    ("a.sh", 'a_mirar=1  # conjunto.json\necho "$a_mirar"\n'),
    ("contracts/a.json", '{"id": "pieza", "error": "the base", "material": "PLA"}\n'),
    ("docs/a.md", "See `workers/fichas/a.py`, and a pieza said in passing.\n"),
    ("workers/fichas/a.py", "\n"),
]


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="talos-old-names-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": str(self.tmp.parent)}
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args], cwd=self.tmp, env=self.env,
                       check=True, capture_output=True)

    def write(self, files):
        for path, text in files.items():
            (self.tmp / path).parent.mkdir(parents=True, exist_ok=True)
            (self.tmp / path).write_text(text, encoding="utf-8")
            self.git("add", "--", path)

    def commit(self, files):
        self.write(files)
        self.git("commit", "-q", "--allow-empty", "--no-verify", "-m", "x")

    def run_it(self, *args, script=SCRIPT):
        r = subprocess.run([sys.executable, str(script), *args], cwd=self.tmp, env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertNotIn("Traceback", r.stderr)
        return r

    def report(self, *args):
        r = self.run_it("--json", *args)
        report = json.loads(r.stdout)
        self.assertEqual(r.returncode, report["code"], r.stderr)
        return report


class OldNames(Repo):
    def test_one_in_each_kind_of_file_and_place_is_red_with_its_line(self):
        self.commit({f"{n}/{path}" if not path.startswith(("app/", ".github/")) else path.replace("/a.", f"/a{n}.", 1): "\n" + text
                     for n, (path, text, _) in enumerate(BREAKS)})
        report = self.report()
        by_file = {}
        for f in report["found"]:
            by_file.setdefault(f["file"], []).append(f)
        for n, (path, text, name) in enumerate(BREAKS):
            place = f"{n}/{path}" if not path.startswith(("app/", ".github/")) else path.replace("/a.", f"/a{n}.", 1)
            with self.subTest(path=path, text=text):
                found = {f["old"]: f for f in by_file.get(place, [])}
                self.assertIn(name, found)
                lines = ("\n" + text).split("\n")
                self.assertIn(name.strip("-"), lines[found[name]["line"] - 1])
                self.assertTrue(found[name]["new"])

    def test_what_only_looks_like_one_is_not(self):
        for path, text in CLEAN:
            with self.subTest(path=path, text=text):
                shutil.rmtree(self.tmp / ".git")
                self.git("init", "-q", "-b", "main")
                self.commit({"workers/fichas/a.py": "\n", path: text})
                self.assertEqual(self.report()["found"], [])

    def test_it_says_the_file_the_line_and_the_new_name_and_exits_with_1(self):
        self.commit({"a.sh": "\ntalos fits a.json --esperar 3\n"})
        r = self.run_it()
        self.assertEqual(r.returncode, 1)
        self.assertIn("a.sh:2: old name «--esperar»; now it is --wait", r.stdout)

    def test_it_looks_at_the_commit_and_with_index_at_the_next_one(self):
        self.commit({"a.sh": "true\n"})
        self.write({"a.sh": "talos lanzar a.json\n"})
        self.assertEqual(self.run_it().returncode, 0)
        self.assertEqual(self.run_it("--index").returncode, 1)


class Exceptions(Repo):
    BREAK = {"a.sh": "talos lanzar a.json --esperar 3\n"}

    def test_one_frees_that_name_in_that_file_and_nothing_else(self):
        self.commit({**self.BREAK, "b.sh": "talos lanzar b.json\n", ALLOWED: "a.sh | lanzar | Because.\n"})
        self.assertEqual([(f["file"], f["old"]) for f in self.report()["found"]], [("a.sh", "--esperar"), ("b.sh", "lanzar")])

    def test_with_an_asterisk_it_frees_the_file(self):
        self.commit({**self.BREAK, ALLOWED: "*.sh | * | Because.\n"})
        self.assertEqual(self.run_it().returncode, 0)

    def test_a_name_or_a_path_that_is_no_longer_needed_fails(self):
        self.commit({**self.BREAK, ALLOWED: "a.sh b.sh | lanzar --esperar cancelar | Because.\n"})
        report = self.report()
        self.assertEqual((report["code"], report["found"], len(report["unused"])), (1, [], 2))
        self.assertIn("«b.sh»", report["unused"][0])
        self.assertIn("«cancelar»", report["unused"][1])

    def test_without_its_reason_nothing_is_checked(self):
        self.commit({**self.BREAK, ALLOWED: "a.sh | *\n"})
        r = self.run_it()
        self.assertEqual(r.returncode, 2)
        self.assertIn(f"{ALLOWED}:1", r.stderr)


class NotChecked(Repo):
    def test_a_folder_without_git_or_without_commits_is_never_clean(self):
        self.assertEqual(self.run_it().returncode, 2)
        shutil.rmtree(self.tmp / ".git")
        self.assertEqual(self.run_it().returncode, 2)

    def test_without_the_table_of_names_it_is_never_clean(self):
        for name in ("old_names.py", "prohibidos.py"):
            (self.tmp / "s" / "scripts").mkdir(parents=True, exist_ok=True)
            shutil.copy(SCRIPT.with_name(name), self.tmp / "s" / "scripts" / name)
        self.commit({"a.sh": "true\n"})
        r = self.run_it(script=self.tmp / "s" / "scripts" / "old_names.py")
        self.assertEqual(r.returncode, 2)
        self.assertIn("table of names", r.stderr)


class TheTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SCRIPT.parent))
        cls.addClassCleanup(sys.path.remove, str(SCRIPT.parent))
        spec = importlib.util.spec_from_file_location("old_names", SCRIPT)
        cls.O = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.O)
        cls.data = json.loads(Path(cls.O.TABLE).read_text(encoding="utf-8"))
        cls.table = cls.O.Table(cls.data)

    def test_a_lone_carriage_return_does_not_stop_it(self):
        """It is the end of a line for Python: the texts that document something are found where they are."""
        self.assertEqual(self.O.documentation('a = 1\r"""one"""\r\n"""two"""\n'), {6, 17})

    def test_a_kind_of_name_that_the_script_does_not_know_is_not_checked(self):
        with self.assertRaises(self.O.P.NoSePudoComprobar):
            self.O.Table({**self.data, "names": {"another": {"uno": [["one", []]]}}})

    def test_every_old_name_is_seen_in_some_place(self):
        """A name of the table that no rule sees would come back in silence."""
        places = ['{{"{0}": 1}}', '{{"enum": ["{0}"]}}', '"{0}"', '"{0}/1"', '"/api/v1/{0}"', '"talos {0}"', '"a {0} b"', '"x/{0}/y"', '"{0}=1"']
        english = self.table.english
        # Too short or too common to be looked for: the ends of an id with the name of a part or a joint, and two words.
        unseen = {"<conjunto>_mjcf", "<pieza>_elementos_finitos", "bloqueo_<junta>", "holgura_<nombre>_mm", "sostener_<junta>",
                  "{coeficiente} {donde} {minimo} … (placeholders of `frase`)", "nada", "cambio"}
        names = {old for kinds in self.data["names"].values() for old, new in kinds.items() if old.rstrip("/") in self.table.new}
        self.assertEqual(unseen - names, set())
        for name in sorted(n.rstrip("/") for n in names - unseen):
            with self.subTest(name):
                self.assertNotIn(name, english)
                found = [old for p in places for _, old in self.O.find("contracts/a.json", p.format(name), self.table)]
                self.assertTrue(found)
                self.assertTrue(all(self.table.new.get(old) for old in found), found)


if __name__ == "__main__":
    unittest.main()
