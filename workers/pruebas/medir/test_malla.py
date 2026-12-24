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

RECHAZOS = {"solido_ilegible", "solido_no_cerrado", "varios_solidos"}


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
        rec, _, salida = self.correr([("solido", self.stl(v, f))])
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "medido_sin_masa"))
        self.assertEqual(rec["mensaje"], "Measured: 6000 mm³. No mass: the slicing of the mesh is missing.")
        d = rec["datos"]
        self.assertEqual(d["solido"], {"solidos": 1, "caras": 12, "cerrado": True, "geometria": "malla",
                                       "triangulos": 12, "formato": "binario", "cascaras": 1})
        self.assertAlmostEqual(d["volumen_mm3"], 6000.0, places=4)       # vértices girados, redondeados a float32
        np.testing.assert_allclose(d["centro_mm"], [40, 30, 5], atol=1e-5)
        r = np.array([[math.cos(math.pi / 6), -math.sin(math.pi / 6), 0],
                      [math.sin(math.pi / 6), math.cos(math.pi / 6), 0], [0, 0, 1]])
        esperado = r @ np.diag([b * b + c * c, a * a + c * c, a * a + b * b]) @ r.T / 12
        np.testing.assert_allclose(d["giro2_mm2"], esperado, atol=2e-4)
        self.assertEqual(d["malla"], {"ruta": "pieza.stl", "sha256": huella(self.lanzar / "pieza.stl"),
                                      "triangulos": 12, "tolerancia_mm": None, "generada": False, "cerrada": True,
                                      "comprobacion": None, "es_la_pieza": True})
        self.assertFalse((salida / "malla").exists())          # no saca otra malla: la pieza ya lo es
        self.assertEqual(rec["umbrales"], {})
        nombres = [h["nombre"] for h in rec["herramientas"]]
        self.assertNotIn("cadquery", nombres)
        self.assertNotIn("OCP", nombres)
        self.assertIn("scipy", nombres)
        self.assertIn("STL mesh", rec["alcance"]["medido_sobre"])
        self.assertTrue(any("does not cut through itself" in x for x in rec["alcance"]["no_cubre"]))

    def test_ascii_mide_lo_mismo_que_binario(self):
        v, f = MC.esfera((0, 0, 5), 5.0, 3)
        b = self.correr([("solido", self.stl(v, f))], nombre="b")[0]
        a = self.correr([("solido", self.stl(v, f, "texto.stl", ascii_=True))], nombre="a")[0]
        for k in ("volumen_mm3", "caja_mm", "centro_mm", "giro2_mm2"):
            self.assertEqual(a["datos"][k], b["datos"][k], k)
        self.assertEqual(a["datos"]["solido"]["formato"], "ascii")

    def test_mismo_solido_en_step_y_en_stl_fino(self):
        """La L de las probetas en STEP y en el STL que saca CadQuery de ella: las caras planas no tienen error de
        cuerda, así que todo coincide al micrómetro."""
        step = self.solido(C.ele())
        stl = self.malla(C.ele(), "ele.stl")
        s = self.correr([("solido", step)], nombre="step")[0]["datos"]
        m = self.correr([("solido", stl)], nombre="stl")[0]["datos"]
        self.assertAlmostEqual(m["volumen_mm3"], s["volumen_mm3"], places=4)
        np.testing.assert_allclose(m["centro_mm"], s["centro_mm"], atol=1e-5)
        np.testing.assert_allclose(m["giro2_mm2"], s["giro2_mm2"], atol=1e-4)
        np.testing.assert_allclose(m["caja_mm"]["min"], s["caja_mm"]["min"], atol=1e-5)

    def test_caja_con_agujero_en_stl_fino_con_su_error_de_cuerda(self):
        """La caja de 30 × 20 × 10 con un agujero de Ø6 (F2a §1): 5 717,2567 mm³ exactos. El STL de 0,01 mm de
        tolerancia tiene el agujero poligonal inscrito, así que mide más; la diferencia no pasa del área × 0,01."""
        forma = cq.Workplane("XY").box(30, 20, 10, centered=(True, True, False)).faces(">Z").workplane().hole(6).val()
        exacto = 6000 - math.pi * 9 * 10
        s = self.correr([("solido", self.solido(forma))], nombre="step")[0]["datos"]
        m = self.correr([("solido", self.malla(forma, "caja.stl", 0.01))], nombre="stl")[0]["datos"]
        self.assertAlmostEqual(s["volumen_mm3"], exacto, places=3)
        self.assertGreater(m["volumen_mm3"], exacto)
        area = 2 * (600 + 200 + 300) - 2 * math.pi * 9 + 2 * math.pi * 3 * 10
        self.assertLess(m["volumen_mm3"] - exacto, area * 0.01)


class Masa(ConMalla):
    def test_con_el_recibo_de_se_imprime_de_este_stl_da_la_masa(self):
        v, f = MC.caja(-10, -10, 0, 10, 10, 20)
        pieza = self.stl(v, f)
        rec = self.correr([("solido", pieza), ("impresion", self.impresion(pieza, gramos=9.5))])[0]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("pasa", "medido"))
        self.assertEqual(rec["datos"]["masa"]["valor_g"], 9.5)
        self.assertIn("tolerancia_masa_maciza", rec["umbrales"])
        self.assertIn("that mesh", rec["alcance"]["medido_sobre"])

    def test_el_recibo_de_otro_stl_no_vale(self):
        pieza = self.stl(*MC.caja(-10, -10, 0, 10, 10, 20))
        otra = self.stl(*MC.caja(-10, -10, 0, 10, 10, 21), "otra.stl")
        rec = self.correr([("solido", pieza), ("impresion", self.impresion(otra))])[0]
        self.assertEqual(rec["codigo"], "impresion_de_otra_malla")
        self.assertIn(huella(self.lanzar / "otra.stl"), rec["mensaje"])

    def test_dar_la_misma_malla_vale_y_otra_no(self):
        pieza = self.stl(*MC.caja(-10, -10, 0, 10, 10, 20))
        copia = self.stl(*MC.caja(-10, -10, 0, 10, 10, 20), "mallas/copia.stl")
        rec = self.correr([("solido", pieza), ("malla", copia)], nombre="igual")[0]
        self.assertEqual(rec["codigo"], "medido_sin_masa")
        otra = self.stl(*MC.caja(-10, -10, 0, 10, 10, 21), "mallas/otra.stl")
        rec = self.correr([("solido", pieza), ("malla", otra)], nombre="otra")[0]
        self.assertEqual(rec["codigo"], "malla_de_otro_solido")
        self.assertIn("with a part given as an STL, the mesh is the part", rec["mensaje"])

    def test_la_tolerancia_de_la_malla_no_se_pide_con_un_stl(self):
        pieza = self.stl(*MC.caja(-10, -10, 0, 10, 10, 20))
        with self.assertRaises(PeticionMal):
            self.correr([("solido", pieza)], {"tolerancia_malla_mm": 0.01})


class Rechazos(ConMalla):
    def test_abierta_dos_cuerpos_y_al_reves_con_los_codigos_del_step(self):
        v, f = MC.caja(0, 0, 0, 10, 10, 10)
        rec = self.correr([("solido", self.stl(v, f[1:], "abierta.stl"))], nombre="abierta")[0]
        self.assertEqual(rec["codigo"], "solido_no_cerrado")
        self.assertTrue(rec["mensaje"].startswith("The STL does not have a closed solid: 3 edges with only one triangle"))
        rec = self.correr([("solido", self.stl(*MC.juntar((v, f), MC.caja(20, 0, 0, 21, 1, 1)), "dos.stl"))],
                          nombre="dos")[0]
        self.assertEqual((rec["codigo"], rec["mensaje"]), ("varios_solidos", "The STL has 2 solids and a part is "
                                                                             "just one."))
        rec = self.correr([("solido", self.stl(*MC.al_reves(v, f), "reves.stl"))], nombre="reves")[0]
        self.assertEqual(rec["codigo"], "solido_no_cerrado")
        self.assertIn("inwards", rec["mensaje"])
        rec = self.correr([("solido", self.stl(v, f[:0], "vacio.stl"))], nombre="vacio")[0]
        self.assertEqual(rec["codigo"], "solido_ilegible")

    def test_obj_y_3mf_siguen_sin_admitirse(self):
        for nombre in ("pieza.obj", "pieza.3mf"):
            (self.lanzar / nombre).write_bytes(MC.stl_binario(*MC.caja(0, 0, 0, 1, 1, 1)))
            rec = self.correr([("solido", nombre)], nombre=nombre)[0]
            self.assertEqual((rec["codigo"], rec["mensaje"]), ("formato_no_admitido", f"{nombre} is neither a STEP "
                                                                             "nor an STL."))

    def test_un_stl_rechazado_no_pide_un_step_y_uno_con_extension_de_step_dice_que_es_un_stl(self):
        # revisión F2b-R, M4: un STL binario llamado .step decía «no es un STEP ni un STL» (sí es un STL), y el
        # «qué sí funcionaría» de solido_ilegible y de varios_solidos pedía un STEP también para un STL
        v, f = MC.caja(0, 0, 0, 10, 10, 10)
        for nombre, ascii_ in (("binario.step", False), ("ascii.STP", True)):
            with self.subTest(fichero=nombre):
                rec = self.correr([("solido", self.stl(v, f, nombre, ascii_))], nombre=nombre)[0]
                self.assertEqual((rec["codigo"], rec["mensaje"]),
                                 ("solido_ilegible", "The solid cannot be read: it is an STL with a STEP extension."))
                self.assertIn("STL", rec["que_si_funcionaria"])
        rec = self.correr([("solido", self.stl(*MC.juntar((v, f), MC.caja(20, 0, 0, 21, 1, 1)), "dos.stl"))],
                          nombre="dos")[0]
        self.assertEqual(rec["codigo"], "varios_solidos")
        self.assertIn("STL", rec["que_si_funcionaria"])
        rec = self.correr([("solido", self.stl(v, f[:0], "vacio.stl"))], nombre="vacio")[0]
        self.assertEqual(rec["codigo"], "solido_ilegible")
        self.assertIn("STL", rec["que_si_funcionaria"])

    def test_el_mensaje_del_step_no_cambia(self):
        """Un STEP de dos sólidos dice lo mismo que antes de admitir mallas."""
        dos = cq.Compound.makeCompound([C.caja(0, 0, 0, 1, 1, 1), C.caja(5, 0, 0, 6, 1, 1)])
        rec = self.correr([("solido", self.solido(dos))])[0]
        self.assertEqual(rec["mensaje"], "The STEP has 2 solids and a part is just one.")


class CrucesYHuecos(ConMalla):
    def test_las_cuatro_mallas_de_la_revision_se_rechazan_con_solido_no_cerrado_y_dicen_donde(self):
        for nombre, ((v, f), motivo, antes) in MC.mallas_de_la_revision().items():
            with self.subTest(malla=nombre, antes=antes):
                rec = self.correr([("solido", self.stl(v, f, f"{nombre}.stl"))], nombre=nombre)[0]
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_no_cerrado"))
                self.assertIn(motivo, rec["mensaje"])
                self.assertIsNone(rec["datos"]["volumen_mm3"])

    def test_con_laminado_tampoco_pasan(self):
        # la estrella con 0,85 g: antes «pasa» `medido` (734,73 × 1,26 = 0,926 g de macizo); con su volumen de verdad
        # (561,29 → 0,707 g × 1,05 = 0,743) el laminado es incoherente; y el hueco enorme daba un macizo de -948 g
        for nombre, gramos in (("estrella", 0.85), ("hueco_enorme", 1.0)):
            with self.subTest(malla=nombre):
                (v, f), motivo, _ = MC.mallas_de_la_revision()[nombre]
                pieza = self.stl(v, f, f"{nombre}.stl")
                rec = self.correr([("solido", pieza), ("impresion", self.impresion(pieza, gramos=gramos))],
                                  nombre=nombre)[0]
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_no_cerrado"))
                self.assertIn(motivo, rec["mensaje"])

    def test_las_mallas_de_la_segunda_revision_se_rechazan_sin_y_con_laminado(self):
        # revisión F2b-R2, R1: la bipirámide {5/2} con 0,55 g daba «pasa» `medido` con 489,821 mm³ (son 374,19: con
        # el macizo de verdad, 0,4715 g × 1,05 = 0,495 g, el laminado sería incoherente)
        for nombre, ((v, f), motivo, antes) in MC.mallas_de_la_revision2().items():
            for gramos in (None, 0.55):
                with self.subTest(malla=nombre, gramos=gramos, antes=antes):
                    pieza = self.stl(np.asarray(v) + [0, 0, 0 if gramos is None else 5.0], f, f"{nombre}_{gramos}.stl")
                    entradas = [("solido", pieza)]
                    if gramos is not None:
                        entradas.append(("impresion", self.impresion(pieza, gramos=gramos)))
                    rec = self.correr(entradas, nombre=f"{nombre}_{gramos}")[0]
                    self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_no_cerrado"))
                    self.assertIn(motivo, rec["mensaje"])
                    self.assertIsNone(rec["datos"]["volumen_mm3"])

    def test_el_recibo_dice_que_se_miran_los_cruces_y_lo_que_se_tolera(self):
        rec = self.correr([("solido", self.stl(*MC.pincho(5e-5)))])[0]
        self.assertEqual(rec["codigo"], "medido_sin_masa")
        [linea] = [x for x in rec["alcance"]["no_cubre"] if "does not cut through itself" in x]
        self.assertIn("0.001 mm", linea)


class LecturaHostil(ConMalla):
    """La operación entera con cada recorte del STL binario de una caja y cada byte de su cabecera, contador y primer
    triángulo cambiado a 0x00, 0x7F, 0x80 y 0xFF: un recibo rechazado con código o el mismo recibo que sin cambiar
    (si lo cambiado no es del sólido); nunca una caída ni un «pasa»."""

    def test_recortes_y_bytes(self):
        datos = MC.stl_binario(*MC.caja(-1.5, 0, 0, 30, 20, 10))
        (self.lanzar / "bien.stl").write_bytes(datos)
        bien = self.correr([("solido", "bien.stl")], nombre="bien")[0]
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
                rec = self.correr([("solido", f"{nombre}.stl")], nombre=f"t{k}")[0]
                self.assertNotEqual(rec["veredicto"], "pasa")
                if igual:
                    self.assertEqual(rec["datos"]["volumen_mm3"], bien["datos"]["volumen_mm3"])
                    self.assertEqual(rec["codigo"], bien["codigo"])
                else:
                    self.assertEqual(rec["veredicto"], "rechazado")
                    self.assertIn(rec["codigo"], RECHAZOS)


class SinOcct(ConMalla):
    def test_medir_un_stl_no_importa_cadquery(self):
        pieza = self.stl(*MC.caja(0, 0, 0, 10, 10, 10))
        base, salida = self.t / "sub" / "entradas", self.t / "sub" / "salida"
        base.mkdir(parents=True)
        trabajo = C.montar(self.lanzar, base, [("solido", pieza)])
        guion = ("import json, sys\nfrom pathlib import Path\nfrom talos_trabajadores.medir import medir\n"
                 "rec = medir(json.loads(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))\n"
                 "print(json.dumps({'codigo': rec['codigo'], 'occt': sorted(m for m in sys.modules "
                 "if m.split('.')[0] in ('cadquery', 'OCP'))}))\n")
        r = subprocess.run([sys.executable, "-c", guion, json.dumps(trabajo), str(base), str(salida)],
                           capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), {"codigo": "medido_sin_masa", "occt": []})


if __name__ == "__main__":
    unittest.main()
