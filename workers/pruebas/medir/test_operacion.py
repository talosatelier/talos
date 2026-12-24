"""La operación medir contra sus once códigos, con sólidos hechos en la prueba con CadQuery: lo que mide del cubo de 20
y de una L (comparado con la fórmula a mano, no con lo que devuelve OCCT), la malla que saca (binaria, mismos bytes en
cada pasada) o la que se le da (de este sólido o no), y la masa del recibo de se_imprime. Cada recibo, validado contra
contracts/ (receipt.schema.json y `data` de contracts/commands/measure.json)."""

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
        rec, _, salida = self.correr([("solid", self.solido(C.cubo()))])
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("to_review", "measured_without_mass", True))
        self.assertEqual(rec["message"], "Measured: 8000 mm³. No mass: the slicing of the mesh is missing.")
        d = rec["data"]
        self.assertAlmostEqual(d["volume_mm3"], 8000.0, places=6)
        self.assertEqual(d["solid"], {"solids": 1, "faces": 6, "closed": True})
        np.testing.assert_allclose(d["box_mm"]["min"], [-10, -10, 0], atol=1e-9)
        np.testing.assert_allclose(d["box_mm"]["max"], [10, 10, 20], atol=1e-9)
        np.testing.assert_allclose(d["center_mm"], [0, 0, 10], atol=1e-9)
        np.testing.assert_allclose(d["inertia_per_mass_mm2"], np.diag([CUBO_GIRO2] * 3), atol=1e-6)
        self.assertAlmostEqual(d["inertia_per_mass_mm2"][0][0], 66.667, places=3)
        self.assertEqual(d["mass"], {"value_g": None, "origin": "not_sliced", "support_g": None,
                                     "brim_g": None, "print_receipt_sha256": None})

    def test_la_ele_tiene_el_centro_y_la_inercia_de_la_formula_y_no_los_de_su_caja(self):
        rec = self.correr([("solid", self.solido(C.ele()))])[0]
        self.assertEqual(rec["code"], "measured_without_mass")
        v, c, j = giro2_a_mano(C.CAJAS_ELE)
        d = rec["data"]
        self.assertAlmostEqual(d["volume_mm3"], v, places=6)
        np.testing.assert_allclose(d["center_mm"], c, atol=1e-6)
        np.testing.assert_allclose(d["center_mm"], [11, 11, 5], atol=1e-6)                    # la caja da (15, 15, 5)
        np.testing.assert_allclose(d["inertia_per_mass_mm2"], j, atol=1e-6)
        self.assertAlmostEqual(d["inertia_per_mass_mm2"][0][1], 36.0, places=6)    # −∫(x − cx)(y − cy) dV / V: la L no es simétrica
        self.assertEqual(d["solid"]["faces"], 8)

    def test_stp_en_mayusculas_tambien_es_un_step(self):
        rec = self.correr([("solid", self.solido(C.cubo(), "PIEZA.STP"))])[0]
        self.assertEqual(rec["code"], "measured_without_mass")


class MallaGenerada(C.ConCarpeta):
    def test_sin_malla_saca_un_stl_binario_en_salida_malla_con_su_huella_y_sus_triangulos(self):
        rec, _, salida = self.correr([("solid", self.solido(C.cubo()))])
        m = rec["data"]["mesh"]
        self.assertEqual(m["path"], "output/mesh/pieza.stl")
        f = salida.parent / m["path"]                     # context.detail_path = la carpeta de output/
        crudo = f.read_bytes()
        self.assertEqual(int.from_bytes(crudo[80:84], "little"), m["triangles"])
        self.assertEqual(len(crudo), 84 + 50 * m["triangles"])               # binario, no ASCII
        self.assertEqual(m["triangles"], 12)
        self.assertEqual(m["sha256"], huella(f))
        self.assertEqual((m["tolerance_mm"], m["generated"], m["closed"]), (0.01, True, True))
        self.assertEqual(rec["thresholds"]["mesh_tolerance_mm"]["origin"], "tool_decision")
        self.assertEqual([p.name for p in f.parent.iterdir()], ["pieza.stl"])         # sin temporales

    def test_dos_pasadas_sobre_el_mismo_step_dan_el_mismo_stl_byte_a_byte(self):
        solido = self.solido(C.cubo().fuse(C.caja(-3, -3, 20, 3, 3, 26)).fuse(
            C.cq.Solid.makeCylinder(4, 10, C.cq.Vector(0, 0, 26))))
        a, _, sa = self.correr([("solid", solido)], nombre="a")
        b, _, sb = self.correr([("solid", solido)], nombre="b")
        self.assertEqual((sa.parent / a["data"]["mesh"]["path"]).read_bytes(),
                         (sb.parent / b["data"]["mesh"]["path"]).read_bytes())
        self.assertEqual(a["data"], b["data"])
        self.assertGreater(a["data"]["mesh"]["triangles"], 100)

    def test_la_tolerancia_pedida_va_a_la_malla_y_a_los_umbrales_con_origen_peticion(self):
        cilindro = C.cq.Solid.makeCylinder(15, 20)
        fino = self.correr([("solid", self.solido(cilindro))], {"mesh_tolerance_mm": 0.005}, nombre="fino")[0]
        basto = self.correr([("solid", self.solido(cilindro))], {"mesh_tolerance_mm": 0.2}, nombre="basto")[0]
        self.assertEqual(fino["thresholds"]["mesh_tolerance_mm"],
                         {"value": 0.005, "unit": "mm", "origin": "request",
                          "origin_detail": "mesh_tolerance_mm from the request"})
        self.assertEqual(fino["data"]["mesh"]["tolerance_mm"], 0.005)
        self.assertGreater(fino["data"]["mesh"]["triangles"], basto["data"]["mesh"]["triangles"])


class MallaDada(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        self.pieza = self.solido(C.cubo())

    def con_malla(self, forma, parametros=None, **kw):
        return self.correr([("solid", self.pieza), ("mesh", self.malla(forma, **kw))], parametros)[0]

    def test_la_malla_del_mismo_cubo_vale_y_no_se_genera_otra(self):
        rec = self.con_malla(C.cubo())
        self.assertEqual(rec["code"], "measured_without_mass")
        m = rec["data"]["mesh"]
        self.assertEqual((m["path"], m["generated"], m["triangles"]), ("meshes/pieza.stl", False, 12))
        self.assertEqual(m["sha256"], huella(self.lanzar / "meshes/pieza.stl"))
        self.assertLessEqual(m["check"]["max_vertex_deviation_mm"], 1e-6)
        self.assertEqual(m["check"]["vertices_inspected"], 8)
        self.assertFalse((self.t / "trabajo" / "output" / "mesh").exists())
        self.assertEqual(rec["thresholds"]["mesh_volume_tolerance_mm3"]["origin"], "derived")

    def test_la_malla_del_cubo_de_21_no_vale_para_el_de_20(self):
        rec = self.con_malla(C.cubo(21))
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "mesh_of_another_solid"))
        self.assertIn("the mesh is not of this solid", rec["message"].lower())
        self.assertAlmostEqual(rec["data"]["volume_mm3"], 8000.0, places=6)   # el sólido sí se midió

    def test_la_malla_del_mismo_cubo_movida_medio_milimetro_no_vale(self):
        rec = self.con_malla(C.cubo().translate(C.cq.Vector(0.5, 0, 0)))
        self.assertEqual(rec["code"], "mesh_of_another_solid")
        self.assertIn("bounding box", rec["message"])

    def test_la_malla_del_mismo_cubo_escalada_1_05_no_vale(self):
        rec = self.con_malla(C.cubo().scale(1.05))
        self.assertEqual(rec["code"], "mesh_of_another_solid")

    def test_la_malla_de_otra_forma_con_la_misma_caja_no_vale(self):
        agujereado = C.cubo().cut(C.cq.Solid.makeCylinder(3, 20))
        hundido = C.cubo().cut(C.caja(-2, -2, 19.5, 2, 2, 20))           # volumen 8 mm³ menos: lo ven los vértices
        for nombre, forma in (("agujereado", agujereado), ("hundido", hundido)):
            with self.subTest(forma=nombre):
                bb = forma.BoundingBox()
                self.assertEqual((bb.xlen, bb.ylen, bb.zlen), (20, 20, 20))
                rec = self.correr([("solid", self.pieza), ("mesh", self.malla(forma, f"meshes/{nombre}.stl"))],
                                  nombre=nombre)[0]
                self.assertEqual(rec["code"], "mesh_of_another_solid", rec["message"])

    def test_con_una_tolerancia_grande_pasa_una_malla_basta_y_con_la_de_serie_no(self):
        cilindro = C.cq.Solid.makeCylinder(15, 20)
        pieza = self.solido(cilindro, "cilindro.step")
        # 13 lados por vuelta: la flecha es 15 · (1 − cos(π/13)) = 0,43 mm y faltan ≈ 550 mm³ de volumen
        malla = self.malla(cilindro, "meshes/cilindro.stl", tolerancia=0.5, angular=0.5)
        serie = self.correr([("solid", pieza), ("mesh", malla)], nombre="serie")[0]
        holgada = self.correr([("solid", pieza), ("mesh", malla)], {"mesh_tolerance_mm": 0.5}, nombre="holgada")[0]
        self.assertEqual(serie["code"], "mesh_of_another_solid")
        self.assertIn("volume", serie["message"])
        self.assertIn("bounding box", serie["message"])
        self.assertEqual(holgada["code"], "measured_without_mass")

    def test_un_stl_que_no_se_lee_o_un_fichero_que_no_es_stl_no_valen(self):
        (self.lanzar / "meshes").mkdir()
        (self.lanzar / "meshes/roto.stl").write_bytes(b"solid nada\nfacet normal\n")
        (self.lanzar / "meshes/vacio.stl").write_bytes(b"")
        (self.lanzar / "meshes/pieza.obj").write_bytes(C.stl(C.cubo(), self.t / "x.stl").read_bytes())
        for malla in ("meshes/roto.stl", "meshes/vacio.stl", "meshes/pieza.obj"):
            with self.subTest(malla=malla):
                rec = self.correr([("solid", self.pieza), ("mesh", malla)], nombre=malla.replace("/", "_"))[0]
                self.assertEqual(rec["code"], "mesh_of_another_solid", rec["message"])


class Rechazos(C.ConCarpeta):
    def assertRechazo(self, rec, codigo):
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("rejected", codigo, False))
        self.assertEqual(rec["what_would_work"], C.DECLARADOS[codigo]["what_would_work"])

    def test_un_stl_con_extension_step_no_es_un_step(self):
        # desde la revisión F2b-R (M4): es un STL y lo dice (antes, unsupported_format «no es un STEP ni un STL»)
        C.stl(C.cubo(), self.lanzar / "pieza.step")
        rec = self.correr([("solid", "pieza.step")])[0]
        self.assertRechazo(rec, "unreadable_solid")
        self.assertEqual(rec["message"], "The solid cannot be read: it is an STL with a STEP extension.")
        self.assertIsNone(rec["data"]["volume_mm3"])

    def test_un_step_con_extension_stl_o_sin_extension_no_se_admite(self):
        """Sin extensión, no es ni STEP ni STL. Con la de un STL se lee como STL (la extensión decide, desde medir
        0.2.0) y no se lee: ilegible, diciendo que es un STEP."""
        self.solido(C.cubo(), "pieza.stl")
        self.solido(C.cubo(), "part")
        rec = self.correr([("solid", "part")], nombre="part")[0]
        self.assertRechazo(rec, "unsupported_format")
        rec = self.correr([("solid", "pieza.stl")], nombre="pieza_stl")[0]
        self.assertRechazo(rec, "unreadable_solid")
        self.assertIn("it is a STEP (it starts with ISO-10303-21) with an STL extension", rec["message"])

    def test_un_step_cortado_en_cualquier_punto_se_rechaza_con_su_codigo_y_nunca_se_cae(self):
        entero = (self.lanzar / self.solido(C.ele())).read_bytes()
        cabecera = len(b"ISO-10303-21")
        cortes = sorted({0, 5, cabecera, cabecera + 1, 100, len(entero) // 3, len(entero) // 2,
                         len(entero) * 9 // 10, len(entero) - 30, len(entero) - 5})
        for n in cortes:
            with self.subTest(bytes=n):
                (self.lanzar / f"corte_{n}.step").write_bytes(entero[:n])
                rec = self.correr([("solid", f"corte_{n}.step")], nombre=f"corte_{n}")[0]
                self.assertRechazo(rec, "unsupported_format" if n < cabecera else "unreadable_solid")
                if n >= cabecera:
                    self.assertTrue(rec["message"].startswith("The solid cannot be read: "), rec["message"])

    def test_un_step_al_que_le_falta_un_trozo_pero_acaba_bien_tampoco_se_cae(self):
        # Con el final de un STEP puesto a mano lo lee OCCT: o no lo lee (RetFail) o saca solo parte de las caras
        entero = (self.lanzar / self.solido(C.ele())).read_bytes()
        vistos = set()
        for frac in (0.1, 0.5, 0.9, 0.97):
            n = int(len(entero) * frac)
            with self.subTest(fraccion=frac):
                (self.lanzar / f"hueco_{n}.step").write_bytes(entero[:n] + b"\nENDSEC;\nEND-ISO-10303-21;\n")
                rec = self.correr([("solid", f"hueco_{n}.step")], nombre=f"hueco_{n}")[0]
                self.assertEqual((rec["verdict"], rec["complete"]), ("rejected", False))
                self.assertIn(rec["code"], {"unreadable_solid", "solid_not_closed"}, rec["message"])
                vistos.add(rec["code"])
        self.assertEqual(vistos, {"unreadable_solid", "solid_not_closed"})

    def test_dos_solidos_en_un_step_no_son_una_pieza(self):
        dos = C.cq.Compound.makeCompound([C.cubo(), C.caja(30, 0, 0, 40, 10, 10)])
        rec = self.correr([("solid", self.solido(dos))])[0]
        self.assertRechazo(rec, "several_solids")
        self.assertEqual(rec["message"], "The STEP has 2 solids and a part is just one.")
        self.assertEqual(rec["data"]["solid"]["solids"], 2)

    def test_una_cascara_abierta_no_es_un_solido_cerrado(self):
        cascara = C.cq.Shell.makeShell(C.cubo().Faces()[:5])
        rec = self.correr([("solid", self.solido(cascara))])[0]
        self.assertRechazo(rec, "solid_not_closed")
        self.assertIn("it has no solid", rec["message"])
        self.assertEqual(rec["data"]["solid"], {"solids": 0, "faces": 5, "closed": False})

    def test_un_solido_con_la_cascara_abierta_no_es_cerrado_aunque_tenga_volumen(self):
        # Un STEP no lo guarda como sólido (OCCT lo escribe como cáscara): se mira con la forma en memoria
        from talos_trabajadores.comun import solido as S

        abierto = C.cq.Solid.makeSolid(C.cq.Shell.makeShell(C.cubo().Faces()[:5]))
        with self.assertRaises(S.Parada) as p:
            S.un_solido(abierto.wrapped)
        self.assertEqual(p.exception.codigo, "solid_not_closed")
        self.assertIn("free edges", p.exception.valores["reason"])

    def test_el_recibo_de_una_malla_sin_la_malla_es_impresion_sin_malla(self):
        pieza = self.solido(C.cubo())
        imp = self.impresion(self.malla(C.cubo()))
        rec = self.correr([("solid", pieza), ("print_receipt", imp)])[0]
        self.assertRechazo(rec, "print_receipt_without_mesh")
        self.assertEqual(rec["message"], "The print receipt sliced a mesh and `mesh` was not given.")
        self.assertIsNone(rec["data"]["mass"])

    def test_el_recibo_de_otro_step_sin_malla_tambien_es_impresion_sin_malla(self):
        pieza = self.solido(C.cubo())
        imp = self.impresion(self.solido(C.cubo(21), "otro.step"))
        rec = self.correr([("solid", pieza), ("print_receipt", imp)])[0]
        self.assertRechazo(rec, "print_receipt_without_mesh")


class Masa(C.ConCarpeta):
    def setUp(self):
        super().setUp()
        self.pieza = self.solido(C.cubo())
        self.m = self.malla(C.cubo())

    def con_impresion(self, imp, nombre="trabajo"):
        return self.correr([("solid", self.pieza), ("mesh", self.m), ("print_receipt", imp)], nombre=nombre)[0]

    def test_con_la_malla_y_su_recibo_la_masa_son_los_gramos_de_la_pieza_del_laminado(self):
        imp = self.impresion(self.m, gramos=9.5)
        laminado = json.loads((self.lanzar / imp).read_text())["data"]["slicing"]
        rec = self.con_impresion(imp)
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("passes", "measured", True))
        self.assertEqual(rec["data"]["mass"], {"value_g": laminado["part_g"], "origin": "slicing",
                                                "support_g": laminado["support_g"],
                                                "brim_g": laminado["brim_g"],
                                                "print_receipt_sha256": huella(self.lanzar / imp)})
        self.assertEqual(laminado["part_g"], 9.5)
        self.assertEqual(rec["message"], "Measured: 8000 mm³, 9.5 g from the slicing, center of mass at (0; 0; 10) mm.")

    def test_sin_malla_vale_el_recibo_que_lamino_este_mismo_step_y_la_masa_son_sus_gramos(self):
        imp = self.impresion(self.pieza, gramos=9.5)
        recibo = json.loads((self.lanzar / imp).read_text())
        self.assertEqual(recibo["inputs"][0]["sha256"], huella(self.lanzar / self.pieza))
        self.assertEqual(recibo["data"]["meshes"][0]["part"], "pieza.step")
        rec = self.correr([("solid", self.pieza), ("print_receipt", imp)], nombre="step")[0]
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("passes", "measured", True), rec["message"])
        self.assertEqual(rec["data"]["mass"], {"value_g": 9.5, "origin": "slicing",
                                                "support_g": recibo["data"]["slicing"]["support_g"],
                                                "brim_g": recibo["data"]["slicing"]["brim_g"],
                                                "print_receipt_sha256": huella(self.lanzar / imp)})
        m = rec["data"]["mesh"]
        self.assertEqual((m["generated"], m["sha256"]), (True, recibo["data"]["meshes"][0]["sha256"]))
        self.assertIn("solid_mass_tolerance", rec["thresholds"])
        self.assertIn("which sliced this same STEP", rec["scope"]["measured_on"])

    def test_sin_malla_el_recibo_del_step_tambien_pasa_por_masa_incoherente(self):
        rec = self.correr([("solid", self.pieza), ("print_receipt", self.impresion(self.pieza, gramos=1000.0))])[0]
        self.assertEqual(rec["code"], "inconsistent_mass", rec["message"])

    def test_con_malla_el_recibo_que_lamino_el_step_es_de_otra_malla(self):
        # Con `malla`, la masa sale del recibo de esa malla (la cadena del STL); el del STEP lleva su huella, no la de
        # la malla
        rec = self.con_impresion(self.impresion(self.pieza))
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "print_receipt_of_another_mesh"), rec["message"])
        self.assertIn(huella(self.lanzar / self.pieza), rec["message"])

    def test_un_recibo_cuyos_gramos_por_categoria_no_cuadran_con_el_total_no_vale(self):
        def no_cuadran(r):
            r["data"]["slicing"]["grams_match"] = False
        imp = self.impresion(self.m, cambiar=no_cuadran)
        rec = self.con_impresion(imp)
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_print_receipt"), rec["message"])
        self.assertIn("do not add up to the total weight", rec["message"])
        bien = json.loads((self.lanzar / self.impresion(self.m, "receipts/bien.json")).read_text())
        self.assertIs(bien["data"]["slicing"]["grams_match"], True)

    def test_la_masa_es_la_de_la_pieza_sin_soporte_ni_borde(self):
        def con_soporte(r):
            lam = r["data"]["slicing"]
            lam.update(total_g=12.0, part_g=9.0, support_g=2.0, brim_g=1.0,
                       grams_by_category={"brim": 1.0, "part": 9.0, "support": 2.0})
        rec = self.con_impresion(self.impresion(self.m, cambiar=con_soporte))
        self.assertEqual(rec["data"]["mass"]["value_g"], 9.0)
        self.assertEqual((rec["data"]["mass"]["support_g"], rec["data"]["mass"]["brim_g"]), (2.0, 1.0))

    def test_el_recibo_de_otra_malla_no_da_la_masa_de_esta(self):
        otra = self.malla(C.cubo(21), "meshes/otra.stl")
        imp = self.impresion(otra)
        rec = self.con_impresion(imp)
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "print_receipt_of_another_mesh"))
        self.assertIn(huella(self.lanzar / otra), rec["message"])

    def test_un_recibo_que_no_es_de_se_imprime_no_vale_como_impresion(self):
        rec_medir = self.correr([("solid", self.pieza)], nombre="previo")[0]
        (self.lanzar / "receipts").mkdir()
        (self.lanzar / "receipts/de_medir.json").write_text(json.dumps(rec_medir))
        rec = self.con_impresion("receipts/de_medir.json")
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_print_receipt"))
        self.assertIn("measure", rec["message"])

    def test_recibos_rotos_o_sin_laminado_terminado_no_valen(self):
        def sin_laminado(r):
            r["data"]["slicing"] = {"error": "LaminadoFallido", "reason": "Bambu Studio salió con 3",
                                      "log": "slicing/logs/sliced.log"}

        def sin_gramos(r):
            del r["data"]["slicing"]["part_g"]

        def sin_entradas(r):
            del r["inputs"]

        def otro_formato(r):
            r["format"] = "talos-receipt/2"
        (self.lanzar / "receipts").mkdir()
        (self.lanzar / "receipts/roto.json").write_bytes(b'{"format": "talos-receipt/1", ')
        (self.lanzar / "receipts/lista.json").write_text("[]")
        casos = {"roto": "receipts/roto.json", "list": "receipts/lista.json"}
        for nombre, cambio in (("sin_laminado", sin_laminado), ("sin_gramos", sin_gramos),
                               ("sin_entradas", sin_entradas), ("otro_formato", otro_formato)):
            casos[nombre] = self.impresion(self.m, f"receipts/{nombre}.json", cambiar=cambio)
        for name in ("part_g", "support_g", "filament_density_g_cm3"):          # JSON allows integers of any length
            casos[f"huge_{name}"] = self.impresion(self.m, f"receipts/huge_{name}.json",
                                                   cambiar=lambda r, name=name: r["data"]["slicing"].update({name: 10 ** 400}))
        for nombre, imp in casos.items():
            with self.subTest(recibo=nombre):
                rec = self.con_impresion(imp, nombre=nombre)
                self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_print_receipt"),
                                 rec["message"])
                self.assertTrue(rec["message"].startswith("The print receipt is not valid: "), rec["message"])

    def test_un_recibo_de_varias_piezas_no_vale_y_dice_por_que(self):
        def dos_piezas(r):
            r["inputs"].insert(1, {**r["inputs"][0], "path": "otra.stl"})
        rec = self.con_impresion(self.impresion(self.m, cambiar=dos_piezas))
        self.assertEqual(rec["code"], "invalid_print_receipt")
        self.assertIn("it sliced 2 parts", rec["message"])

    def test_un_kilo_para_un_cubo_de_8_cm3_es_masa_incoherente_y_no_da_masa(self):
        # Hasta C2b (se_imprime 0.4.0) el recibo no traía la densidad y esto salía «medido» con 1000 g.
        imp = self.impresion(self.m, gramos=1000.0)
        laminado = json.loads((self.lanzar / imp).read_text())["data"]["slicing"]
        self.assertEqual((laminado["filament_density_g_cm3"], laminado["part_g"]), (1.26, 1000.0))
        rec = self.con_impresion(imp)
        self.assertEqual((rec["verdict"], rec["code"], rec["complete"]), ("not_evaluable", "inconsistent_mass", False))
        self.assertEqual(rec["message"], "The slicing gives 1000 g and the fully solid part would weigh 10.08 g at most.")
        self.assertEqual(rec["what_would_work"], C.DECLARADOS["inconsistent_mass"]["what_would_work"])
        self.assertIsNone(rec["data"]["mass"])
        self.assertAlmostEqual(rec["data"]["volume_mm3"], 8000.0, places=6)
        no_cubre = rec["scope"]["does_not_cover"]
        self.assertFalse(any("add up to the volume" in x or "does not have the filament density" in x for x in no_cubre), no_cubre)
        self.assertTrue(any(x.startswith("a slicing result that weighs too little") for x in no_cubre), no_cubre)

    def test_la_tolerancia_de_la_masa_maciza_es_un_umbral_medido_y_el_limite_esta_en_ella(self):
        from talos_trabajadores.medir import recibo as R

        tol = R.TOLERANCIA_MACIZO
        macizo = 8000 / 1000 * 1.26
        for gramos, codigo in ((round(macizo * (1 + tol) - 0.01, 2), "measured"),
                               (round(macizo * (1 + tol) + 0.01, 2), "inconsistent_mass")):
            with self.subTest(gramos=gramos):
                rec = self.con_impresion(self.impresion(self.m, f"receipts/{gramos}.json", gramos=gramos),
                                         nombre=str(gramos))
                self.assertEqual(rec["code"], codigo, rec["message"])
                u = rec["thresholds"]["solid_mass_tolerance"]
                self.assertEqual((u["value"], u["unit"], u["origin"]), (tol, "fraction", "measured"))
                self.assertIn("Bambu Studio", u["origin_detail"])
        self.assertGreaterEqual(tol, 0.02)
        sin = self.correr([("solid", self.pieza)], nombre="sin_impresion")[0]
        self.assertNotIn("solid_mass_tolerance", sin["thresholds"])

    def test_un_recibo_sin_densidad_o_de_varios_filamentos_no_vale_y_dice_que_si_funcionaria(self):
        def sin_densidad(r):
            del r["data"]["slicing"]["filament_density_g_cm3"]

        def dos_filamentos(r):
            r["data"]["slicing"].update(filament_density_g_cm3=[1.26, 1.24], filament_diameter_mm=[1.75, 1.75])

        def densidad_cero(r):
            r["data"]["slicing"]["filament_density_g_cm3"] = 0
        for nombre, cambio, texto in (
                ("sin_densidad", sin_densidad, "does not have the filament density (filament_density_g_cm3), which "
                                               "is needed to check whether the grams fit in the fully solid part: run "
                                               "prints again on this part with a project whose G-code gives "
                                               "filament_density (prints receipts older than 0.4.1 do not have it)"),
                ("dos_filamentos", dos_filamentos, "it was sliced with a project of 2 filaments (densities 1.26 and "
                                                   "1.24 g/cm³) and there is no way to know which one made the part: "
                                                   "slice with a project of a single filament"),
                ("densidad_cero", densidad_cero, "the filament density in its slicing result is not a number > 0")):
            with self.subTest(recibo=nombre):
                rec = self.con_impresion(self.impresion(self.m, f"receipts/{nombre}.json", cambiar=cambio),
                                         nombre=nombre)
                self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "invalid_print_receipt"), rec["message"])
                self.assertIn(texto, rec["message"])


class Sobre(C.ConCarpeta):
    def test_herramientas_umbrales_y_alcance_dicen_con_que_se_midio_y_que_no_cubre(self):
        rec = self.correr([("solid", self.solido(C.cubo()))])[0]
        nombres = {h["name"]: h["version"] for h in rec["tools"]}
        self.assertLessEqual({"talos_trabajadores", "python", "cadquery", "OCP", "trimesh"}, set(nombres))
        self.assertEqual(nombres["cadquery"], C.cq.__version__)
        no_cubre = rec["scope"]["does_not_cover"]
        for frase in ("center of mass and inertia with uniform density: a part with perimeters and infill does not "
                      "spread its mass that way", "that the print receipt is authentic", "the printed part"):
            self.assertTrue(any(x.startswith(frase) for x in no_cubre), (frase, no_cubre))
        self.assertIn("pieza.step", rec["scope"]["measured_on"])

    def test_cada_mensaje_sale_de_la_frase_de_su_codigo(self):
        from talos_trabajadores.medir import CODIGOS

        declarados = {c["code"]: (c["verdict"], c["sentence"], c.get("what_would_work"))
                      for c in C.DECLARACION["codes"]}
        self.assertEqual(CODIGOS, declarados)


class PeticionQueNoVale(C.ConCarpeta):
    def test_sin_solido_dos_solidos_un_papel_desconocido_o_umbrales_en_la_peticion_no_hay_recibo(self):
        pieza = self.solido(C.cubo())
        malos = {"sin_solido": ([], {}, {}), "dos": ([("solid", pieza), ("solid", pieza)], {}, {}),
                 "role": ([("solid", pieza), ("part", pieza)], {}, {}),
                 "parameter": ([("solid", pieza)], {"otra": 1}, {}),
                 "tolerancia_cero": ([("solid", pieza)], {"mesh_tolerance_mm": 0}, {}),
                 "tolerancia_texto": ([("solid", pieza)], {"mesh_tolerance_mm": "0.1"}, {}),
                 "thresholds": ([("solid", pieza)], {}, {"mesh_tolerance_mm": {"value": 0.1, "origin": "request"}})}
        for nombre, (entradas, parametros, umbrales) in malos.items():
            with self.subTest(caso=nombre):
                base = self.t / nombre / "inputs"
                base.mkdir(parents=True)
                trabajo = C.montar(self.lanzar, base, entradas, parametros, umbrales)
                with self.assertRaises(PeticionMal):
                    medir(trabajo, base, self.t / nombre / "output")
                self.assertFalse((self.t / nombre / "output" / "mesh").exists())


if __name__ == "__main__":
    unittest.main()
