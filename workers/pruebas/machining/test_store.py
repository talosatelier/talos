"""What is left in the project: whole, in one go, and without losing what the person wrote in it."""
import hashlib
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from talos_trabajadores.comun import demostracion as D
from talos_trabajadores.machining import store

from .test_sheet import plan as whole_plan

FILES = {"part.stl": b"", "gcode/01_s1_flat-6.nc": b"G21\nM30\n", "gcode/by_operation/s1-face-1.nc": b"G21\n", "tools.csv": b"id\n"}


def plan(**ref) -> dict:
    p = whole_plan()
    del p["id"], p["made_at"]
    p["request"]["part"].update(ref)
    return p


class Store(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name).resolve()
        self.all = self.project / "machining"
        still = mock.patch.object(D, "ya_no_se_para")               # it would leave the test runner deaf to Ctrl-C
        still.start()
        self.addCleanup(still.stop)

    def save(self, p=None, files=FILES):
        return store.save(p or plan(), files, self.project)

    def test_everything_is_there_with_its_id_and_its_date(self):
        said = self.save()
        self.assertEqual(said, {"id": "servo_plate-al6061", "set_aside": None})
        folder = self.all / said["id"]
        self.assertEqual({f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()},
                         {*FILES, "plan.json", "machining.json", "sheet.en.html", "sheet.es.html"})
        p = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(p["id"], said["id"])
        self.assertRegex(p["made_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertIn(said["id"], (folder / "sheet.es.html").read_text(encoding="utf-8"))
        self.assertEqual([x.name for x in self.all.iterdir()], [said["id"]], "nothing half done beside it")
        self.assertTrue(store.untouched(folder))

    def test_made_again_it_takes_its_place(self):
        self.save()
        said = self.save(files={**FILES, "tools.csv": b"other\n"})
        self.assertEqual(said, {"id": "servo_plate-al6061", "set_aside": None})
        self.assertEqual((self.all / said["id"] / "tools.csv").read_bytes(), b"other\n")
        self.assertEqual(len(list(self.all.iterdir())), 1)

    def test_what_the_person_touched_is_set_aside_whole(self):
        ways = {"changed": lambda f: (f / "gcode/01_s1_flat-6.nc").write_text("G21\n(mine)\nM30\n"),
                "added": lambda f: (f / "notes.txt").write_text("x"),
                "removed": lambda f: (f / "tools.csv").unlink(), "a link": lambda f: (f / "x").symlink_to("/etc/hostname"),
                "an empty folder": lambda f: (f / "photos").mkdir()}
        for n, (name, touch) in enumerate(ways.items(), 1):
            with self.subTest(name):
                self.save()
                folder = self.all / "servo_plate-al6061"
                touch(folder)
                was = sorted(x.relative_to(folder).as_posix() for x in folder.rglob("*"))
                said = self.save()
                self.assertEqual(said, {"id": "servo_plate-al6061", "set_aside": f"servo_plate-al6061_{n}"})
                aside = self.all / said["set_aside"]
                self.assertEqual(sorted(x.relative_to(aside).as_posix() for x in aside.rglob("*")), was)
                self.assertTrue(store.untouched(folder))

    def printed(self, data=b"%PDF", said=None):
        folder = self.all / "servo_plate-al6061"
        (folder / "sheet.es.pdf").write_bytes(data)
        if said is not None:
            (folder / "printed.json").write_text(json.dumps({"sheet.es.pdf": hashlib.sha256(said).hexdigest()}))

    def test_a_sheet_the_app_printed_is_not_a_change(self):
        self.save()
        self.printed(said=b"%PDF")
        self.assertIsNone(self.save()["set_aside"])

    def test_a_printed_sheet_somebody_wrote_on_is_kept(self):
        for name, said in (("written on", b"%PDF before"), ("nobody knows whose", None)):
            with self.subTest(name):
                self.save()
                self.printed(b"%PDF with my measures", said)
                aside = self.save()["set_aside"]
                self.assertEqual((self.all / aside / "sheet.es.pdf").read_bytes(), b"%PDF with my measures")
        for text in ("", "[]", '{"sheet.es.pdf": 3}', '{"notes.txt": "x"}'):
            with self.subTest(text):
                self.save()
                self.printed()
                (self.all / "servo_plate-al6061/printed.json").write_text(text)
                self.assertIsNotNone(self.save()["set_aside"])

    def test_a_change_saved_while_it_is_being_replaced_is_kept(self):
        for exchange in (D.cambiar, lambda a, b: False):
            with self.subTest(exchange=exchange):
                self.save()
                gcode, looked = self.all / "servo_plate-al6061/gcode/01_s1_flat-6.nc", store.untouched

                def and_then_the_person_saves(folder, first=[True]):
                    good = looked(folder)
                    if first.pop() if first else False:
                        gcode.write_text("mine")
                    return good
                and_then_the_person_saves.__defaults__[0][:] = [True]
                with mock.patch.object(store, "untouched", and_then_the_person_saves), mock.patch.object(D, "cambiar", exchange):
                    aside = self.save()["set_aside"]
                self.assertIsNotNone(aside)
                self.assertEqual((self.all / aside / "gcode/01_s1_flat-6.nc").read_text(), "mine")
                self.assertTrue(store.untouched(self.all / "servo_plate-al6061"))

    def test_another_part_material_controller_or_measure_is_another_plan(self):
        ids = [self.save()["id"]]
        ids.append(self.save(plan(params={"thickness": 5.0}))["id"])
        other = plan()
        other["request"]["machine"]["controller"] = "linuxcnc"
        ids.append(self.save(other)["id"])
        self.assertEqual(ids, ["servo_plate-al6061", "servo_plate-al6061-2", "servo_plate-al6061-3"])
        self.assertEqual(self.save(plan(params={"thickness": 5.0}))["id"], ids[1], "and made again, each its own")

    def test_what_is_not_ours_is_never_written_over(self):
        def seen(place):
            return os.readlink(place) if place.is_symlink() else sorted(os.listdir(place)) if place.is_dir() else place.read_text()
        for name, make in {"a folder": lambda f: (f.mkdir(), (f / "mine").write_text("x")), "a file": lambda f: f.write_text("x"),
                           "a link": lambda f: f.symlink_to("/tmp")}.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as project:
                place = Path(project, "machining/servo_plate-al6061")
                place.parent.mkdir()
                make(place)
                was = seen(place)
                self.assertEqual(store.save(plan(), FILES, project)["id"], "servo_plate-al6061-2")
                self.assertEqual(was, seen(place))

    def test_the_id_is_one_the_app_takes(self):
        for name in ("Pieza Ñandú (v2).step", "../../x", "ñ", "UPPER", "a" * 200, "-_-", "日本", "preview", "imported"):
            for source in ("imported", "assembly"):
                with self.subTest(name, source=source):
                    p = plan(source=source, id=name)
                    ident = self.save(p)["id"]
                    self.assertRegex(ident, r"^[a-z0-9][a-z0-9_-]{0,55}$")
                    self.assertNotIn(ident, ("preview", "imported"))
                    self.assertTrue((self.all / ident / "plan.json").is_file())

    def test_two_at_once_do_not_take_the_same_name(self):
        said = []
        each = [threading.Thread(target=lambda k=k: said.append(self.save(plan(params={"thickness": float(k)}))["id"])) for k in range(6)]
        [t.start() for t in each]
        [t.join() for t in each]
        self.assertEqual(len(set(said)), 6)
        for ident in said:
            self.assertTrue(store.untouched(self.all / ident))

    def test_a_failure_leaves_the_one_before_and_nothing_half_done(self):
        self.save()
        with mock.patch.object(store.sheet, "html", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.save()
        self.assertEqual([x.name for x in self.all.iterdir()], ["servo_plate-al6061"])
        self.assertTrue(store.untouched(self.all / "servo_plate-al6061"))
        with self.assertRaises(ValueError):
            self.save({**plan(), "notices": [float("nan")]})
        self.assertEqual([x.name for x in self.all.iterdir()], ["servo_plate-al6061"])

    def test_no_file_goes_out_of_its_folder(self):
        for name in ("../x", "/tmp/x", "a/../../x", "plan.json", "machining.json", "a//b", "./x"):
            with self.subTest(name), self.assertRaises(ValueError):
                self.save(files={name: b""})
        self.assertFalse(self.all.exists())

    def test_the_folder_of_plans_that_is_a_link_is_not_followed(self):
        with tempfile.TemporaryDirectory() as out:
            self.all.symlink_to(out)
            with self.assertRaises(D.Fallo) as e:
                self.save()
            self.assertEqual((e.exception.codigo, os.listdir(out)), ("bad_folder", []))

    def test_a_machining_json_somebody_wrote_does_not_break_it(self):
        for text in ("", "[]", "{", '{"format": "talos-machining-files/1", "of": 3}', "[" * 5000):
            with self.subTest(text[:20]):
                self.save()
                (self.all / "servo_plate-al6061" / store.NAME).write_text(text)
                self.assertTrue(re.fullmatch(r"servo_plate-al6061-\d+", self.save()["id"]))


if __name__ == "__main__":
    unittest.main()
