"""La ficha del XL330 contra el sólido oficial de ROBOTIS (XL,XC-330.stp, 15 sólidos, el mismo sistema de coordenadas que
la ficha). El STEP no entra en el repo (D-004): estas pruebas solo corren con TALOS_REF_XL330_STEP=<ruta del STEP>; sin
ella se saltan diciéndolo. Se lee con el lector de STEP de los trabajadores (comun/solido.py) y nada más.

(a) La caja del STEP entero es la de las formas de la ficha, a ±TOL_MM.
(b) Ningún sólido del STEP sobresale de la envolvente de la ficha (las tres partes) más de TOL_MM: se le quita la
    envolvente ensanchada TOL_MM y lo que queda es lo que sobresale; se dice de qué sólido, cuánto volumen y a qué
    distancia de la envolvente llega.
(c) En cada fijación de la ficha hay un agujero cilíndrico (cara cóncava) del radio de la ficha (`hole_diameter_mm`
    / 2, a ±TOL_RADIO_MM), con el eje de la fijación y que pasa por su posición (a ±TOL_MM), dentro del largo que dice
    la ficha (tramo libre + profundidad útil). En stderr, lo encontrado de cada una."""

from __future__ import annotations

import copy
import json
import math
import os
import sys
import unittest
from pathlib import Path

from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp_Face
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.gp import gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from talos_trabajadores.comun import solido
from talos_trabajadores.comun.ficha import leer_ficha, solidos_de_ficha

RAIZ = Path(__file__).resolve().parents[3]
FICHAS = Path(os.environ.get("TALOS_DATASHEETS") or RAIZ / "datasheets").resolve()
XL330 = FICHAS / "xl330-m288-t.json"
STEP = os.environ.get("TALOS_REF_XL330_STEP")

# Tolerancias del encargo C1b (decisión de Claude, no medidas): 0,05 mm para cajas, envolvente y ejes; el radio del
# agujero, 0,01 mm (el STEP lo trae exacto, 0,8).
TOL_MM = 0.05
TOL_RADIO_MM = 0.01
TOL_PARALELO = 1e-6                     # |eje × eje de la cara|
VOLUMEN_NULO_MM3 = 1e-6                 # lo que deja OCCT al restar dos sólidos que no se tocan: ruido
MALLA_MM = 0.01                         # desvío de la malla con la que se mide cuánto sobresale

requiere_step = unittest.skipUnless(STEP, "falta la variable TALOS_REF_XL330_STEP con la ruta del STEP oficial de "
                                          "ROBOTIS (XL,XC-330.stp, no entra en el repo)")


def todas(forma, tipo) -> list:
    e, out = TopExp_Explorer(forma, tipo), []
    while e.More():
        out.append(e.Current())
        e.Next()
    return out


def caja(forma) -> tuple:
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(forma, b, False, False)
    x0, y0, z0, x1, y1, z1 = b.Get()
    return [x0, y0, z0], [x1, y1, z1]


def unir(formas: list):
    union = formas[0]
    for otra in formas[1:]:
        union = BRepAlgoAPI_Fuse(union, otra).Shape()
    return union


def ensanchada(ficha: dict, d: float) -> dict:
    """La ficha con cada forma crecida `d` por todos lados."""
    otra = copy.deepcopy(ficha)
    for f in otra["shapes"]:
        if f["type"] == "box":
            f["min"] = [x - d for x in f["min"]]
            f["max"] = [x + d for x in f["max"]]
        else:
            n = math.sqrt(sum(c * c for c in f["axis"]))
            f["center"] = [c - d * e / n for c, e in zip(f["center"], f["axis"])]
            f["radius"] += d
            f["length"] += 2 * d
    return otra


def distancia(p, forma) -> float:
    medidor = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex(), forma)
    if not medidor.IsDone():
        raise RuntimeError("OCCT no midió la distancia de un punto a la envolvente")
    return medidor.Value()


def cilindros(forma) -> list:
    """Cada cara cilíndrica: {radio, punto y dirección del eje, cóncava (la normal hacia fuera del sólido apunta al eje:
    un agujero), cara}."""
    out = []
    for cara in todas(forma, TopAbs_FACE):
        cara = TopoDS.Face_s(cara)
        s = BRepAdaptor_Surface(cara)
        if s.GetType() != GeomAbs_Cylinder:
            continue
        c = s.Cylinder()
        eje = c.Axis()
        u, v = (s.FirstUParameter() + s.LastUParameter()) / 2, (s.FirstVParameter() + s.LastVParameter()) / 2
        p, n = gp_Pnt(), gp_Vec()
        BRepGProp_Face(cara).Normal(u, v, p, n)
        o, d = eje.Location(), eje.Direction()
        a = [o.X(), o.Y(), o.Z()]
        e = [d.X(), d.Y(), d.Z()]
        q = [p.X(), p.Y(), p.Z()]
        t = sum((qi - ai) * ei for qi, ai, ei in zip(q, a, e))
        al_eje = [ai + t * ei - qi for qi, ai, ei in zip(q, a, e)]
        concava = n.X() * al_eje[0] + n.Y() * al_eje[1] + n.Z() * al_eje[2] > 0
        out.append({"radius": c.Radius(), "point": a, "axis": e, "concava": concava, "cara": cara})
    return out


def cruz(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def norma(a):
    return math.sqrt(sum(x * x for x in a))


@requiere_step
class FichaContraElStepOficial(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.ficha = leer_ficha(XL330)
        cls.step = solido.leer_step(Path(STEP))
        cls.solidos = todas(cls.step, TopAbs_SOLID)
        cls.envolvente = unir(list(solidos_de_ficha(cls.ficha).values()))

    def test_el_step_trae_15_solidos(self):
        self.assertEqual(15, len(self.solidos))

    def test_a_la_caja_del_step_es_la_de_las_formas_de_la_ficha(self):
        (s0, s1), (f0, f1) = caja(self.step), caja(self.envolvente)
        print(f"\n[step] caja del STEP {[round(x, 4) for x in s0 + s1]}; de la ficha {[round(x, 4) for x in f0 + f1]}",
              file=sys.stderr)
        for i, eje in enumerate("xyz"):
            self.assertAlmostEqual(s0[i], f0[i], delta=TOL_MM, msg=f"mínimo en {eje}")
            self.assertAlmostEqual(s1[i], f1[i], delta=TOL_MM, msg=f"máximo en {eje}")

    def test_b_ningun_solido_del_step_sobresale_de_la_envolvente(self):
        ancha = unir(list(solidos_de_ficha(ensanchada(self.ficha, TOL_MM)).values()))
        sobresalen = []
        for i, s in enumerate(self.solidos):
            corte = BRepAlgoAPI_Cut(s, ancha)
            self.assertTrue(corte.IsDone(), f"OCCT no restó la envolvente al sólido {i}")
            resto = corte.Shape()
            volumen = solido.medidas(resto)["volume_mm3"] if todas(resto, TopAbs_SOLID) else 0.0
            if volumen <= VOLUMEN_NULO_MM3:
                continue
            vertices, _ = solido.cq.Shape.cast(resto).tessellate(MALLA_MM, 0.1)
            hasta = max(distancia((v.x, v.y, v.z), self.envolvente) for v in vertices)
            r0, r1 = caja(resto)
            sobresalen.append(f"sólido {i} (caja {[round(x, 3) for x in caja(s)[0] + caja(s)[1]]}): {volumen:.4g} mm³ "
                              f"fuera, hasta {hasta:.3f} mm de la envolvente, en {[round(x, 3) for x in r0 + r1]}")
        for linea in sobresalen:
            print(f"\n[step] sobresale: {linea}", file=sys.stderr)
        self.assertEqual([], sobresalen, f"sólidos del STEP que sobresalen más de {TOL_MM} mm de la ficha")

    def test_c_en_cada_fijacion_hay_un_agujero_del_radio_de_la_ficha_con_su_eje(self):
        caras = cilindros(self.step)
        for fijacion in self.ficha["mounting_holes"]:
            with self.subTest(fijacion=fijacion["id"]):
                rosca = fijacion["thread"]
                p, eje = fijacion["position_mm"]["value"], fijacion["axis"]
                diametro = rosca.get("hole_diameter_mm", {}).get("value")
                self.assertIsNotNone(p, "la fijación no tiene posición")
                self.assertIsNotNone(diametro, "la fijación no dice el diámetro del agujero")
                largo = sum((rosca.get(c) or {}).get("value") or 0 for c in ("free_length_mm", "usable_depth_mm"))
                radio = diametro / 2
                buenas, tramos = [], []
                for c in caras:
                    if abs(c["radius"] - radio) > TOL_RADIO_MM or norma(cruz(c["axis"], eje)) > TOL_PARALELO:
                        continue
                    if norma(cruz([pi - ai for pi, ai in zip(p, c["point"])], c["axis"])) > TOL_MM:
                        continue
                    lo, hi = caja(c["cara"])
                    # Lo que ocupa la cara a lo largo del eje de la fijación, desde su posición (0 = la superficie).
                    t = sorted(sum((x - pi) * ei for x, pi, ei in zip(esquina, p, eje)) for esquina in (lo, hi))
                    tramos.append((round(t[0], 3), round(t[1], 3), "cóncava" if c["concava"] else "convexa"))
                    if c["concava"] and t[0] >= -TOL_MM and t[1] <= largo + TOL_MM:
                        buenas.append(t)
                print(f"\n[step] {fijacion['id']}: radio {radio} en {p} por {eje}; caras de ese radio en su eje "
                      f"(desde, hasta, tipo) mm: {sorted(set(tramos)) or 'ninguna'}", file=sys.stderr)
                self.assertTrue(buenas, f"no hay agujero de radio {radio} con eje {eje} por {p} en los {largo} mm "
                                        f"de la ficha")


if __name__ == "__main__":
    unittest.main()
