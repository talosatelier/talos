"""La puerta sobre G-code de verdad: cada clase lamina en el momento sus probetas con el proyecto neutro y los ajustes
fijados en `gcode_fino._comun.FIJOS` (incluido extruder_offset = 0x0). Solo corren con BAMBU_APPIMAGE.

El laminado no es determinista en unas pocas líneas de movimiento: se afirman niveles, reglas, códigos e ids, no
cifras exactas del G-code."""

from __future__ import annotations

import importlib
import json
import re
import shutil
import time
import zipfile
from pathlib import Path

from talos_trabajadores import puerta as PU
from talos_trabajadores.gcode_fino import analizar
from talos_trabajadores.gcode_fino import mutaciones as MU

from . import _comun as C
from ._comun import GC


def desplazamiento(lam: dict, stl: Path) -> list:
    """STL → cama de la parte que casa con `stl`."""
    return analizar(lam["3mf"], [stl], solo_colocar=True, solo_stl=True)["entradas"]["stl"][0]["desplazamiento_a_cama"]


def mover_vertice(src: Path, dst: Path, dz: float = 0.01) -> Path:
    """Copia del 3MF con el primer vértice de su primera malla subido dz (mismo G-code)."""
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as o:
        hecho = False
        for n in z.namelist():
            b = z.read(n)
            if n.endswith(".model") and not hecho:
                t = b.decode()
                m = re.search(r'<vertex x="[^"]+" y="[^"]+" z="([^"]+)"', t)
                if m:
                    t = t[:m.start(1)] + f"{float(m.group(1)) + dz:.6f}" + t[m.end(1):]
                    b, hecho = t.encode(), True
            o.writestr(n, b)
    assert hecho
    return dst


def correr_x(base: Path, destino: Path, capas: set, dx: float) -> Path:
    """Capa corrida: suma dx a toda X de los movimientos (G0–G3) de esas capas."""
    def cambio(g):
        out, capa = [], 0
        for ln in g.split("\n"):
            if ln.startswith("; CHANGE_LAYER"):
                capa += 1
            if capa in capas and ln[:3] in ("G0 ", "G1 ", "G2 ", "G3 "):
                cod, _, com = ln.partition(";")
                cod = re.sub(r"(?<=\s)X(-?[\d.]+)", lambda m: f"X{float(m.group(1)) + dx:.3f}", cod)
                ln = cod + (";" + com if com else "")
            out.append(ln)
        return "\n".join(out)
    return MU.cambiar_gcode(base, destino, cambio)


class ConPuerta(GC.ConLaminado):
    """Una carpeta por prueba dentro de la de la clase, y la orden con esa carpeta como base."""

    def setUp(self):
        self.t = self.tmp / self.id().rsplit(".", 1)[1]
        self.t.mkdir(parents=True, exist_ok=True)

    def mirar(self, tmf, stls=(), *extra, salida="s", aceptados="a.json", json_=True) -> tuple:
        rc, out = C.orden("mirar", "--3mf", tmf, *sum((["--stl", s] for s in stls), []), "--salida", self.t / salida,
                          "--aceptados", self.t / aceptados, "--base", self.t, *(["--json"] if json_ else []), *extra)
        return rc, out, (json.loads(out) if json_ else None)

    def aceptar(self, ident, salida="s", motivo="sabido") -> int:
        rc, txt = C.orden("aceptar", ident, "--recibo", self.t / salida / "gcode_fino.json", "--aceptados",
                          self.t / "a.json", "--motivo", motivo, "--base", self.t)
        self.assertEqual(rc, 0, txt)
        return rc

    def recibo(self, salida="s") -> dict:
        return json.loads((self.t / salida / "gcode_fino.json").read_text())

    def assertMismaForma(self, sembrado: dict, real: dict):
        """Las claves del hallazgo sembrado de `_comun` = las del hallazgo crudo de verdad (sin las que pone la puerta)."""
        crudo = {k: v for k, v in real.items() if k not in ("nivel", "regla_nivel", "grupo", "familia", "zona")}
        self.assertEqual(C.claves(sembrado), C.claves(crudo), (sembrado, crudo))


@C.requiere_bambu
@C.requiere_corte
class Pasa(ConPuerta):
    """hueco_0_38 + pared_1_0 como partes de un objeto: pasa con 35 a mirar (15 de hueco abierto, 20 de pared)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lam = cls.laminar(("hueco_0_38", "pared_1_0"))
        cls.stl = {Path(s).stem: s for s in cls.lam["stl"]}
        cls.d = desplazamiento(cls.lam, cls.stl["hueco_0_38"])

    def soldado(self, nombre, capas=(6,), desde=(0.19, 3.0), hasta=(0.19, 6.0)) -> Path:
        actual = self.lam["3mf"]
        for c in capas:
            actual = MU.soldar(actual, self.t / f"{nombre}_{c}.3mf", c, desde, hasta, ancho=0.5, desplaza=self.d)
        return actual

    def test_pared_de_dos_perimetros_y_hueco_abierto_de_0_38_son_a_mirar_y_la_puerta_pasa(self):
        r = PU.mirar(self.lam["3mf"], self.lam["stl"], base=self.t, reloj=C.reloj)
        self.assertEqual(C.niveles(r, "paredes"), {("a_mirar", "nivel_pared_perimetros_min")})
        self.assertEqual(C.niveles(r, "huecos"), {("a_mirar", "nivel_hueco_abierto")})
        self.assertEqual(r["codigo"], 1)
        self.assertEqual((r["puerta"]["codigo"], r["puerta"]["veredicto"]), (0, "pasa"))
        self.assertIn("PASSES WITH 35 TO REVIEW [rc 0]", r["puerta"]["linea"])
        g = r["comprobaciones"]["paredes"]["grupos"][0]
        self.assertTrue(g["texto"].startswith("2 perimeters: meets the minimum (fails with < 2) but not the rule of "
                                              "3 lines (pared_min_lineas 3)"), g["texto"])
        hs = r["comprobaciones"]["huecos"]["hallazgos"]
        self.assertTrue(all(abs(h["detalle"]["ancho_hueco_mm"] - 0.38) <= 0.02 for h in hs))
        self.assertMismaForma(C.pared(1, 0, 0, grosor=1.0), r["comprobaciones"]["paredes"]["hallazgos"][0])
        self.assertMismaForma(C.hueco(1, 0, 0), hs[0])

    def test_hueco_soldado_a_mano_en_una_capa_es_falla_y_las_demas_capas_a_mirar(self):
        r = PU.mirar(self.soldado("s6"), self.lam["stl"], base=self.t, reloj=C.reloj)
        hs = {h["capa"]: h for h in r["comprobaciones"]["huecos"]["hallazgos"]}
        self.assertNotEqual(hs[6]["detalle"]["estado"], "abierto")
        self.assertEqual((hs[6]["nivel"], hs[6]["regla_nivel"]), ("falla", "nivel_hueco_soldado"))
        self.assertTrue(all(h["nivel"] == "a_mirar" for c, h in hs.items() if c != 6))
        self.assertEqual((r["puerta"]["codigo"], r["puerta"]["veredicto"]), (1, "falla"))

    def test_aceptar_la_soldadura_pasa_la_puerta_y_cambiar_la_malla_la_caduca(self):
        sold = self.soldado("s6")
        rc, out, j = self.mirar(sold)
        self.assertEqual(rc, 1)
        fid = next(p["familia"] for p in j["peores"] if p["nivel"] == "falla")
        self.aceptar(fid, motivo="soldadura a mano de la prueba")
        rc, out, j = self.mirar(sold)
        self.assertEqual(rc, 0, j["veredicto"])
        self.assertTrue(any(x["id"] == fid for x in j["aceptados"]))
        rc, out, j = self.mirar(mover_vertice(sold, self.t / "movido.3mf"))
        self.assertEqual(rc, 1, j["veredicto"])
        c = next(x for x in j["caducados"] if x["id"] == fid)
        self.assertEqual(c["por"], ["geometría"])
        rc, out, j = self.mirar(sold, (), "--umbral-lineas", "4")
        self.assertEqual(rc, 1)
        c = next(x for x in j["caducados"] if x["id"] == fid)
        self.assertEqual(c["por"], ["proceso"])
        self.assertTrue(any("pared_min_lineas 3 → 4" in x for x in c["detalle"]), c)

    def test_familia_aceptada_no_cubre_la_misma_soldadura_en_otra_capa(self):
        uno = self.soldado("u", capas=(3,), desde=(0.19, 4.0), hasta=(0.19, 5.0))
        rc, out, j = self.mirar(uno)
        self.assertEqual(rc, 1)
        for f in [x["id"] for c in self.recibo()["comprobaciones"].values() for x in c["familias"]
                  if x["nivel"] == "falla"]:
            self.aceptar(f)
        self.assertEqual(self.mirar(uno)[0], 0)
        dos = MU.soldar(uno, self.t / "dos.3mf", 12, (0.19, 4.0), (0.19, 5.0), ancho=0.5, desplaza=self.d)
        rc, out, _ = self.mirar(dos, json_=False)
        self.assertEqual(rc, 1, out[:600])
        self.assertIn("new in an accepted family (not covered): 1", out.splitlines()[0])

    def test_grupo_aceptado_que_empeora_ya_no_cubre(self):
        corto = self.soldado("c", capas=(3,), desde=(0.19, 4.5), hasta=(0.19, 5.5))
        largo = self.soldado("l", capas=(3,), desde=(0.19, 3.0), hasta=(0.19, 7.0))
        self.assertEqual(self.mirar(corto)[0], 1)
        g = next(x for x in self.recibo()["comprobaciones"]["huecos"]["grupos"] if x["nivel"] == "falla")
        self.aceptar(g["id"])
        self.assertEqual(self.mirar(corto)[0], 0)
        rc, out, j = self.mirar(largo, salida="l")
        gl = next(x for x in self.recibo("l")["comprobaciones"]["huecos"]["grupos"] if x["nivel"] == "falla")
        self.assertEqual(rc, 1, j["veredicto"])
        self.assertEqual(gl["id"], g["id"])          # misma capa y mismo centro: el mismo grupo
        self.assertEqual(j["n_empeorados"], 1, j["veredicto"])
        self.assertTrue(any(x.startswith("medida ") for x in j["empeorados"][0]["empeora"]), j["empeorados"])

    def test_rango_de_capas_no_da_nunca_0(self):
        rc, txt, _ = self.mirar(self.lam["3mf"], (), "--capas", "3-4", json_=False)
        self.assertEqual(rc, 2)
        self.assertIn("PARTIAL", txt)
        rc, txt, _ = self.mirar(self.soldado("s6"), (), "--capas", "6-6", salida="p", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("PARTIAL", txt)

    def test_sin_salida_deja_el_recibo_junto_al_3mf_y_dice_donde(self):
        tmf = self.t / "base.3mf"
        shutil.copy(self.lam["3mf"], tmf)
        rc, txt = C.orden("mirar", "--3mf", tmf, "--base", self.t)
        self.assertEqual(rc, 0, txt)
        self.assertTrue((self.t / "gcode_fino_base" / "gcode_fino.json").is_file())
        self.assertIn("Complete receipt: gcode_fino_base/gcode_fino.json", txt)


@C.requiere_bambu
@C.requiere_corte
class Trio(ConPuerta):
    """cubo_20 + pared_1_0 + hueco_0_20: el hueco de 0,20 falla (no imprimible) y la pared queda a mirar."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lam = cls.laminar(("cubo_20", "pared_1_0", "hueco_0_20"))
        cls.stl = {Path(s).stem: s for s in cls.lam["stl"]}

    def test_hueco_de_0_20_falla_por_no_imprimible_y_la_pared_queda_a_mirar(self):
        r = PU.mirar(self.lam["3mf"], self.lam["stl"], base=self.t, reloj=C.reloj)
        self.assertEqual(C.niveles(r, "huecos"), {("falla", "nivel_hueco_no_imprimible")})
        self.assertEqual(C.niveles(r, "paredes"), {("a_mirar", "nivel_pared_perimetros_min")})
        hs = r["comprobaciones"]["huecos"]["hallazgos"]
        self.assertTrue(all(abs(h["detalle"]["ancho_hueco_mm"] - 0.2) <= 0.02 for h in hs))
        self.assertEqual(r["puerta"]["codigo"], 1)
        self.assertEqual(C.rutas_absolutas(r, (str(self.tmp), str(Path.home()))), [])

    def test_ids_y_zonas_iguales_entre_ejecuciones_y_con_1_o_4_procesos(self):
        a = PU.mirar(self.lam["3mf"], self.lam["stl"], base=self.t)
        b = PU.mirar(self.lam["3mf"], self.lam["stl"], base=self.t)
        c = PU.mirar(self.lam["3mf"], self.lam["stl"], base=self.t, procesos=4)
        self.assertEqual(C.ids(a), C.ids(b))
        self.assertEqual(C.ids(a), C.ids(c))
        self.assertTrue(a["zonas"])

    def test_mirar_escribe_el_recibo_entero_a_fichero_y_por_pantalla_solo_el_resumen(self):
        rc, out, j = self.mirar(self.lam["3mf"], self.lam["stl"])
        self.assertEqual(rc, 1)
        self.assertLess(len(out), 8000)
        self.assertEqual(j["recibo"], "s/gcode_fino.json")
        rec = self.recibo()
        h = rec["comprobaciones"]["huecos"]["hallazgos"][0]
        for k in ("nivel", "regla_nivel", "grupo", "familia", "zona"):
            self.assertIn(k, h)
        self.assertEqual(C.rutas_absolutas(rec, (str(self.tmp), str(Path.home()))), [])
        L = [x for x in C.orden("resumen", self.t / "s" / "gcode_fino.json", "--base", self.t)[1].splitlines()
             if re.match(r"\s*\d+\. F-", x)]
        self.assertTrue(any("hueco_0_20" in x for x in L), L)            # tres partes: cada fila dice la suya

    def test_parcial_con_solo_stl_da_1_si_hay_fallas_y_2_si_no(self):
        rc, out, _ = self.mirar(self.lam["3mf"], [self.stl["hueco_0_20"]], "--solo-stl", json_=False)
        self.assertEqual(rc, 1)
        self.assertIn("FAILS", out.splitlines()[0])
        self.assertIn("PARTIAL", out.splitlines()[0])
        rc, out, _ = self.mirar(self.lam["3mf"], [self.stl["pared_1_0"]], "--solo-stl", salida="p", json_=False)
        self.assertEqual(rc, 2)
        self.assertIn("PARTIAL", out.splitlines()[0])

    def test_contorno_borrado_y_capa_corrida_son_falla_y_un_ancho_bajado_a_mirar(self):
        cubo = self.stl["cubo_20"]
        import trimesh
        b = trimesh.load_mesh(str(cubo)).bounds
        centro = (float(b[1][0]), float((b[0][1] + b[1][1]) / 2))
        m = MU.borrar_circulo(self.lam["3mf"], self.t / "circulo.3mf", centro=centro, radio=1.5, capas=range(8, 13),
                              desplaza=desplazamiento(self.lam, cubo))
        r = PU.mirar(m, self.lam["stl"], base=self.t)
        hs = [h for h in r["comprobaciones"]["detalle"]["hallazgos"] if h["pieza"] == "cubo_20"]
        self.assertTrue(hs and {h["capa"] for h in hs} <= set(range(8, 13)), [h["capa"] for h in hs])
        self.assertEqual({h["nivel"] for h in hs}, {"falla"})
        self.assertMismaForma(C.detalle(1, 0, 0), hs[0])
        g = PU.mirar(correr_x(self.lam["3mf"], self.t / "corrida.3mf", {5}, 0.15), self.lam["stl"], base=self.t)
        self.assertEqual({h["nivel"] for h in g["comprobaciones"]["sobra"]["hallazgos"]}, {"falla"})
        self.assertIn("falla", {h["nivel"] for h in g["comprobaciones"]["detalle"]["hallazgos"]})
        self.assertMismaForma(C.sobra(1, 0, 0), g["comprobaciones"]["sobra"]["hallazgos"][0])
        a = PU.mirar(MU.bajar_ancho(self.lam["3mf"], self.t / "ancho.3mf", capa=10, nuevo=0.05), self.lam["stl"],
                     base=self.t)
        self.assertEqual({h["nivel"] for h in a["comprobaciones"]["anchos"]["hallazgos"]}, {"a_mirar"})
        self.assertMismaForma(C.ancho(1, 0, 0), a["comprobaciones"]["anchos"]["hallazgos"][0])


@C.requiere_bambu
@C.requiere_corte
class HuecosYAleta(ConPuerta):
    def test_hueco_con_un_tramo_de_0_20_falla_por_su_ancho_minimo_y_su_mediana_sigue_en_0_38(self):
        lam = self.laminar(("hueco_0_38_tramo_0_20",))
        r = PU.mirar(lam["3mf"], lam["stl"], base=self.t)
        hs = r["comprobaciones"]["huecos"]["hallazgos"]
        self.assertTrue(hs and {h["detalle"]["estado"] for h in hs} == {"abierto"})
        self.assertTrue(all(abs(h["detalle"]["ancho_hueco_min_mm"] - 0.2) <= 0.02 for h in hs))
        self.assertTrue(all(h["detalle"]["largo_bajo_imprimible_mm"] >= 2.5 for h in hs))
        self.assertEqual({round(h["detalle"]["ancho_hueco_mm"], 2) for h in hs}, {0.38})
        self.assertEqual(C.niveles(r, "huecos"), {("falla", "nivel_hueco_no_imprimible")})
        self.assertIn("it does not print open", r["comprobaciones"]["huecos"]["grupos"][0]["texto"])
        lam = self.laminar(("hueco_0_38",))
        u = PU.mirar(lam["3mf"], lam["stl"], base=self.t)
        hs = u["comprobaciones"]["huecos"]["hallazgos"]
        self.assertEqual([h["detalle"]["largo_bajo_imprimible_mm"] for h in hs], [0.0] * len(hs))
        self.assertEqual((C.niveles(u, "huecos"), u["puerta"]["codigo"]), ({("a_mirar", "nivel_hueco_abierto")}, 0))

    def test_aleta_de_0_09_sin_cordones_falla_y_la_cobertura_que_manda_es_la_del_rasgo(self):
        lam = self.laminar(("aleta_0_09",))
        r = PU.mirar(lam["3mf"], lam["stl"], base=self.t)
        hs = r["comprobaciones"]["paredes"]["hallazgos"]
        self.assertTrue(hs)
        self.assertEqual(C.niveles(r, "paredes"), {("falla", "nivel_pared_perimetros_min")})
        self.assertEqual(r["puerta"]["codigo"], 1)
        ra = [h for h in hs if h["detalle"]["forma"] == "rasgo"]
        self.assertTrue(ra and all(h["cobertura_rasgo"]["cubierta"] is not None and h["cobertura_rasgo"]["cubierta"] < 0.1
                                   for h in ra))
        self.assertMismaForma(C.pared(1, 0, 0, perimetros=0, forma="rasgo"), ra[0])

    def test_un_hueco_entre_dos_partes_las_lista_a_las_dos_y_pasa_con_a_mirar(self):
        lam = self.laminar(("dos_partes",))
        r = PU.mirar(lam["3mf"], lam["stl"], base=self.t)
        hs = r["comprobaciones"]["huecos"]["hallazgos"]
        self.assertTrue(hs and all(len(h["detalle"]["piezas"]) == 2 for h in hs))
        self.assertEqual((r["puerta"]["codigo"], C.niveles(r, "huecos")), (0, {("a_mirar", "nivel_hueco_abierto")}))


@C.requiere_bambu
@C.requiere_corte
class Bancos(ConPuerta):
    def test_las_aletas_mas_finas_que_la_capa_sin_extruir_en_z_son_falla(self):
        lam = self.laminar(("banco_paredes",))
        r = PU.mirar(lam["3mf"], lam["stl"], base=self.t)
        hs = [h for h in r["comprobaciones"]["detalle_z"]["hallazgos"] if h["pieza"] == "aletas"]
        self.assertTrue(hs)
        self.assertEqual({h["nivel"] for h in hs}, {"falla"})
        self.assertMismaForma(C.detalle_z(1, 0, 0), hs[0])

    def test_muesca_compacta_tiene_de_ancho_minimo_su_ancho_y_no_su_profundidad(self):
        lam = self.laminar(("banco_huecos",))
        r = PU.mirar(lam["3mf"], lam["stl"], base=self.t)
        comp = [h for h in r["comprobaciones"]["huecos"]["hallazgos"] if h["detalle"]["forma"].startswith("compacto")
                and h["pieza"] in ("ranuras", "ranuras_someras")]
        self.assertTrue(any(h["detalle"]["ancho_circulo_inscrito_mm"] < 0.2 and h["detalle"]["ancho_hueco_mm"] >= 0.3
                            for h in comp))
        for h in comp:
            d = h["detalle"]
            self.assertAlmostEqual(d["ancho_hueco_min_mm"], d["ancho_hueco_mm"], delta=0.001)
            # estricto y sin redondear: una muesca de 0,30 cuyo STL (float32) da 0,2999992 en un tramo ≥ 0,12 mm
            # (largo_hueco_ruido) ya es no imprimible
            no_imprimible = d["ancho_hueco_mm"] < 0.3 or (d["ancho_hueco_min_mm"] < 0.3
                                                         and d["largo_bajo_imprimible_mm"] >= 0.12)
            self.assertEqual(h["nivel"] == "falla", no_imprimible or d["estado"] != "abierto",
                             (h["xy"], d, h["nivel"]))


@C.requiere_bambu
@C.requiere_corte
class Trasladar(ConPuerta):
    """La misma pieza (hueco con tramo de 0,20 y aleta de 0,09) laminada en tres sitios de la cama (junto a un cubo que
    fija la colocación): mismos ids de grupo, familia y zona, y las aceptaciones del primero cubren a los demás."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import trimesh
        from talos_trabajadores.laminado import laminar_proyecto
        cls.lams = []
        for k, (dx, dy) in enumerate(((0.0, 0.0), (7.31, 3.07), (13.77, -9.41))):
            d = cls.tmp / f"tras{k}"
            (d / "stl").mkdir(parents=True)
            ancla = importlib.import_module("test_parts.cubo_20").generar(d / "stl")
            piezas = (importlib.import_module("test_parts.hueco_0_38_tramo_0_20").generar(d / "stl") +
                      importlib.import_module("test_parts.aleta_0_09").generar(d / "stl"))
            movidas = []
            for i, p in enumerate(piezas):
                m = trimesh.load_mesh(str(p), process=False)
                m.apply_translation([30 + dx, 20 * i + dy, 0])
                (d / "movidas").mkdir(exist_ok=True)
                m.export(str(d / "movidas" / p.name))
                movidas.append(d / "movidas" / p.name)
            laminar_proyecto(cls.neutro, d / "laminado.3mf", d, dict(GC.FIJOS), ancla + movidas, appimage=GC.appimage(),
                             tiempo_max=300)
            cls.lams.append((d / "laminado.3mf", ancla + piezas))

    def test_trasladar_la_pieza_en_la_cama_no_cambia_ids_y_las_aceptaciones_siguen_cubriendo(self):
        tmf, stls = self.lams[0]
        rc, out, j = self.mirar(tmf, stls, salida="o")
        rec = self.recibo("o")
        self.assertEqual(rc, 1)
        fam = [f["id"] for c in rec["comprobaciones"].values() for f in c["familias"] if f["nivel"] == "falla"]
        self.assertTrue(fam)
        for f in fam:
            self.aceptar(f, salida="o", motivo="prueba de traslado")
        falla0 = {k: sorted(v) for k, v in C.ids(rec).items() if k != "hallazgos"}
        for k, (tmf, stls) in enumerate(self.lams):
            with self.subTest(sitio=k):
                rc, out, _ = self.mirar(tmf, stls, salida=f"m{k}", json_=False)
                r = self.recibo(f"m{k}")
                self.assertEqual(rc, 0, out.splitlines()[0])
                self.assertIn("; zones with failures: 0;", out.splitlines()[0])
                ids = {k2: sorted(v) for k2, v in C.ids(r).items() if k2 != "hallazgos"}
                for k2 in falla0:
                    self.assertLessEqual(set(falla0[k2]) - {i for i in falla0[k2] if i.startswith("G-an")},
                                         set(ids[k2]), k2)
                q = json.loads(C.orden("consultar", self.t / f"m{k}" / "gcode_fino.json", "--que", "zonas", "--nivel",
                                       "falla", "--json")[1])
                self.assertEqual(q["total"], 0)


@C.requiere_bambu
@C.requiere_corte
class Placa(ConPuerta):
    """placa_muchos_rasgos de 12 × 10 celdas: miles de hallazgos repetidos (120 ranuras de 0,20 y 120 aletas de 0,09 en
    sus 10 capas). Medido el 28-11-2026: mirar 15 s, consultar ~1 s; topes ~5× lo medido."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lam = cls.laminar((("placa_muchos_rasgos", {"n": 12, "m": 10}),))
        cls.base = cls.tmp / "placa"
        cls.base.mkdir()
        t0 = time.time()
        cls.rc, cls.out = C.orden("mirar", "--3mf", cls.lam["3mf"], *sum((["--stl", s] for s in cls.lam["stl"]), []),
                                  "--salida", cls.base / "s", "--aceptados", cls.base / "a.json", "--base", cls.base,
                                  "--json")
        cls.segundos = time.time() - t0
        cls.rec = cls.base / "s" / "gcode_fino.json"
        cls.r = json.loads(cls.rec.read_text())

    def q(self, *args) -> dict:
        rc, out = C.orden("consultar", self.rec, "--base", self.base, "--json", *args)
        self.assertEqual(rc, 0, out[:300])
        return json.loads(out)

    def test_el_resumen_de_miles_de_hallazgos_cabe_en_8000_caracteres_en_texto_y_json(self):
        n = sum(c["n_hallazgos"] for c in self.r["comprobaciones"].values())
        self.assertGreater(n, 3000)
        self.assertEqual(self.rc, 1)
        self.assertLess(self.segundos, 120, self.segundos)
        j = json.loads(self.out)
        self.assertLess(len(self.out), 8000)
        self.assertEqual(list(j)[0], "veredicto")
        self.assertEqual(sum(f["hallazgos"] for f in j["tabla"]), n)
        n_fam = sum(len(c["familias"]) for c in self.r["comprobaciones"].values())
        self.assertEqual(len(j["peores"]), min(10, n_fam))
        self.assertEqual((j["recibo"], j["entrada"]["3mf"]), ("s/gcode_fino.json", "laminado.3mf"))
        rc, txt = C.orden("resumen", self.rec, "--base", self.base)
        self.assertLess(len(txt), 8000)
        self.assertTrue(txt.startswith("PUERTA ") and "[rc 1]" in txt.splitlines()[0])

    def test_el_resumen_es_el_mismo_con_la_carpeta_en_una_ruta_corta_o_larga(self):
        corta = self.t / "c"
        larga = self.t / ("x" * 120) / ("y" * 120) / "c"
        salidas = []
        for d in (corta, larga):
            shutil.copytree(self.base, d)
            salidas.append(C.orden("resumen", d / "s" / "gcode_fino.json", "--base", d, "--json")[1])
            self.assertNotIn(str(d), salidas[-1])
        self.assertEqual(salidas[0], salidas[1])
        self.assertEqual(json.loads(salidas[0]), json.loads(C.orden("resumen", self.rec, "--base", self.base,
                                                                    "--json")[1]))

    def test_las_120_ranuras_iguales_son_una_familia_y_las_aletas_fallan_en_todas_sus_capas(self):
        f = [x for x in self.r["comprobaciones"]["huecos"]["familias"] if x["nivel"] == "falla"]
        self.assertEqual([(x["n_grupos"], x["regla_nivel"]) for x in f], [(120, "nivel_hueco_no_imprimible")])
        self.assertIn("× 120", C.orden("resumen", self.rec, "--base", self.base)[1])
        gs = [g for g in self.r["comprobaciones"]["paredes"]["grupos"] if g["nivel"] == "falla"]
        self.assertTrue(gs)
        self.assertGreaterEqual(max(g["capa_fin"] - g["capa_ini"] + 1 for g in gs), 10)

    def test_consultar_filtra_pagina_y_no_pasa_de_8000_caracteres_en_poco_tiempo(self):
        t0 = time.time()
        j = self.q("--tipo", "huecos")
        dt = time.time() - t0
        self.assertEqual(j["total"], self.r["comprobaciones"]["huecos"]["n_hallazgos"])
        self.assertLess(dt, 5.0, dt)
        j = self.q("--capas", "3-4", "--tipo", "paredes")
        self.assertTrue(j["total"] and all(3 <= x["capa"] <= 4 for x in j["filas"]))
        j = self.q("--nivel", "falla")
        g, f = j["filas"][0]["grupo"], j["filas"][0]["familia"]
        self.assertEqual({x["grupo"] for x in self.q("--grupo", g)["filas"]}, {g})
        self.assertEqual({x["familia"] for x in self.q("--familia", f)["filas"]}, {f})
        p1, p2 = self.q("--tipo", "paredes", "--limite", "20"), self.q("--tipo", "paredes", "--limite", "20",
                                                                      "--desde", "20")
        self.assertEqual((len(p1["filas"]), p1["siguiente"], p2["desde"]), (20, 20, 20))
        self.assertFalse({json.dumps(x) for x in p1["filas"]} & {json.dumps(x) for x in p2["filas"]})
        rc, out = C.orden("consultar", self.rec, "--limite", "100000", "--json", "--base", self.base)
        j = json.loads(out)
        self.assertLess(len(out), 8000)
        self.assertEqual((j["siguiente"], j["total"]), (len(j["filas"]), sum(c["n_hallazgos"] for c in
                                                                              self.r["comprobaciones"].values())))
        self.assertEqual(C.orden("consultar", self.rec, "--limite", "0")[0], 2)

    def test_consultar_zonas_sin_recalcular_en_poco_tiempo(self):
        t0 = time.time()
        rc, out = C.orden("consultar", self.rec, "--base", self.base, "--json", "--que", "zonas", "--nivel", "falla")
        dt = time.time() - t0
        q = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertLess(len(out), 8000)
        self.assertGreater(q["total"], 0)
        self.assertTrue(q["filas"], q["nota"])           # la zona de 567 grupos no cabe entera: sale recortada
        self.assertLess(dt, 5.0, dt)
        zona = next(x for x in self.r["zonas"] if x["hallazgos"]["falla"])
        z = zona["id"]
        self.assertEqual({x["familia"] for x in self.q("--zona", z, "--que", "familias")["filas"]}, set(zona["familias"]))
        self.assertGreater(zona["repeticion"]["islas"], 100)
        rc, txt = C.orden("consultar", self.rec, "--zona", "Z-0000000000")
        self.assertEqual(rc, 2)
        self.assertIn("is not in the receipt", txt)
