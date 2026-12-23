"""Pruebas de scripts/dibujar_conjunto.py y scripts/rasterizar.py.

- Rasterizador (numpy, con el Python que corre las pruebas; sin numpy se saltan diciéndolo): lo de delante tapa a lo
  de detrás desde las dos isométricas contrarias, una caja dentro de una U se ve por la boca y no a través de la
  pared, una arista tapada no pinta, y el corte enseña lo de dentro.
- La rodilla de verdad (como proceso, con el Python de .venv: cadquery y matplotlib; sin .venv se saltan): qué cuerpo
  se ve en píxeles concretos de las vistas, el corte z=8, los mismos bytes en dos pasadas y el tiempo de una lámina
  atada a dos núcleos. Las de antes siguen: un PNG por ángulo, solo el 0 sin juntas, y sale con 2 si encaja rechaza."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SCRIPTS = RAIZ / "scripts"
GUION = SCRIPTS / "dibujar_conjunto.py"
PYTHON = RAIZ / ".venv" / "bin" / "python"
PNG = b"\x89PNG\r\n\x1a\n"
FACTOR = float(os.environ.get("TALOS_PRUEBAS_FACTOR_TIEMPO", "1"))

try:
    import numpy as np
    sys.path.insert(0, str(SCRIPTS))
    import dibujar_conjunto as D
    import rasterizar as R
except ImportError as e:              # el python3 del CI no trae numpy
    np = R = D = None
    SIN_NUMPY = f"no numpy in this Python ({e})"
else:
    SIN_NUMPY = ""


def caja(x0, y0, z0, x1, y1, z1):
    """Los 12 triángulos de una caja, orientados hacia fuera."""
    v = np.array([[(x0, x1)[i], (y0, y1)[j], (z0, z1)[k]] for i in (0, 1) for j in (0, 1) for k in (0, 1)], float)
    caras = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    centro = v.mean(axis=0)
    tris = []
    for a, b, c, d in caras:
        for t in ((a, b, c), (a, c, d)):
            p = v[list(t)]
            n = np.cross(p[1] - p[0], p[2] - p[0])
            tris.append(p if n @ (p.mean(axis=0) - centro) > 0 else p[::-1])
    return np.array(tris)


def escena(*cajas):
    """(triángulos, cuerpo de cada uno, lo, hi) de una lista de (cuerpo, caja)."""
    tris = np.concatenate([t for _, t in cajas])
    cuerpo = np.concatenate([np.full(len(t), k) for k, t in cajas])
    p = tris.reshape(-1, 3)
    return tris, cuerpo, p.min(axis=0) - 1, p.max(axis=0) + 1


@unittest.skipIf(SIN_NUMPY, SIN_NUMPY)
class Rasterizador(unittest.TestCase):
    def ver(self, tris, cuerpo, lo, hi, direccion, arriba=(0, 0, 1), corte=None):
        cam = R.camara(direccion, arriba, lo, hi, 8.0)
        return cam, R.rasterizar(cam, tris, cuerpo, corte)

    def test_la_caja_de_delante_tapa_a_la_de_detras_desde_las_dos_isometricas(self):
        for arriba in ((0, 0, 1), (0, -1, 0)):
            d = D.iso_delante(arriba)
            atras = caja(-7, -7, -7, 7, 7, 7)
            delante = caja(-5, -5, -5, 5, 5, 5) + 25 * d   # una más pequeña, 25 mm hacia el que mira por delante
            tris, cuerpo, lo, hi = escena((0, atras), (1, delante))
            colores = np.array([[0.9, 0.1, 0.1], [0.1, 0.1, 0.9]])
            for direccion, gana in ((d, 1), (-d, 0)):
                cam, img = self.ver(tris, cuerpo, lo, hi, direccion, arriba)
                f, c = cam.pixel(np.zeros(3))
                self.assertEqual(cam.pixel(25 * d), (f, c))   # las dos caen en el mismo píxel
                self.assertEqual(int(img.ids[f, c]), gana, (arriba, direccion))
                rgb = R.pintar(cam, img, tris, colores)[f, c]
                self.assertGreater(rgb[2 * gana], 3 * rgb[2 - 2 * gana], rgb)   # el color es el del que gana
                # desde delante la grande asoma alrededor de la pequeña; desde detrás la grande la tapa entera
                self.assertEqual(set(np.unique(img.ids).tolist()) - {-1}, {0, 1} if gana else {0})

    def test_una_caja_dentro_de_una_u_se_ve_por_la_boca_y_no_a_traves_de_la_pared(self):
        u = np.concatenate([caja(-10, -10, 0, 10, 10, 2), caja(-10, -10, 0, -8, 10, 15), caja(8, -10, 0, 10, 10, 15)])
        dentro = caja(-3, -3, 2, 3, 3, 6)
        tris, cuerpo, lo, hi = escena((0, u), (1, dentro))
        cam, img = self.ver(tris, cuerpo, lo, hi, (0, 0, 1), arriba=(0, 1, 0))    # por la boca
        self.assertEqual(int(img.ids[cam.pixel((0, 0, 0))]), 1)
        for direccion in ((1, 0, 0), (-1, 0, 0)):                                   # por las paredes
            cam, img = self.ver(tris, cuerpo, lo, hi, direccion)
            f, c = cam.pixel((0, 0, 4))
            self.assertEqual(int(img.ids[f, c]), 0)
            self.assertAlmostEqual(float(img.prof[f, c]), 10.0, places=6)      # la cara de fuera de la pared
            self.assertFalse((img.ids == 1).any())                                # ni un píxel de la caja

    def test_una_arista_tapada_no_pinta_y_la_que_se_ve_si(self):
        abajo = caja(-10, -10, 0, 10, 10, 5)
        encima = caja(-5, -5, 10, 5, 5, 15)
        tris, cuerpo, lo, hi = escena((0, abajo), (1, encima))
        cam, img = self.ver(tris, cuerpo, lo, hi, (0, 0, 1), arriba=(0, 1, 0))
        linea = np.array([(-10, 0, 5), (10, 0, 5)], float)        # sobre la cara de arriba de la caja de abajo
        cuadrado = np.array([(-5, -5, 15), (5, -5, 15), (5, 5, 15), (-5, 5, 15), (-5, -5, 15)], float)
        ar = R.aristas(cam, img, [linea, cuadrado], [0, 1])
        f0, c0 = cam.pixel((-4.5, 1.0, 0))
        f1, c1 = cam.pixel((4.5, -1.0, 0))
        zona = ar[min(f0, f1):max(f0, f1) + 1, min(c0, c1):max(c0, c1) + 1]
        self.assertGreater(zona.size, 100)
        self.assertFalse((zona == 0).any(), "the edge of the lower box is drawn under the upper one")
        for x in (-8, 8):                                        # fuera de la de arriba sí se ve
            f, c = cam.pixel((x, 0, 0))
            self.assertTrue((ar[f - 1:f + 2, c - 1:c + 2] == 0).any(), x)
        f, c = cam.pixel((0, -5, 0))                             # el borde de la de arriba se ve
        self.assertTrue((ar[f - 1:f + 2, c - 1:c + 2] == 1).any())

    def test_el_corte_quita_lo_de_delante_y_ensena_lo_de_dentro(self):
        # Una caja hueca (seis paredes de 1 mm) con una caja maciza dentro, cortada a z = 5 y vista desde +z
        hueca = np.concatenate([caja(-10, -10, -10, 10, 10, -9), caja(-10, -10, 9, 10, 10, 10),
                                caja(-10, -10, -9, -9, 10, 9), caja(9, -10, -9, 10, 10, 9),
                                caja(-9, -10, -9, 9, -9, 9), caja(-9, 9, -9, 9, 10, 9)])
        tris, cuerpo, lo, hi = escena((0, hueca), (1, caja(-2, -2, -2, 2, 2, 2)))
        cam, img = self.ver(tris, cuerpo, lo, hi, (0, 0, 1), arriba=(0, 1, 0))
        centro, suelo, pared = cam.pixel((0, 0, 0)), cam.pixel((6, 0, 0)), cam.pixel((9.5, 0, 0))
        self.assertEqual(int(img.ids[centro]), 0)                  # sin corte, la tapa de la caja hueca tapa
        cam, img = self.ver(tris, cuerpo, lo, hi, (0, 0, 1), arriba=(0, 1, 0), corte=(2, 5.0))
        self.assertEqual((int(img.ids[centro]), float(img.prof[centro]), bool(img.trasera[centro])), (1, 2.0, False))
        self.assertEqual((int(img.ids[suelo]), float(img.prof[suelo]), bool(img.trasera[suelo])), (0, -9.0, False))
        self.assertEqual((int(img.ids[pared]), bool(img.trasera[pared])), (0, True))    # la pared cortada, rayada
        self.assertAlmostEqual(float(img.prof[pared]), 5.0, places=6)                 # en el plano del corte

    def test_lo_cortado_tapa_las_aristas_de_detras(self):
        tris, cuerpo, lo, hi = escena((0, caja(-10, -10, -10, 10, 10, 10)))
        cam, img = self.ver(tris, cuerpo, lo, hi, (0, 0, 1), arriba=(0, 1, 0), corte=(2, 5.0))
        lado = cam.pixel((6, 0, 0))
        self.assertTrue(img.trasera[lado])
        self.assertAlmostEqual(float(img.prof[lado]), 5.0, places=6)
        fondo = np.array([(-8, 6, -10), (8, 6, -10)], float)       # en la cara de abajo, lejos de la silueta
        borde = np.array([(10, -10, -10), (10, 10, -10)], float)    # en la silueta: se ve
        ar = R.aristas(cam, img, [fondo, borde], [0, 0], corte=(2, 5.0))
        f, c = cam.pixel((0, 6, 0))
        self.assertFalse((ar[f - 3:f + 4, c - 3:c + 4] >= 0).any())
        f, c = cam.pixel((10, 0, 0))
        self.assertTrue((ar[f - 1:f + 2, c - 1:c + 2] == 0).any())

    def test_el_corte_de_un_tornillo_metido_en_un_plato_macizo_ensena_el_tornillo(self):
        # Como la ficha del servo: el plato es un disco sin agujeros y el vástago del tornillo entra en él. Cortado,
        # en el vástago se ve el tornillo (el de menos volumen), no la cara de arriba del plato que queda debajo.
        plato = caja(-10, -10, 0, 10, 10, 4)
        tornillo = caja(-1, -1, -2, 1, 1, 6)
        tris, cuerpo, lo, hi = escena((0, plato), (1, tornillo))
        for corte, prof in (((2, 3.0), 3.0), ((2, 5.0), 5.0)):
            cam, img = self.ver(tris, cuerpo, lo, hi, (0, 0, 1), arriba=(0, 1, 0), corte=corte)
            centro, lado = cam.pixel((0, 0, 0)), cam.pixel((5, 0, 0))
            self.assertEqual(int(img.ids[centro]), 1, corte)
            self.assertTrue(img.trasera[centro])
            self.assertAlmostEqual(float(img.prof[centro]), prof, places=6)
            esperado_lado = (0, 3.0) if corte[1] < 4 else (0, 4.0)     # a z=5 el plato ya no se corta: su cara de arriba
            self.assertEqual((int(img.ids[lado]), round(float(img.prof[lado]), 6)), esperado_lado, corte)
            self.assertEqual(bool(img.trasera[lado]), corte[1] < 4)
        # visto desde el lado que se queda (desde −z), el corte no pinta tapas
        cam, img = self.ver(tris, cuerpo, lo, hi, (0, 0, -1), arriba=(0, 1, 0), corte=(2, 3.0))
        self.assertFalse(img.trasera.any())
        self.assertEqual(int(img.ids[cam.pixel((0, 0, 0))]), 1)              # la punta del tornillo asoma por debajo

    def test_mismas_entradas_mismos_pixeles(self):
        tris, cuerpo, lo, hi = escena((0, caja(-5, -5, -5, 5, 5, 5)), (1, caja(0, 0, 0, 8, 8, 8)))
        d = D.iso_delante((0, 0, 1))
        a = self.ver(tris, cuerpo, lo, hi, d)[1]
        b = self.ver(tris, cuerpo, lo, hi, d)[1]
        self.assertTrue(np.array_equal(a.tri, b.tri) and np.array_equal(a.prof, b.prof))

    def test_corte_mal_escrito(self):
        self.assertEqual(D.leer_corte("z=8"), (2, 8.0))
        self.assertEqual(D.leer_corte("X=-1.5"), (0, -1.5))
        for malo in ("8", "w=3", "z=", "z=ocho"):
            with self.assertRaises(ValueError):
                D.leer_corte(malo)


# ----------------------------------------------------------------------------------------------------------------
# La rodilla de verdad, con el Python de .venv
# ----------------------------------------------------------------------------------------------------------------
SONDA = r"""
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import numpy as np
import dibujar_conjunto as D
base = Path(sys.argv[2])
G, m = D.leer(base / "conjunto.json", base)
arriba = D.arriba_de(m.c)
consultas = json.loads(sys.argv[3])
angulos = sorted({q["angulo"] for q in consultas})
por_angulo = {a: D.cuerpos_a(G, m, "rodilla", a) for a in angulos}
limites = D.limites_de(por_angulo.values())
mallas = {a: D.malla(cs) for a, cs in por_angulo.items()}
zonas = {a: D.zonas_a(G, m, "rodilla", a) for a in angulos}
out = []
for q in consultas:
    ma = mallas[q["angulo"]]
    v = D.vista(ma, D.vistas(arriba)[q["vista"]][1], arriba, limites, q.get("corte"))
    if "en_zona" in q:                 # las zonas de las fichas encima: ¿qué píxeles tapan y de qué color quedan?
        sin = v.rgb.copy()
        v = D.con_zonas(v, zonas[q["angulo"]], q.get("corte"))
        r0 = {"en_zona": [bool(v.zona[v.cam.pixel(p)]) for p in q["en_zona"]],
              "rgb": [[round(float(x), 3) for x in v.rgb[v.cam.pixel(p)]] for p in q["en_zona"]],
              "rgb_sin": [[round(float(x), 3) for x in sin[v.cam.pixel(p)]] for p in q["en_zona"]],
              "leyenda": sorted({e for _, e, _, _ in zonas[q["angulo"]]}), "pixeles": int(v.zona.sum())}
        out.append(r0)
        continue
    nombre = lambda i: ma.nombres[i] if i >= 0 else None
    r = {"en": [nombre(int(v.img.ids[v.cam.pixel(p)])) for p in q.get("puntos", [])]}
    mitad = v.img.ids[: v.cam.alto // 2]
    r["arriba"] = {ma.nombres[int(i)]: int(n) for i, n in zip(*np.unique(mitad[mitad >= 0], return_counts=True))}
    r["abajo"] = {ma.nombres[int(i)]: int(n) for i, n in zip(*np.unique(v.img.ids[v.cam.alto // 2:],
                                                                         return_counts=True)) if i >= 0}
    if "silueta" in q:                 # qué se ve dentro de la silueta de un cuerpo dibujado solo
        import rasterizar as R
        sel = ma.cuerpo == ma.nombres.index(q["silueta"])
        dentro = R.rasterizar(v.cam, ma.tris[sel], ma.cuerpo[sel]).ids >= 0
        ids = v.img.ids[dentro]
        r["silueta"] = {ma.nombres[int(i)]: int(n) for i, n in zip(*np.unique(ids, return_counts=True))}
    out.append(r)
print(json.dumps(out))
"""


@unittest.skipUnless(PYTHON.is_file(), ".venv is missing: bash trabajadores/probar.sh --solo-montar")
class DibujarConjunto(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="talos-dibujar-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def probeta(self, nombre: str) -> Path:
        base = self.tmp / nombre
        base.mkdir()
        r = subprocess.run([str(PYTHON), str(RAIZ / "probetas" / f"{nombre}.py"), "--salida", str(base)],
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        return base

    def dibujar(self, base: Path, *args: str, salida: Path | None = None, prefijo=()):
        salida = salida or self.tmp / "salida"
        orden = [*prefijo, str(PYTHON), str(GUION), str(base / "conjunto.json"), str(base), str(salida), *args]
        return subprocess.run(orden, capture_output=True, text=True, timeout=600), salida

    def sondear(self, base: Path, consultas: list) -> list:
        r = subprocess.run([str(PYTHON), "-c", SONDA, str(SCRIPTS), str(base), json.dumps(consultas)],
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_la_rodilla_a_dos_angulos_deja_dos_png_no_vacios(self):
        r, salida = self.dibujar(self.probeta("conjunto_rodilla"), "--angulos", "0", "-60")
        self.assertEqual(r.returncode, 0, r.stderr)
        esperados = sorted(["rodilla_0.png", "rodilla_menos60.png"])
        self.assertEqual(sorted(p.name for p in salida.iterdir()), esperados)
        self.assertEqual([Path(x).name for x in r.stdout.split()], ["rodilla_0.png", "rodilla_menos60.png"])
        for p in salida.iterdir():
            datos = p.read_bytes()
            self.assertTrue(datos.startswith(PNG), p)
            self.assertGreater(len(datos), 10_000, p)

    def test_la_pata_con_el_servo_de_la_cadera_al_reves_gira_su_cuerpo_con_el_muslo(self):
        # encargo D2: el servo de la cadera lleva `actuador_cuerpo_en: hijo`; su cuerpo (x −5…15, y −10…0, z −5…5
        # colocado) gira con el muslo +90° alrededor de +Y por el origen (x' = z, z' = −x) y su salida se queda con
        # la cadera
        base = self.probeta("conjunto_pata_dos_servos")
        r, salida = self.dibujar(base, "--junta", "cadera_cabeceo", "--angulos", "0", "90")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(p.name for p in salida.iterdir()),
                         ["pata_dos_servos_0.png", "pata_dos_servos_mas90.png"])
        sonda = ("import json, sys\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\n"
                 "import dibujar_conjunto as D\nbase = Path(sys.argv[2])\nG, m = D.leer(base / 'conjunto.json', base)\n"
                 "out = {}\nfor a in (0, 90):\n"
                 "    for n, _, _, f in D.cuerpos_a(G, m, 'cadera_cabeceo', a):\n"
                 "        out[f'{n}@{a}'] = [round(v, 6) + 0.0 for v in G.caja_exacta(f)]\nprint(json.dumps(out))\n")
        p = subprocess.run([str(PYTHON), "-c", sonda, str(SCRIPTS), str(base)], capture_output=True, text=True,
                           timeout=600)
        self.assertEqual(p.returncode, 0, p.stderr)
        cajas = json.loads(p.stdout)
        self.assertEqual(cajas["servo_cadera.cuerpo@0"], [-5, -10, -5, 15, 0, 5])
        self.assertEqual(cajas["servo_cadera.cuerpo@90"], [-5, -10, -15, 5, 0, 5])
        self.assertEqual(cajas["servo_cadera.salida@90"], cajas["servo_cadera.salida@0"])
        self.assertEqual(cajas["cadera@90"], cajas["cadera@0"])
        self.assertEqual(cajas["muslo@90"], [-5, -12.5, -48, 5, -10, 6])

    def test_un_conjunto_sin_juntas_deja_solo_el_cero(self):
        r, salida = self.dibujar(self.probeta("conjunto_dos_piezas"), "--angulos", "0", "30")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([p.name for p in salida.iterdir()], ["dos_piezas_0.png"])

    def test_un_conjunto_que_encaja_rechaza_sale_con_2_y_su_motivo_sin_dejar_nada(self):
        base = self.probeta("conjunto_rodilla")
        (base / "piezas" / "tibia.step").unlink()
        r, salida = self.dibujar(base)
        self.assertEqual(r.returncode, 2)
        self.assertIn("piezas/tibia.step", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse(salida.exists())

    def test_un_corte_mal_escrito_sale_con_2_sin_dejar_nada(self):
        r, salida = self.dibujar(self.tmp / "no_hace_falta", "--corte", "w=3")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--corte", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertFalse(salida.exists())

    def test_la_rodilla_se_ve_con_lo_de_delante_tapando(self):
        F1, F2 = (8, 7.5, 0), (-8, 7.5, 0)
        consultas = [
            # 0: de frente a 0°: eje, tibia, muslo; las cabezas de arriba no quedan bajo la barra (x = ±8, barra ±6)
            {"angulo": 0, "vista": 2, "puntos": [(0, 0, 0), (0, 30, 0), (0, -15, 0), F1, F2]},
            # 1: isométrica por delante a 0°, con lo que se ve dentro de la silueta del muslo
            {"angulo": 0, "vista": 0, "silueta": "muslo"},
            # 2, 3: a −60° la barra tapa frente_1; con el corte z=8 se ve
            {"angulo": -60, "vista": 2, "puntos": [F1, F2]},
            {"angulo": -60, "vista": 2, "puntos": [F1, F2], "corte": [2, 8.0]},
            # 4, 5: a +60° tapa frente_2
            {"angulo": 60, "vista": 2, "puntos": [F2]},
            {"angulo": 60, "vista": 2, "puntos": [F2], "corte": [2, 8.0]},
            # 6: isométrica por detrás a 0°: la rueda loca sí se ve
            {"angulo": 0, "vista": 1},
        ]
        r = self.sondear(self.probeta("conjunto_rodilla"), consultas)
        eje, tibia, muslo, f1, f2 = r[0]["en"]
        self.assertIn(eje, ["servo_rodilla.salida"] + [f"plato_{i}" for i in range(1, 5)])
        self.assertEqual(tibia, "tibia")
        self.assertEqual(muslo, "muslo")
        self.assertEqual((f1, f2), ("frente_1", "frente_2"))
        # La rueda loca no sale en ningún píxel de la silueta del muslo (lo que le pasaba al dibujo de matplotlib). Ojo:
        # en la mitad de arriba de la imagen sí asoma su canto, de verdad: entre el disco trasero de la tibia y el
        # lado +x del servo (x ≈ 7–8, z ≈ −21), donde nada se pone delante; por eso se mira la silueta y no la mitad.
        iso = r[1]
        self.assertGreater(iso["arriba"].get("muslo", 0), 10_000, iso)
        self.assertGreater(iso["silueta"].get("muslo", 0), 10_000, iso)
        self.assertEqual(iso["silueta"].get("servo_rodilla.apoyo", 0), 0, iso)
        self.assertEqual(r[2]["en"], ["tibia", "frente_2"])
        self.assertEqual(r[3]["en"], ["frente_1", "frente_2"])
        self.assertEqual(r[4]["en"], ["tibia"])
        self.assertEqual(r[5]["en"], ["frente_2"])
        detras = r[6]
        self.assertGreater(detras["arriba"].get("servo_rodilla.apoyo", 0) + detras["abajo"].get("servo_rodilla.apoyo", 0),
                           0, detras)

    def test_las_zonas_de_cable_del_servo_se_ven_en_magenta_encima_de_lo_que_las_tapa_y_salen_en_la_leyenda(self):
        # De frente desde +Z, las dos zonas de cable (x ±6,1…±9,9; y −14…−4; detrás del servo, z −23,5…−19,5) quedan
        # tapadas por el muslo y el servo: se pintan encima, translúcidas y rayadas. El tobillo (0, 42) queda fuera.
        puntos = [(8, -9, -21.5), (-8, -9, -21.5), (0, 42, 0)]
        [r] = self.sondear(self.probeta("conjunto_rodilla"), [{"angulo": 0, "vista": 2, "en_zona": puntos}])
        self.assertEqual(r["en_zona"], [True, True, False])
        self.assertEqual(r["leyenda"], ["free zone: cable (servo_rodilla)"])
        self.assertGreater(r["pixeles"], 500)
        for con, sin in zip(r["rgb"][:2], r["rgb_sin"][:2]):
            self.assertNotEqual(con, sin)
            self.assertGreater(con[0], con[1])            # magenta: más rojo y azul que verde
            self.assertGreater(con[2], con[1])
        self.assertEqual(r["rgb"][2], r["rgb_sin"][2])

    def test_mismos_bytes_en_dos_pasadas_y_una_lamina_en_menos_de_20_s_a_dos_nucleos(self):
        base = self.probeta("conjunto_rodilla")
        prefijo = ()
        if shutil.which("taskset") and {2, 3} <= os.sched_getaffinity(0):
            prefijo = ("taskset", "-c", "2,3")
        t = time.monotonic()
        r1, s1 = self.dibujar(base, "--angulos", "30", "--corte", "z=8", salida=self.tmp / "a", prefijo=prefijo)
        dt = time.monotonic() - t
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertLess(dt, 20 * FACTOR, f"one sheet took {dt:.1f} s")
        r2, s2 = self.dibujar(base, "--angulos", "30", "--corte", "z=8", salida=self.tmp / "b")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertEqual([p.name for p in s1.iterdir()], ["rodilla_mas30_corte_z8.png"])
        self.assertEqual((s1 / "rodilla_mas30_corte_z8.png").read_bytes(), (s2 / "rodilla_mas30_corte_z8.png").read_bytes())


if __name__ == "__main__":
    unittest.main()
