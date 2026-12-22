"""Encargo 5, A4: lo que se quitó para que una pata entera se calcule a tiempo. Nada de esto cambia un número: lo que se
hace de otra manera da los mismos bits que lo de antes, y lo que ya no se repite se cuenta."""

from __future__ import annotations

import hashlib
import json
import math
import unittest
from collections import Counter
from unittest import mock

import numpy as np

from talos_trabajadores.aguanta import camino as CM
from talos_trabajadores.aguanta import concentracion as CO
from talos_trabajadores.aguanta import geometria as GA
from talos_trabajadores.aguanta import junto as JU
from talos_trabajadores.aguanta import operacion as O
from talos_trabajadores.aguanta import secciones as SE

from . import _comun as C
from ._comun import PA, R

from probetas import _aguanta_formas as F  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path


def sin_tapa() -> dict:
    """La rodilla sana con la tibia sin capas macizas arriba: falla una sección de la tibia, y maciza llegaría."""
    return PA.ficheros(PA.SANA, PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA},
                       ajustes={R.TIBIA: {**PA.AJUSTES, "capas_macizas_arriba": 0}})[0]


def brazos_con_relleno() -> dict:
    """Una tibia con relleno a la que no le basta el 100 %, y sí otro material."""
    with mock.patch.object(PA, "MACIZA", {"perimetros": 7, "capas_macizas_arriba": 6, "capas_macizas_abajo": 6}):
        return F.brazos_estrechos(10.2)[0]


class LosMismosBits(C.ConCarpeta):
    def test_el_producto_vectorial(self):
        azar = np.random.default_rng(5)
        for _ in range(5000):
            a, b = azar.normal(size=(2, 3)) * 10.0 ** azar.integers(-9, 6, (2, 3)) * azar.integers(-1, 2, (2, 3))
            self.assertEqual(SE._cruz(a, b).tobytes(), np.cross(a, b).tobytes(), (a, b))

    def test_todas_las_rectas_de_una_vez_o_una_a_una(self):
        import cadquery as cq
        m = GA.malla(cq.Workplane("XY").box(30, 80, 4).faces(">Z").workplane().rect(12, 20).cutBlind(-2)
                     .faces(">Z").workplane().hole(6).val().wrapped)
        perfil = GA.cortes(m, np.array([1.3, 0, 0]), np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0]), [0.0])[0]

        def una(t, w):
            for a, b in CO._tramos(perfil, (t, w - CO.LEJOS_MM), (t, w + CO.LEJOS_MM)):
                a, b = a - CO.LEJOS_MM + w, b - CO.LEJOS_MM + w
                if a - 1e-9 <= w <= b + 1e-9:
                    return a, b
            return None
        ts = [0.04 * 1.35 ** k * sg for k in range(25) for sg in (1, -1)]
        for w in (-0.02, 1.0, 1.99, 5.0):
            juntas = CO._verticales(perfil, ts, w)
            self.assertEqual(juntas, [una(t, w) for t in ts])
        self.assertIn(None, juntas)
        self.assertTrue(any(CO._verticales(perfil, ts, -0.02)))

    def test_partir_por_un_plano_con_una_cara_o_con_varias(self):
        """Los trozos, con los mismos números, que quitando de una vez los enlaces que cortan esas caras."""
        import cadquery as cq
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        import shapely
        X, Y, Z = np.eye(3)
        red = CM.Rejilla(GA.malla(cq.Workplane("XY").box(30, 60, 6).faces(">Z").workplane().rect(14, 30).cutThruAll().val().wrapped),
                         np.zeros(3), Y, 1.5)

        def de_una_vez(plano, caras):
            c, n, e1, e2 = plano
            s, e = (red.p - c) @ n + 1e-7, red.enlaces
            a, b = s[e[:, 0]], s[e[:, 1]]
            x = red.p[e[:, 0]] + (a / np.where(a == b, 1.0, a - b))[:, None] * (red.p[e[:, 1]] - red.p[e[:, 0]]) - c
            corta = (a * b < 0) & np.any([shapely.contains_xy(g.buffer(0.05), x @ e1, x @ e2) for g in caras], axis=0)
            e = e[~corta]
            return connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(len(red),) * 2), directed=False)[1]
        vistos = set()
        for y in (0.0, 20.0, 40.0, 0.0):
            plano = np.array([0, y, 0]), Y, Z, X
            caras = GA.cortes(red.malla, *plano, [0.0])[0]
            for grupo in ([caras[:1], caras, caras[1:]] if caras else [[shapely.box(-1, -1, 1, 1)]]):
                g = red.grupos(plano, grupo)
                self.assertTrue(np.array_equal(g, de_una_vez(plano, grupo)) if grupo else not g.any())
                vistos.add((len(grupo), int(g.max()) + 1))
        self.assertEqual(vistos, {(1, 1), (2, 2), (1, 2), (0, 1)})
        self.assertFalse(red.grupos().any())

    def test_las_estaciones_escritas_una_a_una(self):
        filas = [{"pieza": "biela «ñ»", "punto_mm": [1.0, -0.0, 1e-7], "cota": False, "concentracion": None},
                 {"pieza": "b\n", "punto_mm": [], "concentracion": {"tipo": "agujero", "lados": [1, 2.5]}}]
        for n in range(3):
            with O._Estaciones(self.t) as e:
                for f in filas[:n]:
                    e.append(f)
            bien = O._en_json({"estaciones": filas[:n]})
            self.assertEqual((self.t / "secciones.json").read_bytes(), bien)
            self.assertEqual(e.escrito, {"ruta": "salida/secciones.json", "sha256": hashlib.sha256(bien).hexdigest()})
        with self.assertRaises(ValueError), O._Estaciones(self.t) as e:        # a medias no se publica nada
            e.append({"s_mm": math.nan})
        self.assertIsNone(e.escrito)
        self.assertEqual(sorted(x.name for x in self.t.iterdir() if x.is_file()), ["secciones.json"])


class SinRepetir(C.ConCarpeta):
    def test_la_torsion_de_cada_rama_y_cada_seccion_compuesta_se_miden_una_vez(self):
        veces, de_verdad, juntas, compuesta = Counter(), SE.k_torsion_maciza, Counter(), SE._compuesta

        def cuenta(g):
            veces[g.wkb] += 1
            return de_verdad(g)

        def junta(geometrias):
            juntas[tuple(map(id, geometrias))] += 1
            vivas.append(geometrias)
            return compuesta(geometrias)
        vivas: list = []
        ramas, rama_geo = [], O._rama_geo

        def hecha(*a):
            ramas.append(rama_geo(*a))
            return ramas[-1]
        with mock.patch.object(SE, "k_torsion_maciza", cuenta), mock.patch.object(O, "_rama_geo", hecha), \
                mock.patch.object(SE, "_compuesta", junta):
            self.con(sin_tapa())
        self.assertGreater(len(ramas), 20)
        self.assertLessEqual(sum(veces.values()), len(ramas))
        self.assertGreater(len(juntas), 20)
        self.assertEqual(set(juntas.values()), {1})

    def test_no_guarda_lo_calculado_de_cada_pieza(self):
        """Con un robot de 15 servos, lo de todas las piezas eran 5 GB."""
        vistos, codigo = [], O._codigo

        def espia(ctx, datos, arreglos):
            vistos.append((dict(ctx.junto), {k: type(v) for k, v in arreglos.items()}))
            return codigo(ctx, datos, arreglos)
        with mock.patch.object(O, "_codigo", espia):
            rec, _ = self.con(sin_tapa(), nombre="falla_una_seccion")
            self.assertEqual(rec["codigo"], "seccion_no_aguanta", rec["mensaje"])
            self.assertGreater(len({f["pieza"] for f in rec["datos"]["secciones"]}), 1)
            rec, _ = self.con(C.sana(r=C.R.replace(PA.SANA, rebaje_r=(8.5, 13.5), rebaje_z1=7.0))[0], nombre="falla_una_union")
            self.assertEqual(rec["codigo"], "union_no_aguanta", rec["mensaje"])
        self.assertEqual(vistos, [({}, {"tibia": str}), ({}, {})])


class QueSeccion(C.ConCarpeta):
    """Qué arreglaría la sección que falla: un cambio que ya no llega sin mirar los cambios de forma no los mide; lo que
    se propone y con qué coeficiente no depende de eso."""

    def con_memoria(self, memoria: bool) -> tuple:
        miradas, mirar = [], JU.Junto.mirar

        def espia(junto, filas, minimo):
            miradas.append(len(filas))
            return mirar(junto, filas, minimo)
        with mock.patch.object(JU.Junto, "sin_memoria", lambda junto: not memoria), mock.patch.object(JU.Junto, "mirar", espia):
            rec, _ = self.con(brazos_con_relleno(), nombre=f"con_memoria_{memoria}")
        return rec, len(miradas)

    def test_lo_que_se_mide_antes_no_cambia_lo_que_se_propone(self):
        (suelto, pocas), (con_todo, todas) = self.con_memoria(False), self.con_memoria(True)
        self.assertEqual(suelto["codigo"], "seccion_no_aguanta", suelto["mensaje"])
        self.assertIn("en PETG: coeficiente", suelto["mensaje"])            # el 100 %, que va antes, se ha descartado
        self.assertEqual((suelto["mensaje"], json.dumps(suelto["datos"])), (con_todo["mensaje"], json.dumps(con_todo["datos"])))
        self.assertLess(pocas, todas)

    def test_depende_de_lo_medido_si_no_caben_o_si_dos_direcciones_casi_iguales_se_guardan_juntas(self):
        def junto(*normales):
            j = JU.Junto.__new__(JU.Junto)
            j.cortes = [mock.Mock(n=np.array(n, dtype=float)) for n in normales]
            j.pares, j.lejos, j.tiras, j._claves = [(0, q) for q in range(len(normales))], [], {}, {}
            return j
        self.assertTrue(junto((0, 0, 1), (0, 0, 1), (0, 1, 0)).sin_memoria())
        self.assertFalse(junto((0, 0, 1), (0, 1e-5, 1), (0, 1, 0)).sin_memoria())
        with mock.patch.object(JU, "MAX_SITIOS", 2):
            self.assertFalse(junto((0, 0, 1), (0, 1, 0)).sin_memoria())


if __name__ == "__main__":
    unittest.main()
