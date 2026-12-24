"""La operación medir contra sus once códigos, con sólidos hechos en la prueba con CadQuery: lo que mide del cubo de 20
y de una L (comparado con la fórmula a mano, no con lo que devuelve OCCT), la malla que saca (binaria, mismos bytes en
cada pasada) o la que se le da (de este sólido o no), y la masa del recibo de se_imprime. Cada recibo, validado contra
contracts/ (recibo.schema.json y `datos` de contracts/ordenes/medir.json)."""

from __future__ import annotations

import hashlib
import json
import unittest

import numpy as np

from talos_trabajadores.medir import PeticionMal, medir

from . import _comun as C

CUBO_GIRO2 = 2 * 20.0 ** 2 / 12            # (b² + c²) / 12 de un cubo de 20 mm: 66,667 mm²


def huella(camino) -> str:
    return hashlib.sha256(camino.read_bytes()).hexdigest()


def giro2_a_mano(cajas) -> tuple:
    """(volumen, centro, tensor de inercia / volumen respecto al centro) de cajas que no se solapan, con la fórmula de
    la caja (V/12 · (b² + c², a² + c², a² + b²)) y Steiner."""
    vol = [(x1 - x0) * (y1 - y0) * (z1 - z0) for x0, y0, z0, x1, y1, z1 in cajas]
    cen = [np.array([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2]) for x0, y0, z0, x1, y1, z1 in cajas]
    v = sum(vol)
    c = sum(vi * ci for vi, ci in zip(vol, cen)) / v
    j = np.zeros((3, 3))
    for vi, ci, (x0, y0, z0, x1, y1, z1) in zip(vol, cen, cajas):
        a, b, h = x1 - x0, y1 - y0, z1 - z0
        j += vi / 12 * np.diag([b * b + h * h, a * a + h * h, a * a + b * b])
        d = ci - c
        j += vi * (d @ d * np.eye(3) - np.outer(d, d))
    return v, c, j / v


class Medidas(C.ConCarpeta):
    def test_el_cubo_de_20_mide_8000_mm3_con_el_centro_en_su_centro_y_sin_laminado_es_a_mirar(self):
        rec, _, salida = self.correr([("solido", self.solido(C.cubo()))])
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("a_mirar", "medido_sin_masa", True))
        self.assertEqual(rec["mensaje"], "Measured: 8000 mm³. No mass: the slicing of the mesh is missing.")
        d = rec["datos"]
        self.assertAlmostEqual(d["volumen_mm3"], 8000.0, places=6)
        self.assertEqual(d["solido"], {"solidos": 1, "caras": 6, "cerrado": True})
        np.testing.assert_allclose(d["caja_mm"]["min"], [-10, -10, 0], atol=1e-9)
        np.testing.assert_allclose(d["caja_mm"]["max"], [10, 10, 20], atol=1e-9)
        np.testing.assert_allclose(d["centro_mm"], [0, 0, 10], atol=1e-9)
        np.testing.assert_allclose(d["giro2_mm2"], np.diag([CUBO_GIRO2] * 3), atol=1e-6)
        self.assertAlmostEqual(d["giro2_mm2"][0][0], 66.667, places=3)
        self.assertEqual(d["masa"], {"valor_g": None, "origen": "sin_laminar", "gramos_soporte": None,
                                     "gramos_borde": None, "impresion_sha256": None})

    def test_la_ele_tiene_el_centro_y_la_inercia_de_la_formula_y_no_los_de_su_caja(self):
        rec = self.correr([("solido", self.solido(C.ele()))])[0]
        self.assertEqual(rec["codigo"], "medido_sin_masa")
        v, c, j = giro2_a_mano(C.CAJAS_ELE)
        d = rec["datos"]
        self.assertAlmostEqual(d["volumen_mm3"], v, places=6)
        np.testing.assert_allclose(d["centro_mm"], c, atol=1e-6)
        np.testing.assert_allclose(d["centro_mm"], [11, 11, 5], atol=1e-6)                    # la caja da (15, 15, 5)
        np.testing.assert_allclose(d["giro2_mm2"], j, atol=1e-6)
        self.assertAlmostEqual(d["giro2_mm2"][0][1], 36.0, places=6)    # −∫(x − cx)(y − cy) dV / V: la L no es simétrica
        self.assertEqual(d["solido"]["caras"], 8)

    def test_stp_en_mayusculas_tambien_es_un_step(self):
        rec = self.correr([("solido", self.solido(C.cubo(), "PIEZA.STP"))])[0]
        self.assertEqual(rec["codigo"], "medido_sin_masa")


class MallaGenerada(C.ConCarpeta):
    def test_sin_malla_saca_un_stl_binario_en_salida_malla_con_su_huella_y_sus_triangulos(self):
        rec, _, salida = self.correr([("solido", self.solido(C.cubo()))])
        m = rec["datos"]["malla"]
        self.assertEqual(m["ruta"], "salida/malla/pieza.stl")
        f = salida.parent / m["ruta"]                     # contexto.ruta_detalle = la carpeta de salida/
        crudo = f.read_bytes()
        self.assertEqual(int.from_bytes(crudo[80:84], "little"), m["triangulos"])
        self.assertEqual(len(crudo), 84 + 50 * m["triangulos"])               # binario, no ASCII
        self.assertEqual(m["triangulos"], 12)
        self.assertEqual(m["sha256"], huella(f))
        self.assertEqual((m["tolerancia_mm"], m["generada"], m["cerrada"]), (0.01, True, True))
        self.assertEqual(rec["umbrales"]["tolerancia_malla_mm"]["origen"], "decision_herramienta")
        self.assertEqual([p.name for p in f.parent.iterdir()], ["pieza.stl"])         # sin temporales

    def test_dos_pasadas_sobre_el_mismo_step_dan_el_mismo_stl_byte_a_byte(self):
        solido = self.solido(C.cubo().fuse(C.caja(-3, -3, 20, 3, 3, 26)).fuse(
            C.cq.Solid.makeCylinder(4, 10, C.cq.Vector(0, 0, 26))))
        a, _, sa = self.correr([("solido", solido)], nombre="a")
        b, _, sb = self.correr([("solido", solido)], nombre="b")
        self.assertEqual((sa.parent / a["datos"]["malla"]["ruta"]).read_bytes(),
                         (sb.parent / b["datos"]["malla"]["ruta"]).read_bytes())
        self.assertEqual(a["datos"], b["datos"])
        self.assertGreater(a["datos"]["malla"]["triangulos"], 100)

    def test_la_tolerancia_pedida_va_a_la_malla_y_a_los_umbrales_con_origen_peticion(self):
        cilindro = C.cq.Solid.makeCylinder(15, 20)
        fino = self.correr([("solido", self.solido(cilindro))], {"tolerancia_malla_mm": 0.005}, nombre="fino")[0]
        basto = self.correr([("solido", self.solido(cilindro))], {"tolerancia_malla_mm": 0.2}, nombre="basto")[0]
        self.assertEqual(fino["umbrales"]["tolerancia_malla_mm"],
                         {"valor": 0.005, "unidad": "mm", "origen": "peticion",
                          "detalle_origen": "tolerancia_malla_mm from the request"})
        self.assertEqual(fino["datos"]["malla"]["tolerancia_mm"], 0.005)
        self.assertGreater(fino["datos"]["malla"]["triangulos"], basto["datos"]["malla"]["triangulos"])


class MallaDada(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        self.pieza = self.solido(C.cubo())

    def con_malla(self, forma, parametros=None, **kw):
        return self.correr([("solido", self.pieza), ("malla", self.malla(forma, **kw))], parametros)[0]

    def test_la_malla_del_mismo_cubo_vale_y_no_se_genera_otra(self):
        rec = self.con_malla(C.cubo())
        self.assertEqual(rec["codigo"], "medido_sin_masa")
        m = rec["datos"]["malla"]
        self.assertEqual((m["ruta"], m["generada"], m["triangulos"]), ("mallas/pieza.stl", False, 12))
        self.assertEqual(m["sha256"], huella(self.lanzar / "mallas/pieza.stl"))
        self.assertLessEqual(m["comprobacion"]["desvio_max_vertices_mm"], 1e-6)
        self.assertEqual(m["comprobacion"]["vertices_mirados"], 8)
        self.assertFalse((self.t / "trabajo" / "salida" / "malla").exists())
        self.assertEqual(rec["umbrales"]["tolerancia_volumen_malla_mm3"]["origen"], "derivado")

    def test_la_malla_del_cubo_de_21_no_vale_para_el_de_20(self):
        rec = self.con_malla(C.cubo(21))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "malla_de_otro_solido"))
        self.assertIn("the mesh is not of this solid", rec["mensaje"].lower())
        self.assertAlmostEqual(rec["datos"]["volumen_mm3"], 8000.0, places=6)   # el sólido sí se midió

    def test_la_malla_del_mismo_cubo_movida_medio_milimetro_no_vale(self):
        rec = self.con_malla(C.cubo().translate(C.cq.Vector(0.5, 0, 0)))
        self.assertEqual(rec["codigo"], "malla_de_otro_solido")
        self.assertIn("bounding box", rec["mensaje"])

    def test_la_malla_del_mismo_cubo_escalada_1_05_no_vale(self):
        rec = self.con_malla(C.cubo().scale(1.05))
        self.assertEqual(rec["codigo"], "malla_de_otro_solido")

    def test_la_malla_de_otra_forma_con_la_misma_caja_no_vale(self):
        agujereado = C.cubo().cut(C.cq.Solid.makeCylinder(3, 20))
        hundido = C.cubo().cut(C.caja(-2, -2, 19.5, 2, 2, 20))           # volumen 8 mm³ menos: lo ven los vértices
        for nombre, forma in (("agujereado", agujereado), ("hundido", hundido)):
            with self.subTest(forma=nombre):
                bb = forma.BoundingBox()
                self.assertEqual((bb.xlen, bb.ylen, bb.zlen), (20, 20, 20))
                rec = self.correr([("solido", self.pieza), ("malla", self.malla(forma, f"mallas/{nombre}.stl"))],
                                  nombre=nombre)[0]
                self.assertEqual(rec["codigo"], "malla_de_otro_solido", rec["mensaje"])

    def test_con_una_tolerancia_grande_pasa_una_malla_basta_y_con_la_de_serie_no(self):
        cilindro = C.cq.Solid.makeCylinder(15, 20)
        pieza = self.solido(cilindro, "cilindro.step")
        # 13 lados por vuelta: la flecha es 15 · (1 − cos(π/13)) = 0,43 mm y faltan ≈ 550 mm³ de volumen
        malla = self.malla(cilindro, "mallas/cilindro.stl", tolerancia=0.5, angular=0.5)
        serie = self.correr([("solido", pieza), ("malla", malla)], nombre="serie")[0]
        holgada = self.correr([("solido", pieza), ("malla", malla)], {"tolerancia_malla_mm": 0.5}, nombre="holgada")[0]
        self.assertEqual(serie["codigo"], "malla_de_otro_solido")
        self.assertIn("volume", serie["mensaje"])
        self.assertIn("bounding box", serie["mensaje"])
        self.assertEqual(holgada["codigo"], "medido_sin_masa")

    def test_un_stl_que_no_se_lee_o_un_fichero_que_no_es_stl_no_valen(self):
        (self.lanzar / "mallas").mkdir()
        (self.lanzar / "mallas/roto.stl").write_bytes(b"solid nada\nfacet normal\n")
        (self.lanzar / "mallas/vacio.stl").write_bytes(b"")
        (self.lanzar / "mallas/pieza.obj").write_bytes(C.stl(C.cubo(), self.t / "x.stl").read_bytes())
        for malla in ("mallas/roto.stl", "mallas/vacio.stl", "mallas/pieza.obj"):
            with self.subTest(malla=malla):
                rec = self.correr([("solido", self.pieza), ("malla", malla)], nombre=malla.replace("/", "_"))[0]
                self.assertEqual(rec["codigo"], "malla_de_otro_solido", rec["mensaje"])


class Rechazos(C.ConCarpeta):
    def assertRechazo(self, rec, codigo):
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("rechazado", codigo, False))
        self.assertEqual(rec["que_si_funcionaria"], C.DECLARADOS[codigo]["que_si_funcionaria"])

    def test_un_stl_con_extension_step_no_es_un_step(self):
        # desde la revisión F2b-R (M4): es un STL y lo dice (antes, formato_no_admitido «no es un STEP ni un STL»)
        C.stl(C.cubo(), self.lanzar / "pieza.step")
        rec = self.correr([("solido", "pieza.step")])[0]
        self.assertRechazo(rec, "solido_ilegible")
        self.assertEqual(rec["mensaje"], "The solid cannot be read: it is an STL with a STEP extension.")
        self.assertIsNone(rec["datos"]["volumen_mm3"])

    def test_un_step_con_extension_stl_o_sin_extension_no_se_admite(self):
        """Sin extensión, no es ni STEP ni STL. Con la de un STL se lee como STL (la extensión decide, desde medir
        0.2.0) y no se lee: ilegible, diciendo que es un STEP."""
        self.solido(C.cubo(), "pieza.stl")
        self.solido(C.cubo(), "pieza")
        rec = self.correr([("solido", "pieza")], nombre="pieza")[0]
        self.assertRechazo(rec, "formato_no_admitido")
        rec = self.correr([("solido", "pieza.stl")], nombre="pieza_stl")[0]
        self.assertRechazo(rec, "solido_ilegible")
        self.assertIn("it is a STEP (it starts with ISO-10303-21) with an STL extension", rec["mensaje"])

    def test_un_step_cortado_en_cualquier_punto_se_rechaza_con_su_codigo_y_nunca_se_cae(self):
        entero = (self.lanzar / self.solido(C.ele())).read_bytes()
        cabecera = len(b"ISO-10303-21")
        cortes = sorted({0, 5, cabecera, cabecera + 1, 100, len(entero) // 3, len(entero) // 2,
                         len(entero) * 9 // 10, len(entero) - 30, len(entero) - 5})
        for n in cortes:
            with self.subTest(bytes=n):
                (self.lanzar / f"corte_{n}.step").write_bytes(entero[:n])
                rec = self.correr([("solido", f"corte_{n}.step")], nombre=f"corte_{n}")[0]
                self.assertRechazo(rec, "formato_no_admitido" if n < cabecera else "solido_ilegible")
                if n >= cabecera:
                    self.assertTrue(rec["mensaje"].startswith("The solid cannot be read: "), rec["mensaje"])

    def test_un_step_al_que_le_falta_un_trozo_pero_acaba_bien_tampoco_se_cae(self):
        # Con el final de un STEP puesto a mano lo lee OCCT: o no lo lee (RetFail) o saca solo parte de las caras
        entero = (self.lanzar / self.solido(C.ele())).read_bytes()
        vistos = set()
        for frac in (0.1, 0.5, 0.9, 0.97):
            n = int(len(entero) * frac)
            with self.subTest(fraccion=frac):
                (self.lanzar / f"hueco_{n}.step").write_bytes(entero[:n] + b"\nENDSEC;\nEND-ISO-10303-21;\n")
                rec = self.correr([("solido", f"hueco_{n}.step")], nombre=f"hueco_{n}")[0]
                self.assertEqual((rec["veredicto"], rec["completo"]), ("rechazado", False))
                self.assertIn(rec["codigo"], {"solido_ilegible", "solido_no_cerrado"}, rec["mensaje"])
                vistos.add(rec["codigo"])
        self.assertEqual(vistos, {"solido_ilegible", "solido_no_cerrado"})

    def test_dos_solidos_en_un_step_no_son_una_pieza(self):
        dos = C.cq.Compound.makeCompound([C.cubo(), C.caja(30, 0, 0, 40, 10, 10)])
        rec = self.correr([("solido", self.solido(dos))])[0]
        self.assertRechazo(rec, "varios_solidos")
        self.assertEqual(rec["mensaje"], "The STEP has 2 solids and a part is just one.")
        self.assertEqual(rec["datos"]["solido"]["solidos"], 2)

    def test_una_cascara_abierta_no_es_un_solido_cerrado(self):
        cascara = C.cq.Shell.makeShell(C.cubo().Faces()[:5])
        rec = self.correr([("solido", self.solido(cascara))])[0]
        self.assertRechazo(rec, "solido_no_cerrado")
        self.assertIn("it has no solid", rec["mensaje"])
        self.assertEqual(rec["datos"]["solido"], {"solidos": 0, "caras": 5, "cerrado": False})

    def test_un_solido_con_la_cascara_abierta_no_es_cerrado_aunque_tenga_volumen(self):
        # Un STEP no lo guarda como sólido (OCCT lo escribe como cáscara): se mira con la forma en memoria
        from talos_trabajadores.comun import solido as S

        abierto = C.cq.Solid.makeSolid(C.cq.Shell.makeShell(C.cubo().Faces()[:5]))
        with self.assertRaises(S.Parada) as p:
            S.un_solido(abierto.wrapped)
        self.assertEqual(p.exception.codigo, "solido_no_cerrado")
        self.assertIn("free edges", p.exception.valores["motivo"])

    def test_el_recibo_de_una_malla_sin_la_malla_es_impresion_sin_malla(self):
        pieza = self.solido(C.cubo())
        imp = self.impresion(self.malla(C.cubo()))
        rec = self.correr([("solido", pieza), ("impresion", imp)])[0]
        self.assertRechazo(rec, "impresion_sin_malla")
        self.assertEqual(rec["mensaje"], "The print receipt sliced a mesh and `malla` was not given.")
        self.assertIsNone(rec["datos"]["masa"])

    def test_el_recibo_de_otro_step_sin_malla_tambien_es_impresion_sin_malla(self):
        pieza = self.solido(C.cubo())
        imp = self.impresion(self.solido(C.cubo(21), "otro.step"))
        rec = self.correr([("solido", pieza), ("impresion", imp)])[0]
        self.assertRechazo(rec, "impresion_sin_malla")


class Masa(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        self.pieza = self.solido(C.cubo())
        self.m = self.malla(C.cubo())

    def con_impresion(self, imp, nombre="trabajo"):
        return self.correr([("solido", self.pieza), ("malla", self.m), ("impresion", imp)], nombre=nombre)[0]

    def test_con_la_malla_y_su_recibo_la_masa_son_los_gramos_de_la_pieza_del_laminado(self):
        imp = self.impresion(self.m, gramos=9.5)
        laminado = json.loads((self.lanzar / imp).read_text())["datos"]["laminado"]
        rec = self.con_impresion(imp)
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("pasa", "medido", True))
        self.assertEqual(rec["datos"]["masa"], {"valor_g": laminado["gramos_pieza"], "origen": "laminado",
                                                "gramos_soporte": laminado["gramos_soporte"],
                                                "gramos_borde": laminado["gramos_borde"],
                                                "impresion_sha256": huella(self.lanzar / imp)})
        self.assertEqual(laminado["gramos_pieza"], 9.5)
        self.assertEqual(rec["mensaje"], "Measured: 8000 mm³, 9.5 g from the slicing, center of mass at (0; 0; 10) mm.")

    def test_sin_malla_vale_el_recibo_que_lamino_este_mismo_step_y_la_masa_son_sus_gramos(self):
        imp = self.impresion(self.pieza, gramos=9.5)
        recibo = json.loads((self.lanzar / imp).read_text())
        self.assertEqual(recibo["entradas"][0]["sha256"], huella(self.lanzar / self.pieza))
        self.assertEqual(recibo["datos"]["mallas"][0]["pieza"], "pieza.step")
        rec = self.correr([("solido", self.pieza), ("impresion", imp)], nombre="step")[0]
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("pasa", "medido", True), rec["mensaje"])
        self.assertEqual(rec["datos"]["masa"], {"valor_g": 9.5, "origen": "laminado",
                                                "gramos_soporte": recibo["datos"]["laminado"]["gramos_soporte"],
                                                "gramos_borde": recibo["datos"]["laminado"]["gramos_borde"],
                                                "impresion_sha256": huella(self.lanzar / imp)})
        m = rec["datos"]["malla"]
        self.assertEqual((m["generada"], m["sha256"]), (True, recibo["datos"]["mallas"][0]["sha256"]))
        self.assertIn("tolerancia_masa_maciza", rec["umbrales"])
        self.assertIn("which sliced this same STEP", rec["alcance"]["medido_sobre"])

    def test_sin_malla_el_recibo_del_step_tambien_pasa_por_masa_incoherente(self):
        rec = self.correr([("solido", self.pieza), ("impresion", self.impresion(self.pieza, gramos=1000.0))])[0]
        self.assertEqual(rec["codigo"], "masa_incoherente", rec["mensaje"])

    def test_con_malla_el_recibo_que_lamino_el_step_es_de_otra_malla(self):
        # Con `malla`, la masa sale del recibo de esa malla (la cadena del STL); el del STEP lleva su huella, no la de
        # la malla
        rec = self.con_impresion(self.impresion(self.pieza))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "impresion_de_otra_malla"), rec["mensaje"])
        self.assertIn(huella(self.lanzar / self.pieza), rec["mensaje"])

    def test_un_recibo_cuyos_gramos_por_categoria_no_cuadran_con_el_total_no_vale(self):
        def no_cuadran(r):
            r["datos"]["laminado"]["gramos_cuadran"] = False
        imp = self.impresion(self.m, cambiar=no_cuadran)
        rec = self.con_impresion(imp)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "impresion_invalida"), rec["mensaje"])
        self.assertIn("do not add up to the total weight", rec["mensaje"])
        bien = json.loads((self.lanzar / self.impresion(self.m, "recibos/bien.json")).read_text())
        self.assertIs(bien["datos"]["laminado"]["gramos_cuadran"], True)

    def test_la_masa_es_la_de_la_pieza_sin_soporte_ni_borde(self):
        def con_soporte(r):
            lam = r["datos"]["laminado"]
            lam.update(gramos_total=12.0, gramos_pieza=9.0, gramos_soporte=2.0, gramos_borde=1.0,
                       gramos_por_categoria={"borde": 1.0, "pieza": 9.0, "soporte": 2.0})
        rec = self.con_impresion(self.impresion(self.m, cambiar=con_soporte))
        self.assertEqual(rec["datos"]["masa"]["valor_g"], 9.0)
        self.assertEqual((rec["datos"]["masa"]["gramos_soporte"], rec["datos"]["masa"]["gramos_borde"]), (2.0, 1.0))

    def test_el_recibo_de_otra_malla_no_da_la_masa_de_esta(self):
        otra = self.malla(C.cubo(21), "mallas/otra.stl")
        imp = self.impresion(otra)
        rec = self.con_impresion(imp)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "impresion_de_otra_malla"))
        self.assertIn(huella(self.lanzar / otra), rec["mensaje"])

    def test_un_recibo_que_no_es_de_se_imprime_no_vale_como_impresion(self):
        rec_medir = self.correr([("solido", self.pieza)], nombre="previo")[0]
        (self.lanzar / "recibos").mkdir()
        (self.lanzar / "recibos/de_medir.json").write_text(json.dumps(rec_medir))
        rec = self.con_impresion("recibos/de_medir.json")
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "impresion_invalida"))
        self.assertIn("medir", rec["mensaje"])

    def test_recibos_rotos_o_sin_laminado_terminado_no_valen(self):
        def sin_laminado(r):
            r["datos"]["laminado"] = {"error": "LaminadoFallido", "motivo": "Bambu Studio salió con 3",
                                      "log": "laminado/logs/laminado.log"}

        def sin_gramos(r):
            del r["datos"]["laminado"]["gramos_pieza"]

        def sin_entradas(r):
            del r["entradas"]

        def otro_formato(r):
            r["formato"] = "talos-recibo/2"
        (self.lanzar / "recibos").mkdir()
        (self.lanzar / "recibos/roto.json").write_bytes(b'{"formato": "talos-recibo/1", ')
        (self.lanzar / "recibos/lista.json").write_text("[]")
        casos = {"roto": "recibos/roto.json", "lista": "recibos/lista.json"}
        for nombre, cambio in (("sin_laminado", sin_laminado), ("sin_gramos", sin_gramos),
                               ("sin_entradas", sin_entradas), ("otro_formato", otro_formato)):
            casos[nombre] = self.impresion(self.m, f"recibos/{nombre}.json", cambiar=cambio)
        for name in ("gramos_pieza", "gramos_soporte", "filamento_densidad_g_cm3"):          # JSON allows integers of any length
            casos[f"huge_{name}"] = self.impresion(self.m, f"recibos/huge_{name}.json",
                                                   cambiar=lambda r, name=name: r["datos"]["laminado"].update({name: 10 ** 400}))
        for nombre, imp in casos.items():
            with self.subTest(recibo=nombre):
                rec = self.con_impresion(imp, nombre=nombre)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "impresion_invalida"),
                                 rec["mensaje"])
                self.assertTrue(rec["mensaje"].startswith("The print receipt is not valid: "), rec["mensaje"])

    def test_un_recibo_de_varias_piezas_no_vale_y_dice_por_que(self):
        def dos_piezas(r):
            r["entradas"].insert(1, {**r["entradas"][0], "ruta": "otra.stl"})
        rec = self.con_impresion(self.impresion(self.m, cambiar=dos_piezas))
        self.assertEqual(rec["codigo"], "impresion_invalida")
        self.assertIn("it sliced 2 parts", rec["mensaje"])

    def test_un_kilo_para_un_cubo_de_8_cm3_es_masa_incoherente_y_no_da_masa(self):
        # Hasta C2b (se_imprime 0.4.0) el recibo no traía la densidad y esto salía «medido» con 1000 g.
        imp = self.impresion(self.m, gramos=1000.0)
        laminado = json.loads((self.lanzar / imp).read_text())["datos"]["laminado"]
        self.assertEqual((laminado["filamento_densidad_g_cm3"], laminado["gramos_pieza"]), (1.26, 1000.0))
        rec = self.con_impresion(imp)
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]), ("no_evaluable", "masa_incoherente", False))
        self.assertEqual(rec["mensaje"], "The slicing gives 1000 g and the fully solid part would weigh 10.08 g at most.")
        self.assertEqual(rec["que_si_funcionaria"], C.DECLARADOS["masa_incoherente"]["que_si_funcionaria"])
        self.assertIsNone(rec["datos"]["masa"])
        self.assertAlmostEqual(rec["datos"]["volumen_mm3"], 8000.0, places=6)
        no_cubre = rec["alcance"]["no_cubre"]
        self.assertFalse(any("add up to the volume" in x or "does not have the filament density" in x for x in no_cubre), no_cubre)
        self.assertTrue(any(x.startswith("a slicing result that weighs too little") for x in no_cubre), no_cubre)

    def test_la_tolerancia_de_la_masa_maciza_es_un_umbral_medido_y_el_limite_esta_en_ella(self):
        from talos_trabajadores.medir import recibo as R

        tol = R.TOLERANCIA_MACIZO
        macizo = 8000 / 1000 * 1.26
        for gramos, codigo in ((round(macizo * (1 + tol) - 0.01, 2), "medido"),
                               (round(macizo * (1 + tol) + 0.01, 2), "masa_incoherente")):
            with self.subTest(gramos=gramos):
                rec = self.con_impresion(self.impresion(self.m, f"recibos/{gramos}.json", gramos=gramos),
                                         nombre=str(gramos))
                self.assertEqual(rec["codigo"], codigo, rec["mensaje"])
                u = rec["umbrales"]["tolerancia_masa_maciza"]
                self.assertEqual((u["valor"], u["unidad"], u["origen"]), (tol, "fracción", "medido"))
                self.assertIn("Bambu Studio", u["detalle_origen"])
        self.assertGreaterEqual(tol, 0.02)
        sin = self.correr([("solido", self.pieza)], nombre="sin_impresion")[0]
        self.assertNotIn("tolerancia_masa_maciza", sin["umbrales"])

    def test_un_recibo_sin_densidad_o_de_varios_filamentos_no_vale_y_dice_que_si_funcionaria(self):
        def sin_densidad(r):
            del r["datos"]["laminado"]["filamento_densidad_g_cm3"]

        def dos_filamentos(r):
            r["datos"]["laminado"].update(filamento_densidad_g_cm3=[1.26, 1.24], filamento_diametro_mm=[1.75, 1.75])

        def densidad_cero(r):
            r["datos"]["laminado"]["filamento_densidad_g_cm3"] = 0
        for nombre, cambio, texto in (
                ("sin_densidad", sin_densidad, "does not have the filament density (filamento_densidad_g_cm3), which "
                                               "is needed to check whether the grams fit in the fully solid part: run "
                                               "se_imprime again on this part with a project whose G-code gives "
                                               "filament_density (se_imprime receipts older than 0.4.1 do not have it)"),
                ("dos_filamentos", dos_filamentos, "it was sliced with a project of 2 filaments (densities 1.26 and "
                                                   "1.24 g/cm³) and there is no way to know which one made the part: "
                                                   "slice with a project of a single filament"),
                ("densidad_cero", densidad_cero, "the filament density in its slicing result is not a number > 0")):
            with self.subTest(recibo=nombre):
                rec = self.con_impresion(self.impresion(self.m, f"recibos/{nombre}.json", cambiar=cambio),
                                         nombre=nombre)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "impresion_invalida"), rec["mensaje"])
                self.assertIn(texto, rec["mensaje"])


class Sobre(C.ConCarpeta):
    def test_herramientas_umbrales_y_alcance_dicen_con_que_se_midio_y_que_no_cubre(self):
        rec = self.correr([("solido", self.solido(C.cubo()))])[0]
        nombres = {h["nombre"]: h["version"] for h in rec["herramientas"]}
        self.assertLessEqual({"talos_trabajadores", "python", "cadquery", "OCP", "trimesh"}, set(nombres))
        self.assertEqual(nombres["cadquery"], C.cq.__version__)
        no_cubre = rec["alcance"]["no_cubre"]
        for frase in ("center of mass and inertia with uniform density: a part with perimeters and infill does not "
                      "spread its mass that way", "that the print receipt is authentic", "the printed part"):
            self.assertTrue(any(x.startswith(frase) for x in no_cubre), (frase, no_cubre))
        self.assertIn("pieza.step", rec["alcance"]["medido_sobre"])

    def test_cada_mensaje_sale_de_la_frase_de_su_codigo(self):
        from talos_trabajadores.medir import CODIGOS

        declarados = {c["codigo"]: (c["veredicto"], c["frase"], c.get("que_si_funcionaria"))
                      for c in C.DECLARACION["codigos"]}
        self.assertEqual(CODIGOS, declarados)


class PeticionQueNoVale(C.ConCarpeta):
    def test_sin_solido_dos_solidos_un_papel_desconocido_o_umbrales_en_la_peticion_no_hay_recibo(self):
        pieza = self.solido(C.cubo())
        malos = {"sin_solido": ([], {}, {}), "dos": ([("solido", pieza), ("solido", pieza)], {}, {}),
                 "papel": ([("solido", pieza), ("pieza", pieza)], {}, {}),
                 "parametro": ([("solido", pieza)], {"otra": 1}, {}),
                 "tolerancia_cero": ([("solido", pieza)], {"tolerancia_malla_mm": 0}, {}),
                 "tolerancia_texto": ([("solido", pieza)], {"tolerancia_malla_mm": "0.1"}, {}),
                 "umbrales": ([("solido", pieza)], {}, {"tolerancia_malla_mm": {"valor": 0.1, "origen": "peticion"}})}
        for nombre, (entradas, parametros, umbrales) in malos.items():
            with self.subTest(caso=nombre):
                base = self.t / nombre / "entradas"
                base.mkdir(parents=True)
                trabajo = C.montar(self.lanzar, base, entradas, parametros, umbrales)
                with self.assertRaises(PeticionMal):
                    medir(trabajo, base, self.t / nombre / "salida")
                self.assertFalse((self.t / nombre / "salida" / "malla").exists())


if __name__ == "__main__":
    unittest.main()
