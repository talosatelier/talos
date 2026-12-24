"""`medir` con la pieza en STL (decisión 3 del encargo F2b): volumen, caja, centro e inercia exactos del poliedro, la
malla con huella es el propio fichero, la masa del recibo de `se_imprime` de ese mismo STL casado por huella, los
rechazos con los códigos del STEP y su motivo, la lectura hostil por la operación entera y que no importa OCCT."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
import unittest

import cadquery as cq
import numpy as np

from malla import _comun as MC
from talos_trabajadores.medir import PeticionMal

from . import _comun as C

RECHAZOS = {"unreadable_solid", "solid_not_closed", "several_solids"}


def huella(camino) -> str:
    return hashlib.sha256(camino.read_bytes()).hexdigest()


class ConMalla(C.ConCarpeta):
    def stl(self, v, f, nombre: str = "pieza.stl", ascii_: bool = False) -> str:
        destino = self.lanzar / nombre
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(MC.stl_ascii(v, f) if ascii_ else MC.stl_binario(v, f))
        return nombre


class Medidas(ConMalla):
    def test_caja_girada_en_stl_da_la_formula_y_dice_que_es_una_malla(self):
        a, b, c = 30.0, 20.0, 10.0
        v, f = MC.mover(*MC.caja(-a / 2, -b / 2, 0, a / 2, b / 2, c), (40, 30, 0), (0, 0, 1), 30)
        rec, _, salida = self.correr([("solid", self.stl(v, f))])
        self.assertEqual((rec["verdict"], rec["code"]), ("to_review", "measured_without_mass"))
        self.assertEqual(rec["message"], "Measured: 6000 mm³. No mass: the slicing of the mesh is missing.")
        d = rec["data"]
        self.assertEqual(d["solid"], {"solids": 1, "faces": 12, "closed": True, "geometry": "mesh",
                                       "triangles": 12, "format": "binary", "shells": 1})
        self.assertAlmostEqual(d["volume_mm3"], 6000.0, places=4)       # vértices girados, redondeados a float32
        np.testing.assert_allclose(d["center_mm"], [40, 30, 5], atol=1e-5)
        r = np.array([[math.cos(math.pi / 6), -math.sin(math.pi / 6), 0],
                      [math.sin(math.pi / 6), math.cos(math.pi / 6), 0], [0, 0, 1]])
        esperado = r @ np.diag([b * b + c * c, a * a + c * c, a * a + b * b]) @ r.T / 12
        np.testing.assert_allclose(d["inertia_per_mass_mm2"], esperado, atol=2e-4)
        self.assertEqual(d["mesh"], {"path": "pieza.stl", "sha256": huella(self.lanzar / "pieza.stl"),
                                      "triangles": 12, "tolerance_mm": None, "generated": False, "closed": True,
                                      "check": None, "is_the_part": True})
        self.assertFalse((salida / "mesh").exists())          # no saca otra malla: la pieza ya lo es
        self.assertEqual(rec["thresholds"], {})
        nombres = [h["name"] for h in rec["tools"]]
        self.assertNotIn("cadquery", nombres)
        self.assertNotIn("OCP", nombres)
        self.assertIn("scipy", nombres)
        self.assertIn("STL mesh", rec["scope"]["measured_on"])
        self.assertTrue(any("does not cut through itself" in x for x in rec["scope"]["does_not_cover"]))

    def test_ascii_mide_lo_mismo_que_binario(self):
        v, f = MC.esfera((0, 0, 5), 5.0, 3)
        b = self.correr([("solid", self.stl(v, f))], nombre="b")[0]
        a = self.correr([("solid", self.stl(v, f, "texto.stl", ascii_=True))], nombre="a")[0]
        for k in ("volume_mm3", "box_mm", "center_mm", "inertia_per_mass_mm2"):
            self.assertEqual(a["data"][k], b["data"][k], k)
        self.assertEqual(a["data"]["solid"]["format"], "ascii")

    def test_mismo_solido_en_step_y_en_stl_fino(self):
        """La L de las probetas en STEP y en el STL que saca CadQuery de ella: las caras planas no tienen error de
        cuerda, así que todo coincide al micrómetro."""
        step = self.solido(C.ele())
        stl = self.malla(C.ele(), "ele.stl")
        s = self.correr([("solid", step)], nombre="step")[0]["data"]
        m = self.correr([("solid", stl)], nombre="stl")[0]["data"]
        self.assertAlmostEqual(m["volume_mm3"], s["volume_mm3"], places=4)
        np.testing.assert_allclose(m["center_mm"], s["center_mm"], atol=1e-5)
        np.testing.assert_allclose(m["inertia_per_mass_mm2"], s["inertia_per_mass_mm2"], atol=1e-4)
        np.testing.assert_allclose(m["box_mm"]["min"], s["box_mm"]["min"], atol=1e-5)

    def test_caja_con_agujero_en_stl_fino_con_su_error_de_cuerda(self):
        """La caja de 30 × 20 × 10 con un agujero de Ø6 (F2a §1): 5 717,2567 mm³ exactos. El STL de 0,01 mm de
        tolerancia tiene el agujero poligonal inscrito, así que mide más; la diferencia no pasa del área × 0,01."""
        forma = cq.Workplane("XY").box(30, 20, 10, centered=(True, True, False)).faces(">Z").workplane().hole(6).val()
        exacto = 6000 - math.pi * 9 * 10
        s = self.correr([("solid", self.solido(forma))], nombre="step")[0]["data"]
        m = self.correr([("solid", self.malla(forma, "caja.stl", 0.01))], nombre="stl")[0]["data"]
        self.assertAlmostEqual(s["volume_mm3"], exacto, places=3)
        self.assertGreater(m["volume_mm3"], exacto)
        area = 2 * (600 + 200 + 300) - 2 * math.pi * 9 + 2 * math.pi * 3 * 10
        self.assertLess(m["volume_mm3"] - exacto, area * 0.01)


class Masa(ConMalla):
    def test_con_el_recibo_de_se_imprime_de_este_stl_da_la_masa(self):
        v, f = MC.caja(-10, -10, 0, 10, 10, 20)
        pieza = self.stl(v, f)
        rec = self.correr([("solid", pieza), ("print_receipt", self.impresion(pieza, gramos=9.5))])[0]
        self.assertEqual((rec["verdict"], rec["code"]), ("passes", "measured"))
        self.assertEqual(rec["data"]["mass"]["value_g"], 9.5)
        self.assertIn("solid_mass_tolerance", rec["thresholds"])
        self.assertIn("that mesh", rec["scope"]["measured_on"])

    def test_el_recibo_de_otro_stl_no_vale(self):
        pieza = self.stl(*MC.caja(-10, -10, 0, 10, 10, 20))
        otra = self.stl(*MC.caja(-10, -10, 0, 10, 10, 21), "otra.stl")
        rec = self.correr([("solid", pieza), ("print_receipt", self.impresion(otra))])[0]
        self.assertEqual(rec["code"], "print_receipt_of_another_mesh")
        self.assertIn(huella(self.lanzar / "otra.stl"), rec["message"])

    def test_dar_la_misma_malla_vale_y_otra_no(self):
        pieza = self.stl(*MC.caja(-10, -10, 0, 10, 10, 20))
        copia = self.stl(*MC.caja(-10, -10, 0, 10, 10, 20), "meshes/copia.stl")
        rec = self.correr([("solid", pieza), ("mesh", copia)], nombre="igual")[0]
        self.assertEqual(rec["code"], "measured_without_mass")
        otra = self.stl(*MC.caja(-10, -10, 0, 10, 10, 21), "meshes/otra.stl")
        rec = self.correr([("solid", pieza), ("mesh", otra)], nombre="otra")[0]
        self.assertEqual(rec["code"], "mesh_of_another_solid")
        self.assertIn("with a part given as an STL, the mesh is the part", rec["message"])

    def test_la_tolerancia_de_la_malla_no_se_pide_con_un_stl(self):
        pieza = self.stl(*MC.caja(-10, -10, 0, 10, 10, 20))
        with self.assertRaises(PeticionMal):
            self.correr([("solid", pieza)], {"mesh_tolerance_mm": 0.01})


class Rechazos(ConMalla):
    def test_abierta_dos_cuerpos_y_al_reves_con_los_codigos_del_step(self):
        v, f = MC.caja(0, 0, 0, 10, 10, 10)
        rec = self.correr([("solid", self.stl(v, f[1:], "abierta.stl"))], nombre="abierta")[0]
        self.assertEqual(rec["code"], "solid_not_closed")
        self.assertTrue(rec["message"].startswith("The STL does not have a closed solid: 3 edges with only one triangle"))
        rec = self.correr([("solid", self.stl(*MC.juntar((v, f), MC.caja(20, 0, 0, 21, 1, 1)), "dos.stl"))],
                          nombre="dos")[0]
        self.assertEqual((rec["code"], rec["message"]), ("several_solids", "The STL has 2 solids and a part is "
                                                                             "just one."))
        rec = self.correr([("solid", self.stl(*MC.al_reves(v, f), "reves.stl"))], nombre="reves")[0]
        self.assertEqual(rec["code"], "solid_not_closed")
        self.assertIn("inwards", rec["message"])
        rec = self.correr([("solid", self.stl(v, f[:0], "vacio.stl"))], nombre="vacio")[0]
        self.assertEqual(rec["code"], "unreadable_solid")

    def test_obj_y_3mf_siguen_sin_admitirse(self):
        for nombre in ("pieza.obj", "pieza.3mf"):
            (self.lanzar / nombre).write_bytes(MC.stl_binario(*MC.caja(0, 0, 0, 1, 1, 1)))
            rec = self.correr([("solid", nombre)], nombre=nombre)[0]
            self.assertEqual((rec["code"], rec["message"]), ("unsupported_format", f"{nombre} is neither a STEP "
                                                                             "nor an STL."))

    def test_un_stl_rechazado_no_pide_un_step_y_uno_con_extension_de_step_dice_que_es_un_stl(self):
        # revisión F2b-R, M4: un STL binario llamado .step decía «no es un STEP ni un STL» (sí es un STL), y el
        # «qué sí funcionaría» de unreadable_solid y de several_solids pedía un STEP también para un STL
        v, f = MC.caja(0, 0, 0, 10, 10, 10)
        for nombre, ascii_ in (("binario.step", False), ("ascii.STP", True)):
            with self.subTest(fichero=nombre):
                rec = self.correr([("solid", self.stl(v, f, nombre, ascii_))], nombre=nombre)[0]
                self.assertEqual((rec["code"], rec["message"]),
                                 ("unreadable_solid", "The solid cannot be read: it is an STL with a STEP extension."))
                self.assertIn("STL", rec["what_would_work"])
        rec = self.correr([("solid", self.stl(*MC.juntar((v, f), MC.caja(20, 0, 0, 21, 1, 1)), "dos.stl"))],
                          nombre="dos")[0]
        self.assertEqual(rec["code"], "several_solids")
        self.assertIn("STL", rec["what_would_work"])
        rec = self.correr([("solid", self.stl(v, f[:0], "vacio.stl"))], nombre="vacio")[0]
        self.assertEqual(rec["code"], "unreadable_solid")
        self.assertIn("STL", rec["what_would_work"])

    def test_el_mensaje_del_step_no_cambia(self):
        """Un STEP de dos sólidos dice lo mismo que antes de admitir mallas."""
        dos = cq.Compound.makeCompound([C.caja(0, 0, 0, 1, 1, 1), C.caja(5, 0, 0, 6, 1, 1)])
        rec = self.correr([("solid", self.solido(dos))])[0]
        self.assertEqual(rec["message"], "The STEP has 2 solids and a part is just one.")


class CrucesYHuecos(ConMalla):
    def test_las_cuatro_mallas_de_la_revision_se_rechazan_con_solido_no_cerrado_y_dicen_donde(self):
        for nombre, ((v, f), motivo, antes) in MC.mallas_de_la_revision().items():
            with self.subTest(malla=nombre, antes=antes):
                rec = self.correr([("solid", self.stl(v, f, f"{nombre}.stl"))], nombre=nombre)[0]
                self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "solid_not_closed"))
                self.assertIn(motivo, rec["message"])
                self.assertIsNone(rec["data"]["volume_mm3"])

    def test_con_laminado_tampoco_pasan(self):
        # la estrella con 0,85 g: antes «pasa» `measured` (734,73 × 1,26 = 0,926 g de macizo); con su volumen de verdad
        # (561,29 → 0,707 g × 1,05 = 0,743) el laminado es incoherente; y el hueco enorme daba un macizo de -948 g
        for nombre, gramos in (("estrella", 0.85), ("hueco_enorme", 1.0)):
            with self.subTest(malla=nombre):
                (v, f), motivo, _ = MC.mallas_de_la_revision()[nombre]
                pieza = self.stl(v, f, f"{nombre}.stl")
                rec = self.correr([("solid", pieza), ("print_receipt", self.impresion(pieza, gramos=gramos))],
                                  nombre=nombre)[0]
                self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "solid_not_closed"))
                self.assertIn(motivo, rec["message"])

    def test_las_mallas_de_la_segunda_revision_se_rechazan_sin_y_con_laminado(self):
        # revisión F2b-R2, R1: la bipirámide {5/2} con 0,55 g daba «pasa» `measured` con 489,821 mm³ (son 374,19: con
        # el macizo de verdad, 0,4715 g × 1,05 = 0,495 g, el laminado sería incoherente)
        for nombre, ((v, f), motivo, antes) in MC.mallas_de_la_revision2().items():
            for gramos in (None, 0.55):
                with self.subTest(malla=nombre, gramos=gramos, antes=antes):
                    pieza = self.stl(np.asarray(v) + [0, 0, 0 if gramos is None else 5.0], f, f"{nombre}_{gramos}.stl")
                    entradas = [("solid", pieza)]
                    if gramos is not None:
                        entradas.append(("print_receipt", self.impresion(pieza, gramos=gramos)))
                    rec = self.correr(entradas, nombre=f"{nombre}_{gramos}")[0]
                    self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "solid_not_closed"))
                    self.assertIn(motivo, rec["message"])
                    self.assertIsNone(rec["data"]["volume_mm3"])

    def test_el_recibo_dice_que_se_miran_los_cruces_y_lo_que_se_tolera(self):
        rec = self.correr([("solid", self.stl(*MC.pincho(5e-5)))])[0]
        self.assertEqual(rec["code"], "measured_without_mass")
        [linea] = [x for x in rec["scope"]["does_not_cover"] if "does not cut through itself" in x]
        self.assertIn("0.001 mm", linea)


class LecturaHostil(ConMalla):
    """La operación entera con cada recorte del STL binario de una caja y cada byte de su cabecera, contador y primer
    triángulo cambiado a 0x00, 0x7F, 0x80 y 0xFF: un recibo rechazado con código o el mismo recibo que sin cambiar
    (si lo cambiado no es del sólido); nunca una caída ni un «pasa»."""

    def test_recortes_y_bytes(self):
        datos = MC.stl_binario(*MC.caja(-1.5, 0, 0, 30, 20, 10))
        (self.lanzar / "bien.stl").write_bytes(datos)
        bien = self.correr([("solid", "bien.stl")], nombre="bien")[0]
        variantes = [(f"recorte_{n}", datos[:n], False) for n in range(0, len(datos), 3)]
        for i in range(84 + 50):
            for byte in (0x00, 0x7F, 0x80, 0xFF):
                d = bytearray(datos)
                d[i] = byte
                tri = np.frombuffer(bytes(d[96:132]), dtype="<f4")
                igual = (d[80:84] == datos[80:84]) and bool(np.all(tri == np.frombuffer(datos[96:132], dtype="<f4")))
                variantes.append((f"byte_{i}_{byte:02x}", bytes(d), igual))
        for k, (nombre, contenido, igual) in enumerate(variantes):
            with self.subTest(nombre):
                (self.lanzar / f"{nombre}.stl").write_bytes(contenido)
                rec = self.correr([("solid", f"{nombre}.stl")], nombre=f"t{k}")[0]
                self.assertNotEqual(rec["verdict"], "passes")
                if igual:
                    self.assertEqual(rec["data"]["volume_mm3"], bien["data"]["volume_mm3"])
                    self.assertEqual(rec["code"], bien["code"])
                else:
                    self.assertEqual(rec["verdict"], "rejected")
                    self.assertIn(rec["code"], RECHAZOS)


class SinOcct(ConMalla):
    def test_medir_un_stl_no_importa_cadquery(self):
        pieza = self.stl(*MC.caja(0, 0, 0, 10, 10, 10))
        base, salida = self.t / "sub" / "inputs", self.t / "sub" / "output"
        base.mkdir(parents=True)
        trabajo = C.montar(self.lanzar, base, [("solid", pieza)])
        guion = ("import json, sys\nfrom pathlib import Path\nfrom talos_trabajadores.medir import medir\n"
                 "rec = medir(json.loads(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))\n"
                 "print(json.dumps({'code': rec['code'], 'occt': sorted(m for m in sys.modules "
                 "if m.split('.')[0] in ('cadquery', 'OCP'))}))\n")
        r = subprocess.run([sys.executable, "-c", guion, json.dumps(trabajo), str(base), str(salida)],
                           capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), {"code": "measured_without_mass", "occt": []})


if __name__ == "__main__":
    unittest.main()
