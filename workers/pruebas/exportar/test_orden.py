"""La orden de terminal: lo que contesta, lo que deja en el proyecto y lo que NO deja si se para, falla o el juez no da por
bueno lo escrito."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

from generar._comun import huella, ocultas

from talos_trabajadores.comun import demostracion as D
from talos_trabajadores.comun.demostracion import Fallo
from talos_trabajadores.exportar import __main__ as X
from talos_trabajadores.exportar import mallas, mjcf, paso, proyecto
from talos_trabajadores.generar.proyecto import Carpeta

from ._comun import MEDIDA_TIBIA, SIMULA, ConProyecto, cambiado
from ._comun import proyecto as ficheros

ID = "conjunto_mjcf"
FASES = ["leyendo", "mallando", "escribiendo", "comprobando", "guardando"]


class Orden(ConProyecto):
    def setUp(self):
        super().setUp()
        self.poner(ficheros("rodilla"))
        self.todas, self.tmp = self.p / "exportado", self.t / "tmp"

    def args(self, *mas, conjunto="conjunto") -> list:
        return [sys.executable, "-m", "talos_trabajadores.exportar", "hacer", "--proyecto", str(self.p), "--conjunto",
                conjunto, *mas]

    def correr(self, args: list | None = None) -> tuple:
        """(código, líneas JSON): cualquier otra cosa en la salida 1 haría fallar aquí."""
        p = subprocess.run(args or self.args(), capture_output=True, text=True, timeout=300)
        return p.returncode, [json.loads(x) for x in p.stdout.splitlines()], p.stderr

    def bytes_de(self, carpeta) -> dict:
        """La huella de los de cada fichero: si algo cambia, unittest compararía megas letra a letra para enseñarlo."""
        return {str(f.relative_to(carpeta)): huella(f.read_bytes()) for f in sorted(carpeta.rglob("*")) if f.is_file()}

    # -- lo que contesta ---------------------------------------------------------------------------------------------
    def test_contesta_una_linea_por_fase_y_el_id(self):
        rc, x, err = self.correr()
        self.assertEqual(0, rc, err)
        self.assertEqual([*({"fase": f, "hecho": i, "total": 5} for i, f in enumerate(FASES)), {"hecho": {"id": ID}}], x)
        self.assertEqual([ID], os.listdir(self.todas))
        self.assertEqual({"robot.xml", "exportado.json", "mallas/muslo.stl", "mallas/tibia.stl"},
                         set(self.bytes_de(self.todas / ID)))

    def test_a_project_in_a_folder_with_an_odd_name_leaves_the_same_bytes(self):
        # OCCT does not write in a path with ^ or |, MuJoCo does not open one with a backslash, and neither takes bytes that are not UTF-8
        self.exportar()
        plain = self.bytes_de(self.todas)
        self.p = self.t / os.fsdecode(b"odd ^ | \\ \xf1")
        self.poner(ficheros("rodilla"))
        rc, x, err = self.correr()
        self.assertEqual((0, {"hecho": {"id": ID}}), (rc, x[-1]), err)
        self.assertEqual(plain, self.bytes_de(self.p / "exportado"))

    def test_if_what_reaches_the_project_is_not_what_was_judged_nothing_is_left(self):
        copy = shutil.copyfile

        def one_byte_less(a, b, **k):
            copy(a, b, **k)
            if os.path.basename(b) == "tibia.stl":
                os.truncate(b, os.path.getsize(b) - 1)
        with mock.patch.object(shutil, "copyfile", one_byte_less), self.assertRaises(OSError):
            self.exportar()
        self.assertFalse(self.todas.exists())

    def test_lo_mal_pedido_sale_con_2_y_no_deja_nada(self):
        for args, codigo in ((self.args(conjunto="otro"), "conjunto_no_existe"), (self.args("--mas"), "peticion_mala"),
                             (self.args()[:4], "peticion_mala")):
            with self.subTest(codigo):
                rc, x, _ = self.correr(args)
                self.assertEqual((2, codigo), (rc, x[-1]["fallo"]["codigo"]))
                self.assertFalse(self.todas.exists())

    # -- de qué recibo -----------------------------------------------------------------------------------------------
    def falla(self, codigo: str, *dice):
        shutil.rmtree(self.todas, ignore_errors=True)                # lo que haya dejado otra que debía fallar
        with self.assertRaises(Fallo) as e:
            self.exportar()
        self.assertEqual(codigo, e.exception.codigo, e.exception.texto)
        for x in dice:
            self.assertIn(x, e.exception.texto)
        self.assertFalse(self.todas.exists())

    def cambiar_recibo(self, cambio):
        r = json.loads((self.p / SIMULA).read_bytes())
        cambio(r)
        (self.p / SIMULA).write_text(json.dumps(r), encoding="utf-8")

    def test_sin_recibo_de_simula_dice_cual_pasar(self):
        (self.p / SIMULA).unlink()
        self.falla("faltan_cargas", "First run “Stands”", "the masses and the joints")

    def test_un_recibo_viejo_no_vale(self):
        with open(self.p / "piezas" / "muslo.step", "ab") as f:
            f.write(b"\n")
        self.falla("cargas_viejas", "piezas/muslo.step changed", "run “Stands” again")

    def test_un_recibo_de_otro_modelo_no_vale(self):
        self.cambiar_recibo(lambda r: r["datos"]["mjcf"].update(sha256="0" * 64))
        self.falla("modelo_no_cuadra", f"“{proyecto.SIMULA}”", "run it again")

    def test_un_recibo_a_otra_tension_no_vale(self):
        self.cambiar_recibo(lambda r: r["umbrales"].update(tension_v={"valor": 3.7, "origen": "peticion"}))
        self.falla("modelo_no_cuadra", "un it again")

    def test_when_simula_stops_today_with_the_same_files_the_files_are_not_blamed(self):
        with mock.patch.object(proyecto.SO, "_masas", side_effect=proyecto.Parada("sin_juntas")):
            self.falla("modelo_no_cuadra", f"Run today, “{proyecto.SIMULA}” no longer gives the same result: ", " Run it again.")

    def test_un_recibo_retocado_a_mano_no_se_entiende(self):
        bueno, medida = (self.p / SIMULA).read_bytes(), self.p / MEDIDA_TIBIA
        for que, cambio in {
                "umbrales": lambda r: r.update(umbrales=3), "tensión": lambda r: r["umbrales"].update(tension_v=5),
                "tensión sin valor": lambda r: r["umbrales"].update(tension_v={"origen": "peticion"}),
                "tensión con letras": lambda r: r["umbrales"].update(tension_v={"origen": "peticion", "valor": "5"}),
                "modelo": lambda r: r["datos"].update(mjcf="modelo.xml"), "veredicto": lambda r: r.pop("veredicto"),
                "mensaje": lambda r: r.update(mensaje=float("nan"))}.items():
            with self.subTest(que):
                (self.p / SIMULA).write_bytes(bueno)
                self.cambiar_recibo(cambio)
                self.falla("recibo_malo", f"“{proyecto.SIMULA}” cannot be understood", "run it again")
        r = json.loads(medida.read_bytes())                          # y el de `medir`: `simula` no le pide el volumen
        del r["datos"]["volumen_mm3"]
        medida.write_text(json.dumps(r), encoding="utf-8")
        (self.p / SIMULA).write_bytes(bueno)
        self.cambiar_recibo(lambda r: [e.update(sha256=huella(medida.read_bytes()), bytes=medida.stat().st_size)
                                       for e in r["entradas"] if e["ruta"] == MEDIDA_TIBIA])
        self.falla("recibo_malo", MEDIDA_TIBIA, f"“{proyecto.PR.ROTULO['medir']}”")

    def test_si_no_hay_paso_de_tiempo_que_valga_no_se_exporta(self):
        with mock.patch.object(paso, "frecuencia", lambda _: 1.1e6):
            self.falla("paso_imposible", "too light", "1e-06 s")

    def test_sin_sitio_en_el_disco_al_mallar_lo_dice(self):
        # OCCT solo dice que no ha escrito, no por qué
        def no_escribe(*_):
            raise OSError("OCCT no escribió la malla")
        for libre, codigo in ((100_000, "sin_sitio"), (10 ** 12, None)):
            with self.subTest(libre), mock.patch("talos_trabajadores.comun.solido.exportar_stl", no_escribe), \
                    mock.patch.object(shutil, "disk_usage", lambda _: mock.Mock(free=libre)):
                if codigo:
                    self.falla(codigo, "There is no room left on the disk")
                else:
                    with self.assertRaisesRegex(OSError, "OCCT no escribió"):
                        self.exportar()

    def test_una_junta_que_no_puede_girar_no_se_exporta_y_dice_cual(self):
        # MuJoCo lee `range="0 0"` como «sin límites»: la rodilla bloqueada daría vueltas enteras
        self.poner(cambiado("pata", lambda c: c["juntas"][1].update(limites_grados=[0, 0])))
        self.falla("junta_sin_giro", "Joint rodilla", "no limits")
        with mock.patch.object(proyecto, "con_giro", lambda L: None):                # y si llegara al juez
            self.falla("no_cuadra", "joint rodilla has no limits")

    # -- lo que cambia mientras se exporta ---------------------------------------------------------------------------
    def test_si_algo_de_lo_que_usa_cambia_a_medias_no_se_exporta_y_dice_que(self):
        self.exportar()
        antes, tibia = self.bytes_de(self.todas), self.p / "piezas" / "tibia.step"
        buena = tibia.read_bytes()
        for fase, cambio in (("mallando", lambda: tibia.write_bytes(buena + b"\n")), ("guardando", tibia.unlink)):
            with self.subTest(fase):
                with self.assertRaises(Fallo) as e:
                    self.exportar(**{fase: cambio})
                self.assertEqual("cargas_viejas", e.exception.codigo)
                self.assertIn("piezas/tibia.step changed during the export", e.exception.texto)
                self.assertEqual(antes, self.bytes_de(self.todas))
                tibia.write_bytes(buena)

    def test_se_mira_que_no_cambie_ninguna_de_las_entradas_ni_el_recibo(self):
        entradas = json.loads((self.p / SIMULA).read_bytes())["entradas"]
        self.assertEqual({"conjunto", "solido", "ficha", "medida"}, {e["papel"] for e in entradas})
        carpeta, copia = Carpeta(self.p), self.t / "copia"
        copia = proyecto.copiar(carpeta, "conjunto", copia)
        proyecto.sin_cambios(carpeta, copia)
        for ruta in (*(e["ruta"] for e in entradas), SIMULA):
            with self.subTest(ruta):
                f = self.p / ruta
                datos = f.read_bytes()
                f.write_bytes(datos + b"\n")
                with self.assertRaisesRegex(Fallo, f"{re.escape(ruta)} changed during"):
                    proyecto.sin_cambios(carpeta, copia)
                f.write_bytes(datos)
        (self.p / "piezas" / "tibia.step").write_bytes(b"otra")       # entre elegir el recibo y copiarla
        with self.assertRaisesRegex(Fallo, "piezas/tibia.step changed"):
            proyecto.reunir(proyecto.copiar(carpeta, "conjunto", self.t / "otra"), "conjunto")

    def test_un_step_que_cambia_y_vuelve_a_su_sitio_no_se_cuela(self):
        # cada fichero se lee una vez, con la huella del recibo: lo que pase luego en el proyecto no llega a lo exportado
        self.exportar()
        una = self.bytes_de(self.todas / ID)
        tibia, muslo = (self.p / "piezas" / f"{x}.step" for x in ("tibia", "muslo"))
        buena = tibia.read_bytes()
        self.exportar(mallando=lambda: tibia.write_bytes(muslo.read_bytes()), guardando=lambda: tibia.write_bytes(buena))
        self.assertEqual(una, self.bytes_de(self.todas / ID))

    # -- el juez -----------------------------------------------------------------------------------------------------
    def test_el_juez_no_deja_pasar_nada_que_cambie_en_robot_xml(self):
        numero = r"-?[\d.]+(?:e-?\d+)?"

        def por(patron, hacer, cual=0):
            """Cambia el `cual`-ésimo trozo que casa con el patrón por lo que diga `hacer` de él."""
            def cambio(xml):
                m = list(re.finditer(patron, xml))[cual]
                return xml[:m.start()] + hacer(m[0]) + xml[m.end():]
            return cambio

        def suma(etiqueta, atributo, i, cuanto, cual=0):
            """Le suma `cuanto` al número `i` de ese atributo."""
            def hacer(trozo):
                v = re.search(rf' {atributo}="([^"]*)"', trozo)
                ns = [float(n) for n in re.findall(numero, v[1])]
                ns[i] += cuanto
                return trozo.replace(v[0], f' {atributo}="{" ".join(repr(n) for n in ns)}"')
            return por(rf"<{etiqueta} [^>]*>", hacer, cual)

        def mover(forma, junto_a):
            """La que se ve, al cuerpo de la otra."""
            def cambio(xml):
                linea = re.search(rf' *<geom name="{forma}" .*\n', xml)[0]
                return por(rf' *<geom name="{junto_a}" ', lambda t: linea + t)(xml.replace(linea, ""))
            return cambio

        def girar_inercia(trozo):
            """El tensor sin girar: los ejes Y y Z, cambiados (como si la gravedad no hubiera ido en +Y)."""
            v = re.search(r'fullinertia="([^"]*)"', trozo)[1].split()
            return trozo.replace(" ".join(v), " ".join([v[0], v[2], v[1], *v[3:]]))
        servo = 'geom name="servo_rodilla.cuerpo.0"'
        cambios = {
            "una masa": ("servo_rodilla weighs", suma("inertial", "mass", 0, 1e-8)),
            "un centro": ("center of mass", suma("inertial", "pos", 1, 1e-7)),
            "una inercia": ("the inertia of tibia", suma("inertial", "fullinertia", 1, 1e-12, 1)),
            "una inercia sin girar": ("the inertia of tibia", por(r"<inertial [^>]*>", girar_inercia, 1)),
            "un eje al revés": ("does not turn about its axis", por(r' axis="[^"]*"', lambda t: ' axis="0 -1 0"')),
            "un punto de junta": ("does not go through its point", suma("joint", "pos", 0, 1e-6)),
            "un límite": ("jnt_range", suma("joint", "range", 1, 1e-6)),
            "la junta sin límites": ("jnt_limited", por("<joint ", lambda t: t + 'limited="false" ')),
            "la consigna sin límites": ("the target of rodilla has no limits", por(
                "<position ", lambda t: t + 'ctrllimited="false" ')),
            "amortiguación": ("dof_damping", suma("joint", "damping", 0, 1e-6)),
            "un muelle": ("the same torque", por("<joint ", lambda t: t + 'stiffness="0.01" springref="1" ')),
            "otra postura de partida": ("the same torque", por("<joint ", lambda t: t + 'ref="0.1" ')),
            "un par": ("actuator_forcerange", suma("position", "forcerange", 1, 1e-6)),
            "la ganancia": ("actuator_gainprm", suma("position", "kp", 0, 1e-6)),
            "la junta sin su par máximo": ("maximum torque", por(r' actuatorfrcrange="[^"]*"', lambda t: "")),
            "la junta con otro par máximo": ("maximum torque", suma("joint", "actuatorfrcrange", 1, 1e-6)),
            "la junta sin nombre": ("the joints do not match", lambda xml: re.sub(
                r'joint( name)?="rodilla"', lambda m: f'joint{m[1] or ""}="otra"', xml)),
            "otro integrador": ("RK4", por(' integrator="RK4"', lambda t: "")),
            "un paso largo": ("is long for", suma("option", "timestep", 0, 0.098)),
            "la gravedad": ("gravity does not point to -Z", suma("option", "gravity", 2, 1e-3)),
            "la gravedad en otro eje": ("gravity does not point to -Z", por(r'gravity="[^"]*"', lambda t: 'gravity="0 -9.80665 0"')),
            "la gravedad ladeada": ("gravity does not point to -Z", suma("option", "gravity", 0, 1e-6)),
            "un cuerpo corrido": ("everyone's coordinate system", suma("body", "pos", 1, 1e-6)),
            "un giro en la base": ("everyone's coordinate system", por(r"<body [^>]*", lambda t: t + ' quat="0 0 0 1"')),
            "un cuerpo de otro nombre": ("the bodies are not the same", lambda xml: xml.replace(
                'body name="tibia"', 'body name="otra"').replace('body2="tibia"', 'body2="otra"')),
            "una forma de menos": ("some shape is missing", por(r' *<geom name="plato_1.cabeza".*\n', lambda t: "")),
            "una forma en otro cuerpo": ("does not go in servo_rodilla", mover("muslo", "tibia")),
            "una caja movida": ("servo_rodilla.cuerpo.0", suma(servo, "pos", 0, 1e-6)),
            "una caja más grande": ("servo_rodilla.cuerpo.0", suma(servo, "size", 0, 1e-6)),
            "un cilindro torcido": ("servo_rodilla.salida.1", por(
                r'<geom name="servo_rodilla.salida.1" [^>]*quat="[^"]*"', lambda t: re.sub(
                    'quat=.*', 'quat="0.7 0.71 0 0"', t))),
            "la carga movida": ("carga.pie is not in its place", suma('geom name="carga.pie"', "pos", 0, 1e-6)),
            "la carga en otro cuerpo": ("carga.pie is not in its place", mover("carga.pie", "muslo")),
            "la carga con otro nombre": ("carga.mano is not in its place", lambda xml: xml.replace("carga.pie", "carga.mano")),
            "un tornillo que choca": ("plato_1.cabeza collides", por(
                r'<geom name="plato_1.cabeza"', lambda t: t + ' contype="1"')),
            "una malla que no choca": ("tibia.choque does not collide", por(
                r'<geom name="tibia.choque"', lambda t: t + ' contype="0"')),
            "la malla de otra pieza": ("the mesh of muslo is not", por(r'mesh="muslo"', lambda t: 'mesh="tibia"')),
            "una malla en milímetros": ("the mesh of tibia is not", por(
                r'<mesh name="tibia"', lambda t: t + ' scale="1000 1000 1000"')),
            "una malla movida": ("the mesh of tibia is not", por(r'<geom name="tibia" ', lambda t: t + 'pos="0 0.0001 0" ')),
            "una malla sin girar": ("the mesh of tibia is not", por(
                r'<geom name="tibia" ', lambda t: t + 'quat="0.7071067811865476 0.7071067811865476 0 0" ')),
            "un par sin excluir": ("push each other", por(r" *<exclude .*\n", lambda t: "")),
        }
        escribir = mjcf.escribir
        for que, (motivo, cambio) in cambios.items():
            with self.subTest(que):
                antes = []

                def cambiado(r):
                    xml = escribir(r)
                    if not r.excluidos:                              # la primera pasada, sin juez, solo busca qué se toca
                        return xml
                    antes.append(xml != cambio(xml))
                    return cambio(xml)
                with mock.patch.object(mjcf, "escribir", cambiado):
                    self.falla("no_cuadra", "does not match “Stands”", motivo, "No export was saved")
                self.assertEqual([True], antes)

    def test_el_juez_no_deja_pasar_un_stl_que_no_es_el_de_su_pieza(self):
        def estropear(cambio):
            hacer = mallas.hacer

            def hecho(S, pieza, solido, colocacion, giro, carpeta):
                m = hacer(S, pieza, solido, colocacion, giro, carpeta)
                if pieza == "tibia":
                    t = cambio(mallas.leer(carpeta / "tibia.stl").copy())
                    (carpeta / "tibia.stl").write_bytes(mallas.CABECERA + np.uint32(len(t)).tobytes() + t.tobytes())
                return m
            return mock.patch.object(mallas, "hacer", hecho)

        def mover(t):
            t["vertices"][..., 1] += 1e-4
            return t
        for que, (motivo, cambio) in {
                "movido 0,1 mm": ("the mesh of tibia is not", mover),
                "con caras de menos": ("the mesh of tibia is not closed", lambda t: t[: len(t) * 3 // 4]),
                "con una cara de menos": ("the mesh of tibia is not closed", lambda t: t[1:])}.items():
            with self.subTest(que), estropear(cambio):
                self.falla("no_cuadra", motivo)

    def test_con_el_giro_que_no_es_no_se_exporta(self):
        from talos_trabajadores.exportar import robot
        for giro in ({"eje": [-1.0, 0.0, 0.0], "grados": -90.0}, {"eje": [-1.0, 0.0, 0.0], "grados": 89.999}, None):
            with self.subTest(giro), mock.patch.object(robot, "hacia_abajo", lambda g: giro):
                self.falla("no_cuadra", "the turn does not take the gravity of the assembly to -Z")

    # -- lo que deja -------------------------------------------------------------------------------------------------
    def test_lo_mismo_da_los_mismos_bytes_tambien_en_otro_sitio(self):
        self.exportar()
        una = self.bytes_de(self.todas / ID)
        self.assertEqual(4, len(una))
        rc, _, err = self.correr()                                   # otro proceso, encima de la que hay
        self.assertEqual(0, rc, err)
        self.assertEqual(una, self.bytes_de(self.todas / ID))
        shutil.rmtree(self.p)
        self.p = self.t / "otra carpeta" / "con espacios"
        self.poner(ficheros("rodilla"))
        self.exportar()
        self.assertEqual(una, self.bytes_de(self.p / "exportado" / ID))

    def test_la_nueva_sustituye_entera_a_la_de_antes(self):
        con = self.exportar()
        sin = self.exportar(sin_cargas=True)
        self.assertNotEqual(con.xml, sin.xml)
        self.assertEqual({"id": ID}, self.hecho)
        self.assertFalse(json.loads((self.todas / ID / "exportado.json").read_text(encoding="utf-8"))["cargas"]["dentro"])
        self.assertEqual([ID], os.listdir(self.todas))

    def test_dice_cada_fichero_que_deja_con_su_huella(self):
        e = self.exportar()
        self.assertEqual([{"ruta": n, "bytes": (e.carpeta / n).stat().st_size, "sha256": h}
                          for n, h in self.bytes_de(e.carpeta).items() if n != "exportado.json"], e.json["ficheros"])
        self.assertEqual(["mallas/muslo.stl", "mallas/tibia.stl", "robot.xml"], [f["ruta"] for f in e.json["ficheros"]])

    def test_lo_que_la_persona_ha_tocado_se_aparta_y_no_se_borra(self):
        limpia = self.exportar().carpeta
        una = self.bytes_de(limpia)

        def json_con(cambio):
            def hacer():
                x = json.loads((limpia / "exportado.json").read_bytes())
                cambio(x)
                (limpia / "exportado.json").write_text(json.dumps(x, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            return hacer

        def enlazar():
            shutil.move(limpia / "robot.xml", self.t / "mio.xml")
            (limpia / "robot.xml").symlink_to(self.t / "mio.xml")
        tocar = {
            "amortiguación en robot.xml": lambda: (limpia / "robot.xml").write_bytes(
                (limpia / "robot.xml").read_bytes().replace(b"<joint ", b'<joint damping="0.05" ')),
            "un fichero de más": lambda: (limpia / "mallas" / "notas.txt").write_text("mío", encoding="utf-8"),
            "una carpeta de más": (limpia / "mis cosas").mkdir,
            "un fichero de menos": (limpia / "mallas" / "tibia.stl").unlink,
            "un enlace en vez del fichero": enlazar,
            "un dato de exportado.json": json_con(lambda x: x["paso"].update(s=0.001)),
            "las huellas, al día con lo cambiado": json_con(lambda x: x["ficheros"].pop()),
            "de antes de que llevara las huellas": json_con(lambda x: (x.pop("ficheros"), x.pop("huella"))),
        }
        for n, (que, hacer) in enumerate(tocar.items(), 1):
            with self.subTest(que):
                hacer()
                tocada, nombres = self.bytes_de(limpia), sorted(p.name for p in limpia.rglob("*"))
                self.exportar()
                self.assertEqual({"id": ID, "apartada": f"{ID}_{n}"}, self.hecho)
                apartada = self.todas / f"{ID}_{n}"
                self.assertEqual((tocada, nombres), (self.bytes_de(apartada), sorted(p.name for p in apartada.rglob("*"))))
                self.assertEqual(una, self.bytes_de(limpia))
        self.exportar()                                              # sin tocar nada, se sustituye y no se aparta
        self.assertEqual({"id": ID}, self.hecho)
        self.assertEqual(sorted([ID, *(f"{ID}_{n}" for n in range(1, len(tocar) + 1))]), sorted(os.listdir(self.todas)))

    def test_la_apartada_coge_el_primer_nombre_libre_y_se_dice(self):
        self.exportar()
        (self.todas / f"{ID}_1").write_text("de otro", encoding="utf-8")
        (self.todas / f"{ID}_2").symlink_to("no existe")
        (self.todas / ID / "notas.txt").write_text("mío", encoding="utf-8")
        rc, x, err = self.correr()
        self.assertEqual((0, {"hecho": {"id": ID, "apartada": f"{ID}_3"}}), (rc, x[-1]), err)
        self.assertEqual("mío", (self.todas / f"{ID}_3" / "notas.txt").read_text(encoding="utf-8"))
        self.assertEqual("de otro", (self.todas / f"{ID}_1").read_text(encoding="utf-8"))
        self.assertTrue((self.todas / f"{ID}_2").is_symlink())

    def test_un_conjunto_que_se_llama_como_una_apartada_va_en_su_sitio(self):
        otro = f"{ID}_1"
        r = json.loads((self.p / SIMULA).read_bytes())
        [e] = [e for e in r["entradas"] if e["papel"] == "conjunto"]
        shutil.copy(self.p / e["ruta"], self.p / f"{otro}.json")
        e["ruta"] = f"{otro}.json"
        (self.p / "recibos" / "otro.json").write_text(json.dumps(r), encoding="utf-8")
        self.exportar()
        (self.todas / ID / "notas.txt").write_text("mío", encoding="utf-8")
        self.exportar()
        self.assertEqual(otro, self.hecho["apartada"])
        apartada = self.bytes_de(self.todas / otro)
        for _ in range(2):
            rc, x, err = self.correr(self.args(conjunto=otro))
            self.assertEqual((0, {"hecho": {"id": f"{otro}_mjcf"}}), (rc, x[-1]), err)
        self.assertEqual({ID, otro, f"{otro}_mjcf"}, set(os.listdir(self.todas)))
        self.assertEqual(apartada, self.bytes_de(self.todas / otro))

    def test_si_la_nueva_no_se_puede_poner_la_tocada_sigue_en_su_sitio(self):
        self.exportar()
        (self.todas / ID / "notas.txt").write_text("mío", encoding="utf-8")
        antes, cambiar = self.bytes_de(self.todas), os.rename

        def falla(a, b):
            if ".talos-exportar-" in str(a):
                raise OSError("no se puede")
            cambiar(a, b)
        with mock.patch.object(os, "rename", falla), self.assertRaisesRegex(OSError, "no se puede"):
            self.exportar()
        self.assertEqual(antes, self.bytes_de(self.todas))

    def test_una_carpeta_con_ese_nombre_que_no_es_suya_no_se_toca(self):
        for exportado in (None, '{"formato": "otro/1"}', "no es json",
                          json.dumps({"formato": "talos-exportado/1", "conjunto": {"id": "otro"}})):
            with self.subTest(exportado):
                shutil.rmtree(self.todas, ignore_errors=True)
                (self.todas / ID).mkdir(parents=True)
                (self.todas / ID / "robot.xml").write_text("mío", encoding="utf-8")
                if exportado is not None:
                    (self.todas / ID / "exportado.json").write_text(exportado, encoding="utf-8")
                antes = self.bytes_de(self.todas)
                with self.assertRaises(Fallo) as e:
                    self.exportar()
                self.assertEqual("sin_nombre", e.exception.codigo)
                self.assertEqual(antes, self.bytes_de(self.todas))

    def test_tampoco_si_aparece_mientras_se_exporta(self):
        def aparece():
            (self.todas / ID).mkdir()
            (self.todas / ID / "notas.txt").write_text("mío", encoding="utf-8")
        with self.assertRaises(Fallo) as e:
            self.exportar(guardando=aparece)
        self.assertEqual("sin_nombre", e.exception.codigo)
        self.assertEqual(([ID], ["notas.txt"]), (os.listdir(self.todas), os.listdir(self.todas / ID)))

    def test_la_puede_leer_otro_usuario(self):
        self.exportar()
        self.assertEqual(0o755, (self.todas / ID).stat().st_mode & 0o777)

    def test_si_exportado_apunta_fuera_del_proyecto_no_se_toca(self):
        fuera = self.t / "fuera"
        fuera.mkdir()
        self.todas.symlink_to(fuera)
        with self.assertRaises(Fallo) as e:
            self.exportar()
        self.assertEqual("carpeta_mala", e.exception.codigo)
        self.assertEqual([], os.listdir(fuera))

    def test_mientras_otra_se_guarda_se_espera_y_no_para_siempre(self):
        self.todas.mkdir()
        with D.turno(self.todas, 1, ""), mock.patch.object(X, "TURNO_S", 0.2), self.assertRaises(Fallo) as e:
            self.exportar()
        self.assertEqual("ocupado", e.exception.codigo)
        self.assertEqual([], os.listdir(self.todas))
        self.exportar()
        self.assertEqual([ID], os.listdir(self.todas))

    def test_quien_lee_el_proyecto_no_se_mete_en_lo_exportado(self):
        antes = Carpeta(self.p).jsons()
        self.exportar()
        self.assertEqual(antes, Carpeta(self.p).jsons())

    # -- parar -------------------------------------------------------------------------------------------------------
    def parar(self, senal, en: str) -> int:
        """Arranca la orden y le manda `senal` cuando dice que empieza esa fase; el código con que sale."""
        self.tmp.mkdir(exist_ok=True)
        p = subprocess.Popen(self.args(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             start_new_session=True, env={**os.environ, "TMPDIR": str(self.tmp)})
        self.addCleanup(lambda: p.poll() is None and p.kill())
        for linea in p.stdout:
            if json.loads(linea).get("fase") == en:
                self.assertEqual(1, len(ocultas(self.todas)))         # va a medias de verdad
                p.send_signal(senal)
                break
        p.communicate(timeout=60)
        return p.returncode

    def test_parada_a_medias_no_deja_nada_y_lo_que_habia_sigue_igual(self):
        for senal, en in ((signal.SIGTERM, "mallando"), (signal.SIGINT, "comprobando")):
            with self.subTest(en):
                self.assertEqual(128 + senal, self.parar(senal, en))
                self.assertFalse(self.todas.exists())
                self.assertEqual([], os.listdir(self.tmp))
        self.exportar()
        antes = self.bytes_de(self.todas)
        self.assertEqual(128 + signal.SIGTERM, self.parar(signal.SIGTERM, "comprobando"))
        self.assertEqual(antes, self.bytes_de(self.todas))
        self.assertEqual([ID], os.listdir(self.todas))

    def al_importar(self, senal, modulo: str, *mas) -> tuple:
        """Corre la orden mandándose `senal` justo cuando va a cargar ese módulo. → (código, líneas, señales que tenía bloqueadas
        cada proceso lanzado mientras tanto)"""
        guion = f"""if True:
            import os, runpy, signal, subprocess, sys
            de = subprocess.Popen
            class Popen(de):
                def __init__(self, *a, **k):
                    super().__init__(*a, **k)
                    print("bloqueadas", [x for x in open(f"/proc/{{self.pid}}/status") if x.startswith("SigBlk")], file=sys.stderr)
            subprocess.Popen = Popen
            falta = [{modulo!r}]
            def gancho(que, args):
                if que == "import" and args[0] in falta:
                    falta.clear()
                    os.kill(os.getpid(), {int(senal)})
            sys.addaudithook(gancho)
            sys.argv[0] = "exportar"
            runpy.run_module("talos_trabajadores.exportar", run_name="__main__", alter_sys=True)"""
        rc, x, err = self.correr([sys.executable, "-c", guion, *self.args(*mas)[3:]])
        return rc, x, re.findall(r"bloqueadas .*SigBlk:\\t(\w+)", err)

    def test_parada_mientras_cargan_las_bibliotecas_sale_como_cualquier_otra(self):
        # dentro de un `import`, networkx se tragaba la parada y seguía hasta el final; con vtk salía «falta una dependencia», y con
        # trimesh, un fallo nuestro
        for senal, modulo, *mas in ((signal.SIGTERM, "networkx.classes.multigraph"), (signal.SIGINT, "vtkmodules.vtkRenderingLabel"),
                                    (signal.SIGTERM, "trimesh.exchange.ply"), (signal.SIGTERM, "mujoco"),
                                    (signal.SIGTERM, "pxr.UsdPhysics", "--formato", "usd")):
            with self.subTest(modulo):
                rc, x, bloqueadas = self.al_importar(senal, modulo, *mas)
                self.assertEqual((128 + senal, [{"fase": "leyendo", "hecho": 0, "total": 5}]), (rc, x))
                self.assertFalse(self.todas.exists())
                # mujoco lanza un proceso al cargarse (glfw): se le puede parar como a cualquiera
                self.assertLessEqual(set(bloqueadas), {"0" * 16})

    def test_despues_de_leer_ya_no_se_carga_nada(self):
        # lo que se cargue más tarde ya no está a salvo de una parada
        guion = """if True:
            import signal, sys
            from talos_trabajadores.comun import demostracion as D
            from talos_trabajadores.exportar import __main__ as X
            tarde, correr = [], D.correr
            def gancho(que, args):
                if que == "import" and activo and signal.getsignal(signal.SIGTERM) is D._parar \\
                        and args[0] not in (*sys.modules, *sys.builtin_module_names):
                    tarde.append(args[0])
            activo = []
            D.correr = lambda *a: activo.append(1) or correr(*a)
            sys.addaudithook(gancho)
            rc = X.main(sys.argv[1:])
            activo.clear()
            print(rc, tarde)"""
        for formato in X.FORMATOS:
            with self.subTest(formato):
                p = subprocess.run([sys.executable, "-c", guion, *self.args("--formato", formato)[3:]], capture_output=True,
                                   text=True, timeout=300)
                self.assertEqual("0 []", p.stdout.splitlines()[-1], p.stderr)

    def test_una_parada_cuando_ya_se_esta_poniendo_no_la_corta(self):
        # decir «parado» con la carpeta ya cambiada sería mentira; y entre los dos cambios de nombre de `apartar`, un hueco
        guion = """if True:
            import os, signal, sys
            from talos_trabajadores.comun import demostracion as D
            from talos_trabajadores.exportar import __main__ as X
            def parando(de):
                def f(*a):
                    os.kill(os.getpid(), signal.SIGTERM)
                    return de(*a)
                return f
            D.poner, D.apartar = parando(D.poner), parando(D.apartar)
            sys.exit(X.main(sys.argv[1:]))"""
        for hecho in ({"id": ID}, {"id": ID, "apartada": f"{ID}_1"}):
            with self.subTest(hecho):
                rc, x, err = self.correr([sys.executable, "-c", guion, *self.args()[3:]])
                self.assertEqual((0, {"hecho": hecho}), (rc, x[-1]), err)
                self.assertEqual(sorted(hecho.values()), sorted(os.listdir(self.todas)))
                (self.todas / ID / "notas.txt").write_text("mías", encoding="utf-8")

    def test_lo_que_deja_una_matada_sin_avisar_lo_recoge_la_siguiente(self):
        self.parar(signal.SIGKILL, "mallando")
        self.assertEqual((1, 1), (len(ocultas(self.todas)), len(os.listdir(self.tmp))))
        with mock.patch.object(tempfile, "tempdir", str(self.tmp)):
            self.exportar()
        self.assertEqual(([ID], []), (os.listdir(self.todas), os.listdir(self.tmp)))


if __name__ == "__main__":
    unittest.main()
