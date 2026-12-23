"""encaja 0.4.1 (encargo D5b, arreglos de la revisión adversarial D5a).

- H1: una junta con un límite en el cero ([-X, 0], [0, X], [0, 0]) y zonas: la orden caía (`UnboundLocalError` en
  `_zonas`) porque a un lado del cero no hay ángulos que mirar.
- H2, H3, H13: el hueco de una unión se mide con los elementos de `une` ordenados por su geometría a lo largo del eje
  (no por el orden escrito) y, entre dos seguidos, con la distancia mínima entre sus sólidos recortados por el cilindro
  del radio de la cabeza; un elemento sin material bajo la cabeza deja el hueco sin medir y lo dice (`hueco_sin_medir`).
- H10: pruebas que caen con los tres mutantes que la revisión dejó vivos (zonas).
- H11, H12: `actuador_cuerpo_en` sin `actuador`, y el mensaje de coherencia de una unión al actuador sin `fijacion`.
Cada recibo, validado contra contracts/."""

from __future__ import annotations

import copy
import math
import unittest

import cadquery as cq

from . import _comun as C
from .test_hueco_zonas import ZONA_D, caso_d, ficha_con_zonas, tipos, una


# ------------------------------------------------------------------------------------------------------------------
# H1: límites con un lado vacío
# ------------------------------------------------------------------------------------------------------------------
def caso_d_con(limites, poste_grados: float) -> tuple:
    """El caso D de test_hueco_zonas (zona en el módulo que gira, poste fijo) con otros límites y el poste a otro
    ángulo."""
    c, _, fichas, _ = caso_d()
    c = copy.deepcopy(c)
    c["juntas"][0]["limites_grados"] = list(limites)
    poste = C.caja(41, -0.5, -8, 43, 0.5, -2).rotate((0, 0, 0), (0, 0, 1), poste_grados)
    return c, {"piezas/poste.step": poste.val()}, fichas


class LimiteEnCero(C.ConCarpeta):
    def test_una_junta_que_solo_dobla_hacia_abajo_con_la_zona_libre_da_recibo(self):
        rec = self.encaja(*caso_d_con([-30, 0], 7.5))
        self.assertNotEqual(rec["veredicto"], "no_evaluable", rec["mensaje"])
        [z] = rec["datos"]["zonas"]
        self.assertFalse(z["invadida"])
        [b] = z["barrido"]
        self.assertEqual((b["libre_desde_grados"], b["libre_hasta_grados"]), (-30, 0))

    def test_una_junta_que_solo_dobla_hacia_abajo_y_choca_la_zona_al_girar(self):
        rec = self.encaja(*caso_d_con([-30, 0], -7.5))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "zona_invadida"), rec["mensaje"])
        [z] = rec["datos"]["zonas"]
        [b] = z["barrido"]
        self.assertEqual((b["primera_positiva"], b["primera_negativa"]), (None, -6))
        self.assertEqual((b["libre_desde_grados"], b["libre_hasta_grados"]), (-4.8, 0))

    def test_una_junta_que_solo_dobla_hacia_arriba_con_la_zona_libre_y_con_la_zona_invadida(self):
        rec = self.encaja(*caso_d_con([0, 30], -7.5), nombre="libre")
        [z] = rec["datos"]["zonas"]
        self.assertFalse(z["invadida"])
        self.assertEqual([(b["libre_desde_grados"], b["libre_hasta_grados"]) for b in z["barrido"]], [(0, 30)])
        rec = self.encaja(*caso_d_con([0, 30], 7.5), nombre="invadida")
        self.assertEqual(rec["codigo"], "zona_invadida", rec["mensaje"])
        [z] = rec["datos"]["zonas"]
        self.assertEqual([(b["libre_desde_grados"], b["libre_hasta_grados"]) for b in z["barrido"]], [(0, 4.8)])

    def test_una_junta_sin_recorrido_0_0_solo_mira_el_cero(self):
        rec = self.encaja(*caso_d_con([0, 0], 7.5))
        self.assertNotEqual(rec["veredicto"], "no_evaluable", rec["mensaje"])
        [z] = rec["datos"]["zonas"]
        self.assertFalse(z["invadida"])
        self.assertEqual([(b["libre_desde_grados"], b["libre_hasta_grados"]) for b in z["barrido"]], [(0, 0)])
        [b] = rec["datos"]["barrido"]
        self.assertEqual(b["angulos_mirados"], 1)


# ------------------------------------------------------------------------------------------------------------------
# H2, H3, H13: el hueco que cierra el tornillo
# ------------------------------------------------------------------------------------------------------------------
def _cil(p, d, r, largo):
    return cq.Workplane("XY").add(cq.Solid.makeCylinder(r, largo, cq.Vector(*p), cq.Vector(*d)))


def placa(z0, z1, p, eje, diametro):
    """Una placa de 20 × 20 de z0 a z1 con un agujero de `diametro` a lo largo de la recta (p, eje)."""
    q = [p[i] - 50 * eje[i] for i in range(3)]
    return C.caja(-10, -10, z0, 10, 10, z1).cut(_cil(q, eje, diametro / 2, 100))


def dos_inclinadas(hueco: float, grados: float = 0.0, extra_a=None) -> tuple:
    """B: z 0..3; A: z 3 + hueco .. 6 + hueco (paralelas). Un M2x12 con tuerca por (0, 0) inclinado `grados` alrededor
    de X, con la cabeza (Ø4) apoyada por su borde en la cara de arriba de A. El aire entre las dos caras es `hueco` en
    todas partes."""
    th = math.radians(grados)
    eje = (0.0, math.sin(th), -math.cos(th))
    p = (0.0, 0.0, 6 + hueco + 2.0 * math.sin(th))
    a = placa(3 + hueco, 6 + hueco, p, eje, C.AGUJERO)
    if extra_a is not None:
        a = a.union(extra_a)
    b = placa(0, 3, p, eje, C.AGUJERO)
    c = C.conjunto([C.pieza("b"), C.pieza("a", (0, 0, 3 + hueco))], base="b",
                   uniones=[C.tornillo("t1", ["a", "b"], "M2x12", list(p), eje=list(eje))],
                   montaje=[{"paso": "poner_a", "mueve": ["a"], "direccion": [0, 0, -1], "recorrido_mm": 10},
                            {"paso": "tornillo", "mueve": ["t1"], "direccion": list(eje), "recorrido_mm": 15}])
    return c, {"piezas/b.step": b.val(), "piezas/a.step": C.a_su_sistema(a, (0, 0, 3 + hueco))}


def cuatro(orden: list) -> tuple:
    """Cuatro placas de 3 mm, de abajo arriba b, m2, m1, a; 0,2 mm de aire entre m2 y m1 y 0,1 entre m1 y a; un M2x16
    con tuerca de arriba abajo con `une` en el orden dado."""
    zs = {"b": (0, 3), "m2": (3, 6), "m1": (6.2, 9.2), "a": (9.3, 12.3)}
    p, eje = (0, 0, 12.3), (0, 0, -1)
    piezas = [C.pieza(k, (0, 0, v[0])) for k, v in zs.items()]
    solidos = {f"piezas/{k}.step": C.a_su_sistema(placa(*v, p, eje, C.AGUJERO), (0, 0, v[0])) for k, v in zs.items()}
    c = C.conjunto(piezas, base="b", uniones=[C.tornillo("t1", orden, "M2x16", list(p))],
                   montaje=[*({"paso": f"poner_{k}", "mueve": [k], "direccion": [0, 0, -1], "recorrido_mm": 20}
                              for k in ("m2", "m1", "a")),
                            {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 20}])
    return c, solidos


def espaciador(agujero_m: float) -> tuple:
    """a (z 6,3..9,3), el espaciador m (z 3..6, agujero de Ø`agujero_m`) y b (z 0..3): 0,3 mm de aire entre a y m; un
    M2x14 con tuerca, une [a, m, b]."""
    p, eje = (0, 0, 9.3), (0, 0, -1)
    c = C.conjunto([C.pieza("b"), C.pieza("m", (0, 0, 3)), C.pieza("a", (0, 0, 6.3))], base="b",
                   uniones=[C.tornillo("t1", ["a", "m", "b"], "M2x14", list(p))],
                   montaje=[{"paso": "poner_m", "mueve": ["m"], "direccion": [0, 0, -1], "recorrido_mm": 20},
                            {"paso": "poner_a", "mueve": ["a"], "direccion": [0, 0, -1], "recorrido_mm": 20},
                            {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 20}])
    return c, {"piezas/b.step": placa(0, 3, p, eje, C.AGUJERO).val(),
               "piezas/m.step": C.a_su_sistema(placa(3, 6, p, eje, agujero_m), (0, 0, 3)),
               "piezas/a.step": C.a_su_sistema(placa(6.3, 9.3, p, eje, C.AGUJERO), (0, 0, 6.3))}


class HuecoPorGeometria(C.ConCarpeta):
    def test_h2_con_el_tornillo_inclinado_3_y_5_grados_el_hueco_sigue_siendo_el_aire_entre_las_caras(self):
        for grados in (0, 3, 5):
            with self.subTest(grados=grados):
                rec = self.encaja(*dos_inclinadas(0.25, grados), nombre=f"g{grados}")
                u = una(rec["datos"]["uniones"], union="t1")
                self.assertAlmostEqual(u["hueco_mm"], 0.25, places=4)
                self.assertEqual(u["huecos"], [{"entre": ["a", "b"], "hueco_mm": u["hueco_mm"]}])
                self.assertIn("union_con_hueco", tipos(rec))

    def test_h3_une_fuera_de_orden_da_el_mismo_hueco_que_en_orden(self):
        bien = una(self.encaja(*cuatro(["a", "m1", "m2", "b"]), nombre="bien")["datos"]["uniones"], union="t1")
        cambiado = una(self.encaja(*cuatro(["a", "m2", "m1", "b"]), nombre="cambiado")["datos"]["uniones"],
                       union="t1")
        self.assertAlmostEqual(bien["hueco_mm"], 0.3, places=6)
        self.assertAlmostEqual(cambiado["hueco_mm"], 0.3, places=6)
        # los huecos, en el orden de la geometría desde la cabeza, no en el escrito
        for u in (bien, cambiado):
            self.assertEqual([h["entre"] for h in u["huecos"]], [["a", "m1"], ["m1", "m2"], ["m2", "b"]])
            self.assertEqual([h["hueco_mm"] for h in u["huecos"]], [0.1, 0.2, 0])

    def test_h3_un_espaciador_sin_material_bajo_la_cabeza_deja_el_hueco_sin_medir_y_lo_dice(self):
        rec = self.encaja(*espaciador(5.0))
        self.assertNotEqual(rec["codigo"], "encaja", rec["mensaje"])
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertIsNone(u["hueco_mm"])
        self.assertEqual(u["hueco_sin_material"], ["m"])
        mirar = una(rec["datos"]["a_mirar"], tipo="hueco_sin_medir")
        self.assertEqual((mirar["union"], mirar["sin_material"]), ("t1", ["m"]))
        self.assertIn("m", mirar["texto"])
        self.assertIn("has not been measured", mirar["texto"])
        self.assertNotIn("union_con_hueco", tipos(rec))
        # con el agujero menor que la cabeza sí se mide: 0,3
        rec = self.encaja(*espaciador(C.AGUJERO), nombre="estrecho")
        u = una(rec["datos"]["uniones"], union="t1")
        self.assertAlmostEqual(u["hueco_mm"], 0.3, places=6)
        self.assertEqual(u["hueco_sin_material"], [])
        self.assertNotIn("hueco_sin_medir", tipos(rec))

    def test_lo_que_estaba_bien_sigue_igual_resaltes_y_umbral(self):
        # un resalte fuera del disco de la cabeza que toca la otra placa no quita el hueco bajo la cabeza
        rec = self.encaja(*dos_inclinadas(0.3, extra_a=C.caja(6, -2, 3.0, 8, 2, 3.3)), nombre="fuera")
        self.assertAlmostEqual(una(rec["datos"]["uniones"], union="t1")["hueco_mm"], 0.3, places=6)
        # un resalte anular dentro del disco que toca: contacto bajo la cabeza, 0
        anillo = C.cilindro(0, 0, 3.0, 3.3, 1.5).cut(C.cilindro(0, 0, 2.9, 3.4, 1.2))
        rec = self.encaja(*dos_inclinadas(0.3, extra_a=anillo), nombre="dentro")
        self.assertEqual(una(rec["datos"]["uniones"], union="t1")["hueco_mm"], 0)
        for h, mirar in ((0.049, False), (0.051, True)):
            rec = self.encaja(*dos_inclinadas(h), nombre=f"h{h}")
            self.assertAlmostEqual(una(rec["datos"]["uniones"], union="t1")["hueco_mm"], h, places=6)
            self.assertEqual("union_con_hueco" in tipos(rec), mirar, h)

    def test_h13_el_umbral_dice_lo_que_se_mide(self):
        rec = self.encaja(*C.dos_piezas())
        texto = rec["umbrales"]["hueco_union_max_mm"]["detalle_origen"]
        self.assertNotIn("ring", texto)
        for palabra in ("minimum distance", "cylinder", "radius of the head", "geometry"):
            self.assertIn(palabra, texto)


# ------------------------------------------------------------------------------------------------------------------
# H10: lo que dice contracts/README.md de las zonas, con una prueba que cae si deja de ser verdad
# ------------------------------------------------------------------------------------------------------------------
def bloque_con_tornillo(zona: dict) -> tuple:
    """Un bloque comprado (x, y −5..5; z −10..0) con la fijación f1 en (0, 0, 0) hacia −Z (6 mm de rosca) y la zona
    dada (de fuente); una placa de 3 mm encima (agujero de Ø2,4) y un M2x8 que la atraviesa y rosca en f1: su cabeza
    (Ø4, alto 1,6) va de z 3 a 4,6 y su vástago de z 3 a −5."""
    c = C.conjunto([C.pieza("placa")], base="bloque",
                   componentes=[{"id": "bloque", "ficha": "fichas/bloque.json",
                                 "colocacion": {"posicion_mm": [0, 0, 0]}}],
                   uniones=[C.tornillo("t1", ["placa", "bloque"], "M2x8", (0, 0, 3), fijacion="f1",
                                       rosca_en="plastico")],
                   montaje=[{"paso": "poner_placa", "mueve": ["placa"], "direccion": [0, 0, -1], "recorrido_mm": 10},
                            {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 15}])
    f = ficha_con_zonas(zona, fijaciones=[{"id": "f1", "posicion": (0, 0, 0), "profundidad": 6}], estado="fuente")
    placa_ = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO)
    return c, {"piezas/placa.step": placa_.val()}, {"fichas/bloque.json": f}


ZONA_DENTRO = {"id": "rosca", "tipo": "acceso", "parte": "cuerpo",
               "forma": {"tipo": "caja", "min": [-1.5, -1.5, -6], "max": [1.5, 1.5, -1]},
               "para": "el sitio de la rosca", "estado": "fuente", "fuente": "hoja"}
ZONA_CABEZA = {"id": "encima", "tipo": "acceso", "parte": "cuerpo",
               "forma": {"tipo": "caja", "min": [-3, -3, 3.5], "max": [3, 3, 6]},
               "para": "la llave", "estado": "fuente", "fuente": "hoja"}


def caso_d_obstaculo(con: str) -> tuple:
    """El caso D con el poste por debajo de la zona (no la toca: 1 mm de aire) y, en el camino de la zona hacia +7,5°,
    otro componente (`con` = "componente": un bloque de 2 × 1 × 6 de z −8 a −2) o la cabeza de un tornillo (`con` =
    "tornillo": una tapa sobre el poste y un M2x3 que rosca en él; su cabeza, de z −7 a −5,4, entra en la zona)."""
    c, _, fichas, _ = caso_d()
    c = copy.deepcopy(c)
    fichas = dict(fichas)
    a = 7.5
    centro = (42 * math.cos(math.radians(a)), 42 * math.sin(math.radians(a)))
    poste = C.caja(40, -2, -10, 44, 2, -8)
    solidos = {}
    if con == "componente":
        c["componentes"].append({"id": "tope", "ficha": "fichas/tope.json",
                                 "colocacion": {"posicion_mm": [*centro, 0], "giro": {"eje": [0, 0, 1], "grados": a}}})
        fichas["fichas/tope.json"] = C.ficha_bloque(caja_min=(-1, -0.5, -8), caja_max=(1, 0.5, -2), estado="fuente")
        c["montaje"].insert(0, {"paso": "poner_tope", "mueve": ["tope"], "direccion": [0, 0, -1], "recorrido_mm": 20})
    else:
        poste = C.con_agujeros(poste, [(42, 0)], 1.6)
        tapa = C.con_agujeros(C.caja(40, -2, -8, 44, 2, -7), [(42, 0)], C.AGUJERO)
        c["piezas"].append({"id": "tapa", "solido": "piezas/tapa.step",
                            "colocacion": {"posicion_mm": [0, 0, 0], "giro": {"eje": [0, 0, 1], "grados": a}}})
        solidos["piezas/tapa.step"] = tapa.val()
        c["uniones"] = [C.tornillo("t1", ["tapa", "poste"], "M2x3", (*centro, -7), rosca_en="plastico")]
        c["montaje"][:0] = [
            {"paso": "poner_tapa", "mueve": ["tapa"], "direccion": [0, 0, -1], "recorrido_mm": 5},
            {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 10}]
    c["piezas"][0]["colocacion"] = {"posicion_mm": [0, 0, 0], "giro": {"eje": [0, 0, 1], "grados": a}}
    solidos["piezas/poste.step"] = poste.val()
    return c, solidos, fichas


class ZonasComoDiceElContrato(C.ConCarpeta):
    def test_del_tornillo_que_rosca_en_el_componente_el_vastago_no_cuenta_contra_su_zona(self):
        rec = self.encaja(*bloque_con_tornillo(ZONA_DENTRO))
        [z] = rec["datos"]["zonas"]
        self.assertFalse(z["invadida"], z["invasiones"])
        self.assertNotEqual(rec["codigo"], "zona_invadida", rec["mensaje"])

    def test_la_cabeza_de_ese_mismo_tornillo_si_cuenta(self):
        rec = self.encaja(*bloque_con_tornillo(ZONA_CABEZA))
        self.assertEqual(rec["codigo"], "zona_invadida", rec["mensaje"])
        [z] = rec["datos"]["zonas"]
        [inv] = z["invasiones"]
        self.assertEqual((inv["cuerpo"], inv["donde"]), ("t1", "montado"))
        self.assertAlmostEqual(inv["volumen_mm3"], math.pi * 2 ** 2 * 1.1, places=2)     # Ø4, de z 3,5 a 4,6

    def test_una_zona_medida_invadida_tambien_es_falla(self):
        from .test_hueco_zonas import ZONA_C, caso_c
        zona = {**ZONA_C, "estado": "medido", "nota": "medida con calibre"}
        del zona["fuente"]
        c, solidos, _ = caso_c(7.5)
        rec = self.encaja(c, solidos, {"fichas/bloque.json": ficha_con_zonas(zona, estado="fuente")})
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", "zona_invadida"), rec["mensaje"])
        self.assertNotIn("zona_supuesta_invadida", tipos(rec))

    def test_al_girar_la_zona_la_invade_otro_componente(self):
        rec = self.encaja(*caso_d_obstaculo("componente"))
        self.assertEqual(rec["codigo"], "zona_invadida", rec["mensaje"])
        [z] = rec["datos"]["zonas"]
        self.assertEqual({(i["cuerpo"], i["donde"]) for i in z["invasiones"]}, {("tope.cuerpo", "barrido")})

    def test_al_girar_la_zona_la_invade_la_cabeza_de_un_tornillo(self):
        rec = self.encaja(*caso_d_obstaculo("tornillo"))
        self.assertEqual(rec["codigo"], "zona_invadida", rec["mensaje"])
        [z] = rec["datos"]["zonas"]
        self.assertEqual({(i["cuerpo"], i["donde"]) for i in z["invasiones"]}, {("t1", "barrido")})


# ------------------------------------------------------------------------------------------------------------------
# H11, H12: actuador_cuerpo_en
# ------------------------------------------------------------------------------------------------------------------
class CuerpoDelActuador(C.ConCarpeta):
    def test_h11_actuador_cuerpo_en_en_una_junta_sin_actuador_no_vale(self):
        c, solidos, fichas, _ = caso_d()
        c = copy.deepcopy(c)
        c["juntas"][0]["actuador_cuerpo_en"] = "hijo"
        self.assertEqual(["juntas/0: 'actuador' is a dependency of 'actuador_cuerpo_en'"],
                         C.errores_de_esquema(c, C.ESQUEMA_CONJUNTO))
        rec = self.encaja(c, solidos, fichas, validar=False)
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "conjunto_invalido"), rec["mensaje"])
        self.assertIn("joint giro", rec["mensaje"])
        self.assertIn("actuador_cuerpo_en", rec["mensaje"])
        self.assertIn("no actuador", rec["mensaje"])

    def pata(self, c: dict, nombre: str) -> dict:
        from test_parts import _pata_dos_servos as P2
        solidos = {P2.STEPS[k]: C.a_su_sistema(cq.Workplane("XY").add(P2.solido(k)), P2.colocacion(k)["posicion_mm"])
                   for k in P2.PIEZAS}
        return self.encaja(c, solidos, {P2.FICHA_SERVO: P2.ficha_servo()}, nombre=nombre)

    def test_h12_una_union_al_actuador_sin_fijacion_dice_que_se_toma_por_el_cuerpo_y_que_se_declare(self):
        from test_parts import _pata_dos_servos as P2
        c = P2.conjunto()
        for u in c["uniones"]:
            if u["id"] in ("cadera_a_1", "cadera_a_2"):
                del u["fijacion"]
        rec = self.pata(c, "sin_fijacion")
        self.assertEqual(rec["codigo"], "conjunto_invalido", rec["mensaje"])
        texto = rec["mensaje"]
        self.assertIn("connection cadera_a_1 joins cadera to the body of servo_cadera", texto)
        self.assertIn("a connection without `fijacion` is taken to be on the body", texto)
        self.assertIn("declare its `fijacion`", texto)
        self.assertNotIn("to of", texto)
        self.assertNotIn("it is `actuador_cuerpo_en: padre`", texto)          # cambiar el campo no lo arregla
        # y con el campo cambiado, tampoco propone volver al de antes: el bucle de la revisión
        c["juntas"][0]["actuador_cuerpo_en"] = "padre"
        rec = self.pata(c, "campo_cambiado")
        self.assertEqual(rec["codigo"], "conjunto_invalido", rec["mensaje"])
        self.assertNotIn("it is `actuador_cuerpo_en: hijo`", rec["mensaje"])
        self.assertIn("cadera_a_1", rec["mensaje"])


if __name__ == "__main__":
    unittest.main()
