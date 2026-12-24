"""Encargo 5, A4: lo que se quitó para que una pata entera se calcule a tiempo. Nada de esto cambia un número: lo que se
hace de otra manera da los mismos bits que lo de antes, y lo que ya no se repite se cuenta."""

from __future__ import annotations

import hashlib
import json
import math
import unittest
from collections import Counter
from types import SimpleNamespace
from unittest import mock

import numpy as np

from talos_trabajadores.aguanta import camino as CM
from talos_trabajadores.aguanta import concentracion as CO
from talos_trabajadores.aguanta import geometria as GA
from talos_trabajadores.aguanta import junto as JU
from talos_trabajadores.aguanta import operacion as O
from talos_trabajadores.aguanta import ramales as RA
from talos_trabajadores.aguanta import secciones as SE
from talos_trabajadores.puerta.comun import _fmt as _num

from . import _comun as C
from ._comun import PA, R

from test_parts import _aguanta_formas as F  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path
from test_parts import _pata_dos_servos as P2  # noqa: E402


def sin_tapa() -> dict:
    """La rodilla sana con la tibia sin capas macizas arriba: falla una sección de la tibia, y maciza llegaría."""
    return PA.ficheros(PA.SANA, PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA},
                       ajustes={R.TIBIA: {**PA.AJUSTES, "top_solid_layers": 0}})[0]


def brazos_con_relleno() -> dict:
    """Una tibia con relleno a la que no le basta el 100 %, y sí otro material."""
    with mock.patch.object(PA, "MACIZA", {"perimeters": 7, "top_solid_layers": 6, "bottom_solid_layers": 6}):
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
        # el mismo plano con otros ejes
        for ejes in ((Z, X), (X, Z)):
            plano = np.array([0, 20.0, 0]), Y, *ejes
            caras = GA.cortes(red.malla, *plano, [0.0])[0]
            self.assertTrue(np.array_equal(red.grupos(plano, caras), de_una_vez(plano, caras)))
        # y caras que nadie más guarda: la siguiente suele nacer en el sitio de la que se acaba de tirar
        for k in range(6):
            self.assertEqual(int(red.grupos(plano, [shapely.box(-40, -40, 40, 40) if k % 2 else shapely.box(90, 90, 99, 99)]).max()), k % 2)

    def test_la_seccion_compuesta_de_una_rama_con_cada_companera(self):
        """De una horquilla, la que hace un brazo macizo con el otro entero no es la que hace con la cáscara del otro."""
        import shapely
        una = SE.RamaCalc(shapely.box(0, 0, 4, 4))
        for otra in (shapely.box(10, 0, 14, 4), shapely.box(10, 0, 14, 4).difference(shapely.box(11, 1, 13, 3))):
            ramas = [una, SE.RamaCalc(otra)]
            self.assertAlmostEqual(una.compuesta(ramas).area, 16 + otra.area)
            self.assertIs(una.compuesta(ramas), una.compuesta(list(ramas)))

    def test_las_secciones_que_pasan_por_un_punto_tambien_las_que_se_meten_despues(self):
        """Lo mismo que mirándolas todas cada vez; y por dentro de un tubo también se pasa."""
        import shapely
        X, Y, Z = np.eye(3)
        tubo, lejos = shapely.box(-6, -6, 6, 6).difference(shapely.box(-5, -5, 5, 5)), shapely.box(20, 0, 30, 9)
        filas = [(np.array([0, y, 0.0]), Y, Z, X, forma, fiable) for y, forma, fiable in (
            (0.0, lejos, True), (0.5, tubo, True), (9.0, tubo, True), (1.0, lejos, True), (-1.0, tubo, False), (0.2, tubo, True))]
        q = np.zeros(3)
        poco_a_poco = RA.Secciones(filas[:2])
        self.assertEqual(poco_a_poco.con(q), [(filas[1][1], 44.0, True)])
        for n in range(3, len(filas) + 1):
            poco_a_poco.filas.append(filas[n - 1])
            de_una_vez = [(f[1], f[4].area, f[5]) for f in filas[:n] if f[4] is tubo and abs(f[0][1]) <= RA.CERCA_MM]
            self.assertEqual(poco_a_poco.con(q), de_una_vez)
            self.assertEqual(RA.Secciones(filas[:n]).con(q), de_una_vez)
        self.assertEqual(len(de_una_vez), 3)

    def test_cada_arista_con_los_cortes_que_le_tocan_vaya_cada_uno_hacia_donde_vaya(self):
        """El rincón de una L, con cortes de tres direcciones junto a él: el que va de través a la arista no le toca, ni el
        primero ni a un lado que se quede sin otro."""
        import cadquery as cq
        malla = GA.malla(cq.Workplane("XY").polyline([(0, 0), (40, 0), (40, 6), (6, 6), (6, 40), (0, 40)]).close().extrude(5)
                         .val().wrapped)
        aristas = CO.aristas(malla)
        [rincon] = [j for j in range(len(aristas)) if not np.isfinite(aristas.radio[j])]

        def corte(n, a):
            """La sección de través a n, `a` mm más allá de la mitad del rincón."""
            n, p = np.array(n, dtype=float), np.array([6.0, 6.0, 2.5]) + a * np.array(n, dtype=float)
            e1, e2 = GA.base(n)
            [g] = GA.cortes(malla, p, n, e1, e2, [0.0])[0]
            return JU.Corte(SimpleNamespace(s=a, cota=False, derechas=None, suelto=None), 0, SimpleNamespace(maciza=g), p, n, e1, e2,
                            False, n, p)
        for lejos in ((0.2, 0.4, 0.6), (0.6, 0.2, 0.4), (-0.6, 0.4, 0.2)):
            cortes = [corte(n, a) for n, a in zip(((0, 0, 1), (1, 0, 0), (0, 1, 0)), lejos)]
            pares = JU.Junto(malla, aristas, cortes, []).pares
            suyos = {q for j, q in pares if j == rincon}
            self.assertEqual(suyos, {min((1, 2), key=lambda q: lejos[q])}, lejos)

    def test_las_puntas_de_una_arista_desde_cada_centro(self):
        """La misma sección tiene un centro maciza y otro con relleno."""
        X, Y, Z = np.eye(3)
        j = JU.Junto.__new__(JU.Junto)
        j.a, j._puntas_de = SimpleNamespace(p0=[np.array([1.0, 0, 2])], p1=[np.array([1.0, 0, 5])]), {}
        c = JU.Corte(None, 0, None, np.zeros(3), Y, Z, X, False, Y, np.zeros(3))
        for centro in (np.zeros(2), np.array([1.0, 0.5])):
            for _ in range(2):
                np.testing.assert_array_equal(j._puntas(0, c, centro), np.array([[2.0, 1.0], [5.0, 1.0]]) - centro)

    def test_las_estaciones_escritas_una_a_una(self):
        filas = [{"part": "biela «ñ»", "point_mm": [1.0, -0.0, 1e-7], "upper_bound": False, "stress_concentration": None},
                 {"part": "b\n", "point_mm": [], "stress_concentration": {"type": "hole", "lados": [1, 2.5]}}]
        for n in range(3):
            with O._Estaciones(self.t) as e:
                for f in filas[:n]:
                    e.append(f)
            bien = O._en_json({"stations": filas[:n]})
            self.assertEqual((self.t / "sections.json").read_bytes(), bien)
            self.assertEqual(e.escrito, {"path": "output/sections.json", "sha256": hashlib.sha256(bien).hexdigest()})
        with self.assertRaises(ValueError), O._Estaciones(self.t) as e:        # a medias no se publica nada
            e.append({"s_mm": math.nan})
        self.assertIsNone(e.escrito)
        self.assertEqual(sorted(x.name for x in self.t.iterdir() if x.is_file()), ["sections.json"])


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
            self.assertEqual(rec["code"], "section_does_not_hold", rec["message"])
            self.assertGreater(len({f["part"] for f in rec["data"]["sections"]}), 1)
            # y lo que se propone sale de su peor fila, que no es la primera
            otra, peor = [f for f in rec["data"]["sections"] if f["safety_factor"] is not None]
            self.assertLess(peor["safety_factor"], otra["safety_factor"])
            self.assertIn(f"{_num(round(1 / peor['safety_factor'], 3))} times less stress in that section (now σ = "
                          f"{_num(round(peor['sigma_mpa'], 3))} MPa", rec["message"])
            rec, _ = self.con(C.sana(r=C.R.replace(PA.SANA, rebaje_r=(8.5, 13.5), rebaje_z1=7.0))[0], nombre="falla_una_union")
            self.assertEqual(rec["code"], "connection_does_not_hold", rec["message"])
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
        self.assertEqual(suelto["code"], "section_does_not_hold", suelto["message"])
        self.assertIn("in PETG: safety factor", suelto["message"])            # el 100 %, que va antes, se ha descartado
        self.assertEqual((suelto["message"], json.dumps(suelto["data"])), (con_todo["message"], json.dumps(con_todo["data"])))
        self.assertLess(pocas, todas)

    def test_si_lo_que_se_mide_depende_de_lo_ya_medido_se_mira_todo_y_en_el_mismo_orden(self):
        """Dos casos y tres cambios. El primero ya no llega sin los cambios de forma; el segundo, con ellos, en el primer caso;
        el tercero llega. Sin depender, lo que no hace falta no se mide."""
        def fila():
            return {"stress_concentration": None, "shell": False, "nz": 0.5, "sigma_mpa": 1.0, "tau_mpa": 0.0, "allowable_tau": 9.0,
                    "factor": 0.1, "upper_bound": False, "si": None, "s_mm": 0.0}
        propio = mock.Mock(clave="PLA", traccion=lambda nz: 0.5)
        otros = [mock.Mock(clave=c, traccion=lambda nz, x=x: x, cortante_capas=9.0) for c, x in (("PETG", 2.0), ("ABS", 3.0))]
        props = {c: (mock.Mock(factor=1.0, id=c), [fila()]) for c in "ab"}

        def con(depende):
            miradas = []

            class Falso:
                def sin_memoria(self):
                    return not depende

                def mirar(self, filas, minimo):
                    adm = filas[0]["allowable"]
                    miradas.append(adm)
                    return [{**filas[0], "factor": 0.6 if adm < 3 else 1.5}], []
            ctx = mock.Mock(piezas={"p": mock.Mock(material=propio)}, junto={"p": Falso()}, zonas=[],
                            materiales={m.clave: m for m in (propio, *otros)})
            return O._que_seccion(ctx, "p", props, 1.0, {"safety_factor": 0.1}), miradas
        self.assertEqual(con(False), ("p in ABS: safety factor 1.5", [2.0, 3.0, 3.0]))
        self.assertEqual(con(True), ("p in ABS: safety factor 1.5", [0.5, 0.5, 2.0, 2.0, 3.0, 3.0]))

    def test_con_dos_piezas_empatadas_manda_la_primera_y_se_dice_que_la_arregla(self):
        """Un robot simétrico: el mismo coeficiente, a millonésimas, en las dos patas."""
        lanzar, fila = self.t / "lanzar", O._fila_seccion
        self.dejar(P2.ficheros("holds"), lanzar)
        entradas, extra = C.entradas_de(P2.PETICION_AGUANTA)
        with mock.patch.object(O, "_fila_seccion", lambda *a: {**fila(*a), "safety_factor": 0.05}):
            rec, _, _ = self.correr(entradas, {**extra, "section_step_mm": 5}, lanzar=lanzar)
        self.assertEqual({f["part"] for f in rec["data"]["sections"] if f["safety_factor"]}, {"muslo", "tibia"})
        self.assertEqual(rec["code"], "section_does_not_hold")
        self.assertIn("Part muslo does not hold", rec["message"])
        self.assertIn("It would hold with 20 times less stress in that section", rec["message"])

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
