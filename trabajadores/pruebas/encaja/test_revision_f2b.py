"""encaja 0.5.0 con piezas en STL (encargo F2b-A, arreglos de la revisión adversarial F2b-R).

- H3: un cuerpo de OCCT girado (no paralelo a z) que hace pareja con una malla se teselaba con aristas abiertas (los
  nodos de una arista compartida salen de cada cara con ~1e-17 mm de diferencia y se unían por igualdad exacta) y
  `MallaRota` tiraba la orden sin recibo. Ahora los nodos se unen a menos de Precision::Confusion() de OCCT y, si el
  motor de malla falla igual en cualquier sitio, la orden acaba en `malla_no_evaluable` (no evaluable) nombrando el
  cuerpo y el paso.
- H1 y H2: mallas que no son un sólido (huecos fuera o que se pisan, una cáscara que se corta a sí misma), rechazadas.
- H5: lo medido entre un cuerpo de OCCT teselado y una malla lleva la incertidumbre del teselado (D-076).
- H7: pruebas que matan los tres mutantes de la revisión (criba sin losa, rayos sin tope, teselado más grueso).
- H6 y H4: con una pieza en STL el recibo dice que mide la malla; una ranura en malla no es «no hay agujero».
- Memoria (camino 12): pasar del tope de memoria con mallas grandes da el recibo «memoria» del núcleo (con el binario).
Cada recibo, validado contra contratos/. Las piezas se hacen aquí (CadQuery y numpy): ninguna entra en el repo."""

from __future__ import annotations

import copy
import json
import math
import os
import re
import subprocess
import unittest
from unittest import mock

import numpy as np

from malla import _comun as MC

from . import _comun as C

FINA = (0.01, 0.1)                     # la tolerancia y el ángulo de serie de medir con que se tesela lo de OCCT


def una(lista: list, **claves) -> dict:
    [x] = [e for e in lista if all(e.get(k) == v for k, v in claves.items())]
    return x


def tipos(rec: dict) -> list:
    return [x["tipo"] for x in rec["datos"]["a_mirar"]]


def rotacion(eje, grados: float) -> np.ndarray:
    eje = np.asarray(eje, dtype=float) / np.linalg.norm(eje)
    k = np.array([[0, -eje[2], eje[1]], [eje[2], 0, -eje[0]], [-eje[1], eje[0], 0]])
    a = math.radians(grados)
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k


def girar(c: dict, eje, grados: float) -> dict:
    """El conjunto entero girado alrededor del origen: colocaciones, tornillos y montaje."""
    r = rotacion(eje, grados)
    c = copy.deepcopy(c)
    for p in c["piezas"]:
        pos = r @ np.asarray(p["colocacion"]["posicion_mm"], dtype=float)
        p["colocacion"] = {"posicion_mm": [float(x) for x in pos], "giro": {"eje": list(eje), "grados": grados}}
    for u in c.get("uniones", []):
        u["posicion_mm"] = [float(x) for x in r @ np.asarray(u["posicion_mm"], dtype=float)]
        u["eje"] = [float(x) for x in r @ np.asarray(u["eje"], dtype=float)]
    for p in c.get("montaje", []):
        p["direccion"] = [float(x) for x in r @ np.asarray(p["direccion"], dtype=float)]
    return c


def dos_placas(stl=(), eje=None, grados: float = 0.0) -> tuple:
    """dos_piezas (dos placas de 20 × 20 × 3 con su Ø2,4 y un M2x8 con tuerca), girado `grados` alrededor de `eje`,
    con las placas de `stl` en STL (la malla de OCCT a 0,01 mm / 0,1 rad, el «fino» de F2a) y las demás en STEP."""
    c, solidos = C.dos_piezas()
    if eje is not None:
        c = girar(c, eje, grados)
    out = {}
    for p in c["piezas"]:
        p["solido"] = f"piezas/{p['id']}.{'stl' if p['id'] in stl else 'step'}"
        out[p["solido"]] = solidos[f"piezas/{p['id']}.step"]
    return c, out


def firma(rec: dict) -> dict:
    """Lo que tiene que salir igual en STEP, en STL y mezclado: veredicto, código, choques, a mirar, montaje y cada
    unión (los números aparte, en numeros)."""
    d = rec["datos"]
    return {"veredicto": rec["veredicto"], "codigo": rec["codigo"],
            "choques": [(x["a"], x["b"], x["donde"]) for x in d["choques"]], "a_mirar": tipos(rec),
            "montaje": [(p["paso"], p["libre"]) for p in d["montaje"]],
            "holguras": [(h["nombre"], h["cumple"]) for h in d["holguras"]],
            "uniones": [(u["union"], u["alineada"], u["sujeta"], u["largo"]["cabe"],
                         [(h["pieza"], h["pasa"], h["por_dentro"], h["abierto"]) for h in u["agujeros"]])
                        for u in d["uniones"]]}


def numeros(rec: dict) -> dict:
    d = rec["datos"]
    [u] = d["uniones"]
    out = {"hueco_mm": u["hueco_mm"], "atraviesa_mm": u["largo"]["atraviesa_mm"],
           "cabeza_a_la_pieza_mm": u["cabeza"]["a_la_pieza_mm"]}
    for h in u["agujeros"]:
        out[f"agujero_{h['pieza']}_mm"] = h["agujero_d_mm"]
        out[f"comun_{h['pieza']}_mm3"] = h["volumen_comun_mm3"]
    for h in d["holguras"]:
        out[f"holgura_{h['nombre']}_mm"] = h["medida_mm"]
    for p in d["montaje"]:
        out[f"aire_{p['paso']}_mm"] = p["aire_min_mm"]
    return out


# ------------------------------------------------------------------------------------------------------------------
# H3: el teselado de un cuerpo de OCCT girado cierra; y la caída sin recibo
# ------------------------------------------------------------------------------------------------------------------
class TeseladoGirado(unittest.TestCase):
    def test_una_pieza_con_caras_curvas_y_agujeros_girada_tesela_cerrada_en_24_orientaciones(self):
        # lo que tesela el motor de malla: el cuerpo de OCCT y sus trozos recortados en el marco de un tornillo
        # (geometria.solidos_en_eje: un booleano con la forma ya girada, cuyos nodos salen en coordenadas giradas)
        from talos_trabajadores.comun import malla as M
        from talos_trabajadores.encaja import geometria as G
        from talos_trabajadores.encaja.malla import Base, Mixto

        pieza = (C.caja(-10, -6, 0, 10, 6, 6).edges("|Z").fillet(2.0).faces(">Z").edges().fillet(1.0)
                 .cut(C.cilindro(4, 0, -10, 10, 1.2)).cut(C.cilindro(-4, 0, 2, 10, 1.5))
                 .union(C.cilindro(0, 3, 6, 9, 1.8)).val().wrapped)
        azar = np.random.default_rng(20261202)
        cerrados = 0
        for k in range(24):
            eje = azar.normal(size=3)
            eje /= np.linalg.norm(eje)
            punto = azar.uniform((-3, -2, 1), (3, 2, 5))
            with self.subTest(orientacion=k, eje=eje.round(3).tolist()):
                local = G.mover(pieza, G.marco(punto, eje))
                trozos = [s for _, s in G.solidos_en_eje(local, 3.0, -30.0, 30.0)]
                self.assertTrue(trozos)
                for s in [local, *trozos]:
                    v, f, _ = Mixto(*FINA)._teselar(s)
                    M.validar(v, f)                        # cerrada y orientada, o Parada con dónde está abierta
                    Base(v, f).manifold                    # y manifold3d la acepta
                    cerrados += 1
        self.assertGreaterEqual(cerrados, 48)


class GiradoTresFormas(C.ConCarpeta):
    """El caso de la revisión: dos_piezas girado entero, en STEP, en STL y mezclado (arriba en STL, abajo en STEP)."""

    def tres(self, eje, grados) -> dict:
        out = {}
        for forma, stl in (("step", ()), ("stl", ("arriba", "abajo")), ("mezcla", ("arriba",))):
            out[forma] = self.encaja(*dos_placas(stl, eje, grados), nombre=f"{forma}")
        return out

    def comprobar(self, eje, grados):
        recs = self.tres(eje, grados)
        step = recs["step"]
        self.assertEqual((step["veredicto"], step["codigo"]), ("pasa", "encaja"), step["mensaje"])
        for forma in ("stl", "mezcla"):
            with self.subTest(forma=forma):
                rec = recs[forma]
                self.assertEqual(firma(rec), firma(step), rec["mensaje"])
                # tolerancia declarada: lo de OCCT que hace pareja con una malla, a 0,01 mm; y las placas en STL son
                # la malla de OCCT del mismo sólido a 0,01 mm: dos mallas a 0,01 cada una, 0,02 entre las dos
                for clave, x in numeros(step).items():
                    y = numeros(rec)[clave]
                    if x is None or y is None:
                        self.assertEqual(x, y, clave)
                    elif clave.startswith("comun"):
                        self.assertAlmostEqual(y, x, delta=0.01, msg=clave)
                    else:
                        self.assertAlmostEqual(y, x, delta=2 * FINA[0], msg=clave)

    def test_girado_37_grados_alrededor_de_1_2_3_da_el_mismo_recibo_en_step_en_stl_y_mezclado(self):
        self.comprobar((1, 2, 3), 37.0)

    def test_girado_30_grados_alrededor_de_x_da_el_mismo_recibo_en_step_en_stl_y_mezclado(self):
        self.comprobar((1, 0, 0), 30.0)


# Cada punto de entrada al motor de malla, con un conjunto que pasa por él: (paso que nombra el recibo, función de
# operacion.py, conjunto)
def con_junta() -> tuple:
    """Un brazo en STL que gira contra un pilar en STEP y choca hacia los 40°."""
    from malla import _comun as MC

    cx, cy = 20 * math.cos(math.radians(45)), 20 * math.sin(math.radians(45))
    c = C.conjunto([C.pieza("pilar", solido="piezas/pilar.step"), C.pieza("brazo", solido="piezas/brazo.stl")],
                   base="pilar",
                   juntas=[{"id": "giro", "tipo": "giro", "padre": "pilar", "hijo": "brazo",
                            "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}, "limites_grados": [0, 90]}],
                   montaje=[{"paso": "poner_brazo", "mueve": ["brazo"], "direccion": [0, 0, -1],
                             "recorrido_mm": 10}])
    return c, {"piezas/pilar.step": C.cilindro(cx, cy, -1, 3, 1.0).val(),
               "piezas/brazo.stl": MC.caja(0, -1, 0, 30, 1, 2)}


def placas_sueltas() -> tuple:
    """Las dos placas de dos_piezas, arriba en STL, sin tornillo ni holgura: dos grupos que se tocan (a mirar)."""
    c, solidos = dos_placas(("arriba",))
    c.update(uniones=[], holguras=[], montaje=c["montaje"][:1])
    return c, solidos


def rodilla_en_stl() -> tuple:
    """La rodilla mínima con el muslo y la tibia en STL (las zonas de cable del servo frente a la tibia)."""
    from .test_malla import malla_de

    c = C.rodilla()
    for p in c["piezas"]:
        p["solido"] = f"piezas/{p['id']}.stl"
    return c, {"piezas/muslo.stl": malla_de(C.muslo(), C.posicion_de(c, "muslo")),
               "piezas/tibia.stl": malla_de(C.tibia(), C.posicion_de(c, "tibia"))}, {C.FICHA_XL330_RUTA: C.FICHA_XL330}


PUNTOS_DE_ENTRADA = {
    "_montado": ("the collisions as assembled", lambda: dos_placas(("arriba",))),
    "_uniones": ("the screw connections", lambda: dos_placas(("arriba",))),
    "_barrido": ("the sweep of the joints", con_junta),
    "_holguras": ("the clearances", lambda: dos_placas(("arriba",))),
    "_zonas": ("the zones of the datasheets", rodilla_en_stl),
    "_montaje": ("the assembly step by step", lambda: dos_placas(("arriba",))),
    "_a_mirar": ("what is left to review", placas_sueltas),
}


class MotorQueFalla(C.ConCarpeta):
    def test_si_el_motor_de_malla_falla_en_cualquier_paso_la_orden_acaba_en_malla_no_evaluable_y_nombra_cuerpo_y_paso(
            self):
        # un doble: el motor de malla (cada malla que se pide y cada Manifold de una malla) lanza MallaRota mientras
        # corre ese paso, y solo ese
        from talos_trabajadores.encaja import malla as EM
        from talos_trabajadores.encaja import operacion as O

        for funcion, (paso, conjunto) in PUNTOS_DE_ENTRADA.items():
            with self.subTest(paso=funcion):
                real = getattr(O, funcion)
                llamadas = []

                def doble(*a, **k):
                    llamadas.append(1)
                    raise EM.MallaRota("manifold3d does not accept it as a closed solid (NotManifold)")

                def envuelta(*a, _real=real, **k):
                    with mock.patch.object(EM.Mixto, "malla", side_effect=doble), \
                            mock.patch.object(EM.Malla, "manifold", side_effect=doble):
                        return _real(*a, **k)
                with mock.patch.object(O, funcion, envuelta):
                    rec = self.encaja(*conjunto(), nombre=funcion)
                self.assertTrue(llamadas, f"{funcion} no llamó al motor de malla con este conjunto")
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["completo"]),
                                 ("no_evaluable", "malla_no_evaluable", False), rec["mensaje"])
                self.assertIn(paso, rec["mensaje"])
                self.assertIn("NotManifold", rec["mensaje"])
                nombres = {p["pieza"] for p in rec["datos"]["motor_de_malla"]["piezas"]} | {"pilar", "abajo", "t1"}
                self.assertTrue(any(n in rec["mensaje"] for n in nombres), rec["mensaje"])
                self.assertIn(paso, " ".join(rec["alcance"]["no_cubre"]))

    def test_una_excepcion_cualquiera_del_motor_de_malla_tambien_acaba_en_recibo(self):
        from talos_trabajadores.encaja import malla as EM

        with mock.patch.object(EM, "volumen_comun", side_effect=ValueError("algo raro dentro de manifold3d")):
            rec = self.encaja(*dos_placas(("arriba",)))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("no_evaluable", "malla_no_evaluable"), rec["mensaje"])
        self.assertIn("ValueError: algo raro dentro de manifold3d", rec["mensaje"])
        self.assertIn("arriba", rec["mensaje"])

    def test_el_proceso_del_trabajador_con_el_caso_girado_escribe_su_recibo_y_sale_con_0(self):
        import json
        import subprocess
        import sys

        c, solidos = dos_placas(("arriba",), (1, 2, 3), 37.0)
        entradas = self.escribir(c, solidos)
        base, salida = self.t / "cli" / "entradas", self.t / "cli" / "salida"
        base.mkdir(parents=True)
        pet = self.t / "cli" / "peticion.json"
        pet.write_text(json.dumps(C.montar(self.lanzar, base, entradas), ensure_ascii=False), encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "talos_trabajadores.encaja", str(pet), str(salida)], cwd=base,
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        rec = json.loads((salida / "recibo.json").read_text(encoding="utf-8"))
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("pasa", "encaja"), rec["mensaje"])


# ------------------------------------------------------------------------------------------------------------------
# H1 y H2: mallas que no son un sólido (huecos fuera o que se pisan, una cáscara que se corta a sí misma)
# ------------------------------------------------------------------------------------------------------------------
class MallasQueNoSonSolidos(C.ConCarpeta):
    def test_las_cuatro_mallas_de_la_revision_como_pieza_del_conjunto_dan_solido_ilegible_y_dicen_donde(self):
        # antes manifold3d las aceptaba: con la del hueco enorme, distancia 0 a una caja a 40 mm; con la estrella,
        # volúmenes comunes de 24 mm³ (son 12) y 69,06 (son 50,52)
        from malla import _comun as MC

        for nombre, ((v, f), motivo, _) in MC.mallas_de_la_revision().items():
            with self.subTest(malla=nombre):
                c, solidos = dos_placas(("arriba",))
                solidos["piezas/arriba.stl"] = (v, f)
                rec = self.encaja(c, solidos, nombre=nombre)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_ilegible"), rec["mensaje"])
                self.assertIn("piezas/arriba.stl", rec["mensaje"])
                self.assertIn(motivo, rec["mensaje"])

    def test_las_mallas_de_la_segunda_revision_como_pieza_del_conjunto_dan_solido_ilegible(self):
        # revisión F2b-R2, R1: se cruzan solo entre triángulos con un vértice en común y se aceptaban
        for nombre, ((v, f), motivo, antes) in MC.mallas_de_la_revision2().items():
            with self.subTest(malla=nombre, antes=antes):
                c, solidos = dos_placas(("arriba",))
                solidos["piezas/arriba.stl"] = (v, f)
                rec = self.encaja(c, solidos, nombre=nombre)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_ilegible"), rec["mensaje"])
                self.assertIn("piezas/arriba.stl", rec["mensaje"])
                self.assertIn(motivo, rec["mensaje"])


# ------------------------------------------------------------------------------------------------------------------
# H5: lo medido con un cuerpo de OCCT teselado lleva la incertidumbre del teselado, y el veredicto la cuenta
# ------------------------------------------------------------------------------------------------------------------
R_PASADOR = 10.0


def pasador(radio: float = R_PASADOR):
    """Un pasador de 30 mm tumbado (eje x), con el centro de su círculo en el origen de su sistema."""
    import cadquery as cq

    return cq.Workplane("YZ").circle(radio).extrude(30)


def pasador_sobre_placa(hueco: float, placa: str = "stl", pasa: str = "step", minimo: float | None = None,
                        grados: float = 0.0, direccion=(0, 0, -1)) -> tuple:
    """El caso de la revisión (sonda 14b): el pasador tumbado a `hueco` mm de la cara de arriba de una placa de
    40 × 40 × 5 (negativo: se mete), girado `grados` sobre su eje; `placa` y `pasa` (el pasador), «stl» o «step»; con
    `minimo`, la holgura «pasador_placa»; un paso de montaje que pone el pasador en `direccion`."""
    from malla import _comun as MC

    c = C.conjunto([C.pieza("placa", solido=f"piezas/placa.{placa}"),
                    {"id": "pasador", "solido": f"piezas/pasador.{pasa}",
                     "colocacion": {"posicion_mm": [5, 20, 5 + hueco + R_PASADOR],
                                    "giro": {"eje": [1, 0, 0], "grados": grados}}}],
                   base="placa",
                   montaje=[{"paso": "poner_pasador", "mueve": ["pasador"], "direccion": list(direccion),
                             "recorrido_mm": 20}])
    if minimo is not None:
        c["holguras"] = [{"nombre": "pasador_placa", "entre": ["pasador", "placa"], "minimo_mm": minimo,
                          "origen": "propuesta"}]
    caja = MC.caja(0, 0, 0, 40, 40, 5) if placa == "stl" else C.caja(0, 0, 0, 40, 40, 5).val()
    return c, {f"piezas/placa.{placa}": caja, f"piezas/pasador.{pasa}": pasador().val()}


def subido(c: dict, cuanto: float, piezas=("arriba",), uniones=("t1",)) -> dict:
    """El conjunto con esas piezas y uniones subidas `cuanto` mm en z."""
    c = copy.deepcopy(c)
    for p in c["piezas"]:
        if p["id"] in piezas:
            p["colocacion"]["posicion_mm"][2] += cuanto
    for u in c["uniones"]:
        if u["id"] in uniones:
            u["posicion_mm"][2] += cuanto
    return c


class IncertidumbreDelTeselado(C.ConCarpeta):
    """Revisión F2b-R, H5: con un cuerpo de OCCT teselado frente a una malla, la medida se aparta de la exacta como
    mucho la tolerancia del teselado (0,01 mm; las caras planas salen exactas): de más con lo convexo (la malla de OCCT
    va inscrita), de menos con lo cóncavo (un agujero teselado es más estrecho). El veredicto la cuenta: «cumple» o
    «choque» solo si lo es con la medida movida esa incertidumbre hacia el otro lado; si no, a mirar."""

    def test_un_cilindro_teselado_frente_a_un_plano_mide_de_mas_hasta_la_tolerancia_y_nunca_de_menos(self):
        from malla import _comun as MC
        from talos_trabajadores.comun.ficha import colocar
        from talos_trabajadores.encaja.malla import Base, Malla, Mixto, distancia_mallas

        placa = Malla(Base(*MC.caja(-5, -20, 0, 40, 20, 5)))
        for radio in (2.5, 10.0):
            mx = Mixto(*FINA)
            forma = pasador(radio).val().wrapped
            desvios = []
            for grados in np.arange(0.0, 12.0, 0.25):        # más que un lado del polígono (≤ 0,1 rad = 5,7°)
                f = colocar(forma, {"posicion_mm": [0, 0, 5 + 0.2 + radio],
                                    "giro": {"eje": [1, 0, 0], "grados": float(grados)}})
                self.assertEqual(mx.incertidumbre(f, placa), FINA[0])
                desvios.append(distancia_mallas(mx.malla(f), placa) - 0.2)
            with self.subTest(radio=radio):
                self.assertGreaterEqual(min(desvios), -1e-9)          # inscrita: nunca de menos
                self.assertLessEqual(max(desvios), FINA[0])           # y de más, como mucho la tolerancia
                # de más de verdad: la flecha de un lado de ~0,05 rad es R·(1 − cos 0,025) = 0,0008 mm con R 2,5
                self.assertGreater(max(desvios), 3e-4)

    def test_un_agujero_teselado_frente_a_una_punta_mide_de_menos_hasta_la_tolerancia_y_nunca_de_mas(self):
        from malla import _comun as MC
        from talos_trabajadores.encaja.malla import Base, Malla, Mixto, distancia_mallas

        mx = Mixto(*FINA)
        placa = C.caja(-10, -10, 0, 10, 10, 6).cut(C.cilindro(0, 0, -1, 7, 5.0)).val().wrapped
        octaedro = (np.array([(0.5, 0, 0), (-0.5, 0, 0), (0, 0.3, 0), (0, -0.3, 0), (0, 0, 0.3), (0, 0, -0.3)])
                    + (4.3, 0, 3), np.array([(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5),
                                              (3, 1, 5), (0, 3, 5)]))
        desvios = []
        for grados in np.arange(0.0, 12.0, 0.25):
            punta = Malla(Base(*MC.mover(*octaedro, (0, 0, 0), (0, 0, 1), float(grados))))  # su punta a 4,8 del eje
            self.assertEqual(mx.incertidumbre(placa, punta), FINA[0])
            desvios.append(distancia_mallas(mx.malla(placa), punta) - 0.2)
        self.assertLessEqual(max(desvios), 1e-9)                      # el agujero teselado, más estrecho: de menos
        self.assertGreaterEqual(min(desvios), -FINA[0])
        self.assertLess(min(desvios), -3e-4)                          # flecha con R 5: ~0,0016 mm

    def test_la_malla_de_occt_no_se_aparta_de_la_forma_mas_que_la_tolerancia_que_dice_el_recibo(self):
        # el desvío de verdad, medido aquí: 15 puntos de cada uno de 400 triángulos de caras curvas proyectados sobre
        # la superficie exacta. BRepMesh solo a 0,01 deja la esfera a 0,016 y el cono a 0,023 (lo mide OCCT, y aquí
        # sale de más de 0,01): _teselar los refina hasta quedar dentro
        import cadquery as cq
        from OCP.BRep import BRep_Tool
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        from OCP.GeomAbs import GeomAbs_Plane
        from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
        from OCP.gp import gp_Pnt
        from OCP.TopAbs import TopAbs_FACE
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS
        from talos_trabajadores.encaja.malla import Mixto

        def curvas(forma):
            out, e = [], TopExp_Explorer(forma, TopAbs_FACE)
            while e.More():
                cara = TopoDS.Face_s(e.Current())
                if BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane:
                    out.append(BRep_Tool.Surface_s(cara))
                e.Next()
            return out

        def desvio(v, f, sup) -> float:
            tri = v[f]
            tri = tri[np.random.default_rng(20261202).choice(len(tri), min(400, len(tri)), replace=False)]
            puntos = [t[0] + a / 4 * (t[1] - t[0]) + b / 4 * (t[2] - t[0]) for t in tri
                      for a in range(5) for b in range(5 - a)]
            return max(min(GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), s).LowerDistance() for s in sup) for p in puntos)

        formas = {"cilindro R10": pasador(10.0).val().wrapped, "cilindro R2,5": pasador(2.5).val().wrapped,
                  "cono": cq.Solid.makeCone(8, 2, 12).wrapped, "esfera": cq.Workplane().sphere(6).val().wrapped,
                  "toro": cq.Solid.makeTorus(10, 3).wrapped,
                  "b-spline": cq.Workplane("XY").ellipse(8, 4).workplane(offset=10).circle(5).loft().val().wrapped}
        for nombre, forma in formas.items():
            with self.subTest(forma=nombre):
                v, f, curva = Mixto(*FINA)._teselar(forma)
                self.assertLessEqual(desvio(v, f[curva], curvas(forma)), FINA[0])
        # sin refinar, la esfera se aparta más (por eso _teselar refina)
        copia = BRepBuilderAPI_Copy(formas["esfera"], True, False).Shape()
        BRepMesh_IncrementalMesh(copia, *FINA[:1], False, FINA[1], False)
        e = TopExp_Explorer(copia, TopAbs_FACE)
        self.assertGreater(BRep_Tool.Triangulation_s(TopoDS.Face_s(e.Current()), e.Current().Location()).Deflection(),
                           FINA[0])

    def test_una_caja_de_occt_se_tesela_exacta_y_no_lleva_incertidumbre(self):
        from malla import _comun as MC
        from talos_trabajadores.encaja.malla import Base, Malla, Mixto

        mx = Mixto(*FINA)
        placa = Malla(Base(*MC.caja(0, 0, 0, 40, 40, 5)))
        caja = C.caja(10, 10, 4, 20, 20, 9).val().wrapped               # se mete 1 mm en la placa
        self.assertEqual(mx.incertidumbre(caja, placa), 0.0)
        v, lo, hi = mx.comun_acotado(caja, placa)
        self.assertAlmostEqual(v, 100.0, places=6)
        self.assertEqual((lo, hi), (v, v))

    def test_el_volumen_comun_de_verdad_queda_entre_las_cotas_del_motor_de_malla(self):
        from malla import _comun as MC
        from talos_trabajadores.comun.ficha import colocar
        from talos_trabajadores.encaja import geometria as G
        from talos_trabajadores.encaja.malla import Base, Malla, Mixto

        mx = Mixto(*FINA)
        placa_step = C.caja(-5, -20, 0, 40, 20, 5).val().wrapped
        placa = Malla(Base(*MC.caja(-5, -20, 0, 40, 20, 5)))
        forma = pasador().val().wrapped
        clases = set()
        for se_mete in (-0.2, 0.0, 0.002, 0.004, 0.02, 0.5):
            for grados in (0.0, 1.3, 2.6):
                f = colocar(forma, {"posicion_mm": [0, 0, 5 - se_mete + R_PASADOR],
                                    "giro": {"eje": [1, 0, 0], "grados": grados}})
                exacto = G.comun(f, placa_step)
                v, lo, hi = mx.comun_acotado(f, placa)
                with self.subTest(se_mete=se_mete, grados=grados, exacto=exacto, cotas=(lo, v, hi)):
                    self.assertLessEqual(lo, v)
                    self.assertLessEqual(v, hi)
                    self.assertLessEqual(lo, exacto + 1e-9)
                    self.assertGreaterEqual(hi, exacto - 1e-9)
                clases.add("choque" if lo > 0.01 else "nada" if hi <= 0.01 else "sin_decidir")
        self.assertEqual(clases, {"choque", "nada", "sin_decidir"})

    def test_con_una_esfera_cuya_malla_se_aparta_casi_la_tolerancia_el_volumen_de_verdad_queda_entre_las_cotas(self):
        # revisión F2b-R2, m12: la malla de una esfera R20 se aparta 0,0097 (medido: el centro y los medios de los
        # lados de cada triángulo frente al radio), casi la tolerancia; con la banda de medio lado r/2, en este giro la
        # verdad (OCCT, exacto en una esfera) se sale de la cota de arriba en las cuatro hondas
        import cadquery as cq
        from malla import _comun as MC
        from talos_trabajadores.comun.ficha import colocar
        from talos_trabajadores.encaja import geometria as G
        from talos_trabajadores.encaja.malla import Base, Malla, Mixto

        mx = Mixto(*FINA)
        placa_step = C.caja(-40, -40, -10, 40, 40, 0).val().wrapped
        placa = Malla(Base(*MC.caja(-40, -40, -10, 40, 40, 0)))
        esfera = colocar(cq.Solid.makeSphere(20).wrapped,
                         {"posicion_mm": [0, 0, 0], "giro": {"eje": [0.0148, 0.943, 0.3325], "grados": 113.0}})
        for se_mete in (0.002, 0.005, 0.01, 0.05):
            f = colocar(esfera, {"posicion_mm": [0, 0, 20 - se_mete]})
            exacto = G.comun(f, placa_step)
            v, lo, hi = mx.comun_acotado(f, placa)
            with self.subTest(se_mete=se_mete, exacto=exacto, cotas=(lo, v, hi)):
                self.assertGreater(exacto, 0)
                self.assertLessEqual(lo, exacto + 1e-9)
                self.assertGreaterEqual(hi, exacto - 1e-9)

    def test_las_cotas_con_la_banda_hecha_junto_a_lo_que_hace_falta_son_las_de_la_banda_entera(self):
        # revisión F2b-R2, R2: la banda se hace solo con los triángulos que tocan lo común y la otra pieza (Base.banda)
        from malla import _comun as MC
        from talos_trabajadores.comun.ficha import colocar
        from talos_trabajadores.encaja.malla import Base, Malla, Mixto, _banda, _relativa

        mx = Mixto(*FINA)
        forma = pasador().val().wrapped
        for x0, se_mete in ((2, 0.004), (2, 0.5), (12, 0.004), (12, 0.5), (24, 3.0)):
            placa = Malla(Base(*MC.caja(x0, -3, 0, x0 + 4, 3, 5)))        # tapa solo un trozo del pasador
            f = colocar(forma, {"posicion_mm": [0, 0, 5 - se_mete + R_PASADOR],
                                "giro": {"eje": [1, 0, 0], "grados": 1.3}})
            v, lo, hi = mx.comun_acotado(f, placa)
            t = mx.malla(f)
            entera = _banda(t.base, FINA[0], np.flatnonzero(t.base.curvas))
            o = placa.base.manifold.transform(_relativa(placa, t)[:3, :4])
            lo_entera, hi_entera = (float((o ^ x).volume()) for x in (t.base.manifold - entera,
                                                                       t.base.manifold + entera))
            with self.subTest(x0=x0, se_mete=se_mete, cotas=(lo, v, hi), enteras=(lo_entera, hi_entera)):
                self.assertGreater(v, 0)
                self.assertAlmostEqual(lo, max(0.0, min(lo_entera, v)), delta=1e-6 * max(1.0, v))
                self.assertAlmostEqual(hi, max(hi_entera, v), delta=1e-6 * max(1.0, v))
                self.assertLess(lo, hi)

    def test_la_holgura_de_la_revision_a_0_200_con_minimo_0_202_en_las_tres_formas(self):
        # todo STEP: mide 0,2 exactos y falla; placa en STL y pasador en STEP (teselado): antes medía 0,203108 y
        # cumplía; ahora 0,203108 ± 0,01 no decide frente a 0,202 → a mirar; todo STL: la malla es la pieza (lo que se
        # fabrica), sin incertidumbre del teselado: decide su propia medida
        from talos_trabajadores.puerta.comun import _fmt as _num

        recs = {forma: self.encaja(*pasador_sobre_placa(0.2, placa, pasa, minimo=0.202), nombre=forma)
                for forma, placa, pasa in (("step", "step", "step"), ("mezcla", "stl", "step"),
                                           ("stl", "stl", "stl"))}
        [h] = recs["step"]["datos"]["holguras"]
        self.assertEqual((recs["step"]["codigo"], h["medida_mm"], h["incertidumbre_mm"], h["cumple"]),
                         ("holgura_insuficiente", 0.2, 0.0, False))
        rec = recs["mezcla"]
        [h] = rec["datos"]["holguras"]
        self.assertEqual((rec["veredicto"], rec["codigo"]), ("a_mirar", "encaja_con_a_mirar"), rec["mensaje"])
        self.assertEqual((h["incertidumbre_mm"], h["cumple"]), (FINA[0], None))
        self.assertGreater(h["medida_mm"], 0.202)                    # lo que la malla teselada mide de más
        x = una(rec["datos"]["a_mirar"], tipo="holgura_sin_decidir")
        self.assertEqual((x["nombre"], x["medida_mm"], x["incertidumbre_mm"], x["minimo_mm"]),
                         ("pasador_placa", h["medida_mm"], FINA[0], 0.202))
        self.assertIn("it cannot be decided", x["texto"])
        self.assertIn(f"{_num(round(0.202 - (h['medida_mm'] - FINA[0]), 6))} mm more are needed", x["texto"])
        rec = recs["stl"]
        [h] = rec["datos"]["holguras"]
        self.assertEqual(h["incertidumbre_mm"], 0.0)
        self.assertEqual(h["cumple"], h["medida_mm"] >= 0.202)
        self.assertNotIn("holgura_sin_decidir", tipos(rec))

    def test_un_minimo_de_cero_se_cumple_aunque_la_medida_lleve_incertidumbre(self):
        rec = self.encaja(*pasador_sobre_placa(0.0, minimo=0.0))
        [h] = rec["datos"]["holguras"]
        self.assertEqual((h["incertidumbre_mm"], h["cumple"]), (FINA[0], True))

    def test_un_choque_que_la_malla_teselada_no_ve_queda_a_mirar_y_no_pasa_por_bueno(self):
        # se mete 0,003 mm: el pasador de verdad tiene ~0,029 mm³ en común con la placa (choque), pero su malla
        # (girada 0°, una cara abajo a 0,0031 del círculo) no la toca: antes, ni choque ni nada
        recs = {forma: self.encaja(*pasador_sobre_placa(-0.003, placa, "step"), nombre=forma)
                for forma, placa in (("step", "step"), ("mezcla", "stl"))}
        self.assertEqual(recs["step"]["codigo"], "choque_montado")
        rec = recs["mezcla"]
        self.assertEqual(rec["datos"]["choques"], [])
        x = una(rec["datos"]["a_mirar"], tipo="volumen_sin_decidir", donde="montado")
        self.assertEqual((x["a"], x["b"]), ("placa", "pasador"))
        lo, hi = x["volumen_entre_mm3"]
        self.assertLessEqual(lo, 0.01)
        self.assertGreater(hi, recs["step"]["datos"]["choques"][0]["volumen_mm3"])
        self.assertIn("it cannot be decided", x["texto"])

    def test_un_choque_hondo_con_malla_teselada_sigue_siendo_choque_y_lleva_sus_cotas(self):
        rec = self.encaja(*pasador_sobre_placa(-0.5))
        self.assertEqual(rec["codigo"], "choque_montado", rec["mensaje"])
        [ch] = [x for x in rec["datos"]["choques"] if x["donde"] == "montado"]
        lo, hi = ch["volumen_entre_mm3"]
        self.assertGreater(lo, 0.01)
        self.assertLessEqual(lo, ch["volumen_mm3"])
        self.assertLessEqual(ch["volumen_mm3"], hi)

    def test_una_caja_de_step_apoyada_en_una_malla_no_deja_nada_sin_decidir(self):
        from malla import _comun as MC

        c = C.conjunto([C.pieza("placa", solido="piezas/placa.stl"), C.pieza("caja", (10, 10, 5))], base="placa",
                       montaje=[{"paso": "poner_caja", "mueve": ["caja"], "direccion": [0, 0, -1],
                                 "recorrido_mm": 10}])
        rec = self.encaja(c, {"piezas/placa.stl": MC.caja(0, 0, 0, 40, 40, 5),
                              "piezas/caja.step": C.caja(0, 0, 0, 10, 10, 10).val()})
        self.assertFalse({"volumen_sin_decidir", "holgura_sin_decidir"} & set(tipos(rec)), tipos(rec))
        self.assertEqual([p["libre"] for p in rec["datos"]["montaje"]], [True])

    def test_un_par_a_menos_de_0_2_que_la_malla_teselada_pone_a_mas_queda_a_mirar(self):
        # a 0,198 de verdad (menos de 0,2: par cercano); la malla del pasador, a 0,2011: antes no quedaba a mirar
        for forma, placa in (("step", "step"), ("mezcla", "stl")):
            with self.subTest(forma=forma):
                rec = self.encaja(*pasador_sobre_placa(0.198, placa, "step"), nombre=forma)
                x = una(rec["datos"]["a_mirar"], tipo="par_cercano_sin_holgura")
                self.assertEqual(x["incertidumbre_mm"], 0.0 if forma == "step" else FINA[0])
                if forma == "mezcla":
                    self.assertGreater(x["distancia_mm"], 0.2)
                    self.assertIn("it may be", x["texto"])

    def test_un_hueco_de_union_cerca_del_tope_con_malla_teselada_queda_a_mirar(self):
        # las placas a 0,045 (el tope es 0,05): en STEP y en STL, medido exacto, no queda a mirar; mezclado, el trozo
        # de la de abajo bajo la cabeza tiene un lado curvo (el cilindro de la cabeza) y lleva ± 0,01: puede pasar
        for forma, stl in (("step", ()), ("stl", ("arriba", "abajo")), ("mezcla", ("arriba",))):
            with self.subTest(forma=forma):
                c, solidos = dos_placas(stl)
                rec = self.encaja(subido(c, 0.045), solidos, nombre=forma)
                [u] = rec["datos"]["uniones"]
                self.assertAlmostEqual(u["hueco_mm"], 0.045, delta=1e-6)
                if forma == "mezcla":
                    self.assertEqual(u["hueco_incertidumbre_mm"], FINA[0])
                    x = una(rec["datos"]["a_mirar"], tipo="union_con_hueco")
                    self.assertEqual(x["incertidumbre_mm"], FINA[0])
                    self.assertIn("it may be", x["texto"])
                else:
                    self.assertEqual(u["hueco_incertidumbre_mm"], 0.0)
                    self.assertNotIn("union_con_hueco", tipos(rec))

    def test_una_cabeza_cerca_del_tope_de_asiento_con_malla_teselada_queda_a_mirar(self):
        # la cabeza a 0,045 de la placa de arriba (el tope es 0,05): en STEP sujeta; con la de arriba en STL, la
        # cabeza (de OCCT, con su lado curvo) se tesela y lleva ± 0,01: ni sujeta ni no sujeta, a mirar; a 0,07,
        # no sujeta en las dos
        for forma, stl in (("step", ()), ("mezcla", ("arriba",))):
            c, solidos = dos_placas(stl)
            with self.subTest(forma=forma, a=0.045):
                rec = self.encaja(subido(c, 0.045, piezas=()), solidos, nombre=f"{forma}_045")
                [u] = rec["datos"]["uniones"]
                if forma == "step":
                    self.assertIs(u["sujeta"], True)
                    self.assertNotIn("asiento_sin_decidir", tipos(rec))
                else:
                    self.assertIsNone(u["sujeta"])
                    self.assertEqual(u["cabeza"]["a_la_pieza_incertidumbre_mm"], FINA[0])
                    x = una(rec["datos"]["a_mirar"], tipo="asiento_sin_decidir")
                    self.assertIn("it cannot be decided", x["texto"])
                    self.assertNotEqual(rec["codigo"], "tornillo_no_sujeta")
            with self.subTest(forma=forma, a=0.07):
                rec = self.encaja(subido(c, 0.07, piezas=()), solidos, nombre=f"{forma}_07")
                self.assertEqual(rec["codigo"], "tornillo_no_sujeta", rec["mensaje"])

    def test_al_girar_un_choque_sin_decidir_corta_el_tramo_libre_y_queda_a_mirar(self):
        # un brazo gira hasta quedar tangente a un pilar redondo en STEP justo en su límite (39,26°): exacto, libre
        # hasta el límite; con el brazo en STL el pilar se tesela y a ese ángulo no se puede decidir si lo pisa
        from malla import _comun as MC

        limite = round(45 - math.degrees(math.asin(2 / 20)), 6)
        cx, cy = 20 * math.cos(math.radians(45)), 20 * math.sin(math.radians(45))
        for forma, brazo in (("step", "step"), ("mezcla", "stl")):
            with self.subTest(forma=forma):
                c = C.conjunto([C.pieza("pilar"), C.pieza("brazo", solido=f"piezas/brazo.{brazo}")], base="pilar",
                               juntas=[{"id": "giro", "tipo": "giro", "padre": "pilar", "hijo": "brazo",
                                        "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]},
                                        "limites_grados": [0, limite]}],
                               montaje=[{"paso": "poner_brazo", "mueve": ["brazo"], "direccion": [0, 0, -1],
                                         "recorrido_mm": 30}])
                solidos = {"piezas/pilar.step": C.cilindro(cx, cy, -1, 21, 1.0).val(),
                           f"piezas/brazo.{brazo}": (MC.caja(0, -1, 0, 30, 1, 20) if brazo == "stl"
                                                     else C.caja(0, -1, 0, 30, 1, 20).val())}
                rec = self.encaja(c, solidos, nombre=forma)
                [b] = rec["datos"]["barrido"]
                self.assertEqual(rec["datos"]["choques"], [])
                if forma == "step":
                    self.assertEqual(b["libre_hasta_grados"], limite)
                    self.assertNotIn("volumen_sin_decidir", tipos(rec))
                else:
                    self.assertLess(b["libre_hasta_grados"], limite)
                    x = una(rec["datos"]["a_mirar"], tipo="volumen_sin_decidir", donde="barrido")
                    self.assertEqual((x["junta"], x["angulo"]), ("giro", limite))

    def test_un_paso_de_montaje_con_un_choque_sin_decidir_no_se_da_por_libre(self):
        # el pasador, tangente a la placa, se pone deslizando en x: en cada tramo puede pisarla o no
        for forma, placa in (("step", "step"), ("mezcla", "stl")):
            with self.subTest(forma=forma):
                rec = self.encaja(*pasador_sobre_placa(0.0, placa, "step", direccion=(1, 0, 0)), nombre=forma)
                [p] = rec["datos"]["montaje"]
                if forma == "step":
                    self.assertIs(p["libre"], True)
                else:
                    self.assertIsNone(p["libre"])
                    una(rec["datos"]["a_mirar"], tipo="volumen_sin_decidir", donde="montaje")
                    self.assertNotEqual(rec["codigo"], "no_se_puede_montar")


# ------------------------------------------------------------------------------------------------------------------
# Revisión F2b-R2, R2: la medida de OCCT (Deflection) que no baja al refinar no es el desvío de la malla
# ------------------------------------------------------------------------------------------------------------------
def semielipsoide(a: float, b: float, c: float):
    """La semiesfera de CadQuery (z de 0 a 1) escalada con BRepBuilderAPI_GTransform a semiejes a × b × c: su cara
    curva sale B-spline con polos, y en ella la Deflection de OCCT se queda clavada al refinar."""
    import cadquery as cq
    from OCP.BRepBuilderAPI import BRepBuilderAPI_GTransform
    from OCP.gp import gp_GTrsf, gp_Mat, gp_XYZ

    escala = gp_GTrsf(gp_Mat(a, 0, 0, 0, b, 0, 0, 0, c), gp_XYZ(0, 0, 0))
    return cq.Shape.cast(BRepBuilderAPI_GTransform(cq.Solid.makeSphere(1.0).wrapped, escala, True).Shape())


def desvio_de_verdad(v, f, forma) -> float:
    """Lo más que se apartan de las caras curvas de `forma` 15 puntos de cada uno de 400 triángulos de (v, f) al azar
    (proyección sobre la superficie entera, GeomAPI_ProjectPointOnSurf: la medida de la prueba de H5)."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    sup, e = [], TopExp_Explorer(forma, TopAbs_FACE)
    while e.More():
        cara = TopoDS.Face_s(e.Current())
        if BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane:
            sup.append(BRep_Tool.Surface_s(cara))
        e.Next()
    tri = v[f]
    tri = tri[np.random.default_rng(20261203).choice(len(tri), min(400, len(tri)), replace=False)]
    puntos = [t[0] + a / 4 * (t[1] - t[0]) + b / 4 * (t[2] - t[0]) for t in tri for a in range(5) for b in range(5 - a)]
    return max(min(GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), s).LowerDistance() for s in sup) for p in puntos)


def bola_sobre_placa(semiejes: tuple) -> tuple:
    """La sonda p13 de la revisión: el semielipsoide en STEP con su base plana a 1 + semieje z mm sobre una placa de
    200 × 200 × 5 en STL, una holgura de mínimo 0,5 y un paso de montaje en z."""
    from malla import _comun as MC

    a, b, c = semiejes
    conj = C.conjunto([C.pieza("placa", solido="piezas/placa.stl"),
                       {"id": "bola", "solido": "piezas/bola.step", "colocacion": {"posicion_mm": [0, 0, 6 + c]}}],
                      base="placa",
                      montaje=[{"paso": "poner", "mueve": ["bola"], "direccion": [0, 0, 1], "recorrido_mm": 30}])
    conj["holguras"] = [{"nombre": "bola_placa", "entre": ["bola", "placa"], "minimo_mm": 0.5, "origen": "propuesta"}]
    return conj, {"piezas/placa.stl": MC.caja(-100, -100, 0, 100, 100, 5), "piezas/bola.step": semielipsoide(a, b, c)}


class DesvioQueOcctNoDa(C.ConCarpeta):
    """Un semielipsoide B-spline de 60 × 20 × 10 junto a una malla daba `malla_no_evaluable` («tras 4 refinados, una
    cara curva se aparta 0,0158 mm») porque la medida de OCCT no baja al refinar, y su malla se aparta menos de la
    mitad de la tolerancia. Ahora, si no baja un 25 % entre dos teselados, se mide por muestreo y vale si lo medido
    queda en la mitad de la tolerancia o menos."""

    def test_el_semielipsoide_grande_se_mide_por_muestreo_y_su_malla_queda_dentro(self):
        from talos_trabajadores.encaja.malla import Mixto

        forma = semielipsoide(60, 20, 10).wrapped
        muestreo = []
        v, f, curva = Mixto(*FINA)._teselar(forma, muestreo)
        [m] = muestreo
        self.assertEqual(m["paso_mm"], 0.0025)                # 0,0253 → 0,0158 baja; 0,0158 → 0,0158, no
        self.assertGreater(m["desvio_occt_mm"], 0.015)
        self.assertLessEqual(m["desvio_medido_mm"], FINA[0] / 2)
        self.assertGreater(m["puntos"], 10000)
        self.assertLessEqual(desvio_de_verdad(v, f[curva], forma), FINA[0] / 2)

    def test_la_esfera_el_cono_y_el_semielipsoide_pequeno_refinan_como_antes_sin_muestreo(self):
        import cadquery as cq
        from talos_trabajadores.encaja.malla import Mixto

        for nombre, forma in (("esfera", cq.Workplane().sphere(6).val()), ("cono", cq.Solid.makeCone(8, 2, 12)),
                              ("semielipsoide 6 × 2 × 1", semielipsoide(6, 2, 1))):
            with self.subTest(forma=nombre):
                muestreo = []
                Mixto(*FINA)._teselar(forma.wrapped, muestreo)
                self.assertEqual(muestreo, [])

    def test_si_lo_medido_pasa_de_la_mitad_de_la_tolerancia_no_vale_y_el_motivo_lo_dice(self):
        # con tolerancia 0,005, el mismo semielipsoide se queda clavado a un paso de 0,0025 y su malla se aparta
        # ~0,0039 (medido): más que la mitad (0,0025) y menos que la tolerancia. Mata «aceptar sin medir» y «margen 1»
        from talos_trabajadores.encaja.malla import MallaRota, Mixto

        with self.assertRaises(MallaRota) as cm:
            Mixto(0.005, FINA[1])._teselar(semielipsoide(60, 20, 10).wrapped, [])
        motivo = cm.exception.motivo
        self.assertRegex(motivo, "^OCCT does not tessellate it to within 0.005 mm of its shape: with a step of 0.0025 "
                                 "mm its measure \(Deflection\) stays at 0.0158 mm when refining and, measured by "
                                 "sampling \(\d+ points of the mesh projected onto its curved faces\), the mesh is "
                                 "0.00\d+ mm off at one point, more than half the tolerance$")
        medido = float(re.search("the mesh is ([0-9.]+) mm off", motivo).group(1))
        self.assertGreater(medido, 0.0025)
        self.assertLessEqual(medido, 0.005)

    def test_la_orden_entera_mide_la_holgura_y_el_recibo_dice_que_el_desvio_es_de_un_muestreo(self):
        for semiejes, holgura, muestreado in (((60, 20, 10), 11.0, True), ((6, 2, 1), 2.0, False)):
            with self.subTest(semiejes=semiejes):
                rec = self.encaja(*bola_sobre_placa(semiejes), nombre=f"bola_{semiejes[0]}")
                self.assertNotEqual(rec["codigo"], "malla_no_evaluable", rec["mensaje"])
                [h] = rec["datos"]["holguras"]
                self.assertEqual((h["medida_mm"], h["incertidumbre_mm"], h["cumple"]), (holgura, FINA[0], True))
                muestreos = rec["datos"]["motor_de_malla"]["desvio_por_muestreo"]
                linea = [x for x in rec["alcance"]["no_cubre"] if "sampling, which is not a bound" in x]
                if muestreado:
                    [m] = muestreos
                    self.assertEqual(m["cuerpo"], "bola")
                    self.assertLessEqual(m["desvio_medido_mm"], FINA[0] / 2)
                    self.assertEqual(len(linea), 1)
                    self.assertIn("mesh of bola", linea[0])
                else:
                    self.assertEqual((muestreos, linea), ([], []))


# ------------------------------------------------------------------------------------------------------------------
# H7: lo que las pruebas de malla no veían (tres mutantes de la revisión vivían con todas en verde; el del teselado
# grueso lo mata test_la_malla_de_occt_no_se_aparta_de_la_forma_mas_que_la_tolerancia_que_dice_el_recibo, arriba)
# ------------------------------------------------------------------------------------------------------------------
def brazo_que_gira_hacia_un_pilar(forma: str) -> tuple:
    """Un brazo alto (30 × 2 × 20) que gira de 0 a 33° alrededor de z hacia un pilar bajo (R1, 2 de alto) a 20 mm del
    eje y a 40°, con una holgura de 0,5 entre los dos que solo se incumple al girar: a 33° la cara del brazo queda a
    20·sen 7° − 1 del centro del pilar, a 20·sen 7° − 2 = 0,437387 de su pared; montado (a 0°), a 10,856. En STL, el
    pilar es un prisma de 256 lados inscrito en el círculo."""
    cx, cy = 20 * math.cos(math.radians(40)), 20 * math.sin(math.radians(40))
    solidos = ({"piezas/brazo.stl": MC.caja(0, -1, 0, 30, 1, 20),
                "piezas/pilar.stl": MC.cilindro_z(cx, cy, 0, 2, 1.0, lados=256)} if forma == "stl" else
               {"piezas/brazo.step": C.caja(0, -1, 0, 30, 1, 20).val(),
                "piezas/pilar.step": C.cilindro(cx, cy, 0, 2, 1.0).val()})
    c = C.conjunto([C.pieza("pilar", solido=f"piezas/pilar.{forma}"), C.pieza("brazo", solido=f"piezas/brazo.{forma}")],
                   base="pilar",
                   juntas=[{"id": "giro", "tipo": "giro", "padre": "pilar", "hijo": "brazo",
                            "eje": {"punto_mm": [0, 0, 0], "direccion": [0, 0, 1]}, "limites_grados": [0, 33]}],
                   holguras=[{"nombre": "brazo_pilar", "entre": ["brazo", "pilar"], "minimo_mm": 0.5,
                              "origen": "propuesta"}],
                   montaje=[{"paso": "poner_brazo", "mueve": ["brazo"], "direccion": [0, 0, -1], "recorrido_mm": 25}])
    return c, solidos


class LoQueLasPruebasDeMallaNoVeian(C.ConCarpeta):
    def test_una_holgura_que_solo_se_incumple_al_girar_falla_tambien_con_las_dos_piezas_en_stl(self):
        # mutante m21 de la revisión (Mixto.en_losa → []): la criba de la holgura no veía el brazo y daba «cumple,
        # 10,856». El prisma de 256 lados queda dentro del círculo hasta R·(1 − cos(π/256)) = 7,5e-5 mm: la holgura
        # en STL queda entre la exacta y la exacta más eso (y el redondeo del recibo, 5e-7)
        exacta = 20 * math.sin(math.radians(7)) - 2
        for forma in ("step", "stl"):
            with self.subTest(forma=forma):
                rec = self.encaja(*brazo_que_gira_hacia_un_pilar(forma), nombre=forma)
                [h] = rec["datos"]["holguras"]
                self.assertEqual((rec["codigo"], h["cumple"], h["angulo"]), ("holgura_insuficiente", False, 33.0),
                                 rec["mensaje"])
                self.assertGreaterEqual(h["medida_mm"], exacta - 1e-6)
                self.assertLessEqual(h["medida_mm"], exacta + (1 - math.cos(math.pi / 256)) + 1e-6)
                self.assertAlmostEqual(h["montado_mm"], 10.855752, delta=1e-4)

    def test_un_tornillo_por_una_ranura_abierta_a_un_borde_cercano_queda_a_mirar_tambien_en_stl(self):
        # mutante m7 (Mixto.rayos sin el tope s ≤ 1 del lado del triángulo): el rayo que sale por la boca de la ranura
        # chocaba con la prolongación de un lado y la ranura parecía cerrada: «pasa», agujero Ø2,4. Aquí la boca queda
        # a 5 mm del eje, dentro de lo que se mira alrededor del tornillo
        arriba = C.caja(-10, -10, 0, 5, 10, 3).cut(C.caja(0, -1.2, -1, 20, 1.2, 10)).cut(C.cilindro(0, 0, -1, 10, 1.2))
        abajo = C.con_agujeros(C.caja(-10, -10, 0, 10, 10, 3), [(0, 0)], C.AGUJERO)
        for forma in ("step", "stl"):
            with self.subTest(forma=forma):
                c, _ = C.dos_piezas()
                for p in c["piezas"]:
                    p["solido"] = f"piezas/{p['id']}.{forma}"
                rec = self.encaja(c, {f"piezas/abajo.{forma}": abajo.val(), f"piezas/arriba.{forma}": arriba.val()},
                                  nombre=forma)
                [u] = rec["datos"]["uniones"]
                h = una(u["agujeros"], pieza="arriba")
                self.assertEqual((h["abierto"], h["agujero_d_mm"], h["ancho_mm"]), (True, None, 2.4), h)
                self.assertEqual(rec["codigo"], "encaja_con_a_mirar", rec["mensaje"])
                una(rec["datos"]["a_mirar"], tipo="agujero_abierto", union="t1", pieza="arriba")


# ------------------------------------------------------------------------------------------------------------------
# H6 y H4: lo que el recibo con mallas dice de ellas (la malla es la pieza; una abertura que no es redonda)
# ------------------------------------------------------------------------------------------------------------------
def ranura_con_el_tornillo_desplazado(forma: str, redondo_al_lado: bool = False) -> tuple:
    """dos_piezas con la placa de arriba con una ranura de 2,4 × 5 a lo largo de x en vez de su agujero y el tornillo
    desplazado 0,3 mm a lo ancho: su vástago (R1) llega a 1,3 del centro y la pared de la ranura está a 1,2, así que la
    pisa (y el agujero de abajo, Ø2,4 en el centro, también). `forma`: step, stl (las dos) o mezcla (arriba en STL).
    `redondo_al_lado`: con un agujero redondo de Ø2,4 en (0, 4), sin tocar la ranura y a 3,7 de la recta del tornillo
    (sonda p17 de la revisión F2b-R2)."""
    import cadquery as cq
    ranura = cq.Workplane("XY").slot2D(5.0, C.AGUJERO).extrude(20).translate((0, 0, -10))
    arriba = C.caja(-10, -10, 0, 10, 10, 3).cut(ranura)
    if redondo_al_lado:
        arriba = arriba.cut(cq.Workplane("XY").circle(C.AGUJERO / 2).extrude(20).translate((0, 4, -10)))
    c, solidos = C.dos_piezas()
    c["uniones"][0]["posicion_mm"] = [0, 0.3, 6]
    stl = {"step": (), "stl": ("abajo", "arriba"), "mezcla": ("arriba",)}[forma]
    out = {}
    for p in c["piezas"]:
        p["solido"] = f"piezas/{p['id']}.{'stl' if p['id'] in stl else 'step'}"
        out[p["solido"]] = arriba.val() if p["id"] == "arriba" else solidos["piezas/abajo.step"]
    return c, out


class LoQueElReciboDiceDeLaMalla(C.ConCarpeta):
    def test_con_una_pieza_en_stl_el_recibo_dice_que_mide_la_malla_y_no_la_pieza_que_representa(self):
        con = self.encaja(*dos_placas(stl=("arriba",)), nombre="malla")
        [linea] = [x for x in con["alcance"]["no_cubre"] if "chord error" in x]
        self.assertIn("is not known", linea)
        self.assertIn("the measurements are those of the mesh", linea)
        sin = self.encaja(*dos_placas(), nombre="step")
        self.assertFalse([x for x in sin["alcance"]["no_cubre"] if "chord error" in x])

    def test_un_tornillo_que_pisa_una_ranura_en_stl_no_dice_que_no_hay_agujero(self):
        # en STEP, OCCT ajusta la circunferencia de un arco de la ranura y da su desvío; en malla, la ranura no es una
        # circunferencia y no se mide su desvío: que lo diga, con el mismo código, y que no niegue la abertura
        step = self.encaja(*ranura_con_el_tornillo_desplazado("step"), nombre="step")
        self.assertEqual(step["codigo"], "union_desalineada", step["mensaje"])
        for forma in ("stl", "mezcla"):
            with self.subTest(forma=forma):
                rec = self.encaja(*ranura_con_el_tornillo_desplazado(forma), nombre=forma)
                self.assertEqual(rec["codigo"], step["codigo"], rec["mensaje"])
                self.assertNotIn("there is no hole", rec["mensaje"])
                self.assertIn("the opening of arriba it goes through is not a round hole", rec["mensaje"])
                h = una(una(rec["datos"]["uniones"], union="t1")["agujeros"], pieza="arriba")
                self.assertEqual((h["pasa"], h["desvio_mm"], h["abertura_no_redonda"]), (False, None, True), h)

    def test_con_un_agujero_redondo_al_lado_de_la_ranura_se_dice_la_ranura_y_no_el_desvio_del_vecino(self):
        # revisión F2b-R2, R4 (sonda p17): con el agujero redondo a 3,7 de la recta, a menos de 3·d, el recibo daba su
        # desvío («3,7 mm de desvío del centro del agujero de arriba») y la ranura por la que pasa el tornillo no salía
        for forma in ("stl", "mezcla"):
            with self.subTest(forma=forma):
                rec = self.encaja(*ranura_con_el_tornillo_desplazado(forma, redondo_al_lado=True), nombre=forma)
                self.assertEqual(rec["codigo"], "union_desalineada", rec["mensaje"])
                self.assertNotIn("3.7", rec["mensaje"])
                self.assertIn("the opening of arriba it goes through is not a round hole", rec["mensaje"])
                h = una(una(rec["datos"]["uniones"], union="t1")["agujeros"], pieza="arriba")
                self.assertEqual((h["pasa"], h["desvio_mm"], h["diametro_mm"], h["abertura_no_redonda"]),
                                 (False, None, None, True), h)

    def test_un_tornillo_tapado_en_stl_sigue_diciendo_que_no_hay_agujero(self):
        # el contorno de fuera de la placa tampoco es redondo, pero no es una abertura: no cuenta
        c, solidos = dos_placas(stl=("arriba", "abajo"))
        solidos["piezas/arriba.stl"] = C.caja(-10, -10, 0, 10, 10, 3).val()
        rec = self.encaja(c, solidos, nombre="tapado")
        self.assertEqual(rec["codigo"], "union_desalineada", rec["mensaje"])
        self.assertIn("there is no hole in arriba for it to go through", rec["mensaje"])
        h = una(una(rec["datos"]["uniones"], union="t1")["agujeros"], pieza="arriba")
        self.assertNotIn("abertura_no_redonda", h)


# ------------------------------------------------------------------------------------------------------------------
# Memoria (camino 12 de la revisión): con mallas grandes, pasar del tope de memoria da el recibo «memoria» del núcleo
# ------------------------------------------------------------------------------------------------------------------
TOPE_PRUEBA_MB = 1000              # el tope de encaja en el fichero de ejecutores de la prueba (el de serie: 2560)


class MemoriaPorElNucleo(C.ConCarpeta):
    def test_dos_mallas_que_piden_mas_memoria_que_el_tope_acaban_en_el_recibo_memoria_y_no_en_una_caida(self):
        # Dos esferas de 1.310.720 triángulos (icosfera de 8 subdivisiones) a 0,2 mm: el trabajador sin núcleo llega a
        # 1,41 GB de RSS máx. (/usr/bin/time -v, 2-12-2026) y da montaje_sin_declarar; con piezas pequeñas ronda
        # 0,6 GB (dos de 81.920 triángulos: 0,58 GB). Con el tope de serie le pasa lo mismo a seis carcasas del pie
        # F1b (fuera del repo: informe del encargo F2b-A)
        from se_imprime.test_ejecutor import EJEMPLO, SIN_BINARIO, SIN_TOPE, bin_del_entorno, binario

        if binario() is None:
            self.skipTest(SIN_BINARIO)
        base, estado = self.t / "nucleo", self.t / "estado"
        (base / "piezas").mkdir(parents=True)
        estado.mkdir()
        ejecutores = json.loads(EJEMPLO.read_text(encoding="utf-8"))
        ejecutores["ordenes"]["encaja"]["memoria_max_mb"] = TOPE_PRUEBA_MB
        (self.t / "ejecutores.json").write_text(json.dumps(ejecutores), encoding="utf-8")
        piezas = []
        for i in range(2):
            (base / "piezas" / f"e{i}.stl").write_bytes(MC.stl_binario(*MC.esfera((20.2 * i, 0, 0), 10.0, 8)))
            piezas.append(C.pieza(f"e{i}", solido=f"piezas/e{i}.stl"))
        (base / "conjunto.json").write_text(json.dumps(C.conjunto(piezas, base="e0")), encoding="utf-8")
        (base / "argumentos.json").write_text(json.dumps({"conjunto": "conjunto.json",
                                                          "solidos": [p["solido"] for p in piezas]}), encoding="utf-8")
        env = {**os.environ, "TALOS_ESTADO": str(estado), "TALOS_EJECUTORES": str(self.t / "ejecutores.json"),
               "PATH": bin_del_entorno() + os.pathsep + os.environ.get("PATH", "")}
        r = subprocess.run([str(binario()), "encaja", "argumentos.json", "--hasta-acabar"], cwd=base, env=env,
                           capture_output=True, text=True, timeout=600)
        rec = json.loads(r.stdout)
        if rec.get("codigo") == "tope_no_disponible":
            self.skipTest(SIN_TOPE)
        self.assertEqual((r.returncode, rec["veredicto"], rec["codigo"], rec["completo"]),
                         (2, "no_evaluable", "memoria", False), r.stdout[:2000])
        self.assertIn(f"{TOPE_PRUEBA_MB} MiB", rec["mensaje"])
        esquema = json.loads((C.CONTRATOS / "recibo.schema.json").read_text(encoding="utf-8"))
        self.assertEqual([], C.errores_de_esquema(rec, esquema))


if __name__ == "__main__":
    unittest.main()
