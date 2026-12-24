"""`encaja` con piezas en STL (encargo F2b, decisiones 4 y 5): el motor de malla (encaja/malla.py) para toda pareja en
la que haya una malla, con las mismas reglas, umbrales y códigos que el de OCCT.

- Control con respuesta exacta (F2a §1): caja 30 × 20 × 10 con un agujero de Ø6 y un pasador de Ø5 que entra por él,
  en STEP, en STL fino (la malla de OCCT a 0,01 mm y 0,1 rad) y mezclados: mismo veredicto, holgura 0,5 mm ± 0,005 y
  0 mm³ en común. Con un pasador de Ø6,2, choque con el volumen común de la cuenta a mano.
- Respuestas analíticas: dos esferas que se pisan (la lente, entre la de la esfera inscrita y la de la circunscrita),
  dos esferas separadas (la distancia, igual), una caja dentro de otra hueca (la holgura de cada cara) y un brazo que
  gira contra un pilar (el primer ángulo que choca, de la cuenta).
- Rechazos de una malla que no es un sólido, la lectura hostil y el STL ASCII.
- Tornillos que atraviesan piezas en malla: agujero centrado, desplazado 0,3 mm, tapado, cabeza sin material debajo y
  0,25 mm de hueco entre lo que une; cada uno con el código de su gemelo en STEP.
- Mezcla de STEP y malla (la rodilla con el muslo en STL) y un conjunto de solo STEP sin nada de malla en el recibo.

Las mallas se hacen aquí (trimesh, numpy o la malla de OCCT de un sólido de CadQuery): ninguna entra en el repo."""

from __future__ import annotations

import math
import unittest

import numpy as np

from malla import _comun as MC

from . import _comun as C

FINA = (0.01, 0.1)                     # la malla «fina» de F2a: la tolerancia y el ángulo de serie de medir
CAJA_CONTROL = (0, 0, 0, 30, 20, 10)
AGUJERO_CONTROL = 6.0
VOLUMEN_CAJA = 30 * 20 * 10 - math.pi * 3 ** 2 * 10          # 5 717,2567 mm³


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


def tipos(rec: dict) -> list:
    return [x["type"] for x in rec["data"]["to_review"]]


def flecha(radio: float, angular: float = FINA[1]) -> float:
    """Lo más que se aparta de la circunferencia de `radio` la cuerda de una malla de OCCT con ese ángulo (y 0,01 mm
    de desvío, que en estos radios no manda)."""
    return min(FINA[0], radio * (1 - math.cos(angular / 2)))


# ------------------------------------------------------------------------------------------------------------------
# Control (F2a §1)
# ------------------------------------------------------------------------------------------------------------------
def control(radio_pasador: float = 2.5, stl=("caja", "pasador")) -> tuple:
    """(conjunto, sólidos) del control: la caja en su sitio y el pasador de Ø 2·radio_pasador × 16 en (15, 10, −3), en
    STL fino las piezas de `stl` y en STEP las demás. Holgura «pasador_agujero» de 0,3 mm; el pasador sale 20 mm por
    arriba."""
    caja = C.con_agujeros(C.caja(*CAJA_CONTROL), [(15, 10)], AGUJERO_CONTROL)
    pasador = C.cilindro(0, 0, 0, 16, radio_pasador)
    c = C.conjunto([C.pieza("caja", solido="parts/caja." + ("stl" if "caja" in stl else "step")),
                    C.pieza("pasador", (15, 10, -3), solido="parts/pasador." + ("stl" if "pasador" in stl else "step"))],
                   base="caja",
                   clearances=[{"name": "pasador_agujero", "between": ["caja", "pasador"], "min_mm": 0.3,
                              "origin": "proposal", "origin_detail": "control F2a"}],
                   assembly_steps=[{"step": "meter_pasador", "moves": ["pasador"], "direction": [0, 0, -1],
                             "travel_mm": 20}])
    return c, {c["parts"][0]["solid"]: caja.val(), c["parts"][1]["solid"]: pasador.val()}


class Control(C.ConCarpeta):
    def test_en_step_en_stl_fino_y_mezclado_mismo_veredicto_holgura_de_0_5_y_nada_en_comun(self):
        recibos = {}
        for nombre, stl in (("step", ()), ("stl", ("caja", "pasador")), ("mezcla", ("caja",))):
            with self.subTest(piezas=nombre):
                rec = self.encaja(*control(stl=stl), nombre=nombre)
                recibos[nombre] = rec
                self.assertEqual(rec["data"]["collisions"], [])
                h = una(rec["data"]["clearances"], name="pasador_agujero")
                self.assertAlmostEqual(h["measured_mm"], 0.5, delta=0.005 if stl else 1e-6)
                self.assertTrue(h["met"])
                self.assertEqual([p["free"] for p in rec["data"]["assembly_steps"]], [True])
                self.assertEqual("mesh_engine" in rec["data"], bool(stl))
        self.assertEqual({(r["verdict"], r["code"]) for r in recibos.values()},
                         {("to_review", "fits_with_items_to_review")})
        self.assertEqual({tuple(tipos(r)) for r in recibos.values()}, {("body_without_connection", "body_without_connection")})
        mallas = recibos["mezcla"]["data"]["mesh_engine"]
        self.assertEqual([p["part"] for p in mallas["parts"]], ["caja"])
        self.assertEqual((mallas["tessellation_tolerance_mm"], mallas["tessellation_angle_rad"]), FINA)
        self.assertIn("pasador", [t["body"] for t in mallas["tessellations"]])

    def test_el_volumen_de_la_caja_en_stl_fino_se_aparta_del_exacto_lo_que_da_la_cuerda(self):
        from talos_trabajadores.comun import malla as M

        c, solidos = control()
        self.escribir(c, solidos)
        med = M.medidas(M.leer(self.lanzar / "parts" / "caja.stl"))
        # el agujero facetado es un polígono inscrito: le falta a lo sumo el área entre la circunferencia y la cuerda
        tope = 2 * math.pi * 3 * flecha(3) * 10
        self.assertGreater(med["volume_mm3"], VOLUMEN_CAJA)
        self.assertLess(med["volume_mm3"] - VOLUMEN_CAJA, tope)

    def test_un_pasador_de_6_2_choca_con_el_volumen_comun_de_la_cuenta_a_mano(self):
        exacto = math.pi * (3.1 ** 2 - 3 ** 2) * 10          # el anillo de 0,1 mm a lo alto de la caja: 19,164 mm³
        # cada circunferencia facetada se aparta como mucho su flecha: el anillo cambia a lo sumo eso por su perímetro
        tope = 2 * math.pi * (3.1 * flecha(3.1) + 3 * flecha(3)) * 10
        for nombre, stl in (("step", ()), ("stl", ("caja", "pasador")), ("mezcla", ("pasador",))):
            with self.subTest(piezas=nombre):
                rec = self.encaja(*control(3.1, stl=stl), nombre=nombre)
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "collision_when_assembled"), rec["message"])
                [ch] = [x for x in rec["data"]["collisions"] if x["where"] == "assembled"]
                self.assertAlmostEqual(ch["volume_mm3"], exacto, delta=tope if stl else 1e-3)


# ------------------------------------------------------------------------------------------------------------------
# Respuestas analíticas
# ------------------------------------------------------------------------------------------------------------------
def esferas(d: float, r: float = 10.0, subdivisiones: int = 4) -> tuple:
    """(conjunto, sólidos, radio de la esfera inscrita en la malla) de dos esferas de radio r en STL con los centros
    a d en x; holgura «entre» de 0 mm."""
    v, f = MC.esfera((0, 0, r), r, subdivisiones)
    tri = v[f]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    inscrita = float(np.min(np.einsum("ij,ij->i", tri[:, 0] - (0, 0, r), normal)))
    c = C.conjunto([C.pieza("a", solido="parts/a.stl"), C.pieza("b", (d, 0, 0), solido="parts/b.stl")], base="a",
                   clearances=[{"name": "between", "between": ["a", "b"], "min_mm": 0, "origin": "proposal"}],
                   assembly_steps=[{"step": "poner_b", "moves": ["b"], "direction": [-1, 0, 0], "travel_mm": 3 * r}])
    return c, {"parts/a.stl": (v, f), "parts/b.stl": (v, f)}, inscrita


def caja_hueca(hueco_min, hueco_max) -> tuple:
    """La caja de 30 mm de lado centrada en (0, 0, 15) con el hueco cerrado de `hueco_min` a `hueco_max` (una cáscara
    hacia dentro)."""
    fuera = MC.caja(-15, -15, 0, 15, 15, 30)
    dentro = MC.al_reves(*MC.caja(*hueco_min, *hueco_max))
    return MC.juntar(fuera, dentro)


class Analiticas(C.ConCarpeta):
    def test_dos_esferas_que_se_pisan_tienen_en_comun_la_lente(self):
        c, solidos, inscrita = esferas(15.0)
        rec = self.encaja(c, solidos)
        self.assertEqual((rec["verdict"], rec["code"]), ("fails", "collision_when_assembled"), rec["message"])
        [ch] = [x for x in rec["data"]["collisions"] if x["where"] == "assembled"]
        # la malla queda entre la esfera inscrita y la circunscrita: la lente también
        self.assertGreater(ch["volume_mm3"], MC.lente(inscrita, inscrita, 15.0))
        self.assertLess(ch["volume_mm3"], MC.lente(10, 10, 15.0))
        self.assertAlmostEqual(una(rec["data"]["clearances"], name="between")["measured_mm"], 0.0, places=9)

    def test_dos_esferas_separadas_dan_su_distancia(self):
        c, solidos, inscrita = esferas(23.0)
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["data"]["collisions"], [])
        d = una(rec["data"]["clearances"], name="between")["measured_mm"]
        self.assertGreaterEqual(d, 23.0 - 20.0 - 1e-6)
        self.assertLessEqual(d, 23.0 - 2 * inscrita + 1e-6)

    def test_una_caja_dentro_de_otra_hueca_da_la_holgura_de_cada_cara(self):
        # hueco de 21 mm de lado alrededor de una caja de 20: 0,5 mm por cara; se corre la caja hacia cada cara
        hueco = caja_hueca((-10.5, -10.5, 4.5), (10.5, 10.5, 25.5))
        caras = [(eje, signo) for eje in range(3) for signo in (-1, 1)]
        for k, (eje, signo) in enumerate(caras):
            g = round(0.11 + 0.06 * k, 2)          # la holgura de esa cara: 0,11, 0,17 … 0,41
            with self.subTest(eje=eje, signo=signo, holgura=g):
                corre = np.zeros(3)
                corre[eje] = signo * (0.5 - g)
                caja = MC.mover(*MC.caja(-10, -10, 5, 10, 10, 25), corre)
                c = C.conjunto([C.pieza("fuera", solido="parts/fuera.stl"),
                                C.pieza("dentro", solido="parts/dentro.stl")], base="fuera",
                               clearances=[{"name": "aire", "between": ["fuera", "dentro"], "min_mm": 0.1,
                                          "origin": "proposal"}],
                               assembly_steps=[{"step": "meter_dentro", "moves": ["dentro"], "direction": [0, 0, -1],
                                         "travel_mm": 40}])
                rec = self.encaja(c, {"parts/fuera.stl": hueco, "parts/dentro.stl": caja}, nombre=f"cara{k}")
                self.assertAlmostEqual(una(rec["data"]["clearances"], name="aire")["measured_mm"], g, places=5)
                self.assertEqual([x for x in rec["data"]["collisions"] if x["where"] == "assembled"], [])
                # encerrada: al sacarla choca con la tapa del hueco
                self.assertEqual(rec["code"], "cannot_be_assembled", rec["message"])

    def test_un_brazo_que_gira_choca_con_el_pilar_en_el_primer_angulo_pasado_el_de_la_cuenta(self):
        # brazo de 30 × 2 a lo largo de +x desde el eje z; pilar de radio 1 a 20 mm del eje, a 40°: tocan cuando
        # 20·sen(40° − θ) = 2, θ = 40° − asen(0,1) = 34,26°; el paso de serie con 30 mm de radio es 1,9°
        contacto = 40 - math.degrees(math.asin(0.1))
        cx, cy = 20 * math.cos(math.radians(40)), 20 * math.sin(math.radians(40))
        brazo = MC.caja(0, -1, 0, 30, 1, 2)
        pilar = MC.cilindro_z(cx, cy, -1, 3, 1.0, lados=256)
        for nombre, solidos in (("stl", {"parts/brazo.stl": brazo, "parts/pilar.stl": pilar}),
                                ("step", {"parts/brazo.step": C.caja(0, -1, 0, 30, 1, 2).val(),
                                          "parts/pilar.step": C.cilindro(cx, cy, -1, 3, 1.0).val()})):
            with self.subTest(piezas=nombre):
                ext = "stl" if nombre == "stl" else "step"
                c = C.conjunto([C.pieza("pilar", solido=f"parts/pilar.{ext}"),
                                C.pieza("brazo", solido=f"parts/brazo.{ext}")], base="pilar",
                               joints=[{"id": "giro", "type": "revolute", "parent": "pilar", "child": "brazo",
                                        "axis": {"point_mm": [0, 0, 0], "direction": [0, 0, 1]},
                                        "limits_deg": [0, 90]}],
                               assembly_steps=[{"step": "poner_brazo", "moves": ["brazo"], "direction": [0, 0, -1],
                                         "travel_mm": 10}])
                rec = self.encaja(c, solidos, nombre=nombre)
                self.assertEqual((rec["verdict"], rec["code"]), ("fails", "collision_when_turning"), rec["message"])
                [b] = rec["data"]["sweep"]
                self.assertEqual(b["step_deg"], 1.9)
                self.assertEqual(b["first_positive_collision"]["angle"], 36.1)
                self.assertLess(b["free_to_deg"], contacto)
                self.assertEqual(b["free_to_deg"], 34.2)


# ------------------------------------------------------------------------------------------------------------------
# Rechazos, lectura hostil y STL ASCII
# ------------------------------------------------------------------------------------------------------------------
def placa_stl(x0=-10, y0=-10, z0=0, x1=10, y1=10, z1=3) -> tuple:
    return MC.caja(x0, y0, z0, x1, y1, z1)


def dos_placas_stl(arriba, abajo=None) -> tuple:
    """dos_piezas (C) con las dos placas en STL: las mallas dadas en coordenadas del conjunto."""
    c, _ = C.dos_piezas()
    c["parts"][0]["solid"] = "parts/abajo.stl"
    c["parts"][1]["solid"] = "parts/arriba.stl"
    return c, {"parts/abajo.stl": abajo if abajo is not None else placa_stl(),
               "parts/arriba.stl": arriba}


class Rechazos(C.ConCarpeta):
    def rechazo(self, datos, nombre: str) -> dict:
        c, solidos = dos_placas_stl(datos)
        rec = self.encaja(c, solidos, nombre=nombre)
        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "unreadable_solid"), rec["message"])
        self.assertTrue(rec["message"].startswith("The solid parts/arriba.stl cannot be read: "), rec["message"])
        return rec

    def test_cada_malla_que_no_es_un_solido_se_rechaza_con_su_motivo(self):
        v, f = placa_stl(z0=0, z1=3)
        a = MC.stl_binario(v, f)
        casos = {
            "abierta": (MC.stl_binario(v, f[1:]), "3 edges with only one triangle"),
            "dos_cuerpos": (MC.stl_binario(*MC.juntar((v, f), MC.mover(v, f, (30, 0, 0)))),
                            "it has 2 solids and a part is a single one"),
            "al_reves": (MC.stl_binario(*MC.al_reves(v, f)), "point inwards"),
            "degenerado": (MC.stl_binario(v, np.vstack([[f[0, 0], f[0, 0], f[0, 2]], f[1:]])), "degenerate triangles"),
            "vacio": (a[:80] + (0).to_bytes(4, "little"), "it has no triangles"),
            "cabecera_miente": (a[:80] + (13).to_bytes(4, "little") + a[84:], "the header says 13 triangles"),
            "step_con_extension_stl": (b"ISO-10303-21;\nHEADER;\n", "it is a STEP"),
        }
        for nombre, (datos, motivo) in casos.items():
            with self.subTest(caso=nombre):
                rec = self.rechazo(datos, nombre)
                self.assertIn(motivo, rec["message"])

    def test_una_malla_que_manifold3d_no_acepta_se_rechaza_al_leerla_sin_caer(self):
        # comun/mesh y manifold3d piden casi lo mismo (aristas en dos triángulos, orientación coherente); una malla
        # que pase la primera y no la segunda (p. ej. un vértice pellizcado) se rechaza al leer la pieza, no a media
        # orden. Aquí manifold3d la rechaza por un doble: no se ha construido una malla real que lo haga.
        from unittest import mock

        from talos_trabajadores.encaja import malla as EM
        original = EM._manifold

        def doble(v, f):
            if len(f) != 12:                                  # la esfera (arriba); las placas de 12 pasan
                raise EM.MallaRota("manifold3d does not accept it as a closed solid (NotManifold)")
            return original(v, f)
        with mock.patch.object(EM, "_manifold", doble):
            rec = self.rechazo(MC.stl_binario(*MC.esfera((0, 0, 12), 5, 2)), "manifold3d_no_la_acepta")
        self.assertIn("manifold3d does not accept it as a closed solid (NotManifold)", rec["message"])

    def test_a_solid_that_cannot_be_meshed_is_the_only_one_blamed(self):
        """Of two bodies measured together, the receipt names the one that fails, also when it is meshed by itself."""
        from unittest import mock

        from talos_trabajadores.encaja import malla as EM
        servo, bracket = C.caja(0, 0, 0, 1, 1, 1).val().wrapped, C.caja(0, 0, 0, 2, 2, 2).val().wrapped
        v, f = malla_de(C.caja(0, 0, 0, 3, 3, 3), (0, 0, 0))
        m = EM.Mixto(*FINA)
        m.nombrar(servo, "servo.body")
        m.nombrar(bracket, "bracket")
        with mock.patch.object(EM.Mixto, "_teselar", side_effect=RuntimeError("forced")):
            for what, call in (("alone", lambda: m.malla(servo)),
                               ("with another", lambda: m.comun(EM.Malla(EM.Base(v, f, nombre="part")), servo))):
                with self.subTest(what), self.assertRaises(EM.MallaRota) as e:
                    call()
                self.assertEqual(["servo.body"], e.exception.cuerpos)

    def test_el_stl_ascii_da_el_mismo_recibo_que_el_binario(self):
        placa = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO)
        v, f = malla_de(placa, (0, 0, 0))
        recs = []
        for nombre, escribir in (("binary", MC.stl_binario), ("ascii", MC.stl_ascii)):
            c, _ = dos_placas_stl(None)
            c["parts"][0]["solid"] = "parts/abajo.step"
            recs.append(self.encaja(c, {"parts/abajo.step": placa.val(), "parts/arriba.stl": escribir(v, f)},
                                    nombre=nombre))
        a, b = recs
        self.assertEqual(a["data"]["mesh_engine"]["parts"][0]["format"], "binary")
        self.assertEqual(b["data"]["mesh_engine"]["parts"][0]["format"], "ascii")
        for r in (a, b):
            r["data"]["mesh_engine"]["parts"][0].pop("format")
        self.assertEqual(a["data"], b["data"])
        self.assertEqual((a["verdict"], a["code"]), (b["verdict"], b["code"]))

    def test_lectura_hostil_cabecera_contador_y_primer_triangulo_nunca_pasa_ni_cae(self):
        # lo exhaustivo (cada byte de los 134 primeros con 0x00, 0x7F, 0x80 y 0xFF, y cada recorte) está en
        # mesh/test_lectura.py contra el lector; aquí, por la orden entera, un byte de cada parte del fichero
        placa = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO)
        abajo = MC.stl_binario(*malla_de(placa, (0, 0, 0)))
        bueno = abajo
        base = self.encaja(*dos_placas_stl(bueno, abajo), nombre="base")
        self.assertEqual(base["code"], "fits", base["message"])
        k = 0
        for i in (0, 80, 83, 84, 96, 100, 132):
            for byte in (0x00, 0xFF):
                datos = bytearray(bueno)
                if datos[i] == byte:
                    continue
                datos[i] = byte
                k += 1
                with self.subTest(byte=i, valor=byte):
                    rec = self.encaja(*dos_placas_stl(bytes(datos), abajo), nombre=f"h{k}")
                    if 80 <= i < 84 or 96 <= i < 132:    # contador y vértices: deja de ser el sólido o no se lee
                        self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "unreadable_solid"),
                                         rec["message"])
                    else:                                # cabecera, normal y atributo: no definen el sólido
                        self.assertEqual((rec["code"], rec["data"]["connections"]),
                                         (base["code"], base["data"]["connections"]))
        for corte in (0, 83, 84, 133, len(bueno) - 1):
            with self.subTest(corte=corte):
                rec = self.encaja(*dos_placas_stl(bueno[:corte], abajo), nombre=f"c{corte}")
                self.assertEqual((rec["verdict"], rec["code"]), ("rejected", "unreadable_solid"))


# ------------------------------------------------------------------------------------------------------------------
# Tornillos que atraviesan piezas en malla
# ------------------------------------------------------------------------------------------------------------------
def malla_de(forma, posicion, tolerancia: float = 0.001, angular: float = 0.05) -> tuple:
    """(vértices, caras) de la malla de OCCT de un sólido de CadQuery dibujado en el conjunto, llevada a su sistema
    (menos `posicion`); fina para que el agujero facetado no cambie lo que se mide."""
    import trimesh
    s = forma.translate(tuple(-p for p in posicion)).val()
    v, f = s.tessellate(tolerancia, angular)
    m = trimesh.Trimesh(np.array([p.toTuple() for p in v]), np.array(f), process=True)
    return np.asarray(m.vertices), np.asarray(m.faces)


def tornillo_en_malla(agujero_arriba=C.AGUJERO, agujero_abajo=C.AGUJERO, hueco: float = 0.0, x: float = 0.0,
                      stl: bool = True) -> tuple:
    """dos_piezas con las placas en STL (o en STEP) y el M2 de x mm del centro: el agujero de cada placa (None: tapado)
    y la placa de arriba levantada `hueco` mm."""
    c, _ = C.dos_piezas()
    c["parts"][1]["placement"]["position_mm"] = [0, 0, 3 + hueco]
    c["connections"][0]["position_mm"] = [x, 0, 6 + hueco]
    c["connections"][0]["screw"]["designation"] = "M2x10" if hueco else "M2x8"

    def placa(d):
        p = C.caja(-10, -10, 0, 10, 10, 3)
        return p if d is None else C.con_agujeros(p, [(0, 0)], d)
    abajo, arriba = placa(agujero_abajo), placa(agujero_arriba)
    if not stl:
        return c, {"parts/abajo.step": abajo.val(), "parts/arriba.step": arriba.val()}
    c["parts"][0]["solid"] = "parts/abajo.stl"
    c["parts"][1]["solid"] = "parts/arriba.stl"
    return c, {"parts/abajo.stl": malla_de(abajo, (0, 0, 0)), "parts/arriba.stl": malla_de(arriba, (0, 0, 0))}


class Tornillos(C.ConCarpeta):
    def gemelos(self, **k) -> tuple:
        """(recibo en malla, recibo en STEP) del mismo tornillo; los dos con el mismo veredicto y código."""
        malla = self.encaja(*tornillo_en_malla(**k), nombre="mesh")
        step = self.encaja(*tornillo_en_malla(stl=False, **k), nombre="step")
        self.assertEqual((malla["verdict"], malla["code"]), (step["verdict"], step["code"]),
                         (malla["message"], step["message"]))
        return malla, step

    def test_agujero_centrado_pasa_sujeta_y_cabe(self):
        malla, step = self.gemelos()
        self.assertEqual(malla["code"], "fits", malla["message"])
        u, s = (una(r["data"]["connections"], connection="t1") for r in (malla, step))
        self.assertTrue(u["aligned"] and u["clamped"] and u["length"]["goes_in"])
        for h, hs in zip(u["holes"], s["holes"]):
            self.assertTrue(h["goes_through"] and h["inside"])
            self.assertAlmostEqual(h["hole_d_mm"], hs["hole_d_mm"], delta=0.01)
        self.assertAlmostEqual(u["gap_mm"], 0.0, places=6)
        self.assertAlmostEqual(u["length"]["goes_through_mm"], s["length"]["goes_through_mm"], places=5)

    def test_desplazado_0_3_mm_no_coincide_con_su_agujero_y_dice_el_desvio(self):
        malla, _ = self.gemelos(x=0.3)
        self.assertEqual(malla["code"], "misaligned_connection", malla["message"])
        h = una(malla["data"]["connections"], connection="t1")["holes"][0]
        self.assertFalse(h["goes_through"])
        self.assertAlmostEqual(h["deviation_mm"], 0.3, delta=0.002)
        self.assertAlmostEqual(h["diameter_mm"], C.AGUJERO, delta=0.01)
        self.assertIn("0.3 mm off the center of the hole of arriba", malla["message"])

    def test_tapado_no_pasa(self):
        malla, _ = self.gemelos(agujero_abajo=None)
        self.assertEqual(malla["code"], "misaligned_connection", malla["message"])
        h = una(una(malla["data"]["connections"], connection="t1")["holes"], part="abajo")
        self.assertFalse(h["goes_through"])
        self.assertIn("there is no hole in abajo for it to go through", malla["message"])

    def test_cabeza_sin_material_debajo_no_sujeta(self):
        malla, _ = self.gemelos(agujero_arriba=5.0)
        self.assertEqual(malla["code"], "screw_does_not_clamp", malla["message"])
        self.assertIn("the head (Ø4) slips through its hole of Ø", malla["message"])
        self.assertIn("gap_not_measured", tipos(malla))

    def test_un_hueco_de_0_25_entre_lo_que_une_queda_a_mirar(self):
        malla, _ = self.gemelos(hueco=0.25)
        u = una(malla["data"]["connections"], connection="t1")
        self.assertAlmostEqual(u["gap_mm"], 0.25, places=5)
        self.assertIn("connection_with_gap", tipos(malla))


class SegmentoYSolido(unittest.TestCase):
    def test_un_segmento_entero_dentro_da_0_como_occt_y_uno_fuera_su_distancia(self):
        # Mixto.distancia_a_segmento promete lo de geometria (OCCT): 0 si el segmento corta la malla o queda entero
        # dentro del sólido. Por la orden no se llega a «entero dentro» (el vástago chocaría antes): se prueba aquí.
        from talos_trabajadores.encaja import geometria as G
        from talos_trabajadores.encaja.malla import Base, Malla, Mixto

        malla = Malla(Base(*MC.caja(-10, -10, -10, 10, 10, 10)))
        solido = C.caja(-10, -10, -10, 10, 10, 10).val().wrapped
        casos = {"inside": ((0, 0, -5), (0, 0, 5), 0.0), "cruza": ((0, 0, -15), (0, 0, 15), 0.0),
                 "fuera": ((15, 0, -5), (15, 0, 5), 5.0),
                 "fuera_en_diagonal": ((13, 14, 12), (20, 20, 20), math.sqrt(3 ** 2 + 4 ** 2 + 2 ** 2))}   # a la esquina
        for nombre, (a, b, esperado) in casos.items():
            with self.subTest(caso=nombre):
                self.assertAlmostEqual(Mixto(*FINA).distancia_a_segmento(malla, a, b), esperado, places=9)
                self.assertAlmostEqual(G.distancia_a_segmento(solido, a, b), esperado, places=6)


class Tubo(unittest.TestCase):
    def test_el_tubo_envuelve_el_cilindro_de_su_radio_y_lo_que_quita_queda_dentro_del_hueco(self):
        # el material alrededor del eje de un tornillo se mira con este tubo de LADOS lados: tiene que ver todo lo que
        # entra en el cilindro de su radio (circunscrito) y no quitar nada de fuera del cilindro del hueco (inscrito).
        # Lo que se aparta un polígono del otro es radio · (1/cos(π/LADOS) − 1) = 7,5e-5 · radio: por la orden no se ve.
        from talos_trabajadores.encaja import malla as EM

        radio, hueco = 2.0, 1.2
        contornos = EM._contornos(EM._tubo(radio, 0.0, 5.0, hueco).slice(2.5))
        self.assertEqual(len(contornos), 2)
        fuera, dentro = sorted(contornos, key=lambda p: np.linalg.norm(p, axis=1).max(), reverse=True)
        medios = (fuera + np.roll(fuera, -1, axis=0)) / 2               # lo más cerca del eje de cada lado de fuera
        self.assertGreaterEqual(float(np.linalg.norm(medios, axis=1).min()), radio - 1e-7)
        self.assertLessEqual(float(np.linalg.norm(dentro, axis=1).max()), hueco + 1e-7)


# ------------------------------------------------------------------------------------------------------------------
# Mezcla y solo STEP
# ------------------------------------------------------------------------------------------------------------------
class MezclaYSoloStep(C.ConCarpeta):
    def test_la_rodilla_con_el_muslo_en_stl_da_lo_mismo_que_en_step(self):
        step = self.rodilla(nombre="step")
        c = C.rodilla()
        muslo = next(p for p in c["parts"] if p["id"] == "muslo")
        muslo["solid"] = "parts/muslo.stl"
        tibia = C.a_su_sistema(C.tibia(), C.posicion_de(c, "tibia"))
        solidos = {"parts/muslo.stl": malla_de(C.muslo(), C.posicion_de(c, "muslo")),
                   "parts/tibia.step": tibia}
        malla = self.encaja(c, solidos, {C.FICHA_XL330_RUTA: C.FICHA_XL330}, nombre="mesh")
        self.assertEqual((malla["verdict"], malla["code"]), (step["verdict"], step["code"]), malla["message"])
        # revisión F2b-R, H5: la holgura muslo_tibia mide 0,5 justos (su mínimo) entre la cara de arriba del muslo y
        # la de abajo del disco de la tibia; con el muslo en STL, la tibia (con caras curvas) se tesela y la medida
        # lleva ± 0,01: no se puede decidir si cumple y queda a mirar (en STEP cumple)
        self.assertEqual(tipos(malla), tipos(step) + ["clearance_undecided"])
        [hs], [hm] = step["data"]["clearances"], malla["data"]["clearances"]
        self.assertEqual((hs["measured_mm"], hs["uncertainty_mm"], hs["met"]), (0.5, 0.0, True))
        self.assertEqual((hm["uncertainty_mm"], hm["met"]), (FINA[0], None))
        self.assertEqual([(x["a"], x["b"], x["where"]) for x in malla["data"]["collisions"]],
                         [(x["a"], x["b"], x["where"]) for x in step["data"]["collisions"]])
        for um, us in zip(malla["data"]["connections"], step["data"]["connections"]):
            self.assertEqual((um["connection"], um["aligned"], um["clamped"]), (us["connection"], us["aligned"], us["clamped"]))
        for hm, hs in zip(malla["data"]["clearances"], step["data"]["clearances"]):
            self.assertAlmostEqual(hm["measured_mm"], hs["measured_mm"], delta=0.01)
        self.assertEqual([p["part"] for p in malla["data"]["mesh_engine"]["parts"]], ["muslo"])

    def test_un_conjunto_de_solo_step_no_lleva_nada_de_malla_en_el_recibo(self):
        rec = self.encaja(*C.dos_piezas())
        self.assertNotIn("mesh_engine", rec["data"])
        self.assertNotIn("manifold3d", [h["name"] for h in rec["tools"]])
        self.assertNotIn("tessellation_tolerance_mm", rec["thresholds"])
        self.assertIn("STEP read with OCCT", rec["scope"]["measured_on"])

    def test_con_una_malla_el_recibo_dice_el_motor_y_la_tolerancia(self):
        rec = self.encaja(*tornillo_en_malla())
        self.assertIn("manifold3d", [h["name"] for h in rec["tools"]])
        self.assertEqual(rec["thresholds"]["tessellation_tolerance_mm"]["value"], FINA[0])
        self.assertEqual(rec["thresholds"]["tessellation_angle_rad"]["value"], FINA[1])
        self.assertIn("meshes", rec["scope"]["measured_on"])
        self.assertIn("manifold3d", rec["data"]["mesh_engine"]["engine"])


if __name__ == "__main__":
    unittest.main()
