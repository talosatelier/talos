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
    return [x["tipo"] for x in rec["datos"]["a_mirar"]]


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
    c = C.conjunto([C.pieza("caja", solido="piezas/caja." + ("stl" if "caja" in stl else "step")),
                    C.pieza("pasador", (15, 10, -3), solido="piezas/pasador." + ("stl" if "pasador" in stl else "step"))],
                   base="caja",
                   holguras=[{"nombre": "pasador_agujero", "entre": ["caja", "pasador"], "minimo_mm": 0.3,
                              "origen": "propuesta", "detalle_origen": "control F2a"}],
                   montaje=[{"paso": "meter_pasador", "mueve": ["pasador"], "direccion": [0, 0, -1],
                             "recorrido_mm": 20}])
    return c, {c["piezas"][0]["solido"]: caja.val(), c["piezas"][1]["solido"]: pasador.val()}


class Control(C.ConCarpeta):
    def test_en_step_en_stl_fino_y_mezclado_mismo_veredicto_holgura_de_0_5_y_nada_en_comun(self):
        recibos = {}
        for nombre, stl in (("step", ()), ("stl", ("caja", "pasador")), ("mezcla", ("caja",))):
            with self.subTest(piezas=nombre):
                rec = self.encaja(*control(stl=stl), nombre=nombre)
                recibos[nombre] = rec
                self.assertEqual(rec["datos"]["choques"], [])
                h = una(rec["datos"]["holguras"], nombre="pasador_agujero")
                self.assertAlmostEqual(h["medida_mm"], 0.5, delta=0.005 if stl else 1e-6)
                self.assertTrue(h["cumple"])
                self.assertEqual([p["libre"] for p in rec["datos"]["montaje"]], [True])
                self.assertEqual("motor_de_malla" in rec["datos"], bool(stl))
        self.assertEqual({(r["veredicto"], r["codigo"]) for r in recibos.values()},
                         {("a_mirar", "encaja_con_a_mirar")})
        self.assertEqual({tuple(tipos(r)) for r in recibos.values()}, {("cuerpo_sin_union", "cuerpo_sin_union")})
        mallas = recibos["mezcla"]["datos"]["motor_de_malla"]
        self.assertEqual([p["pieza"] for p in mallas["piezas"]], ["caja"])
        self.assertEqual((mallas["tolerancia_teselado_mm"], mallas["angular_teselado_rad"]), FINA)
        self.assertIn("pasador", [t["cuerpo"] for t in mallas["teselados"]])

    def test_el_volumen_de_la_caja_en_stl_fino_se_aparta_del_exacto_lo_que_da_la_cuerda(self):
        from talos_trabajadores.comun import malla as M

        c, solidos = control()
        self.escribir(c, solidos)
        med = M.medidas(M.leer(self.lanzar / "piezas" / "caja.stl"))
        # el agujero facetado es un polígono inscrito: le falta a lo sumo el área entre la circunferencia y la cuerda
        tope = 2 * math.pi * 3 * flecha(3) * 10
        self.assertGreater(med["volumen_mm3"], VOLUMEN_CAJA)
        self.assertLess(med["volumen_mm3"] - VOLUMEN_CAJA, tope)

    def test_un_pasador_de_6_2_choca_con_el_volumen_comun_de_la_cuenta_a_mano(self):
        exacto = math.pi * (3.1 ** 2 - 3 ** 2) * 10          # el anillo de 0,1 mm a lo alto de la caja: 19,164 mm³
        # cada circunferencia facetada se aparta como mucho su flecha: el anillo cambia a lo sumo eso por su perímetro
        tope = 2 * math.pi * (3.1 * flecha(3.1) + 3 * flecha(3)) * 10
        for nombre, stl in (("step", ()), ("stl", ("caja", "pasador")), ("mezcla", ("pasador",))):
            with self.subTest(piezas=nombre):
                rec = self.encaja(*control(3.1, stl=stl), nombre=nombre)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "choque_montado"), rec["mensaje"])
                [ch] = [x for x in rec["datos"]["choques"] if x["donde"] == "montado"]
                self.assertAlmostEqual(ch["volumen_mm3"], exacto, delta=tope if stl else 1e-3)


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
    c = C.conjunto([C.pieza("a", solido="piezas/a.stl"), C.pieza("b", (d, 0, 0), solido="piezas/b.stl")], base="a",
                   holguras=[{"nombre": "entre", "entre": ["a", "b"], "minimo_mm": 0, "origen": "propuesta"}],
                   montaje=[{"paso": "poner_b", "mueve": ["b"], "direccion": [-1, 0, 0], "recorrido_mm": 3 * r}])
    return c, {"piezas/a.stl": (v, f), "piezas/b.stl": (v, f)}, inscrita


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
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "choque_montado"), rec["mensaje"])
        [ch] = [x for x in rec["datos"]["choques"] if x["donde"] == "montado"]
        # la malla queda entre la esfera inscrita y la circunscrita: la lente también
        self.assertGreater(ch["volumen_mm3"], MC.lente(inscrita, inscrita, 15.0))
        self.assertLess(ch["volumen_mm3"], MC.lente(10, 10, 15.0))
        self.assertAlmostEqual(una(rec["datos"]["holguras"], nombre="entre")["medida_mm"], 0.0, places=9)

    def test_dos_esferas_separadas_dan_su_distancia(self):
        c, solidos, inscrita = esferas(23.0)
        rec = self.encaja(c, solidos)
        self.assertEqual(rec["datos"]["choques"], [])
        d = una(rec["datos"]["holguras"], nombre="entre")["medida_mm"]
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
                c = C.conjunto([C.pieza("fuera", solido="piezas/fuera.stl"),
                                C.pieza("dentro", solido="piezas/dentro.stl")], base="fuera",
                               holguras=[{"nombre": "aire", "entre": ["fuera", "dentro"], "minimo_mm": 0.1,
                                          "origen": "propuesta"}],
                               montaje=[{"paso": "meter_dentro", "mueve": ["dentro"], "direccion": [0, 0, -1],
                                         "recorrido_mm": 40}])
                rec = self.encaja(c, {"piezas/fuera.stl": hueco, "piezas/dentro.stl": caja}, nombre=f"cara{k}")
                self.assertAlmostEqual(una(rec["datos"]["holguras"], nombre="aire")["medida_mm"], g, places=5)
                self.assertEqual([x for x in rec["datos"]["choques"] if x["donde"] == "montado"], [])
                # encerrada: al sacarla choca con la tapa del hueco
                self.assertEqual(rec["codigo"], "no_se_puede_montar", rec["mensaje"])

    def test_un_brazo_que_gira_choca_con_el_pilar_en_el_primer_angulo_pasado_el_de_la_cuenta(self):
        # brazo de 30 × 2 a lo largo de +x desde el eje z; pilar de radio 1 a 20 mm del eje, a 40°: tocan cuando
        # 20·sen(40° − θ) = 2, θ = 40° − asen(0,1) = 34,26°; el paso de serie con 30 mm de radio es 1,9°
        contacto = 40 - math.degrees(math.asin(0.1))
        cx, cy = 20 * math.cos(math.radians(40)), 20 * math.sin(math.radians(40))
        brazo = MC.caja(0, -1, 0, 30, 1, 2)
        pilar = MC.cilindro_z(cx, cy, -1, 3, 1.0, lados=256)
        for nombre, solidos in (("stl", {"piezas/brazo.stl": brazo, "piezas/pilar.stl": pilar}),
                                ("step", {"piezas/brazo.step": C.caja(0, -1, 0, 30, 1, 2).val(),
                                          "piezas/pilar.step": C.cilindro(cx, cy, -1, 3, 1.0).val()})):
            with self.subTest(piezas=nombre):
                ext = "stl" if nombre == "stl" else "step"
                c = C.conjunto([C.pieza("pilar", solido=f"piezas/pilar.{ext}"),
                                C.pieza("brazo", solido=f"piezas/brazo.{ext}")], base="pilar",
                               juntas=[{"id": "giro", "tipo": "giro", "padre": "pilar", "hijo": "brazo",
                                        "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]},
                                        "limites_grados": [0, 90]}],
                               montaje=[{"paso": "poner_brazo", "mueve": ["brazo"], "direccion": [0, 0, -1],
                                         "recorrido_mm": 10}])
                rec = self.encaja(c, solidos, nombre=nombre)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "choque_al_girar"), rec["mensaje"])
                [b] = rec["datos"]["barrido"]
                self.assertEqual(b["paso_grados"], 1.9)
                self.assertEqual(b["primer_choque_positivo"]["angulo"], 36.1)
                self.assertLess(b["libre_hasta_grados"], contacto)
                self.assertEqual(b["libre_hasta_grados"], 34.2)


# ------------------------------------------------------------------------------------------------------------------
# Rechazos, lectura hostil y STL ASCII
# ------------------------------------------------------------------------------------------------------------------
def placa_stl(x0=-10, y0=-10, z0=0, x1=10, y1=10, z1=3) -> tuple:
    return MC.caja(x0, y0, z0, x1, y1, z1)


def dos_placas_stl(arriba, abajo=None) -> tuple:
    """dos_piezas (C) con las dos placas en STL: las mallas dadas en coordenadas del conjunto."""
    c, _ = C.dos_piezas()
    c["piezas"][0]["solido"] = "piezas/abajo.stl"
    c["piezas"][1]["solido"] = "piezas/arriba.stl"
    return c, {"piezas/abajo.stl": abajo if abajo is not None else placa_stl(),
               "piezas/arriba.stl": arriba}


class Rechazos(C.ConCarpeta):
    def rechazo(self, datos, nombre: str) -> dict:
        c, solidos = dos_placas_stl(datos)
        rec = self.encaja(c, solidos, nombre=nombre)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_ilegible"), rec["mensaje"])
        self.assertTrue(rec["mensaje"].startswith("The solid piezas/arriba.stl cannot be read: "), rec["mensaje"])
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
                self.assertIn(motivo, rec["mensaje"])

    def test_una_malla_que_manifold3d_no_acepta_se_rechaza_al_leerla_sin_caer(self):
        # comun/malla y manifold3d piden casi lo mismo (aristas en dos triángulos, orientación coherente); una malla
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
        self.assertIn("manifold3d does not accept it as a closed solid (NotManifold)", rec["mensaje"])

    def test_el_stl_ascii_da_el_mismo_recibo_que_el_binario(self):
        placa = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO)
        v, f = malla_de(placa, (0, 0, 0))
        recs = []
        for nombre, escribir in (("binario", MC.stl_binario), ("ascii", MC.stl_ascii)):
            c, _ = dos_placas_stl(None)
            c["piezas"][0]["solido"] = "piezas/abajo.step"
            recs.append(self.encaja(c, {"piezas/abajo.step": placa.val(), "piezas/arriba.stl": escribir(v, f)},
                                    nombre=nombre))
        a, b = recs
        self.assertEqual(a["datos"]["motor_de_malla"]["piezas"][0]["formato"], "binario")
        self.assertEqual(b["datos"]["motor_de_malla"]["piezas"][0]["formato"], "ascii")
        for r in (a, b):
            r["datos"]["motor_de_malla"]["piezas"][0].pop("formato")
        self.assertEqual(a["datos"], b["datos"])
        self.assertEqual((a["veredicto"], a["codigo"]), (b["veredicto"], b["codigo"]))

    def test_lectura_hostil_cabecera_contador_y_primer_triangulo_nunca_pasa_ni_cae(self):
        # lo exhaustivo (cada byte de los 134 primeros con 0x00, 0x7F, 0x80 y 0xFF, y cada recorte) está en
        # malla/test_lectura.py contra el lector; aquí, por la orden entera, un byte de cada parte del fichero
        placa = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO)
        abajo = MC.stl_binario(*malla_de(placa, (0, 0, 0)))
        bueno = abajo
        base = self.encaja(*dos_placas_stl(bueno, abajo), nombre="base")
        self.assertEqual(base["codigo"], "encaja", base["mensaje"])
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
                        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_ilegible"),
                                         rec["mensaje"])
                    else:                                # cabecera, normal y atributo: no definen el sólido
                        self.assertEqual((rec["codigo"], rec["datos"]["uniones"]),
                                         (base["codigo"], base["datos"]["uniones"]))
        for corte in (0, 83, 84, 133, len(bueno) - 1):
            with self.subTest(corte=corte):
                rec = self.encaja(*dos_placas_stl(bueno[:corte], abajo), nombre=f"c{corte}")
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_ilegible"))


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
    c["piezas"][1]["colocacion"]["posicion_mm"] = [0, 0, 3 + hueco]
    c["uniones"][0]["posicion_mm"] = [x, 0, 6 + hueco]
    c["uniones"][0]["tornillo"]["designacion"] = "M2x10" if hueco else "M2x8"

    def placa(d):
        p = C.caja(-10, -10, 0, 10, 10, 3)
        return p if d is None else C.con_agujeros(p, [(0, 0)], d)
    abajo, arriba = placa(agujero_abajo), placa(agujero_arriba)
    if not stl:
        return c, {"piezas/abajo.step": abajo.val(), "piezas/arriba.step": arriba.val()}
    c["piezas"][0]["solido"] = "piezas/abajo.stl"
    c["piezas"][1]["solido"] = "piezas/arriba.stl"
    return c, {"piezas/abajo.stl": malla_de(abajo, (0, 0, 0)), "piezas/arriba.stl": malla_de(arriba, (0, 0, 0))}


class Tornillos(C.ConCarpeta):
    def gemelos(self, **k) -> tuple:
        """(recibo en malla, recibo en STEP) del mismo tornillo; los dos con el mismo veredicto y código."""
        malla = self.encaja(*tornillo_en_malla(**k), nombre="malla")
        step = self.encaja(*tornillo_en_malla(stl=False, **k), nombre="step")
        self.assertEqual((malla["veredicto"], malla["codigo"]), (step["veredicto"], step["codigo"]),
                         (malla["mensaje"], step["mensaje"]))
        return malla, step

    def test_agujero_centrado_pasa_sujeta_y_cabe(self):
        malla, step = self.gemelos()
        self.assertEqual(malla["codigo"], "encaja", malla["mensaje"])
        u, s = (una(r["datos"]["uniones"], union="t1") for r in (malla, step))
        self.assertTrue(u["alineada"] and u["sujeta"] and u["largo"]["cabe"])
        for h, hs in zip(u["agujeros"], s["agujeros"]):
            self.assertTrue(h["pasa"] and h["por_dentro"])
            self.assertAlmostEqual(h["agujero_d_mm"], hs["agujero_d_mm"], delta=0.01)
        self.assertAlmostEqual(u["hueco_mm"], 0.0, places=6)
        self.assertAlmostEqual(u["largo"]["atraviesa_mm"], s["largo"]["atraviesa_mm"], places=5)

    def test_desplazado_0_3_mm_no_coincide_con_su_agujero_y_dice_el_desvio(self):
        malla, _ = self.gemelos(x=0.3)
        self.assertEqual(malla["codigo"], "union_desalineada", malla["mensaje"])
        h = una(malla["datos"]["uniones"], union="t1")["agujeros"][0]
        self.assertFalse(h["pasa"])
        self.assertAlmostEqual(h["desvio_mm"], 0.3, delta=0.002)
        self.assertAlmostEqual(h["diametro_mm"], C.AGUJERO, delta=0.01)
        self.assertIn("0.3 mm off the center of the hole of arriba", malla["mensaje"])

    def test_tapado_no_pasa(self):
        malla, _ = self.gemelos(agujero_abajo=None)
        self.assertEqual(malla["codigo"], "union_desalineada", malla["mensaje"])
        h = una(una(malla["datos"]["uniones"], union="t1")["agujeros"], pieza="abajo")
        self.assertFalse(h["pasa"])
        self.assertIn("there is no hole in abajo for it to go through", malla["mensaje"])

    def test_cabeza_sin_material_debajo_no_sujeta(self):
        malla, _ = self.gemelos(agujero_arriba=5.0)
        self.assertEqual(malla["codigo"], "tornillo_no_sujeta", malla["mensaje"])
        self.assertIn("the head (Ø4) slips through its hole of Ø", malla["mensaje"])
        self.assertIn("hueco_sin_medir", tipos(malla))

    def test_un_hueco_de_0_25_entre_lo_que_une_queda_a_mirar(self):
        malla, _ = self.gemelos(hueco=0.25)
        u = una(malla["datos"]["uniones"], union="t1")
        self.assertAlmostEqual(u["hueco_mm"], 0.25, places=5)
        self.assertIn("union_con_hueco", tipos(malla))


class SegmentoYSolido(unittest.TestCase):
    def test_un_segmento_entero_dentro_da_0_como_occt_y_uno_fuera_su_distancia(self):
        # Mixto.distancia_a_segmento promete lo de geometria (OCCT): 0 si el segmento corta la malla o queda entero
        # dentro del sólido. Por la orden no se llega a «entero dentro» (el vástago chocaría antes): se prueba aquí.
        from talos_trabajadores.encaja import geometria as G
        from talos_trabajadores.encaja.malla import Base, Malla, Mixto

        malla = Malla(Base(*MC.caja(-10, -10, -10, 10, 10, 10)))
        solido = C.caja(-10, -10, -10, 10, 10, 10).val().wrapped
        casos = {"dentro": ((0, 0, -5), (0, 0, 5), 0.0), "cruza": ((0, 0, -15), (0, 0, 15), 0.0),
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
        muslo = next(p for p in c["piezas"] if p["id"] == "muslo")
        muslo["solido"] = "piezas/muslo.stl"
        tibia = C.a_su_sistema(C.tibia(), C.posicion_de(c, "tibia"))
        solidos = {"piezas/muslo.stl": malla_de(C.muslo(), C.posicion_de(c, "muslo")),
                   "piezas/tibia.step": tibia}
        malla = self.encaja(c, solidos, {C.FICHA_XL330_RUTA: C.FICHA_XL330}, nombre="malla")
        self.assertEqual((malla["veredicto"], malla["codigo"]), (step["veredicto"], step["codigo"]), malla["mensaje"])
        # revisión F2b-R, H5: la holgura muslo_tibia mide 0,5 justos (su mínimo) entre la cara de arriba del muslo y
        # la de abajo del disco de la tibia; con el muslo en STL, la tibia (con caras curvas) se tesela y la medida
        # lleva ± 0,01: no se puede decidir si cumple y queda a mirar (en STEP cumple)
        self.assertEqual(tipos(malla), tipos(step) + ["holgura_sin_decidir"])
        [hs], [hm] = step["datos"]["holguras"], malla["datos"]["holguras"]
        self.assertEqual((hs["medida_mm"], hs["incertidumbre_mm"], hs["cumple"]), (0.5, 0.0, True))
        self.assertEqual((hm["incertidumbre_mm"], hm["cumple"]), (FINA[0], None))
        self.assertEqual([(x["a"], x["b"], x["donde"]) for x in malla["datos"]["choques"]],
                         [(x["a"], x["b"], x["donde"]) for x in step["datos"]["choques"]])
        for um, us in zip(malla["datos"]["uniones"], step["datos"]["uniones"]):
            self.assertEqual((um["union"], um["alineada"], um["sujeta"]), (us["union"], us["alineada"], us["sujeta"]))
        for hm, hs in zip(malla["datos"]["holguras"], step["datos"]["holguras"]):
            self.assertAlmostEqual(hm["medida_mm"], hs["medida_mm"], delta=0.01)
        self.assertEqual([p["pieza"] for p in malla["datos"]["motor_de_malla"]["piezas"]], ["muslo"])

    def test_un_conjunto_de_solo_step_no_lleva_nada_de_malla_en_el_recibo(self):
        rec = self.encaja(*C.dos_piezas())
        self.assertNotIn("motor_de_malla", rec["datos"])
        self.assertNotIn("manifold3d", [h["nombre"] for h in rec["herramientas"]])
        self.assertNotIn("tolerancia_teselado_mm", rec["umbrales"])
        self.assertIn("STEP read with OCCT", rec["alcance"]["medido_sobre"])

    def test_con_una_malla_el_recibo_dice_el_motor_y_la_tolerancia(self):
        rec = self.encaja(*tornillo_en_malla())
        self.assertIn("manifold3d", [h["nombre"] for h in rec["herramientas"]])
        self.assertEqual(rec["umbrales"]["tolerancia_teselado_mm"]["valor"], FINA[0])
        self.assertEqual(rec["umbrales"]["angular_teselado_rad"]["valor"], FINA[1])
        self.assertIn("meshes", rec["alcance"]["medido_sobre"])
        self.assertIn("manifold3d", rec["datos"]["motor_de_malla"]["motor"])


if __name__ == "__main__":
    unittest.main()
