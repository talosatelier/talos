"""`exportar --formato usd --entrenable FICHERO`: `entrenable.json`, contra el USD de al lado y contra MuJoCo; lo que se dice cuando a la
persona le falta algo por declarar; y su juez, con el fichero roto de una en una."""

from __future__ import annotations

import copy
import json
import math
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from pxr import UsdGeom, UsdPhysics, Vt

from generar._comun import huella

from talos_trabajadores.comun.demostracion import Fallo, PeticionMala
from talos_trabajadores.exportar import __main__ as X
from talos_trabajadores.exportar import entrenable, juez_entrenable
from talos_trabajadores.generar.proyecto import Carpeta

from ._comun import R, bipedo, declaracion, girar
from .test_libre import ConLibre
from .test_usd import abrir

ID = "conjunto_entrenable"
FICHERO = "para_entrenar.json"
CON = {"entrenable": FICHERO}


def con(cambiar=None, conjunto=None) -> dict:
    """El bípedo, con su declaración pasada por `cambiar` y su conjunto por `conjunto`."""
    d = declaracion()
    if cambiar is not None:
        cambiar(d)
    return {**bipedo(conjunto), FICHERO: R.texto_json(d)}


def postura(**grados):
    return lambda d: [j.update(postura_grados=grados.get(j["id"], 0)) for j in d["juntas"]]


def tobillos_en(yi, yd):
    """El mismo robot: el punto de un eje puede ser cualquiera de su recta, y los de los tobillos van a lo largo de Y."""
    def cambiar(c):
        for j in c["juntas"]:
            j["eje"]["punto_mm"][1] = {"tobillo_i": yi, "tobillo_d": yd}.get(j["id"], j["eje"]["punto_mm"][1])
    return cambiar


def cambiar_pies(d):
    d["pies"] = {"izq": d["pies"]["der"], "der": d["pies"]["izq"]}


class ConEntrenable(ConLibre):
    def entrenar(self, f: dict | None):
        u = self.exportar_libre(f, CON, ID)
        u.para = json.loads((u.carpeta / "entrenable.json").read_text(encoding="utf-8"))
        return u


class Contrato(ConEntrenable):
    def test_dice_lo_que_hay_en_el_usd(self):
        e = self.exportar(con())
        u = self.entrenar(None)
        x, robot = u.para, u.etapa.GetDefaultPrim()
        self.assertEqual({"formato", "usd", "masa_kg", "base", "juntas", "pies", "alimentacion", "origen"}, set(x))
        self.assertEqual(("robot_entrenable/1", "robot.usdc"), (x["formato"], x["usd"]))
        self.assertAlmostEqual(e.modelo.body_mass.sum(), x["masa_kg"], delta=1e-9)
        base = robot.GetPrimAtPath(x["base"]["cuerpo"])
        self.assertEqual("torso", base.GetDisplayName())
        self.assertTrue(base.HasAPI(UsdPhysics.ArticulationRootAPI))
        self.assertIs(True, x["base"]["libre"])
        self.assertEqual({"izq": "pie_i", "der": "pie_d"}, x["pies"])
        self.assertEqual(["cadera_i", "tobillo_i", "cadera_d", "tobillo_d"], [j["nombre"] for j in x["juntas"]])
        for j, suya in zip(x["juntas"], declaracion()["juntas"], strict=True):
            en_usd = u.juntas[j["nombre"]]
            self.assertEqual(en_usd.primPath, robot.GetPath().AppendPath(j["prim"]))
            np.testing.assert_allclose(j["limite_rad"], e.modelo.joint(j["nombre"]).range, atol=1e-12)
            np.testing.assert_allclose(np.degrees(j["limite_rad"]), [en_usd.limit.lower, en_usd.limit.upper], atol=1e-5)
            self.assertEqual((suya["grupo"], 0.0, "servo de prueba"), (j["grupo"], j["postura_rad"], j["motor"]))
        self.assertEqual(5.0, x["alimentacion"]["nominal_V"])
        self.assertIn(FICHERO, x["origen"]["supuestos"][0])
        self.assertEqual(FICHERO, u.json["entrenable"]["ruta"])
        self.assertIn("entrenable.json", [f["ruta"] for f in u.json["ficheros"]])
        self.como_en_mujoco(u, e, "torso")

    def test_la_altura_deja_los_pies_en_el_suelo(self):
        """De pie sin doblar nada, el suelo es el z = 0 del conjunto y la altura, la del centro de masas del torso. Con las dos caderas
        abiertas, la da MuJoCo."""
        e = self.exportar(con())
        u = self.entrenar(None)
        self.assertAlmostEqual(e.modelo.body("torso").ipos[2], u.para["base"]["altura_inicial_m"], delta=1e-9)
        # el eje de una pata va al revés que en la otra: su padre es el pie, y no el torso
        for grados in (dict(tobillo_i=10, tobillo_d=-10), dict(cadera_i=-12, cadera_d=-12, tobillo_i=5, tobillo_d=-5)):
            with self.subTest(grados):
                self.poner({FICHERO: R.texto_json({**declaracion(), "juntas": [{**j, "postura_grados": grados.get(j["id"], 0)}
                                                                              for j in declaracion()["juntas"]]})})
                d = e.datos(**grados)
                puntos = np.concatenate([e.puntos(e.modelo.geom(g).name, d) for g in range(e.modelo.ngeom) if e.modelo.geom_contype[g]])
                torso = d.body("torso")
                m, o = torso.xmat.reshape(3, 3), torso.xpos + torso.xmat.reshape(3, 3) @ e.modelo.body("torso").ipos
                bajo = ((puntos / 1000 - o) @ m)[:, 2].min()        # visto desde el torso, que va derecho
                self.assertAlmostEqual(-bajo, self.entrenar(None).para["base"]["altura_inicial_m"], delta=2e-7)

    def test_mira_hacia_delante_venga_como_venga_el_conjunto(self):
        """El conjunto torcido entero, y `delante` con él: sale el mismo robot."""
        recto = self.entrenar(con())
        dicho = declaracion()

        def torcer(c):
            aqui = {**c, "cargas": [*c["cargas"], {"id": "d", "posicion_mm": [1, 0, 0]}]}
            girar(aqui, [1, 2, 3], 70)
            c.update(aqui, cargas=aqui["cargas"][:-1])
            dicho["delante"] = aqui["cargas"][-1]["posicion_mm"]
        torcido = self.entrenar({**bipedo(torcer), FICHERO: R.texto_json(dicho)})
        for n in recto.cuerpos:
            for a, b in zip(recto.inercia(n), torcido.inercia(n), strict=True):
                np.testing.assert_allclose(a, b, atol=1e-7)
            a, b = (np.array(u.mundo.GetLocalToWorldTransform(u.cuerpos[n])) for u in (recto, torcido))
            np.testing.assert_allclose(a, b, atol=1e-6)
        self.assertAlmostEqual(recto.para["base"]["altura_inicial_m"], torcido.para["base"]["altura_inicial_m"], delta=1e-6)

    def test_avisa_de_lo_que_se_empuja_de_pie(self):
        u = self.entrenar(con())
        self.assertFalse([x for x in u.para["origen"]["supuestos"] if "push each other" in x])
        u = self.entrenar(con(postura(cadera_i=12, cadera_d=12)))   # las patas, hacia dentro: los pies se montan uno en otro
        self.assertTrue([x for x in u.para["origen"]["supuestos"] if x.startswith("pie_d and pie_i touch in the standing pose")])

    def test_no_esta_de_pie(self):
        de_pie = entrenable.de_pie
        for que, cambiar, bajos, dice in (
                ("un pie más alto", postura(tobillo_i=20), {}, "higher than the other"),
                ("algo por debajo de los pies", None, {"torso": -0.002}, "torso is 2.0 mm below the feet")):
            with self.subTest(que), mock.patch.object(entrenable, "de_pie", lambda r, q, bajos=bajos: {**de_pie(r, q), **bajos}), \
                    self.assertRaises(PeticionMala) as e:
                self.entrenar(con(cambiar))
            self.assertEqual("declaracion_mala", e.exception.codigo)
            self.assertIn(dice, e.exception.texto)


class Declarar(ConEntrenable):
    """Lo que falta por decir se dice, y no se adivina."""
    MAL = {
        "otro formato": (lambda d: d.update(formato="talos-conjunto/1"), "talos-para-entrenar/1"),
        "sin base": (lambda d: d.pop("base"), "does not say `base`"),
        "sin delante": (lambda d: d.pop("delante"), "does not say `delante`"),
        "sin pies": (lambda d: d.pop("pies"), "does not say `pies`"),
        "un solo pie": (lambda d: d["pies"].pop("der"), "`izq` and which one is `der`"),
        "sin una junta": (lambda d: d["juntas"].pop(1), "joint missing from `juntas`: tobillo_i"),
        "sin dos": (lambda d: d.update(juntas=d["juntas"][2:]), "joints missing from `juntas`: tobillo_i, cadera_i"),
        "una junta dos veces": (lambda d: d["juntas"].append(d["juntas"][0]), "“cadera_i” appears twice"),
        "una junta que no hay": (lambda d: d["juntas"][0].update(id="cola"), "there is no joint “cola”"),
        "sin postura": (lambda d: d["juntas"][0].pop("postura_grados"), "“cadera_i” does not say `postura_grados`"),
        "sin grupo": (lambda d: d["juntas"][0].pop("grupo"), "“cadera_i” does not say `grupo`"),
        "un grupo que no hay": (lambda d: d["juntas"][0].update(grupo="ala"), "pata_izq, pata_der, cuello or otro"),
        "una postura imposible": (postura(cadera_i=80), "is outside its limits (-20° to 25°)"),
        "una postura que no es un número": (postura(cadera_i="0"), "is not a number"),
        "una base que no es una pieza": (lambda d: d.update(base="tronco"), "“tronco”, given as base, is not a part"),
        "un pie que no es una pieza": (lambda d: d["pies"].update(izq="s_tobillo_i"), "“s_tobillo_i”, given as foot izq"),
        "los dos pies, el mismo": (lambda d: d["pies"].update(izq="pie_d"), "three different bodies"),
        "delante hacia arriba": (lambda d: d.update(delante=[0, 0, 2]), "`delante` points up"),
        "delante sin dirección": (lambda d: d.update(delante=[0, 0, 0]), "`delante` is not a direction"),
        "algo de más": (lambda d: d.update(suelo=True), "`suelo` should not be there")}

    def test_dice_que_falta(self):
        base = bipedo()
        for que, (cambiar, dice) in self.MAL.items():
            d = declaracion()
            cambiar(d)
            with self.subTest(que):
                self.poner({**base, FICHERO: R.texto_json(d)})
                with self.assertRaises(PeticionMala) as e:
                    self.hacer(None, False, "usd", CON)
                self.assertEqual("declaracion_mala", e.exception.codigo)
                self.assertIn(dice, e.exception.texto)
                self.assertIn(FICHERO, e.exception.texto)
                self.assertFalse((self.p / "exportado").exists())

    # what no dict can give: the text of the file → how it ends up, and what is said
    RAW = {
        "cut short": (lambda t: t[:t.index('"juntas"')], "not JSON (line "),
        "another encoding": (lambda t: t.encode("utf-16"), "not UTF-8 text"),
        "a list": (lambda t: "[]", "it is not an object"),
        "nested too deep": (lambda t: "[" * 100_000, "too many levels"),
        "a pose of 400 digits": (lambda t: t.replace('"postura_grados": 0', f'"postura_grados": 1{"0" * 400}', 1),
                                 "the pose of “cadera_i” is not a number"),
        "one of 5000, which Python refuses to read": (lambda t: t.replace('"postura_grados": 0', f'"postura_grados": 1{"0" * 5000}', 1),
                                                      "the pose of “cadera_i” is not a number"),
        "delante with 400 digits": (lambda t: t.replace("[1, 0, 0]", f"[1{'0' * 400}, 0, 0]"), "`delante` is not a direction"),
        "half a character in the base": (lambda t: t.replace('"torso"', '"\\ud800"'), "“\\ud800”, given as base, is not a part"),
        "half a character in a joint": (lambda t: t.replace('"cadera_i"', '"\\ud800"'), "there is no joint “\\ud800”"),
        "half a character in an extra key": (lambda t: t.replace('"base"', '"\\ud800": 1, "base"'), "`\\ud800` should not be there"),
        "the base twice": (lambda t: t.replace('"base": "torso"', '"base": "torso", "base": "pata_i"'), "`base` appears twice"),
        "a foot twice": (lambda t: t.replace('"izq": "pie_i"', '"izq": "pie_i", "izq": "pie_i"'), "`izq` appears twice"),
        "the pose of a joint twice": (lambda t: t.replace('"postura_grados": 0', '"postura_grados": 5, "postura_grados": 0', 1),
                                      "`postura_grados` appears twice in joint “cadera_i”")}

    def test_nothing_in_the_file_blows_up_or_goes_unsaid(self):
        self.poner(bipedo())
        for what, (change, says) in self.RAW.items():
            good = json.dumps(declaracion(), ensure_ascii=False)
            text = change(good)
            self.assertNotEqual(good, text)
            with self.subTest(what):
                self.poner({FICHERO: text if isinstance(text, bytes) else text.encode("utf-8")})
                with self.assertRaises(PeticionMala) as e:
                    self.hacer(None, False, "usd", CON)
                self.assertEqual(("declaracion_mala", 2), (e.exception.codigo, e.exception.salida))
                self.assertIn(says, e.exception.texto)
                e.exception.texto.encode("utf-8")                      # otherwise not even the line with the failure would arrive
                self.assertIn(FICHERO, e.exception.texto)
                self.assertFalse((self.p / "exportado").exists())

    def read(self, d: dict):
        self.poner({FICHERO: R.texto_json(d)})
        (self.t / "copy").mkdir(exist_ok=True)
        return entrenable.leer(Carpeta(self.p), FICHERO, Carpeta(self.t / "copy"))

    def test_delante_is_a_direction_whatever_its_length(self):
        for v, same in (([1e200, 0, 0], [1, 0, 0]), ([-1e300, 1e300, 0], [-1, 1, 0]), ([0, 5e-324, 0], [0, 1, 0]), ([10 ** 200, 0, 0], [1, 0, 0]),
                        ([2, -4, 1], [0.5, -1, 0.25])):
            with self.subTest(v):
                self.assertEqual(same, self.read({**declaracion(), "delante": v}).delante)

    def test_a_file_that_is_not_there_or_whose_name_cannot_be_written(self):
        self.poner(bipedo())
        odd = os.fsdecode(b"odd\xff.json")
        (self.p / odd).write_text(json.dumps(declaracion()))
        os.mkfifo(self.p / "pipe.json")
        for path, says in (("missing.json", "missing.json is missing or cannot be read"), ("pipe.json", "is missing or cannot be read"),
                           ("a" * 5000, "is missing or cannot be read"), (odd, "“odd\\udcff.json” cannot be written in UTF-8")):
            with self.subTest(path[:20]), self.assertRaises(PeticionMala) as e:
                self.hacer(None, False, "usd", {"entrenable": path})
            self.assertEqual("declaracion_mala", e.exception.codigo)
            self.assertIn(says, e.exception.texto)
            e.exception.texto.encode("utf-8")

    def test_it_is_read_once(self):
        """The fingerprint that is published is that of what was used, even if the file changes right after it is read."""
        read, other = Path.read_bytes, R.texto_json({**declaracion(), "base": "pata_i"})

        def changes_once_read(p):
            data = read(p)
            if p.name == FICHERO:
                p.write_bytes(other)
            return data
        with mock.patch.object(Path, "read_bytes", changes_once_read):
            dicho = self.read(declaracion())
        self.assertEqual(("torso", huella(R.texto_json(declaracion()))), (dicho.base, dicho.sha256))
        self.assertEqual(R.texto_json(declaracion()), (self.t / "copy" / FICHERO).read_bytes())

    def test_if_it_changes_or_is_deleted_while_exporting_nothing_is_left(self):
        f = self.p / FICHERO
        self.poner(con())
        for what, change in (("changes", lambda *_: f.write_bytes(f.read_bytes() + b"\n")), ("is deleted", lambda *_: f.unlink())):
            # the export itself does not matter here: it changes while that is running
            with self.subTest(what), mock.patch.object(X, "_escribir", change), self.assertRaises(Fallo) as e:
                self.hacer(None, False, "usd", CON)
            self.assertEqual("cargas_viejas", e.exception.codigo)
            self.assertEqual(f"{FICHERO} changed during the export: export again.", e.exception.texto)
            self.assertFalse((self.p / "exportado").exists())

    def test_lo_dice_todo_de_una_vez(self):
        with self.assertRaises(PeticionMala) as e:
            self.hacer(con(lambda d: [d.pop("delante"), d["juntas"][0].pop("grupo"), d["juntas"][2].pop("postura_grados")]), False, "usd", CON)
        for x in ("`delante`", "“cadera_i” does not say `grupo`", "“cadera_d” does not say `postura_grados`"):
            self.assertIn(x, e.exception.texto)

    def test_una_ruta_de_fuera_del_proyecto(self):
        (self.t / "fuera.json").write_text(json.dumps(declaracion()))
        with self.assertRaises(PeticionMala):
            self.hacer(bipedo(), False, "usd", {"entrenable": "../fuera.json"})


class JuezEntrenable(ConEntrenable):
    def uno_bueno(self, f: dict) -> dict:
        """Lo que se le pasa al juez al exportar `f`: {"carpeta": una copia, "resto": lo demás}."""
        guardado = {}
        juzgar = juez_entrenable.juzgar

        def apuntar(carpeta, *resto):
            guardado.update(resto=resto, carpeta=shutil.copytree(carpeta, self.t / "bueno"))
            return juzgar(carpeta, *resto)
        with mock.patch.object(juez_entrenable, "juzgar", apuntar):
            self.entrenar(f)
        return guardado

    def test_lo_mas_bajo_de_lo_que_se_ve_de_cada_pie_esta_en_el_suelo(self):
        """A lo que choca le falta 1 mm por abajo, y la altura se ha sacado de ahí: de pie, los pies se hunden en el suelo."""
        guardado = self.uno_bueno(con())
        usdc, dicho = guardado["carpeta"] / "robot.usdc", guardado["carpeta"] / "entrenable.json"
        bueno, x = usdc.read_bytes(), json.loads(dicho.read_text(encoding="utf-8"))
        x["base"]["altura_inicial_m"] -= 0.001

        def romper(cambio):
            usdc.write_bytes(bueno)
            etapa = abrir(usdc)
            for pie in ("pie_i", "pie_d"):
                cambio(etapa, etapa.GetDefaultPrim().GetChild(pie))
            usdc.unlink()
            etapa.GetRootLayer().Export(str(usdc))

        def mas_corta(etapa, pie):
            malla = pie.GetChild("choque").GetChild(pie.GetName()).GetAttribute("points")
            p = np.array(malla.Get())
            p[p[:, 2] < p[:, 2].min() + 1e-6, 2] += 0.001
            malla.Set(Vt.Vec3fArray.FromNumpy(p))

        def con_un_tornillo(etapa, pie):                               # se ve y no choca: puede asomar por la suela
            UsdGeom.Sphere.Define(etapa, pie.GetPath().AppendPath("visual/tornillo")).CreateRadiusAttr(0.05)
        romper(con_un_tornillo)
        juez_entrenable.juzgar(guardado["carpeta"], *guardado["resto"])
        romper(mas_corta)
        dicho.write_text(json.dumps(x), encoding="utf-8")
        with self.assertRaises(Fallo) as e:
            juez_entrenable.juzgar(guardado["carpeta"], *guardado["resto"])
        self.assertEqual("no_cuadra", e.exception.codigo)
        self.assertIn("what is seen of foot izq is 1 mm below the ground", e.exception.texto)

    def test_caza_cada_rotura(self):
        guardado, juzgar = self.uno_bueno(con(postura(cadera_i=5, cadera_d=5, tobillo_i=3, tobillo_d=-3))), juez_entrenable.juzgar
        donde = guardado["carpeta"] / "entrenable.json"
        bueno = json.loads(donde.read_text(encoding="utf-8"))
        juzgar(guardado["carpeta"], *guardado["resto"])

        def j(i, **mas):
            return lambda x: x["juntas"][i].update(mas)
        roturas = {
            "otro formato": (lambda x: x.update(formato="robot_entrenable/2"), "robot_entrenable/1"),
            "otro usd": (lambda x: x.update(usd="otro.usdc"), "robot.usdc"),
            "sin origen": (lambda x: x.pop("origen"), "origen"),
            "un campo de más": (lambda x: x.update(tope=1), "tope"),
            "la masa, en gramos": (lambda x: x.update(masa_kg=x["masa_kg"] * 1000), "kg"),
            "la masa, un 0,01 % más": (lambda x: x.update(masa_kg=x["masa_kg"] * 1.0001), "kg"),
            "otra base": (lambda x: x["base"].update(cuerpo="pata_i"), "the base is"),
            "la base, con la ruta entera": (lambda x: x["base"].update(cuerpo="/bipedo/torso"), "the base is"),
            "la base, sujeta": (lambda x: x["base"].update(libre=False), "is not the free base of the robot"),
            "la altura, 1 mm más": (lambda x: x["base"].update(altura_inicial_m=x["base"]["altura_inicial_m"] + 1e-3), "from the ground"),
            "la altura, 2 µm menos": (lambda x: x["base"].update(altura_inicial_m=x["base"]["altura_inicial_m"] - 2e-6), "from the ground"),
            "los pies, cambiados": (lambda x: x.update(pies={"izq": "pie_d", "der": "pie_i"}), "foot "),
            "un pie que no está": (lambda x: x["pies"].update(izq="pie"), "foot izq"),
            "las juntas, en otro orden": (lambda x: x["juntas"].reverse(), "or they are not in their order"),
            "una junta menos": (lambda x: x["juntas"].pop(), "or they are not in their order"),
            "el prim de otra": (lambda x: x["juntas"][0].update(prim=x["juntas"][1]["prim"]), "joint cadera_i"),
            "un límite, en grados": (j(0, limite_rad=[-20, 25]), "the limits of cadera_i"),
            "los límites, con el signo cambiado": (lambda x: x["juntas"][0].update(limite_rad=[-v for v in x["juntas"][0]["limite_rad"][::-1]]),
                                                   "the limits of cadera_i"),
            "la postura, en grados": (j(0, postura_rad=5), "the pose of cadera_i"),
            "la postura, al revés": (j(1, postura_rad=-math.radians(3)), "the pose of tobillo_i"),
            "otro grupo": (j(0, grupo="pata_der"), "the group or the motor of cadera_i"),
            "otro motor": (j(0, motor="XL430"), "the group or the motor of cadera_i"),
            "sin motor": (lambda x: x["juntas"][0].pop("motor"), "motor"),
            "otra tensión": (lambda x: x["alimentacion"].update(nominal_V=7.4), "supply voltage"),
            "sin tensión": (lambda x: x.pop("alimentacion"), "supply voltage")}
        for que, (romper, dice) in roturas.items():
            with self.subTest(que):
                x = copy.deepcopy(bueno)
                romper(x)
                self.assertNotEqual(bueno, x)
                donde.write_text(json.dumps(x), encoding="utf-8")
                with self.assertRaises(Fallo) as e:
                    juzgar(guardado["carpeta"], *guardado["resto"])
                self.assertEqual("no_cuadra", e.exception.codigo)
                self.assertIn(dice, e.exception.texto)
        donde.write_text(json.dumps(bueno), encoding="utf-8")
        o, dicho, giro = guardado["resto"]
        for que, mal, dice in (("otro delante", (o, dicho, {"eje": [0, 0, 1], "grados": 180.0}), "does not face +X"),
                               ("delante, torcido", (o, dicho, {"eje": [0, 0, 1], "grados": 0.01}), "does not face +X")):
            with self.subTest(que), self.assertRaises(Fallo) as e:
                juzgar(guardado["carpeta"], *mal)
            self.assertIn(dice, e.exception.texto)

    def test_los_pies_cambiados_o_delante_al_reves_son_de_la_declaracion(self):
        """El izquierdo queda a la derecha: lo ha dicho mal la persona, y no es un fallo de TALOS."""
        # con los puntos cruzados, los ejes quedan cada uno al lado contrario de su pie
        for que, cambiar, puntos in (("delante", lambda d: d.update(delante=[-1, 0, 0]), None), ("los pies", cambiar_pies, None),
                                     ("los pies, y los puntos de sus ejes cruzados", cambiar_pies, tobillos_en(-40, 40))):
            with self.subTest(que), self.assertRaises(PeticionMala) as e:
                self.entrenar(con(cambiar, puntos))
            self.assertEqual("declaracion_mala", e.exception.codigo)
            self.assertIn("the left foot is not to the left of the right one", e.exception.texto)
            if que == "los pies":                                      # al juez, por el punto y por dónde mira
                continue
            with self.subTest(f"{que}: si se escapara, el juez"), mock.patch.object(entrenable, "_a_su_lado"), self.assertRaises(Fallo) as e:
                self.entrenar(None)
            self.assertIn("the left foot is on the right", e.exception.texto)

    def test_el_punto_del_eje_de_un_pie_no_dice_de_que_lado_esta(self):
        u = self.entrenar(con(None, tobillos_en(0, 0)))                # crossed, in the test above
        y = {k: u.puntos(u.formas(n, "choque")[n])[:, 1] for k, n in u.para["pies"].items()}
        self.assertGreater(y["izq"].min(), y["der"].max())


if __name__ == "__main__":
    unittest.main()
