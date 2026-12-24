"""Leer una pieza en STL (comun/malla.py): binario y ASCII, qué es un sólido y qué no, y la lectura hostil (recortes
y bytes cambiados): siempre un rechazo con código o el mismo sólido, nunca una caída."""

from __future__ import annotations

import math
import re
import tempfile
import unittest
from pathlib import Path

import numpy as np

from malla import _comun as C

from talos_trabajadores.comun import malla as M
from talos_trabajadores.comun.codigos import Parada

RECHAZOS = {"unreadable_solid", "solid_not_closed", "several_solids"}


class ConFichero(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="talos_malla_")
        self.t = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def escribir(self, datos: bytes, nombre: str = "pieza.stl") -> Path:
        p = self.t / nombre
        p.write_bytes(datos)
        return p

    def rechazo(self, datos: bytes) -> Parada:
        with self.assertRaises(Parada) as cm:
            M.leer(self.escribir(datos))
        self.assertIn(cm.exception.codigo, RECHAZOS)
        return cm.exception


class Lectura(ConFichero):
    def test_caja_binaria_y_ascii_dan_el_mismo_solido(self):
        v, f = C.caja(0, 0, 0, 30, 20, 10)
        b = M.leer(self.escribir(C.stl_binario(v, f)))
        a = M.leer(self.escribir(C.stl_ascii(v, f), "texto.stl"))
        self.assertEqual((b.formato, a.formato), ("binary", "ascii"))
        self.assertEqual((b.triangulos, len(b.vertices)), (12, 8))
        self.assertEqual(M.medidas(a), M.medidas(b))
        self.assertEqual(M.medidas(b)["volume_mm3"], 6000.0)

    def test_binario_que_empieza_por_solid_se_lee_como_binario(self):
        v, f = C.caja(0, 0, 0, 1, 1, 1)
        P = M.leer(self.escribir(C.stl_binario(v, f, cabecera=b"solid caja exportada en binario")))
        self.assertEqual((P.formato, P.triangulos), ("binary", 12))

    def test_vacio_y_cabecera_que_miente(self):
        p = self.rechazo(b"x" * 80 + (0).to_bytes(4, "little"))
        self.assertEqual(p.codigo, "unreadable_solid")
        self.assertIn("empty", p.valores["reason"])
        v, f = C.caja(0, 0, 0, 1, 1, 1)
        datos = bytearray(C.stl_binario(v, f))
        datos[80:84] = (13).to_bytes(4, "little")             # dice 13 y trae 12
        p = self.rechazo(bytes(datos))
        self.assertEqual(p.codigo, "unreadable_solid")
        self.assertIn("the header says 13 triangles", p.valores["reason"])
        self.assertEqual(self.rechazo(b"").codigo, "unreadable_solid")
        self.assertEqual(self.rechazo(b"solid nada\nendsolid nada\n").codigo, "unreadable_solid")

    def test_cabecera_que_dice_menos_de_los_que_trae_o_bytes_de_mas_tras_el_ultimo(self):
        v, f = C.caja(0, 0, 0, 1, 1, 1)
        datos = bytearray(C.stl_binario(v, f))
        datos[80:84] = (11).to_bytes(4, "little")             # dice 11 y trae 12: no se lee la mitad abierta
        p = self.rechazo(bytes(datos))
        self.assertEqual(p.codigo, "unreadable_solid")
        self.assertIn("the header says 11 triangles", p.valores["reason"])
        p = self.rechazo(C.stl_binario(v, f) + b"\0" * 7)
        self.assertEqual(p.codigo, "unreadable_solid")
        self.assertIn("the header says 12 triangles, which in binary are 684 bytes, and the file has 691",
                      p.valores["reason"])

    def test_un_step_con_extension_stl_lo_dice(self):
        for datos in (b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n", b"\xef\xbb\xbf  ISO-10303-21;\n" + b"x" * 200):
            with self.subTest(datos=datos[:12]):
                p = self.rechazo(datos)
                self.assertEqual(p.codigo, "unreadable_solid")
                self.assertIn("it is a STEP", p.valores["reason"])

    def test_ascii_que_no_cuadra_o_con_letras_en_un_vertice(self):
        v, f = C.caja(0, 0, 0, 1, 1, 1)
        texto = C.stl_ascii(v, f)
        sin_un_vertice = texto.replace(b"vertex", b"vertice", 1)
        self.assertIn("does not add up", self.rechazo(sin_un_vertice).valores["reason"])
        primero = texto.index(b"vertex") + len(b"vertex ")
        letras = texto[:primero] + b"uno" + texto[texto.index(b" ", primero):]
        self.assertIn("that are not numbers", self.rechazo(letras).valores["reason"])

    def test_un_ascii_cuyo_nombre_dice_facet_se_lee_y_uno_con_cola_larga_lo_dice(self):
        # revisión F2b-R, M1 y M2: «solid facet» se rechazaba («no cuadra: 14 facet, 12 endfacet») y un ASCII con más
        # de 4 KB detrás de endsolid se leía como binario («la cabecera dice 1702130277 triángulos»)
        v, f = C.caja(0, 0, 0, 1, 1, 1)
        tri, formato = M.leer_stl(self.escribir(C.stl_ascii(v, f, nombre="facet vertex 1 2 3 endloop")))
        self.assertEqual((len(tri), formato), (12, "ascii"))
        tri, formato = M.leer_stl(self.escribir(C.stl_ascii(v, f) + b" \n" * 3000))
        self.assertEqual((len(tri), formato), (12, "ascii"))
        motivo = self.rechazo(C.stl_ascii(v, f) + b"basura " * 1000).valores["reason"]
        self.assertIn("“endsolid”", motivo)
        self.assertNotIn("the header says", motivo)

    def test_un_ascii_con_bom_utf8_se_lee_como_sin_el(self):
        # revisión F2b-R2, R5: el BOM UTF-8 (EF BB BF) que pone algún editor delante de «solid» hacía leerlo como
        # binario: «la cabecera dice 538976288 triángulos» (los cuatro espacios de las líneas 80 a 84)
        v, f = C.caja(0, 0, 0, 30, 20, 10)
        sin = M.leer(self.escribir(C.stl_ascii(v, f), "sin_bom.stl"))
        for delante in (b"\xef\xbb\xbf", b"\xef\xbb\xbf  \n"):
            with self.subTest(delante=delante):
                con = M.leer(self.escribir(delante + C.stl_ascii(v, f), "con_bom.stl"))
                self.assertEqual((con.formato, con.triangulos), ("ascii", 12))
                self.assertEqual(M.medidas(con), M.medidas(sin))
        motivo = self.rechazo(b"\xef\xbb\xbf" + C.stl_ascii(v, f) + b"basura " * 1000).valores["reason"]
        self.assertIn("“endsolid”", motivo)
        self.assertNotIn("the header says", motivo)

    def test_coordenada_que_no_es_un_numero(self):
        v, f = C.caja(0, 0, 0, 1, 1, 1)
        datos = bytearray(C.stl_binario(v, f))
        datos[84 + 12 + 4: 84 + 12 + 8] = np.float32("nan").tobytes()
        p = self.rechazo(bytes(datos))
        self.assertEqual(p.codigo, "unreadable_solid")
        self.assertIn("NaN or infinity", p.valores["reason"])


class Solido(ConFichero):
    def test_malla_abierta_dice_cuantas_aristas_y_donde(self):
        v, f = C.caja(0, 0, 0, 30, 20, 10)
        p = self.rechazo(C.stl_binario(v, f[1:]))
        self.assertEqual(p.codigo, "solid_not_closed")
        self.assertIn("3 edges with only one triangle", p.valores["reason"])
        self.assertIn("the first one between (", p.valores["reason"])

    def test_dos_cuerpos(self):
        p = self.rechazo(C.stl_binario(*C.juntar(C.caja(0, 0, 0, 1, 1, 1), C.caja(5, 0, 0, 6, 1, 1))))
        self.assertEqual((p.codigo, p.valores["n"]), ("several_solids", 2))

    def test_dos_cuerpos_que_se_tocan_en_un_vertice_son_dos(self):
        p = self.rechazo(C.stl_binario(*C.juntar(C.caja(0, 0, 0, 1, 1, 1), C.caja(1, 1, 1, 2, 2, 2))))
        self.assertEqual((p.codigo, p.valores["n"]), ("several_solids", 2))

    def test_normales_al_reves_todas_o_en_parte(self):
        v, f = C.caja(0, 0, 0, 2, 3, 4)
        p = self.rechazo(C.stl_binario(*C.al_reves(v, f)))
        self.assertEqual(p.codigo, "solid_not_closed")
        self.assertIn("inwards", p.valores["reason"])
        self.assertIn("-24 mm³", p.valores["reason"])
        g = f.copy()
        g[0] = g[0, ::-1]
        p = self.rechazo(C.stl_binario(v, g))
        self.assertEqual(p.codigo, "solid_not_closed")
        self.assertIn("3 edges between two triangles with opposite orientation", p.valores["reason"])

    def test_triangulo_degenerado(self):
        v, f = C.caja(0, 0, 0, 1, 1, 1)
        g = np.vstack([f, [[f[0, 0], f[0, 0], f[0, 1]]]])
        p = self.rechazo(C.stl_binario(v, g))
        self.assertEqual(p.codigo, "solid_not_closed")
        self.assertIn("1 degenerate triangles", p.valores["reason"])
        self.assertIn("no. 13", p.valores["reason"])

    def test_arista_en_tres_triangulos(self):
        v, f = C.caja(0, 0, 0, 1, 1, 1)
        g = np.vstack([f, f[:1]])                           # un triángulo repetido
        p = self.rechazo(C.stl_binario(v, g))
        self.assertEqual(p.codigo, "solid_not_closed")
        self.assertIn("edges in more than two triangles", p.valores["reason"])

    def test_superficie_cerrada_plana_junto_al_cuerpo_se_rechaza(self):
        # dos triángulos espalda con espalda: cada arista en dos triángulos con la orientación bien, volumen 0
        plana = (np.array([[20.0, 0, 0], [21, 0, 0], [20, 1, 0]]), np.array([[0, 1, 2], [0, 2, 1]]))
        p = self.rechazo(C.stl_binario(*C.juntar(C.caja(0, 0, 0, 10, 10, 10), plana)))
        self.assertEqual(p.codigo, "solid_not_closed")
        self.assertIn("1 shells with no volume", p.valores["reason"])

    def test_caja_hueca_es_un_cuerpo_con_su_hueco(self):
        fuera, dentro = C.caja(0, 0, 0, 10, 10, 10), C.al_reves(*C.caja(2, 2, 2, 8, 8, 8))
        P = M.leer(self.escribir(C.stl_binario(*C.juntar(fuera, dentro))))
        self.assertEqual(P.cascaras, 2)
        self.assertEqual(M.medidas(P)["volume_mm3"], 1000.0 - 216.0)

    def test_cuerpo_del_reves_fuera_del_otro_no_es_un_hueco(self):
        p = self.rechazo(C.stl_binario(*C.juntar(C.caja(0, 0, 0, 10, 10, 10),
                                                  C.al_reves(*C.caja(12, 0, 0, 14, 2, 2)))))
        self.assertEqual(p.codigo, "solid_not_closed")
        self.assertIn("that is not a cavity of the other one", p.valores["reason"])

    def test_cuerpo_dentro_del_hueco_de_otro_son_dos(self):
        mallas = C.juntar(C.caja(0, 0, 0, 10, 10, 10), C.al_reves(*C.caja(2, 2, 2, 8, 8, 8)), C.caja(4, 4, 4, 6, 6, 6))
        self.assertEqual(self.rechazo(C.stl_binario(*mallas)).codigo, "several_solids")

    def test_menos_cero_es_cero(self):
        v, f = C.caja(-1, -1, -1, 0, 0, 0)
        tri = np.asarray(v, dtype=np.float32)[f]
        tri[0][tri[0] == 0] = np.float32(-0.0)             # un triángulo con −0 donde los demás tienen 0
        self.assertTrue(np.signbit(tri[0]).sum() > 0)
        P = M.poliedro(tri)
        self.assertEqual(len(P.vertices), 8)


def _segmento_toca_triangulo(p, q, t) -> bool:
    """¿El segmento [p, q] toca el triángulo t (cerrado)? Lados del plano y, si lo cruza, punto dentro (en posición
    general: sin tolerancias)."""
    n = np.cross(t[1] - t[0], t[2] - t[0])
    dp, dq = n @ (p - t[0]), n @ (q - t[0])
    if dp * dq > 0 or dp == dq:
        return False
    x = p + (q - p) * (dp / (dp - dq))
    s = [n @ np.cross(t[(e + 1) % 3] - t[e], x - t[e]) for e in range(3)]
    return min(s) >= 0 or max(s) <= 0


def _se_cruzan_con_un_vertice(A, B) -> bool:
    """Dos triángulos con un solo vértice en común se tocan más allá de él si y solo si el lado de enfrente de ese
    vértice en uno toca al otro: lo que comparten es un tramo desde el vértice por la recta de los dos planos, y su
    otro extremo está en el lado de enfrente de uno de los dos (en posición general)."""
    c = [k for k in range(3) if any(np.array_equal(A[k], x) for x in B)][0]
    d = [k for k in range(3) if np.array_equal(B[k], A[c])][0]
    return (_segmento_toca_triangulo(A[(c + 1) % 3], A[(c + 2) % 3], B)
            or _segmento_toca_triangulo(B[(d + 1) % 3], B[(d + 2) % 3], A))


def octaedro(centro, radio: float) -> tuple:
    v = np.array([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)], dtype=float)
    f = np.array([(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)])
    return v * radio + np.asarray(centro, dtype=float), f


def tetraedro(puntos) -> tuple:
    """El tetraedro de esos cuatro puntos, con sus caras hacia fuera."""
    v = np.asarray(puntos, dtype=float)
    f = np.array([(0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2)])
    centro = v.mean(axis=0)
    fuera = np.einsum("ij,ij->i", np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), v[f].mean(axis=1) - centro)
    return v, np.where((fuera > 0)[:, None], f, f[:, ::-1])


def u_cerrada(alto: float = 4.0) -> tuple:
    """Una U en planta (brazos de x = 2 a 10 y de 2 a 9, de 1 de ancho) sin hueco entre los brazos, extruida `alto`:
    una sola cáscara cerrada y orientada (el vértice (2, 1) del fondo de la U es el mismo para los dos brazos) en la
    que la cara de arriba del brazo de abajo (normal +y) y la de abajo del de arriba (−y) se tocan cara con cara en
    y = 1, x de 2 a 9."""
    planta = [(0, 0), (10, 0), (10, 1), (2, 1), (9, 1), (9, 2), (0, 2)]
    tapa = [(0, 1, 2), (0, 2, 3), (3, 4, 5), (3, 5, 6), (0, 3, 6)]
    n = len(planta)
    v = np.array([(x, y, z) for z in (0.0, alto) for x, y in planta], dtype=float)
    f = [t[::-1] for t in tapa] + [tuple(i + n for i in t) for t in tapa]
    for i in range(n):
        j = (i + 1) % n
        f += [(i, j, j + n), (i, j + n, i + n)]
    return v, np.array(f)


class CrucesYHuecos(ConFichero):
    """Revisión F2b-R, H1 y H2: un hueco tiene que estar entero dentro de la cáscara de fuera sin tocarla, los huecos
    no se pisan ni van uno dentro de otro, y la malla no se corta a sí misma (si no, el volumen, la caja y el centro que
    salen de sumar con signo no son los de ninguna pieza)."""

    CAJA = C.caja(0, 0, 0, 10, 10, 10)

    def no_cerrado(self, v, f) -> str:
        p = self.rechazo(C.stl_binario(v, f))
        self.assertEqual(p.codigo, "solid_not_closed", p.valores)
        return p.valores["reason"]

    def test_hueco_casi_entero_fuera_con_su_primer_vertice_dentro_se_rechaza(self):
        # H1: la caja de 0 a 10 y un hueco de 9 a 100 cuyo primer vértice, (9, 9, 9), cae dentro; antes, -752 571 mm³
        motivo = self.no_cerrado(*C.con_hueco(self.CAJA, C.caja(9, 9, 9, 100, 100, 100), (9, 9, 9)))
        self.assertIn("the total volume comes out as -752571 mm³", motivo)

    def test_hueco_que_sale_por_la_pared_se_rechaza(self):
        # H2: hueco de 2 a 12 en x dentro de la caja de 0 a 10; antes, 640 mm³ (son 712) y la caja hasta x = 12
        motivo = self.no_cerrado(*C.con_hueco(self.CAJA, C.caja(2, 2, 2, 12, 8, 8), (2, 2, 2)))
        self.assertIn("a cavity touches or crosses the outer shell", motivo)

    def test_hueco_que_toca_la_pared_por_dentro_en_una_cara_o_en_un_punto_se_rechaza(self):
        motivo = self.no_cerrado(*C.juntar(self.CAJA, C.al_reves(*C.caja(4, 2, 2, 10, 8, 8))))
        self.assertIn("a cavity touches or crosses the outer shell", motivo)
        motivo = self.no_cerrado(*C.juntar(self.CAJA, C.al_reves(*octaedro((8, 3, 6), 2.0))))   # punta en x = 10
        self.assertIn("a cavity touches or crosses the outer shell near (10; 3; 6)", motivo)

    def test_dos_huecos_que_se_pisan_o_se_tocan_se_rechazan(self):
        # H2: antes, 872 mm³ (son 880)
        motivo = self.no_cerrado(*C.juntar(self.CAJA, C.al_reves(*C.caja(2, 2, 2, 6, 6, 6)),
                                           C.al_reves(*C.caja(4, 4, 4, 8, 8, 8))))
        self.assertIn("two cavities touch or cross each other near (", motivo)
        motivo = self.no_cerrado(*C.juntar(self.CAJA, C.al_reves(*C.caja(2, 2, 2, 5, 8, 8)),
                                           C.al_reves(*C.caja(5, 3, 3, 8, 7, 7))))
        self.assertIn("two cavities touch or cross each other", motivo)

    def test_un_hueco_dentro_de_otro_hueco_se_rechaza(self):
        motivo = self.no_cerrado(*C.juntar(self.CAJA, C.al_reves(*C.caja(2, 2, 2, 8, 8, 8)),
                                           C.al_reves(*C.caja(4, 4, 4, 6, 6, 6))))
        self.assertIn("a cavity (-8 mm³) is inside another cavity", motivo)

    def test_un_hueco_que_comparte_un_vertice_con_la_cascara_de_fuera_se_rechaza(self):
        # revisión F2b-R2, m02: el hueco (un tetraedro) tiene una punta en la esquina (0, 0, 0) de la caja, el mismo
        # vértice; el resto, dentro. Sin mirar los vértices de dos cáscaras se aceptaba (la revisión, antes de R1); con
        # R1, se rechaza por otro motivo («un cuerpo con las normales hacia dentro que no es un hueco del otro»)
        hueco = C.al_reves(*tetraedro([(0, 0, 0), (3, 1, 1), (1, 3, 1), (1, 1, 3)]))
        v, f = C.juntar(self.CAJA, hueco)
        self.assertEqual(len(np.unique(v.astype(np.float32), axis=0)), len(v) - 1)      # un vértice en común
        motivo = self.no_cerrado(v, f)
        self.assertIn("a cavity touches or crosses the outer shell near (0; 0; 0)", motivo)

    def test_dos_caras_de_la_misma_cascara_que_se_tocan_mirandose_se_rechazan(self):
        # revisión F2b-R2, m05: la U cerrada es una sola cáscara, cerrada y orientada, pero sus dos brazos se tocan cara
        # con cara (en el mismo plano, mirando a lados opuestos). En una malla cerrada con los vértices unidos, ese
        # contacto no va solo: por su borde libre (el final del brazo de arriba, en x = 9, y las tapas) otros triángulos
        # tocan la cara de enfrente a lo largo de un tramo, y eso también es un cruce. Sin mirar los coplanarios que se
        # miran, se rechaza igual pero por el borde («cerca de (9; 1; 2,25)», 3,5 mm); con ellos, el cruce más largo es
        # el contacto entero (el rectángulo de 8 × 4 de y = 1: 8,94 mm de diagonal)
        motivo = self.no_cerrado(*u_cerrada())
        self.assertIn("the mesh cuts through itself near (6; 1; 2) (the crossing spans up to 8.94427 mm", motivo)

    def test_el_prisma_de_la_estrella_se_corta_a_si_mismo_y_se_rechaza(self):
        # H2: antes, 734,73 mm³ (son 561,29)
        motivo = self.no_cerrado(*C.prisma_estrella())
        self.assertIn("the mesh cuts through itself", motivo)
        self.assertIn("near (", motivo)

    def test_un_pincho_que_atraviesa_la_pared_de_enfrente_se_rechaza_y_uno_que_no_llega_no(self):
        # el pincho pasa 0,5 o 0,05 mm: la curva del cruce mide ~0,06 o ~0,006 mm, más que lo que se tolera (0,001)
        for pasa in (0.5, 0.05):
            with self.subTest(pasa=pasa):
                self.assertIn("the mesh cuts through itself", self.no_cerrado(*C.pincho(pasa)))
        P = M.leer(self.escribir(C.stl_binario(*C.pincho(-0.05))))
        self.assertEqual(P.cascaras, 1)

    def test_un_cruce_cuya_curva_mide_menos_de_una_micra_se_tolera(self):
        # el caso de pie_planta.stl de F1b (un vértice que asoma 6,9e-5 mm por un triángulo casi plano): aquí, el
        # pincho pasa 5e-5 mm y la curva del cruce mide ~6e-6 mm; el volumen que cambia, menos de 1e-15 mm³
        P = M.leer(self.escribir(C.stl_binario(*C.pincho(5e-5))))
        self.assertEqual(P.cascaras, 1)

    def test_las_bipiramides_sobre_una_estrella_y_la_aleta_sin_grueso_se_rechazan(self):
        # revisión F2b-R2, R1: todos sus cruces de más de un punto son entre triángulos con un vértice en común, y esos
        # pares no se miraban: pasaban con 489,82 mm³ (son 374,19), 506,20, y 1000 mm³ con la caja hasta z = 14
        for nombre, ((v, f), motivo, antes) in C.mallas_de_la_revision2().items():
            with self.subTest(malla=nombre, antes=antes):
                self.assertIn(motivo, self.no_cerrado(v, f))

    def test_la_aleta_sin_grueso_no_cambia_el_volumen_y_si_la_caja(self):
        # sus dos lados se pliegan uno sobre otro (comparten una arista y miran a lados opuestos, en el mismo plano):
        # quien cruza por ahí cruza los dos y el número de vueltas no cambia, así que la suma con signo da los 1000
        # mm³ del cubo; la caja de los vértices, en cambio, llega a la punta (z = 14). Se rechaza porque sus pies pisan
        # la tapa más allá del vértice que comparten con ella (pares con un vértice en común)
        v, f = C.cubo_con_aleta()
        x = M.propiedades(*M.unir_vertices(np.asarray(v, dtype=np.float32)[f]))
        self.assertAlmostEqual(x["volume"], 1000.0, places=9)
        self.assertEqual(float(x["max"][2]), 14.0)
        motivo = self.no_cerrado(v, f)
        self.assertRegex(motivo, r"the mesh cuts through itself near \([3-7](\.\d+)?; 5; 10\) \(the crossing spans ")

    def test_la_bipiramide_con_el_ecuador_movido_una_y_diez_micras_se_sigue_rechazando(self):
        # p18 de la revisión: con el ecuador movido al azar ± 1 µm pasaban 14 de 20; ahora ninguna. Las caras de una
        # cúspide se cruzan igual (de la cúspide a donde se cortan sus aristas del ecuador, unos 5 mm): mover el
        # ecuador micras no lo cambia
        azar = np.random.default_rng(20261203)
        for n, paso in ((5, 2), (7, 3)):
            for mueve in (1e-3, 1e-2):
                for k in range(10):
                    with self.subTest(estrella=f"{{{n}/{paso}}}", micras=mueve * 1e3, k=k):
                        malla = C.bipiramide(n, paso, ecuador=azar.uniform(-mueve, mueve, n))
                        motivo = self.no_cerrado(*malla)
                        self.assertIn("the mesh cuts through itself", motivo)
                        abarca = float(re.search(r"spans up to ([0-9.]+) mm", motivo).group(1))
                        self.assertGreater(abarca, 1.0)

    def test_la_bipiramide_pentagonal_de_control_se_acepta_con_su_volumen(self):
        P = M.leer(self.escribir(C.stl_binario(*C.bipiramide(5, 1))))
        self.assertEqual(M.medidas(P)["volume_mm3"], 792.54707)
        P = M.leer(self.escribir(C.stl_binario(*C.mover(*C.bipiramide(5, 1), (3, -2, 7), (1, 2, 3), 37.0))))
        self.assertAlmostEqual(M.medidas(P)["volume_mm3"], 792.54707, places=3)

    def test_dos_triangulos_con_un_vertice_en_comun_cuentan_solo_si_comparten_algo_mas(self):
        # A, en z = 0 y mirando a +z, contra triángulos con el mismo primer vértice (el origen): en su plano y
        # mirando a -z, uno en la cuña de enfrente (solo el vértice), uno dentro de la suya y uno con un lado sobre el
        # suyo (se pisan); fuera del plano, uno que la cruza por dentro (tramo de 0,53 mm) y uno que la cruza por la
        # cuña de enfrente (solo el vértice)
        o = (0.0, 0.0, 0.0)
        otros = {"enfrente": [o, (0, -1, 0), (-1, 0, 0)], "inside": [o, (1, 2, 0), (2, 1, 0)],
                 "lado_sobre_lado": [o, (2, 0, 0), (0, -1, 0)], "cruza": [o, (0.5, 0.25, 0.5), (0.25, 0.5, -0.5)],
                 "cruza_enfrente": [o, (-0.5, -0.25, 0.5), (-0.25, -0.5, -0.5)]}
        v = np.array([o, (1, 0, 0), (0, 1, 0)] + [p for t in otros.values() for p in t[1:]], dtype=float)
        f = np.array([[0, 1, 2]] + [[0, 3 + 2 * k, 4 + 2 * k] for k in range(len(otros))])
        b = np.arange(1, len(f))
        uno = np.ones(len(b), dtype=bool)
        i, p1, p2 = M._cortes(v, f, np.zeros(len(b), dtype=int), b, uno, uno)
        self.assertEqual({list(otros)[k] for k in i.tolist()}, {"inside", "lado_sobre_lado", "cruza"})
        k = list(i).index(list(otros).index("cruza"))
        self.assertAlmostEqual(float(np.linalg.norm(p2[k] - p1[k])), math.sqrt(2 * 0.375 ** 2), places=12)

    def test_los_pares_con_un_vertice_en_comun_que_no_se_miran_no_se_cruzan_frente_a_mirarlos_todos(self):
        # icosferas pequeñas (r 5, 80 y 320 triángulos) con los vértices movidos al azar (σ de 0,3 a 3 mm): unas se
        # cruzan entre triángulos con un vértice en común y otras no. Fuerza bruta: todos esos pares, mirados con un
        # cruce de segmento y triángulo hecho aquí (el lado de enfrente del vértice común de uno toca al otro). Camino
        # nuevo: solo los de los vértices cuya estrella no se ve llana (_estrellas_llanas), con _cortes. Los dos dan
        # los mismos pares. Medido: 5 056 pares que se cruzan; 12 594 pares sin mirar y 39 606 mirados
        azar = np.random.default_rng(20261203)
        cruzan = saltados = mirados = 0
        for k in range(60):
            v, f = C.esfera((0, 0, 0), 5.0, 1 + k % 2)
            v = v + azar.normal(size=v.shape) * (0.3, 1.0, 2.0, 3.0)[k % 4]
            i, j = np.triu_indices(len(f), 1)
            comunes = (f[i][:, :, None] == f[j][:, None, :]).sum(axis=(1, 2))
            a, b = i[comunes == 1], j[comunes == 1]
            bruta = {(x, y) for x, y in zip(a.tolist(), b.tolist()) if _se_cruzan_con_un_vertice(v[f[x]], v[f[y]])}
            comun = np.array([np.intersect1d(f[x], f[y])[0] for x, y in zip(a, b)])
            mira = ~M._estrellas_llanas(v, f)[comun]
            hay, _, _ = M._cortes(v, f, a[mira], b[mira], np.ones(int(mira.sum()), dtype=bool),
                                  uno=np.ones(int(mira.sum()), dtype=bool))
            nuevo = set(zip(a[mira][hay].tolist(), b[mira][hay].tolist()))
            self.assertEqual(nuevo, bruta, f"malla {k}")
            cruzan, saltados, mirados = cruzan + len(bruta), saltados + int((~mira).sum()), mirados + int(mira.sum())
        self.assertGreater(cruzan, 50)
        self.assertGreater(saltados, 5000)
        self.assertGreater(mirados, 5000)

    def test_la_busqueda_por_rejilla_da_cada_par_de_cajas_que_se_tocan_una_vez_frente_a_la_fuerza_bruta(self):
        # triángulos sueltos de tamaños de 0,01 a 10 mm (cuatro niveles de la rejilla, grandes entre pequeños) y
        # algunos que se tocan justo en el borde de su caja: todos los pares cuyas cajas se tocan, cada uno una vez
        azar = np.random.default_rng(20261202)
        n = 1500
        centro = azar.uniform(0, 3, (n, 3))
        tam = np.where(azar.uniform(size=n) < 0.93, 10 ** azar.uniform(-2, -1, n), 10 ** azar.uniform(-1, 1, n))
        v = (centro[:, None, :] + azar.normal(size=(n, 3, 3)) * tam[:, None, None]).reshape(-1, 3)
        v[3:30:3] = v[:27:3] + [tam[0] * 3, 0, 0]          # vértices que caen justo en la cara de otra caja
        f = np.arange(3 * n).reshape(n, 3)
        lo, hi = M._cajas(v, f)
        ext = (hi - lo).max(axis=1)
        niveles = np.ceil(np.log2(ext / (2 * np.percentile(ext, 90))))
        self.assertGreaterEqual(int(niveles.max()), 4)       # la rejilla usa al menos cinco niveles
        vistos = []
        for a, b in M._pares(lo, hi):
            cerca = (np.maximum(lo[a], lo[b]) <= np.minimum(hi[a], hi[b])).all(axis=1)
            vistos += [(min(x, y), max(x, y)) for x, y in zip(a[cerca].tolist(), b[cerca].tolist())]
        i, j = np.triu_indices(n, 1)
        todos = (np.maximum(lo[i], lo[j]) <= np.minimum(hi[i], hi[j])).all(axis=1)
        self.assertEqual(len(vistos), len(set(vistos)), "un par salió dos veces")
        self.assertEqual(set(vistos), set(zip(i[todos].tolist(), j[todos].tolist())))
        self.assertGreater(len(vistos), 500)

    def test_mallas_buenas_con_caras_planas_partidas_y_giradas_no_dan_cruces_falsos(self):
        # una caja con cada cara en 2048 triángulos, girada: en float32 las caras ya no son planas y los triángulos
        # vecinos de vecinos quedan casi en el mismo plano; y la caja hueca girada
        import trimesh

        m = trimesh.Trimesh(*self.CAJA)
        for _ in range(5):
            m = m.subdivide()
        for v, f in ((np.asarray(m.vertices), np.asarray(m.faces)),
                     C.juntar(self.CAJA, C.al_reves(*C.caja(2, 2, 2, 8, 8, 8)))):
            g = C.mover(v, f, (13.7, -4.1, 2.9), (1, 2, 3), 37.0)
            P = M.leer(self.escribir(C.stl_binario(*g)))
            self.assertGreater(M.medidas(P)["volume_mm3"], 700)

    def test_tapas_en_abanico_giradas_no_dan_cruces_falsos(self):
        # revisión F2b-R2, R1: los triángulos de un abanico comparten el vértice del centro y ahora esos pares se miran
        # si su estrella no se ve llana; en float32 y girada, la tapa ya no es plana del todo. Cilindros de trimesh
        # (tapas en abanico desde el centro) de 128 y 4000 lados, R 20 y 10 de alto, girados
        for lados in (128, 4000):
            with self.subTest(lados=lados):
                v, f = C.mover(*C.cilindro_z(0, 0, 0, 10, 20.0, lados), (13.7, -4.1, 2.9), (1, 2, 3), 37.0)
                P = M.leer(self.escribir(C.stl_binario(v, f)))
                poligono = lados / 2 * 400 * math.sin(2 * math.pi / lados) * 10
                self.assertAlmostEqual(M.medidas(P)["volume_mm3"] / poligono, 1.0, places=5)


class LecturaHostil(ConFichero):
    """Cada recorte del STL binario de una caja y cada byte de su cabecera, su contador y su primer triángulo cambiado a
    0x00, 0x7F, 0x80 y 0xFF: o un rechazo con su código, o (si lo cambiado no es del sólido: el texto de la cabecera, la
    normal guardada o el atributo, o el valor no cambia) el mismo sólido. Nunca otra excepción."""

    def setUp(self):
        super().setUp()
        self.v, self.f = C.caja(-1.5, 0, 0, 30, 20, 10)
        self.datos = C.stl_binario(self.v, self.f)
        self.bien = M.medidas(M.leer(self.escribir(self.datos)))

    def leer(self, datos: bytes):
        try:
            return M.medidas(M.leer(self.escribir(datos)))
        except Parada as p:
            self.assertIn(p.codigo, RECHAZOS)
            return p

    def test_cada_recorte_se_rechaza(self):
        for n in range(len(self.datos)):
            with self.subTest(bytes=n):
                r = self.leer(self.datos[:n])
                self.assertIsInstance(r, Parada)
                self.assertEqual(r.codigo, "unreadable_solid")

    def test_bytes_cambiados(self):
        for i in range(84 + 50):
            for byte in (0x00, 0x7F, 0x80, 0xFF):
                datos = bytearray(self.datos)
                datos[i] = byte
                with self.subTest(byte=i, valor=byte):
                    r = self.leer(bytes(datos))
                    vertices = 84 + 12 <= i < 84 + 48
                    if 80 <= i < 84:
                        mismo = datos[80:84] == self.datos[80:84]
                    elif vertices:
                        antes = np.frombuffer(self.datos[96:132], dtype="<f4")
                        despues = np.frombuffer(bytes(datos[96:132]), dtype="<f4")
                        mismo = bool(np.all(antes == despues))
                    else:
                        mismo = True                       # cabecera, normal guardada, atributo: no son del sólido
                    if mismo:
                        self.assertEqual(r, self.bien)
                    else:
                        self.assertIsInstance(r, Parada)


class Medidas(ConFichero):
    def test_caja_girada_da_la_inercia_de_la_formula(self):
        a, b, c = 30.0, 20.0, 10.0
        v, f = C.mover(*C.caja(-a / 2, -b / 2, -c / 2, a / 2, b / 2, c / 2), (5, 7, 3), (0, 0, 1), 30)
        m = M.medidas(M.leer(self.escribir(C.stl_binario(v, f))))
        r = np.array([[math.cos(math.pi / 6), -math.sin(math.pi / 6), 0], [math.sin(math.pi / 6),
                                                                          math.cos(math.pi / 6), 0], [0, 0, 1]])
        esperado = r @ np.diag([b * b + c * c, a * a + c * c, a * a + b * b]) @ r.T / 12
        self.assertAlmostEqual(m["volume_mm3"], a * b * c, places=3)
        np.testing.assert_allclose(m["center_mm"], [5, 7, 3], atol=1e-5)
        np.testing.assert_allclose(np.array(m["inertia_per_mass_mm2"]), esperado, atol=2e-4)
        self.assertLess(m["inertia_per_mass_mm2"][0][1], 0)           # producto con su signo (−∫xy dV / V), como OCCT
        self.assertAlmostEqual(m["area_mm2"], 2 * (a * b + b * c + a * c), places=3)

    def test_esfera_fina_se_acerca_a_la_de_la_formula(self):
        v, f = C.esfera((1, 2, 3), 5.0, 5)
        m = M.medidas(M.leer(self.escribir(C.stl_binario(v, f))))
        exacto = 4 / 3 * math.pi * 125
        self.assertLess(m["volume_mm3"], exacto)             # los vértices en la esfera: el poliedro queda dentro
        self.assertGreater(m["volume_mm3"], exacto * 0.998)
        np.testing.assert_allclose(m["center_mm"], [1, 2, 3], atol=1e-4)
        np.testing.assert_allclose(np.diag(m["inertia_per_mass_mm2"]), [2 / 5 * 25] * 3, rtol=3e-3)


if __name__ == "__main__":
    unittest.main()
