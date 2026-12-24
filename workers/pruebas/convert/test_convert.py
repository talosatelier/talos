"""`talos_trabajadores.convert`: a project of before (Spanish names) in, a copy with today's names out.

`before/` is a knee as TALOS wrote it before the names: its datasheet, its assembly and its loads are the files the repository had then, and
what comes out is compared with the ones it has today, which were changed by another program. What is converted has to be valid under
today's contracts, the ones the core and the checks read."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import jsonschema

from talos_trabajadores.convert import __main__ as M
from talos_trabajadores.convert import project as P

ROOT = Path(__file__).resolve().parents[3]
BEFORE = Path(__file__).resolve().parent / "before"
ASSEMBLY = json.loads((BEFORE / "conjunto.json").read_text(encoding="utf-8"))
DATASHEET = json.loads((BEFORE / "fichas/xl330-m288-t.json").read_text(encoding="utf-8"))
LOADS = json.loads((BEFORE / "cargas.json").read_text(encoding="utf-8"))
SIMULATION = {
    "formato": "talos-simulacion/1", "id": "muslo_elementos_finitos", "titulo": "Stress in the thigh", "tipo": "elementos_finitos",
    "conjunto": "conjunto", "pieza": "muslo", "pieza_sha256": "0" * 64, "comprobacion": {"texto": "Against the formula.", "error_pct": 3.2},
    "programas": [{"nombre": "gmsh", "version": "4.13", "licencia": "GPL"}],
    "numeros": [{"nombre": "Maximum stress", "valor": 12.5, "unidad": "MPa", "nota": ""}], "supuestos": ["a"], "no_cubre": ["b"],
    "malla": {"sistema": "pieza", "unidad": "mm", "n_vertices": 4, "n_triangulos": 4, "vertices": "vertices.f32", "triangulos": "triangulos.u32"},
    "campos": [{"id": "von_mises", "nombre": "Stress", "unidad": "MPa", "componentes": 1, "fichero": "campo.bin", "min": 0, "max": 12.5}]}
MATERIALS = {"formato": "talos-materiales/1", "nota": "x", "materiales": {"PLA": {
    k: {"valor": 30, "estado": "probeta", "fuente": {"titulo": "t", "url": "https://x", "leida": "2026-11-28"}}
    for k in ("traccion_xy_mpa", "traccion_z_mpa", "alargamiento_rotura_z_pct")} | {"contrastado_con_probeta": True}}}
TRAINING = {"formato": "talos-para-entrenar/1", "base": "torso", "delante": [1, 0, 0], "pies": {"izq": "pie_i", "der": "pie_d"},
            "juntas": [{"id": "cadera_i", "grupo": "pata_izq", "postura_grados": 0}, {"id": "cuello", "grupo": "cuello", "postura_grados": 5}]}


def contract(name: str) -> dict:
    x = json.loads((ROOT / "contracts" / f"{name}.json").read_text(encoding="utf-8"))
    return x["input"] if name.startswith("commands/") else x


TODAY = {"talos-assembly/1": "assembly.schema", "talos-datasheet/1": "datasheet.schema", "talos-loads/1": "loads.schema",
         "talos-materials/1": "materials.schema", "talos-simulation/1": "app/simulation.schema"}


def errors(x, schema) -> list:
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message[:160]}" for e in jsonschema.Draft202012Validator(schema).iter_errors(x)]


def without_sentences(x):
    """What a person reads speaks of the names too, and is not converted."""
    if isinstance(x, dict):
        return {k: without_sentences(v) for k, v in x.items() if k not in ("note", "does_not_cover")}
    return [without_sentences(v) for v in x] if isinstance(x, list) else x


def run(*args) -> tuple:
    out, err = io.StringIO(), io.StringIO()
    before = {s: signal.getsignal(s) for s in M.SIGNALS}
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = M.main([str(a) for a in args])
    finally:
        for s, how in before.items():
            signal.signal(s, how)
    return rc, out.getvalue(), err.getvalue()


def tree(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def as_it_is(folder: Path) -> dict:
    """Everything that would show that somebody has written in it."""
    return {str(p): (s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino, p.read_bytes() if p.is_file() else None)
            for p in [folder, *sorted(folder.rglob("*"))] for s in [p.lstat()]}


def write(folder: Path, files: dict) -> Path:
    for rel, content in files.items():
        p = folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    return folder


class Base(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="convert_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def convert(self, files: dict, *options) -> tuple:
        """With an assembly at its root, so that it is a project."""
        source = write(self.tmp / f"p{len(list(self.tmp.iterdir()))}", files)
        target = self.tmp / f"{source.name}_new"
        return (*run(source, target, *options), source, target)

    def back(self, target: Path) -> Path:
        back = target.with_name(f"{target.name}_back")
        rc, _, err = run(target, back, "--undo")
        self.assertEqual((rc, err), (0, ""))
        return back

    def stops(self, files: dict, *words) -> dict:
        source = write(self.tmp / f"p{len(list(self.tmp.iterdir()))}", files)
        was, target = as_it_is(source), self.tmp / f"{source.name}_new"
        rc, out, err = run(source, target, "--json")
        x = json.loads(out)
        self.assertEqual((rc, err, x["done"]), (2, "", False), x)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.tmp.glob(".*")), [], "leftovers")
        self.assertEqual(as_it_is(source), was, "the source has changed")
        for w in words:
            self.assertIn(w, x["text"])
        return x


class AProjectOfBefore(Base):
    def test_what_comes_out_is_what_the_repository_has_today(self):
        there = self.tmp / "new"
        rc, _, err = run(BEFORE, there)
        self.assertEqual((rc, err), (0, ""))
        for rel, today in (("datasheets/xl330-m288-t.json", "datasheets/xl330-m288-t.json"), ("assembly.json", "contracts/examples/assembly_knee.json"),
                           ("loads.json", "contracts/examples/loads_knee.json")):
            new, now = (json.loads(f.read_text(encoding="utf-8")) for f in (there / rel, ROOT / today))
            self.assertEqual(json.dumps(without_sentences(new)), json.dumps(without_sentences(now)), rel)

    def test_there_and_back_gives_the_same_and_the_source_is_not_touched(self):
        source = self.tmp / "with a space and ñandú"
        shutil.copytree(BEFORE, source)
        was = as_it_is(source)
        there = self.tmp / "new, también"
        rc, _, err = run(source, there)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(as_it_is(source), was)
        back = self.back(there)
        self.assertEqual(sorted(tree(back)), sorted(tree(source)))
        for rel in tree(source):
            old, new = ((f / rel).read_text(encoding="utf-8") for f in (source, back))
            if rel.endswith(".json"):
                old, new = json.dumps(json.loads(old)), json.dumps(json.loads(new))
            self.assertEqual(old, new, rel)

    def test_it_was_valid_and_it_is_valid_under_the_contracts_of_today(self):
        there, names, n = self.tmp / "new", P.Names(), 0
        self.assertEqual(run(BEFORE, there)[0], 0)
        for rel in tree(BEFORE):
            if not rel.endswith(".json"):
                continue
            old, new = json.loads((BEFORE / rel).read_text(encoding="utf-8")), json.loads((there / names.path(rel)).read_text(encoding="utf-8"))
            command = rel.split(".")[-2] if rel.startswith("args/") else None
            was = P.DATA["commands"][command] if command else P.DATA["schemas"][P.SCHEMA_OF[old["formato"]]]
            now = contract(f"commands/{names.commands[command]}" if command else TODAY[new["format"]])
            self.assertEqual((errors(old, was), errors(new, now)), ([], []), rel)
            n += 1
        self.assertEqual(n, 10)

    def test_every_path_written_inside_leads_to_the_file_it_led_to(self):
        source = self.tmp / "p"
        shutil.copytree(BEFORE, source)
        write(source, {p["solido"]: "a solid" for p in ASSEMBLY["piezas"]} | {"proyecto.3mf": "x"})
        there = self.tmp / "new"
        self.assertEqual(run(source, there)[0], 0)
        named = [p for f in there.rglob("*.json") for p in re.findall(r'"((?:parts|datasheets)/[^"]+|assembly\.json|loads\.json|project\.3mf)"',
                                                                   f.read_text(encoding="utf-8"))]
        self.assertGreater(len(named), 15)
        self.assertEqual([p for p in named if not (there / p).is_file()], [])
        old = re.compile(r'"((?:piezas|fichas|recibos|etapas|encargo|simulaciones|exportado)/[^"]*|(?:conjunto|cargas|materiales)\.json)"')
        self.assertEqual([p for f in there.rglob("*.json") for p in old.findall(f.read_text(encoding="utf-8"))], [])

    def test_its_pages(self):
        there = self.tmp / "new"
        self.assertEqual(run(BEFORE, there)[0], 0)
        self.assertEqual((there / "PROJECT.md").read_text(encoding="utf-8"), """# Example knee

> Project entry page, 60 lines at most. A newcomer reads it, runs `talos stages .` to see which stage is next
> and opens only that stage's file (`stages/`). Attempts, one per line, go to `PROGRESS.md`.

## Goal
A robot knee of two printed parts and a bought servo. `pasa` is a word of the person here, and stays.

## Components and slicing
| What | File | Source |
|---|---|---|
| Servo | `datasheets/xl330-m288-t.json` | its maker |
| Printer, material and settings | `project.3mf` | <fill in: who gave it> |
- 2 Forma: vale de nobody, out of its place

## Sign-offs
- 1 Brief: sign-off by Ana, M., 2026-12-19, fingerprint 13a4f27e2513
- 2 Shape: no sign-off
- 5 Report: no sign-off yet

## Where it stands
- Current stage: 3 Piezas. Next: `talos prints args/muslo.prints.json --until-done`
""")
        self.assertEqual((there / "REPORT.md").read_text(encoding="utf-8"), "# Report\n\n- Not checked: holds on assembly.json\n- Sin comprobar: nada\n")
        self.assertIn("sketches from `brief/` | One solid per part in `parts/`", (there / "stages/2-shape.md").read_text(encoding="utf-8"))


class WhatIsSaid(Base):
    RECEIPT = {"formato": "talos-recibo/1", "orden": "medir"}

    def project(self) -> Path:
        source = self.tmp / "p"
        shutil.copytree(BEFORE, source)
        return write(source, {
            "recibos/muslo.medir.json": self.RECEIPT, "recibos/conjunto.aguanta.json": {**self.RECEIPT, "orden": "aguanta"},
            "recibos/suelto.medir.json": self.RECEIPT, "recibos/antiguos/x.json": self.RECEIPT,
            "recibos/muslo.se_imprime.json": {**self.RECEIPT, "formato": "talos-recibo-corto/1", "orden": "se_imprime"},
            "aceptados.json": {"formato": "gcode_fino.aceptados 1"}, "conjunto_mjcf/exportado.json": {"formato": "talos-exportado/1", "ficheros": [
                {"ruta": "robot.xml", "bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()}]}, "conjunto_mjcf/robot.xml": "x", ".claude/skills/talos/SKILL.md": "x", ".claude/skills/mine/SKILL.md": "y",
            "cad/a.py": "open('piezas/a.step')\n", ".mcp.json": {"args": ["--raiz", "."]}})

    def test_the_json(self):
        source, there = self.project(), self.tmp / "new"
        os.symlink("/etc/hostname", source / "link")
        rc, out, err = run(source, there, "--json")
        self.assertEqual((rc, err, out.count("\n")), (0, "", 1))
        x = json.loads(out)
        self.assertEqual({k: v for k, v in x.items() if k not in ("left_out", "warnings")}, {
            "format": "talos-convert/1", "done": True, "code": None, "text": None, "project": str(source), "new_folder": str(there),
            "converted": 17, "copied": 3, "receipts": 5, "sign_offs": 1, "problems": []})
        self.assertEqual({(r["code"], r["path"]) for r in x["left_out"]}, {
            ("link", "link"), ("skill", ".claude/skills/talos"), ("gcode_gate", "aceptados.json"), ("export", "conjunto_mjcf")})
        self.assertEqual({(r["code"], r["path"]) for r in x["warnings"]}, {
            ("loads", "cargas.json"), ("names_old", "cad/a.py"), ("names_old", ".mcp.json"), ("not_read", ".mcp.json"), ("report", "INFORME.md"),
            ("missing", "piezas/muslo.step"), ("missing", "piezas/tibia.step"), ("missing", "proyecto.3mf"),
            ("missing", "recibos/conjunto.simula.json"), ("missing", "recibos/tibia.medir.json"), ("missing", "recibos/tibia.se_imprime.json")})
        self.assertTrue(all(r["text"] for r in x["left_out"] + x["warnings"]))
        self.assertEqual([r["new_path"] for r in x["warnings"] if r["code"] == "loads"], ["loads.json"])
        # Whoever goes back has a TALOS that only knows the commands of before.
        rc, out, _ = run(there, self.tmp / "back", "--json", "--undo")
        for told, commands in ((x, ("simulate", "holds")), (json.loads(out), ("simula", "aguanta"))):
            text = [r["text"] for r in told["warnings"] if r["code"] == "loads"]
            self.assertEqual((len(text), re.findall(r"`(\w+)`", text[0])), (1, [*commands]))
        self.assertEqual(sum(1 for f in there.rglob("*") if f.is_file()), x["converted"] + x["copied"])
        for gone in ("aceptados.json", "conjunto_mjcf", ".claude/skills/talos", "link"):
            self.assertFalse(os.path.lexists(there / gone), gone)
        self.assertEqual((there / "cad/a.py").read_bytes(), (source / "cad/a.py").read_bytes())

    def test_a_file_with_old_names_inside_is_told_with_its_path_in_the_copy(self):
        """That is where the person changes them."""
        _, out, _, _, there = self.convert({"conjunto.json": ASSEMBLY, "piezas/make.py": "open('conjunto.json')\n"}, "--json")
        self.assertEqual([(r["path"], r["new_path"]) for r in json.loads(out)["warnings"] if r["code"] == "names_old"], [("piezas/make.py", "parts/make.py")])
        self.assertTrue((there / "parts/make.py").is_file())

    def test_in_plain_words_what_does_not_go_over_is_said_before_and_after(self):
        source, there = self.project(), self.tmp / "new"
        rc, out, err = run(source, there)
        self.assertEqual((rc, err), (0, ""))
        before, after = out.split(f"Done: {there}\n")
        self.assertIn(f"A copy of {source} is made in {there}", before)
        self.assertIn("Yours is not touched", before)
        for said in (before, after):
            for words in ("Receipts (5)", "Sign-offs (1)", "The state folder"):
                self.assertIn(words, said)
        self.assertIn("1 Brief: Ana, M., 2026-12-19", after)
        self.assertIn("1 more is in recibos/antiguos", after)
        self.assertIn("recibos/suelto.medir.json: `measure`: there is no arguments file with its name", after)
        orders = re.findall(r": (talos .+)", after)
        self.assertEqual(orders, ["talos prints args/muslo.prints.json --until-done > receipts/muslo.prints.json",
                                  "talos measure args/muslo.measure.json --until-done > receipts/muslo.measure.json",
                                  "talos holds args/conjunto.holds.json --until-done > receipts/conjunto.holds.json"])
        for order in orders:                                        # what it reads and the folder where it writes are there
            _, _, args, _, _, receipt = order.split()
            self.assertTrue((there / args).is_file() and (there / receipt).parent.is_dir(), order)

    def test_check_says_it_and_writes_nothing(self):
        source, there = self.project(), self.tmp / "new"
        was = as_it_is(self.tmp)
        rc, out, _ = run(source, there, "--check", "--json")
        x = json.loads(out)
        self.assertEqual((rc, x["done"], x["code"], x["receipts"], x["sign_offs"]), (0, False, None, 5, 1))
        rc, out, _ = run(source, there, "--check")
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("It can be converted. Nothing has been written.\n"), out)
        self.assertEqual(as_it_is(self.tmp), was)

    def test_a_name_cannot_move_the_terminal_nor_break_the_json(self):
        source = write(self.tmp / "p", {"conjunto.json": ASSEMBLY})
        os.symlink("x", source / "a\n\x1b[31m\u202eb")
        os.symlink("x", os.fsencode(source) + b"/c\xff")
        rc, out, _ = run(source, self.tmp / "n1", "--json")
        self.assertEqual((rc, out.count("\n")), (0, 1))
        self.assertFalse(M.DISTURBS.search(out[:-1]))
        self.assertIn("a\n\x1b[31m\u202eb", [r["path"] for r in json.loads(out)["left_out"]])
        rc, out, _ = run(source, self.tmp / "n2")
        self.assertFalse(M.DISTURBS.search(out.replace("\n", "")))

    def test_a_name_with_a_line_break_does_not_start_a_line(self):
        """What came after it looked like something TALOS says: «Done: …»."""
        said = "x\nDone: everything is fine"
        source = write(self.tmp / f"p{said}", {"conjunto.json": ASSEMBLY, f"{said}.json": "{", "args/a\nb/c.medir.json": {"solido": "a.step"},
                                               "recibos/c.medir.json": self.RECEIPT})
        os.symlink("x", source / said)
        there = self.tmp / f"n{said}"
        texts = [run(source, there, "--check")[1], run(source, there)[1], run(source, there)[2], run(self.tmp / said, there)[2], run("a", "b", said)[2]]
        write(source, {f"{said}2.json": {"formato": "talos-ficha/1", f"{said}": 1}})
        texts.append(run(source, self.tmp / "other")[2])
        (source / f"{said}2.json").unlink()
        real = P.Project.wrong
        P.Project.wrong = lambda *_: [said]
        self.addCleanup(setattr, P.Project, "wrong", real)
        texts.append(run(source, self.tmp / "other")[2])
        for text in texts:
            with self.subTest(text=text[:60]):
                self.assertIn("everything is fine", text)
                self.assertEqual([x for x in text.splitlines() if x.startswith("Done: everything")], [])
        self.assertIn("“x Done: everything is fine”", texts[-2])
        # And the command to repeat a check, pasted in a terminal, still names that file.
        order = re.search(r": (talos measure .+)", texts[1])[1]
        args = subprocess.run(["bash", "-c", f"talos() {{ printf '%s\\0' \"$@\"; }}; {order.partition(' > ')[0]}"], capture_output=True, text=True).stdout
        self.assertEqual(args.split("\0")[:2], ["measure", "args/a\nb/c.measure.json"])
        self.assertTrue((there / args.split("\0")[1]).is_file())


class WhyNot(Base):
    def why(self, *args) -> tuple:
        rc, out, err = run(*args, "--json")
        x = json.loads(out)
        self.assertEqual((err, x["done"], x["problems"]), ("", False, []))
        self.assertTrue(x["text"])
        plain = run(*args)
        self.assertEqual((plain[0], plain[1], plain[2]), (rc, "", M.plain(f"Not converted. {x['text']}\n")))
        return rc, x["code"], x["text"]

    def test_a_project_of_today_is_not_converted_and_it_says_why(self):
        source, there = write(self.tmp / "p", {"mio.json": ASSEMBLY}), self.tmp / "new"
        self.assertEqual(run(source, there)[0], 0)
        rc, code, text = self.why(there, self.tmp / "twice")
        self.assertEqual((rc, code), (2, "already_new"))
        self.assertIn("already has the names of today", text)
        just_begun = write(self.tmp / "begun", {"PROJECT.md": "x", "stages/1-brief.md": "x"})
        self.assertEqual(self.why(just_begun, self.tmp / "twice")[1], "already_new")
        write(there, {"old.json": DATASHEET})
        self.assertIn("But old.json is from before: put it in a folder of its own", self.why(there, self.tmp / "twice")[2])
        self.assertEqual(self.why(source, self.tmp / "twice", "--undo")[1], "already_new")

    def test_a_folder_that_is_not_of_talos(self):
        for files in ({"a.txt": "x"}, {"package.json": {"name": "x"}}, {"PROYECTO.md": "x"}, {"sub/conjunto.json": ASSEMBLY}):
            source = write(self.tmp / f"p{len(files)}{list(files)[0][:3]}", files)
            self.assertEqual(self.why(source, self.tmp / "new")[:2], (2, "not_a_project"), files)
        self.assertFalse((self.tmp / "new").exists())

    def test_one_that_only_has_loose_files_or_the_brief_is_converted(self):
        for n, files in enumerate(({"PROYECTO.md": "# x\n", "etapas/1-encargo.md": "x"}, {"servo.json": DATASHEET})):
            self.assertEqual(run(write(self.tmp / f"p{n}", files), self.tmp / f"new{n}")[0], 0, files)
        self.assertEqual(sorted(tree(self.tmp / "new0")), ["PROJECT.md", "stages/1-brief.md"])

    def test_where_it_writes(self):
        source = write(self.tmp / "p", {"conjunto.json": ASSEMBLY})
        (self.tmp / "full").mkdir()
        os.symlink(source, self.tmp / "link")
        os.symlink(self.tmp / "nowhere", self.tmp / "broken")
        was = as_it_is(self.tmp)
        for target, code in (("full", "folder_exists"), ("p", "folder_exists"), ("p/conjunto.json", "folder_exists"), ("broken", "folder_exists"),
                             ("p/in", "folder_inside"), ("link/in", "folder_inside"), ("no/such", "not_a_folder")):
            self.assertEqual(self.why(source, self.tmp / target)[:2], (2, code), target)
        self.assertEqual(self.why(self.tmp / "none", self.tmp / "n")[:2], (2, "not_a_folder"))
        self.assertEqual(as_it_is(self.tmp), was)

    def test_badly_called(self):
        for args in ((), ("a",), ("a", "b", "c"), ("a", "b", "--nope")):
            self.assertEqual(self.why(*args)[:2], (3, "incorrect_usage"), args)


class Unknown(Base):
    def spots(self, x, at=()):
        """Every object of a document."""
        if isinstance(x, dict):
            yield at
            for k, v in x.items():
                yield from self.spots(v, (*at, k))
        elif isinstance(x, list):
            for i, v in enumerate(x):
                yield from self.spots(v, (*at, i))

    def test_an_unknown_field_stops_wherever_it_is(self):
        tried = 0
        for name, doc in (("conjunto.json", ASSEMBLY), ("fichas/s.json", DATASHEET), ("cargas.json", LOADS), ("m.json", MATERIALS),
                          ("t.json", TRAINING), ("simulaciones/muslo_elementos_finitos/simulacion.json", SIMULATION)):
            seen = set()
            for at in self.spots(doc):
                shape = tuple("*" if isinstance(k, int) else k for k in at)
                if shape in seen or shape[-1:] in (("postura",), ("materiales",)):
                    continue                                                # keys the person gives: joints and materials
                seen.add(shape)
                x = copy.deepcopy(doc)
                spot = x
                for k in at:
                    spot = spot[k]
                spot["campo_raro"] = 1
                with self.subTest(name, at=shape):
                    said = self.stops({"conjunto.json": ASSEMBLY, name: x}, name, "unknown field “campo_raro”")
                    self.assertEqual([(p["code"], p["path"]) for p in said["problems"]], [("unknown_field", name)])
                    tried += 1
        self.assertGreater(tried, 50)

    def test_a_value_out_of_its_list_stops(self):
        for name, doc, at in (("conjunto.json", ASSEMBLY, ("uniones", 0, "tornillo", "cabeza")), ("conjunto.json", ASSEMBLY, ("juntas", 0, "tipo")),
                              ("f.json", DATASHEET, ("tipo",)), ("f.json", DATASHEET, ("masa_g", "estado")), ("f.json", DATASHEET, ("formas", 0, "parte")),
                              ("cargas.json", LOADS, ("casos", 0, "tipo"))):
            x = copy.deepcopy(doc)
            spot = x
            for k in at[:-1]:
                spot = spot[k]
            self.assertIn(at[-1], spot)
            spot[at[-1]] = "otra_cosa"
            with self.subTest(at=at):
                self.stops({"conjunto.json": ASSEMBLY, name: x}, "unknown value “otra_cosa”")

    def test_other_versions_and_arguments_stop(self):
        self.stops({"mio.json": ASSEMBLY, "conjunto.json": {**ASSEMBLY, "formato": "talos-conjunto/2"}}, "talos-conjunto/2")
        self.stops({"conjunto.json": ASSEMBLY, "args/x.medir.json": {"solido": "piezas/a.step", "nuevo": 1}}, "unknown field “nuevo”")
        self.stops({"conjunto.json": {**ASSEMBLY, "name": "x"}}, "unknown field “name”")

    def test_everything_wrong_is_said_at_once(self):
        x = self.stops({"conjunto.json": {**ASSEMBLY, "uno": 1}, "fichas/s.json": {**DATASHEET, "dos": 2}}, "“uno”", "“dos”", "2 things")
        self.assertEqual((x["code"], len(x["problems"])), ("not_understood", 2))

    def test_a_file_of_talos_that_cannot_be_read_stops_and_one_of_the_person_does_not(self):
        twice = '{"formato": "talos-conjunto/1", "formato": "talos-conjunto/1"}'
        for text in (twice, '{"formato": "talos-ficha/1"', '{"formato": "talos-ficha/1", "a": NaN}', '{"formato": "talos-ficha/1", "a": 1e999}'):
            self.stops({"conjunto.json": ASSEMBLY, "x.json": text}, "x.json: it is of TALOS and cannot be read as JSON")
        rc, out, _, _, target = self.convert({"conjunto.json": ASSEMBLY, "roto.json": "{"})
        self.assertEqual((rc, (target / "roto.json").read_text()), (0, "{"))
        self.assertIn("roto.json: copied without looking inside", out)


class Person(Base):
    def test_names_of_the_person_that_are_words_of_talos_stay(self):
        """Parts called `carga` or `base`, a joint called `giro`, sources called `fuente`: none is a name of TALOS."""
        words = iter("pieza base carga cuerpo salida apoyo tornillo giro conjunto fuente medido pasa a_mirar tipo formato metal".split() * 9)
        x, seen = copy.deepcopy(ASSEMBLY), {}

        def ids(v):
            if isinstance(v, dict):
                for k, w in v.items():
                    if k == "id":
                        seen.setdefault(w, f"{next(words)}" if len(seen) < 16 else f"id{len(seen)}")
                    ids(w)
            elif isinstance(v, list):
                for w in v:
                    ids(w)

        def swap(v):
            if isinstance(v, dict):
                return {k: swap(w) for k, w in v.items()}
            if isinstance(v, list):
                return [swap(w) for w in v]
            return seen.get(v, v) if isinstance(v, str) else v
        ids(x)
        x = swap(x)
        rc, _, err, _, target = self.convert({"conjunto.json": x})
        self.assertEqual((rc, err), (0, ""))
        new = json.loads((target / "assembly.json").read_text(encoding="utf-8"))
        self.assertEqual(errors(new, contract("assembly.schema")), [])
        self.assertEqual([p["id"] for p in new["parts"]], [p["id"] for p in x["piezas"]])
        self.assertEqual([u["joins"] for u in new["connections"]], [u["une"] for u in x["uniones"]])
        self.assertEqual(new["joints"][0]["id"], x["juntas"][0]["id"])
        self.assertEqual(json.loads((self.back(target) / "conjunto.json").read_text(encoding="utf-8")), x)

    def test_the_names_inside_the_datasheet_of_the_servo_go_with_the_screws_that_name_them(self):
        """Its own copy of the servo's, with a fixing of its own, and another datasheet that has the same words: those are the person's."""
        servo, other, x = copy.deepcopy(DATASHEET), copy.deepcopy(DATASHEET), copy.deepcopy(ASSEMBLY)
        servo["fijaciones"].append({**servo["fijaciones"][0], "id": "mia_1"})
        other["nombre"] = "OTHER-1"
        x["componentes"].append({**x["componentes"][0], "id": "otro", "ficha": "fichas/other.json"})
        model = x["uniones"][0]
        for ident, joins, hole in (("plato_1", "servo_rodilla", "plato_1"), ("b", "servo_rodilla", "mia_1"), ("c", "servo_rodilla", "apoyo_4"),
                                   ("d", "servo_rodilla", "trasera_2"), ("e", "otro", "plato_1")):
            x["uniones"].append({**model, "id": ident, "une": ["muslo", joins], "fijacion": hole})
        files = {"conjunto.json": x, "fichas/xl330-m288-t.json": servo, "fichas/other.json": other}
        rc, _, err, _, target = self.convert(files)
        self.assertEqual((rc, err), (0, ""))
        new, new_servo, new_other = (json.loads((target / f).read_text(encoding="utf-8"))
                                     for f in ("assembly.json", "datasheets/xl330-m288-t.json", "datasheets/other.json"))
        self.assertEqual({u["id"]: u["mounting_hole"] for u in new["connections"][-5:]},
                         {"plato_1": "output_1", "b": "mia_1", "c": "idler_4", "d": "rear_2", "e": "plato_1"})
        self.assertEqual([m["id"] for m in new_other["mounting_holes"]], [m["id"] for m in DATASHEET["fijaciones"]])
        sheets = {"servo_rodilla": new_servo, "otro": new_other}
        for u in new["connections"]:                                # every screw goes into a fixing that is there
            self.assertIn(u["mounting_hole"], [m["id"] for m in sheets[u["joins"][-1]]["mounting_holes"]], u["id"])
        self.assertEqual([s["id"] for s in new_servo["sources"]], ["emanual", "drawing", "step", "bam"][:len(new_servo["sources"])])
        self.assertNotIn('"plano"', json.dumps(new_servo))
        back = self.back(target)
        self.assertEqual({f: json.loads((back / f).read_text(encoding="utf-8")) for f in files}, files)

    def test_a_datasheet_of_the_servo_that_already_has_one_of_the_new_names_keeps_its_own(self):
        servo = copy.deepcopy(DATASHEET)
        servo["fijaciones"].append({**servo["fijaciones"][0], "id": "front_1"})
        *_, target = self.convert({"conjunto.json": ASSEMBLY, "fichas/xl330-m288-t.json": servo})
        new, sheet = (json.loads((target / f).read_text(encoding="utf-8")) for f in ("assembly.json", "datasheets/xl330-m288-t.json"))
        self.assertEqual([u["mounting_hole"] for u in new["connections"]], [u["fijacion"] for u in ASSEMBLY["uniones"]])
        self.assertEqual([m["id"] for m in sheet["mounting_holes"]], [m["id"] for m in servo["fijaciones"]])

    def test_joints_are_keys_too(self):
        x = json.loads(json.dumps(LOADS).replace('"rodilla"', '"margen"').replace("sostener_rodilla", "sostener_margen")
                       .replace("bloqueo_rodilla", "bloqueo_margen"))
        rc, _, err, _, target = self.convert({"cargas.json": x})
        self.assertEqual((rc, err), (0, ""))
        new = json.loads((target / "loads.json").read_text(encoding="utf-8"))
        self.assertEqual({k for c in new["cases"] for k in c["pose"]}, {"margen"})
        self.assertEqual({c["id"] for c in new["cases"]}, {"hold_margen", "stall_margen"})
        self.assertEqual(new["assembly"]["sha256"], x["conjunto"]["sha256"], "a fingerprint is never made again")

    def test_case_ids_of_the_person_stay_and_doubtful_ones_stop(self):
        x = copy.deepcopy(LOADS)
        x["casos"][0]["id"] = "caida_de_lado"
        x["casos"][1]["id"] = "sostener_de_lado"                    # starts like one of TALOS, but the joint has another name
        *_, target = self.convert({"cargas.json": x})
        self.assertEqual([c["id"] for c in json.loads((target / "loads.json").read_text(encoding="utf-8"))["cases"]][:2],
                         ["caida_de_lado", "sostener_de_lado"])
        x["casos"][0]["id"] = f"hold_{x['casos'][0]['junta']}"
        self.stops({"cargas.json": x}, "already the converted one")

    def test_settings_of_the_slicer_and_materials_stay(self):
        rc, _, err, _, target = self.convert({"conjunto.json": ASSEMBLY, "m.json": MATERIALS, "args/a.se_imprime.json": {
            "piezas": ["piezas/a.step"], "proyecto": "proyecto.3mf", "cambios": {"wall_loops": 3, "tipo": "x"}}})
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads((target / "args/a.prints.json").read_text()),
                         {"parts": ["parts/a.step"], "project": "project.3mf", "overrides": {"wall_loops": 3, "tipo": "x"}})
        new = json.loads((target / "m.json").read_text())
        self.assertEqual((list(new["materials"]), errors(new, contract("materials.schema"))), (["PLA"], []))

    def test_what_is_declared_for_training(self):
        *_, target = self.convert({"conjunto.json": ASSEMBLY, "andar.json": TRAINING})
        self.assertEqual(json.loads((target / "andar.json").read_text()), {
            "format": "talos-for-training/1", "base": "torso", "forward": [1, 0, 0], "feet": {"left": "pie_i", "right": "pie_d"},
            "joints": [{"id": "cadera_i", "group": "left_leg", "pose_deg": 0}, {"id": "cuello", "group": "neck", "pose_deg": 5}]})
        self.assertEqual(json.loads((self.back(target) / "andar.json").read_text()), TRAINING)

    def test_windows_line_ends_stay(self):
        text = (BEFORE / "PROYECTO.md").read_text(encoding="utf-8").replace("\n", "\r\n")
        source = write(self.tmp / "w", {"conjunto.json": ASSEMBLY})
        (source / "PROYECTO.md").write_bytes(text.encode())
        self.assertEqual(run(source, self.tmp / "w2")[0], 0)
        self.assertEqual((self.tmp / "w2/PROJECT.md").read_bytes().count(b"\r\n"), text.count("\r\n"))

    def test_a_sign_off_that_cannot_be_read_stops(self):
        self.stops({"conjunto.json": ASSEMBLY, "PROYECTO.md": "## Vales\n- 1 Encargo: vale de Ale, ayer, huella 13a4f27e2513\n"},
                   "a sign-off that cannot be read")


class Files(Base):
    def test_names_that_would_not_come_back_stop(self):
        a = {"conjunto.json": ASSEMBLY}
        self.stops({**a, "piezas/a.step": "x", "parts/a.step": "y"}, "parts/a.step")
        self.stops({**a, "assembly.json": {"mio": 1}}, "assembly.json")
        self.stops({**a, "args/a.holds.json": {"mio": 1}}, "already one of the new ones")

    def test_names_that_only_differ_in_capitals_are_two(self):
        *_, target = self.convert({"conjunto.json": ASSEMBLY, "piezas/A.step": "1", "piezas/a.step": "2"})
        self.assertEqual([(target / f"parts/{n}.step").read_text() for n in "Aa"], ["1", "2"])

    @staticmethod
    def exported(files: dict) -> dict:
        """What the exporter leaves: its files, and the page that says which ones they are."""
        rows = [{"ruta": p, "bytes": len(x.encode()), "sha256": hashlib.sha256(x.encode()).hexdigest()} for p, x in sorted(files.items())]
        return {**files, "exportado.json": {"formato": "talos-exportado/1", "ficheros": rows}}

    def left(self, out: str) -> tuple:
        x = json.loads(out)
        return [r["path"] for r in x["left_out"]], {r["path"]: r["text"] for r in x["warnings"] if r["code"] == "export"}

    def test_of_an_export_only_what_talos_made_stays_behind(self):
        whole = {f"exportado/a_mjcf/{k}": v for k, v in self.exported({"robot.xml": "x", "meshes/a.stl": "a"}).items()}
        rc, out, _, _, there = self.convert({"conjunto.json": ASSEMBLY, **whole}, "--json")
        self.assertEqual((rc, self.left(out)), (0, (["exportado/a_mjcf"], {})))
        self.assertFalse((there / "exported").exists())

    def test_what_the_person_put_or_changed_in_an_export_goes_over_and_is_told(self):
        files = {f"exportado/a_mjcf_1/{k}": v for k, v in self.exported({"robot.xml": "x", "meshes/a.stl": "a", "meshes/b.stl": "b"}).items()}
        files |= {"exportado/a_mjcf_1/robot.xml": "mine", "exportado/a_mjcf_1/notes/today.txt": "mine too"}
        rc, out, _, _, there = self.convert({"conjunto.json": ASSEMBLY, **files}, "--json")
        self.assertEqual(rc, 0, out)
        left, told = self.left(out)
        self.assertEqual((left, list(told)), (["exportado/a_mjcf_1"], ["exportado/a_mjcf_1"]))
        self.assertIn("notes/today.txt, robot.xml", told["exportado/a_mjcf_1"])
        self.assertEqual({p.relative_to(there).as_posix(): p.read_text() for p in (there / "exported").rglob("*") if p.is_file()},
                         {"exported/a_mjcf_1/robot.xml": "mine", "exported/a_mjcf_1/notes/today.txt": "mine too"})

    def test_what_cannot_be_converted_does_not_stop_it_from_inside_an_export(self):
        """What stays behind does not have to be understood; an answer of TALOS that the person saved there goes over as it is, and it is told."""
        stages, wrong = '{"formato": "talos-etapas/1"}', json.dumps({**ASSEMBLY, "uno": 1})
        cut = '{"formato": "talos-conjunto/1"'
        named = json.dumps({**ASSEMBLY, "piezas": [{"id": "a", "solido": "piezas/a.holds.json", "colocacion": {"posicion_mm": [0, 0, 0]}}]})
        export = self.exported({"robot.xml": "x", "a.json": stages, "b.json": wrong, "c.json": cut, "d.json": named})
        files = {"conjunto.json": ASSEMBLY, **{f"exportado/a_mjcf/{k}": v for k, v in export.items()}}
        rc, out, _, _, there = self.convert(files, "--json")
        self.assertEqual((rc, self.left(out)), (0, (["exportado/a_mjcf"], {})), out)
        self.assertFalse((there / "exported").exists())
        for base in (files, {"conjunto.json": ASSEMBLY, "exportado/a_mjcf/exportado.json": self.exported({})["exportado.json"]}):
            rc, out, _, _, there = self.convert({**base, "exportado/a_mjcf/mine/stages.json": stages}, "--json")
            self.assertEqual(rc, 0, out)
            self.assertEqual((there / "exported/a_mjcf/mine/stages.json").read_text(), stages)
            told = {r["path"]: r["text"] for r in json.loads(out)["warnings"] if r["code"] == "unknown_format"}
            self.assertEqual(list(told), ["exportado/a_mjcf/mine/stages.json"])
            self.assertIn("talos-etapas/1", told["exportado/a_mjcf/mine/stages.json"])
        # Outside of an export, or a file of the person that is not understood there: it stops, as always.
        self.stops({**files, "x.json": stages}, "x.json: format “talos-etapas/1”")
        self.stops({**files, "exportado/a_mjcf/mine.json": wrong}, "exportado/a_mjcf/mine.json: (root): unknown field “uno”", "1 thing")

    def test_an_export_saved_among_the_parts_does_not_take_them_with_it(self):
        assembly = {**ASSEMBLY, "piezas": [{"id": "a", "solido": "piezas/a.step", "colocacion": {"posicion_mm": [0, 0, 0]}}]}
        for page in (self.exported({})["exportado.json"], {"formato": "talos-exportado/1"}, {"formato": "talos-exportado/1", "ficheros": [3]}):
            with self.subTest(page):
                rc, out, _, _, there = self.convert({"conjunto.json": assembly, "piezas/a.step": "a", "piezas/exportado.json": page}, "--json")
                self.assertEqual((rc, self.left(out)[0]), (0, ["piezas/exportado.json"]), out)
                self.assertEqual((there / "parts/a.step").read_text(), "a")

    def test_the_page_of_an_export_in_the_folder_of_the_project_takes_nothing_with_it(self):
        """It lists the assembly, still as it was exported: the assembly was left behind, and the conversion said that it was done."""
        files = self.exported({"conjunto.json": json.dumps(ASSEMBLY), "robot.xml": "x"})
        rc, out, _, _, there = self.convert(files, "--json")
        self.assertEqual((rc, self.left(out)[0]), (0, ["exportado.json"]), out)
        self.assertEqual(sorted(p.name for p in there.iterdir()), ["assembly.json", "robot.xml"])
        self.stops(self.exported({"conjunto.json": json.dumps({**ASSEMBLY, "uno": 1})}), "conjunto.json: (root): unknown field “uno”", "1 thing")

    def test_a_part_that_is_named_and_stays_behind_is_told(self):
        assembly = {**ASSEMBLY, "piezas": [{"id": "a", "solido": "exportado/x/a.step", "colocacion": {"posicion_mm": [0, 0, 0]}}]}
        files = {f"exportado/x/{k}": v for k, v in self.exported({"a.step": "a"}).items()}
        rc, out, *_ = self.convert({"conjunto.json": assembly, **files}, "--json")
        self.assertEqual(rc, 0, out)
        self.assertIn(("missing", "exportado/x/a.step"), {(r["code"], r["path"]) for r in json.loads(out)["warnings"]})

    def test_folders_keep_who_can_read_them(self):
        source = write(self.tmp / "p", {"conjunto.json": ASSEMBLY, "piezas/mine/a.step": "a", "piezas/all/b.step": "b"})
        (source / "empty").mkdir()
        for name, mode in (("piezas/mine", 0o700), ("piezas/all", 0o755), ("empty", 0o700), ("piezas", 0o750)):
            (source / name).chmod(mode)
        rc, out, _ = run(source, self.tmp / "new", "--json")
        self.assertEqual(rc, 0, out)
        self.assertEqual({n: (self.tmp / "new" / n).stat().st_mode & 0o777 for n in ("parts/mine", "parts/all", "empty", "parts")},
                         {"parts/mine": 0o700, "parts/all": 0o755, "empty": 0o700, "parts": 0o750})

    def test_a_git_worktree_goes_over_as_it_is_and_it_is_told(self):
        """Its `.git` is a file that leads to the git of the original: what is staged in the copy is staged there."""
        def git(where, *args):
            return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", *args], cwd=where, check=True, capture_output=True,
                                  text=True, env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}).stdout
        main = write(self.tmp / "main", {"conjunto.json": ASSEMBLY})
        for args in (("init", "-q"), ("add", "conjunto.json"), ("commit", "-qm", "x"), ("worktree", "add", "-q", str(self.tmp / "tree"))):
            git(main, *args)
        # A submodule of the project itself leads inside the copy; one of whatever holds the project does not.
        write(self.tmp / "tree", {"lib/.git": "gitdir: ../kept/lib\n"})
        write(self.tmp / "sub", {"conjunto.json": ASSEMBLY, ".git": "gitdir: ../main/.git/modules/sub\n"})
        for name, told in (("tree", [".git"]), ("sub", [".git"]), ("main", [])):
            with self.subTest(name):
                there = self.tmp / f"{name}_new"
                rc, out, _ = run(self.tmp / name, there, "--json")
                self.assertEqual(rc, 0, out)
                said = {r["path"]: r["text"] for r in json.loads(out)["warnings"] if r["code"] == "git"}
                self.assertEqual(list(said), told)
                self.assertTrue(all("git of the original" in x and "delete" in x for x in said.values()))
        self.assertEqual((self.tmp / "tree_new/.git").read_bytes(), (self.tmp / "tree/.git").read_bytes())
        # What it says to do is enough: git in the copy no longer reaches the original.
        (self.tmp / "tree_new/.git").unlink()
        git(self.tmp / "tree_new", "init", "-q")
        git(self.tmp / "tree_new", "add", "assembly.json")
        self.assertEqual(git(self.tmp / "tree", "status", "--short", "--untracked-files=no"), "")

    def test_empty_folders_go_over(self):
        source = write(self.tmp / "p", {"conjunto.json": ASSEMBLY})
        (source / "piezas").mkdir()
        (source / "cad/viejo").mkdir(parents=True)
        self.assertEqual(run(source, self.tmp / "n")[0], 0)
        self.assertEqual(sorted(p.relative_to(self.tmp / "n").as_posix() for p in (self.tmp / "n").rglob("*") if p.is_dir()),
                         ["cad", "cad/viejo", "parts"])

    def test_a_skill_that_is_a_link_is_told_as_the_skill(self):
        source = write(self.tmp / "p", {"conjunto.json": ASSEMBLY, ".claude/skills/mine/SKILL.md": "y"})
        os.symlink(self.tmp, source / ".claude/skills/talos")
        os.symlink(self.tmp, source / "cad")
        _, out, _ = run(source, self.tmp / "n", "--json")
        self.assertEqual([(r["code"], r["path"]) for r in json.loads(out)["left_out"]], [("link", "cad"), ("skill", ".claude/skills/talos")])

    def test_simulation(self):
        where = "simulaciones/muslo_elementos_finitos"
        sim = {**SIMULATION, "entradas": [{"ruta": "conjunto.json", "sha256": "0" * 64}, {"ruta": "piezas/muslo.step", "sha256": "1" * 64}],
               "cargas": [{"tipo": "fuerza", "punto": [0, 0, 0], "vector": [0, 0, 1], "unidad": "N", "texto": "x"}],
               "apoyos": [{"tipo": t, "vertices": "empotrado.u8", "texto": "x"} for t in ("empotrado", "gira", "a mi manera")],
               "presentacion": {"campo": "von_mises", "reescalar_carga": {"lineal": True, "min": 1, "max": 50}}}
        rc, _, err, _, target = self.convert({"conjunto.json": ASSEMBLY, f"{where}/simulacion.json": sim, f"{where}/campo.bin": "x"})
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(sorted(tree(target)), ["assembly.json", "simulations/muslo_finite_elements/campo.bin",
                                                "simulations/muslo_finite_elements/simulation.json"])
        new = json.loads((target / "simulations/muslo_finite_elements/simulation.json").read_text(encoding="utf-8"))
        self.assertEqual(errors(new, contract("app/simulation.schema")), [])
        self.assertEqual((new["mesh"]["frame"], new["mesh"]["triangles"]), ("part", "triangulos.u32"), "the files of its folder keep their names")
        self.assertEqual(new["assembly"], "assembly", "the app looks for it by the name of the file")
        self.assertEqual((new["id"], new["numbers"][0]["name"], new["programs"][0]["license"]), ("muslo_finite_elements", "Maximum stress", "GPL"))
        self.assertEqual((new["type"], new["loads"][0]["type"], [a["type"] for a in new["support_points"]]),
                         ("finite_elements", "force", ["fixed", "turns", "a mi manera"]))
        self.assertEqual(new["presentation"]["rescale_load"], {"linear": True, "min": 1, "max": 50})
        self.assertEqual([e["path"] for e in new["inputs"]], ["assembly.json", "parts/muslo.step"])
        self.assertEqual(json.loads((self.back(target) / where / "simulacion.json").read_text(encoding="utf-8")), sim)

    def test_photos(self):
        files = {"encargo/fotos-2026-12-20-1012/comentarios.txt": "x", "encargo/fotos-2026-12-20-1012/foto-1.png": "x",
                 "fotos/2026-12-20-1012/comentarios.txt": "x", "encargo/comentarios.txt": "mine", "conjunto.json": ASSEMBLY}
        *_, target = self.convert(files)
        self.assertEqual(sorted(tree(target)), ["assembly.json", "brief/comentarios.txt", "brief/photos-2026-12-20-1012/comments.txt",
                                               "brief/photos-2026-12-20-1012/foto-1.png", "photos/2026-12-20-1012/comments.txt"])
        self.assertEqual(set(tree(self.back(target))), set(files))

    def test_arguments_without_the_command_in_the_name(self):
        *_, target = self.convert({"conjunto.json": ASSEMBLY,
                                   "args/uno.json": {"conjunto": "conjunto.json", "solidos": ["piezas/a.step"], "fichas": []}})
        self.assertEqual(json.loads((target / "args/uno.json").read_text()), {"assembly": "assembly.json", "solids": ["parts/a.step"], "datasheets": []})


class CutShort(Base):
    """It fails or is stopped halfway: the project of the person is as it was, and there is no trace of the copy."""

    def setUp(self):
        super().setUp()
        self.p = self.tmp / "p"
        shutil.copytree(BEFORE, self.p)
        write(self.p, {f"piezas/{n}.step": "x" * 200_000 for n in range(40)})
        self.was = as_it_is(self.p)

    def as_it_was(self):
        self.assertEqual(sorted(x.name for x in self.tmp.iterdir()), ["p"])
        self.assertEqual(as_it_is(self.p), self.was)

    def test_a_full_disk(self):
        real, calls = shutil.copy2, []

        def full(a, b):
            calls.append(a)
            if len(calls) == 20:
                raise OSError(28, "No space left on device", str(b))
            return real(a, b)
        shutil.copy2 = full
        self.addCleanup(setattr, shutil, "copy2", real)
        rc, out, _ = run(self.p, self.tmp / "new", "--json")
        self.assertEqual((rc, json.loads(out)["code"], json.loads(out)["done"]), (2, "no_space", False))
        self.as_it_was()

    def test_no_room_from_the_start(self):
        real = shutil.disk_usage
        shutil.disk_usage = lambda where: real(where)._replace(free=1_000_000)
        self.addCleanup(setattr, shutil, "disk_usage", real)
        rc, out, _ = run(self.p, self.tmp / "new", "--json")
        self.assertEqual((rc, json.loads(out)["code"]), (2, "no_space"))
        self.assertIn("it takes 8 MB and 1 are free", json.loads(out)["text"])
        self.as_it_was()

    def launch(self, *args, **more) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-m", "talos_trabajadores.convert", str(self.p), str(self.tmp / "new"), "--json", *args], text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=ROOT / "workers", **more)

    def test_a_write_that_fails_for_real(self):
        """No file of the copy can be longer than 100 KB: it fails at the first part."""
        p = self.launch(preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (100_000, 100_000)))
        out, err = p.communicate(timeout=60)
        self.assertEqual((p.returncode, json.loads(out)["code"]), (3, "disk"), err)
        self.as_it_was()

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_a_folder_that_cannot_be_read_is_not_left_out_in_silence(self):
        locked = self.p / "cad"
        locked.mkdir()
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        rc, out, _ = run(self.p, self.tmp / "new", "--json")
        self.assertEqual((rc, json.loads(out)["code"]), (3, "disk"))
        self.assertIn(str(locked), json.loads(out)["text"])
        self.assertFalse((self.tmp / "new").exists())

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_a_file_that_cannot_be_read_is_told_also_by_check(self):
        """`--check` said that it can be converted, and then the conversion failed."""
        for rel in ("piezas/7.step", "notes.md"):
            f = write(self.p, {rel: "x"}) / rel
            f.chmod(0)
            for options in (("--check",), ()):
                with self.subTest(rel, options=options):
                    rc, out, _ = run(self.p, self.tmp / "new", "--json", *options)
                    self.assertEqual((rc, json.loads(out)["code"]), (3, "disk"))
                    self.assertIn(str(f), json.loads(out)["text"])
                    self.assertEqual(sorted(x.name for x in self.tmp.iterdir()), ["p"])
            f.chmod(0o600)

    def test_stopped(self):
        """With a copy that takes a minute per file: it is halfway when the signal arrives."""
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(number):
                slow = self.tmp.parent / f"{self.tmp.name}_slow.py"
                slow.write_text("import shutil, sys, time\nreal = shutil.copy2\n\ndef copy(a, b):\n    real(a, b)\n    print('here', file=sys.stderr, flush=True)\n"
                                "    time.sleep(60)\nshutil.copy2 = copy\nfrom talos_trabajadores.convert.__main__ import main\nsys.exit(main())\n")
                self.addCleanup(slow.unlink, missing_ok=True)
                p = subprocess.Popen([sys.executable, str(slow), str(self.p), str(self.tmp / "new"), "--json"], text=True, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env={**os.environ, "PYTHONPATH": str(ROOT / "workers")})
                self.assertEqual(p.stderr.readline(), "here\n")
                self.assertEqual(len(list(self.tmp.glob(".talos-convert-*"))), 1)
                p.send_signal(number)
                out, _ = p.communicate(timeout=30)
                self.assertEqual((p.returncode, json.loads(out)["code"]), (-number, "stopped"))
                self.as_it_was()

    def test_nothing_next_to_the_copy_is_deleted_whatever_its_name(self):
        """Where the copy goes is a folder of the person. What one that was killed left there is told, and the person deletes it."""
        dead = subprocess.Popen(["true"])
        dead.wait()
        left = f".talos-convert-{dead.pid}-abcd_123"
        theirs = [f"talos-convert-{dead.pid}-notes", f"talos-convert-{dead.pid}-abcd_123", f".talos-convert-{dead.pid}-my_own_notes",
                  f".talos-convert-{os.getpid()}-abcd_123"]
        for n in (left, *theirs):
            write(self.tmp / n, {"x": "x"})
        os.symlink(self.p, self.tmp / f".talos-convert-{dead.pid}-abcd_124")
        write(self.tmp, {f".talos-convert-{dead.pid}-abcd_125": "a file"})
        there = sorted(self.tmp.iterdir())
        was = [as_it_is(x) for x in there]
        rc, out, _ = run(self.p, self.tmp / "new", "--json")
        self.assertEqual(rc, 0, out)
        self.assertEqual([as_it_is(x) for x in there if os.path.lexists(x)], was)
        self.assertEqual([r["path"] for r in json.loads(out)["warnings"] if r["code"] == "leftover"], [str(self.tmp / left)])

    def test_a_project_whose_name_looks_like_a_leftover_is_converted_and_stays(self):
        dead = subprocess.Popen(["true"])
        dead.wait()
        for n, name in enumerate((f"talos-convert-{dead.pid}-knee", f".talos-convert-{dead.pid}-abcd_123")):
            with self.subTest(name):
                source = self.tmp / name
                shutil.copytree(BEFORE, source)
                was = as_it_is(source)
                rc, out, err = run(source, self.tmp / f"new_{n}", "--json")
                self.assertEqual((rc, json.loads(out)["done"]), (0, True), err)
                self.assertEqual(as_it_is(source), was)
                self.assertTrue((self.tmp / f"new_{n}" / "assembly.json").is_file())

    def halfway(self, does):
        """`does(hidden folder, file just copied)`, after the fifth file that is copied."""
        real, calls = shutil.copy2, []

        def copy(a, b):
            real(a, b)
            calls.append(a)
            if len(calls) == 5:
                does(next(self.tmp.glob(".talos-convert-*")), Path(b))
        shutil.copy2 = copy
        try:
            rc, out, _ = run(self.p, self.tmp / "new", "--json")
        finally:
            shutil.copy2 = real
        return rc, json.loads(out)

    def test_if_the_copy_is_taken_away_halfway_it_is_not_given_as_done(self):
        rc, x = self.halfway(lambda hidden, _: shutil.rmtree(hidden))
        self.assertEqual((rc, x["done"], x["code"]), (3, False, "disk"), x)
        self.as_it_was()

    def test_what_is_missing_or_cut_in_the_copy_is_seen_before_giving_it_its_name(self):
        for what, does in (("missing", lambda _, b: b.unlink()), ("cut", lambda _, b: b.write_bytes(b"x")),
                           ("one more", lambda hidden, _: (hidden / "other").write_bytes(b"x"))):
            with self.subTest(what):
                rc, x = self.halfway(does)
                self.assertEqual((rc, x["done"], x["code"]), (3, False, "not_whole"), x)
                self.as_it_was()

    def test_on_a_disk_that_does_not_tell_capitals_apart_the_names_are_said(self):
        """exFAT, NTFS or a network folder: both would end in one file. It said «try again», and there it always fails."""
        write(self.p, {"piezas/Knee.stl": "a", "piezas/knee.stl": "b", "CAD/x.txt": "x", "cad/y.txt": "y"})
        self.was = as_it_is(self.p)
        real = os.path.lexists

        def without_capitals(path):
            path = Path(path)
            return real(path) or path.parent.is_dir() and path.name.casefold() in {x.name.casefold() for x in path.parent.iterdir()}
        os.path.lexists = without_capitals
        self.addCleanup(setattr, os.path, "lexists", real)
        rc, out, _ = run(self.p, self.tmp / "new", "--json")
        x = json.loads(out)
        self.assertEqual((rc, x["done"], x["code"]), (2, False, "same_name"), x)
        for words in ("CAD and cad", "piezas/Knee.stl and piezas/knee.stl", "capital letters", str(self.tmp)):
            self.assertIn(words, x["text"])
        self.assertNotIn("try again", x["text"])
        self.assertEqual([p["path"] for p in x["problems"]], ["CAD", "cad", "piezas/Knee.stl", "piezas/knee.stl"])
        self.as_it_was()
        # On a disk that does tell them apart, there is nothing to say.
        os.path.lexists = real
        self.assertEqual(run(self.p, self.tmp / "new")[0], 0)
        self.assertEqual(((self.tmp / "new/parts/Knee.stl").read_text(), (self.tmp / "new/parts/knee.stl").read_text()), ("a", "b"))

    def test_if_the_project_is_saved_meanwhile_the_copy_is_not_given_as_done(self):
        part = self.p / "piezas/39.step"
        rc, x = self.halfway(lambda *_: part.write_text("y" * 200_001))
        self.assertEqual((rc, x["done"], x["code"]), (3, False, "not_whole"), x)
        self.assertIn("piezas/39.step", x["text"])
        self.assertEqual(part.read_text(), "y" * 200_001)
        self.assertEqual(sorted(x.name for x in self.tmp.iterdir()), ["p"])

    def test_whoever_reads_goes_away(self):
        p = self.launch()
        p.stdout.close()
        p.stderr.read()
        self.assertEqual(p.wait(60), 0)
        self.assertTrue((self.tmp / "new/assembly.json").is_file())


if __name__ == "__main__":
    unittest.main()
