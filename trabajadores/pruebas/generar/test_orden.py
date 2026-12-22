"""La orden de terminal que arranca la ventana: lo que contesta, lo que deja en el proyecto y lo que NO deja si se para, falla
o se pide mal (contrato `generar-simulacion-v1`)."""

from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import signal
import stat
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from generar._comun import AC, RAIZ, SIMULA, ConProyecto, huella, ocultas, requiere_gmsh

from talos_trabajadores.generar import __main__ as M
from talos_trabajadores.generar import mallador, simulacion
from talos_trabajadores.generar.fallos import Fallo

ESQUEMA = json.loads((RAIZ / "contratos" / "ventana" / "simulacion.schema.json").read_text(encoding="utf-8"))
ID = "tibia_elementos_finitos"


class Orden(ConProyecto):
    def env(self, **mas) -> dict:
        return {**os.environ, "TMPDIR": str(self.temporal), **mas}

    def setUp(self):
        super().setUp()
        self.temporal = self.t / "tmp"
        self.temporal.mkdir()
        self.sims = self.p / "simulaciones"

    def args(self, pieza="tibia", tipo="elementos_finitos", conjunto="conjunto") -> list:
        return [sys.executable, "-m", "talos_trabajadores.generar", "hacer", "--tipo", tipo, "--proyecto", str(self.p),
                "--conjunto", conjunto, *([] if pieza is None else ["--pieza", pieza])]

    def correr(self, args: list, **mas) -> tuple:
        p = subprocess.run(args, capture_output=True, text=True, env=self.env(**mas), timeout=300)
        return p.returncode, [json.loads(x) for x in p.stdout.splitlines()], p.stderr

    def falso(self, texto: str) -> str:
        p = self.t / "gmsh"
        p.write_text("#!/bin/sh\nif [ \"$1\" = -version ]; then echo 4.15.2; exit 0; fi\n" + texto)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
        return str(p)

    def nada_a_medias(self):
        self.assertEqual([], ocultas(self.sims))
        self.assertEqual([], os.listdir(self.temporal))

    # -- que-se-puede ----------------------------------------------------------------------------------------------
    def test_que_se_puede_da_los_cinco_tipos_en_orden_y_por_que_no(self):
        que = [sys.executable, "-m", "talos_trabajadores.generar", "que-se-puede"]
        rc, x, _ = self.correr(que, TALOS_GMSH=self.falso(""))
        self.assertEqual((0, 1), (rc, len(x)))
        tipos = x[0]["tipos"]
        self.assertEqual(["elementos_finitos", "fluidos", "calor", "movimiento", "vibracion"], [t["tipo"] for t in tipos])
        self.assertEqual({"tipo": "elementos_finitos", "se_puede": True}, tipos[0])
        for t in tipos[1:]:
            self.assertFalse(t["se_puede"])
            self.assertTrue(t["todavia"])
            self.assertTrue(t["motivo"].strip())
        rc, x, _ = self.correr(que, TALOS_GMSH="/no/esta")
        self.assertEqual(0, rc)
        self.assertEqual({"tipo": "elementos_finitos", "se_puede": False, "motivo": mallador.SIN_GMSH}, x[0]["tipos"][0])

    # -- peticiones malas y fallos: nada en el proyecto --------------------------------------------------------------
    def test_lo_mal_pedido_sale_con_2_y_lo_que_no_se_puede_con_1(self):
        g = self.falso("exit 1")
        for args, rc, codigo in (
                (self.args(tipo="magia"), 2, "tipo_desconocido"), (self.args(tipo="fluidos"), 1, "todavia_no"),
                (self.args(pieza="femur"), 2, "pieza_no_existe"), (self.args(pieza=None), 2, "falta_pieza"),
                (self.args(conjunto="otro"), 2, "conjunto_no_existe"), (self.args()[:4], 2, "peticion_mala"),
                (self.args()[:-4] + ["--conjunto", "conjunto", "--pieza", "tibia", "--mas"], 2, "peticion_mala"),
                (self.args(), 1, "sin_malla")):
            with self.subTest(codigo):
                r, x, _ = self.correr(args, TALOS_GMSH=g)
                self.assertEqual((rc, codigo), (r, x[-1]["fallo"]["codigo"]))
                self.assertTrue(x[-1]["fallo"]["texto"].strip())
                self.assertFalse(self.sims.exists())
                self.nada_a_medias()

    def test_sin_gmsh_lo_dice(self):
        rc, x, _ = self.correr(self.args(), TALOS_GMSH="/no/esta")
        self.assertEqual((1, [{"fallo": {"codigo": "sin_gmsh", "texto": mallador.SIN_GMSH}}]), (rc, x))

    def test_sin_las_cargas_dice_que_prueba_pasar(self):
        (self.p / SIMULA).unlink()
        rc, x, _ = self.correr(self.args(), TALOS_GMSH=self.falso(""))
        self.assertEqual(1, rc)
        self.assertIn("Primero pasa «Se sostiene»", x[-1]["fallo"]["texto"])

    def test_un_material_del_que_no_se_sabe_la_rigidez_para(self):
        with self.assertRaises(Fallo) as e:
            simulacion.rigidez("ABS")
        self.assertIn("ABS", e.exception.texto)
        self.assertEqual(2680, simulacion.rigidez("pla")["young_xy_mpa"])

    def test_simulaciones_que_apunta_fuera_del_proyecto_no_se_toca(self):
        fuera = self.t / "fuera"
        fuera.mkdir()
        self.sims.symlink_to(fuera)
        rc, x, _ = self.correr(self.args(), TALOS_GMSH=self.falso(""))
        self.assertEqual((1, "carpeta_mala"), (rc, x[-1]["fallo"]["codigo"]))
        self.assertEqual([], os.listdir(fuera))

    # -- parar -----------------------------------------------------------------------------------------------------
    def parar(self, senal) -> subprocess.Popen:
        """Arranca un cálculo cuyo gmsh no acaba nunca, espera a que malle y manda `senal`."""
        g = self.falso("echo $$ > '" + str(self.t / "pid") + "'\nsleep 1000 & wait")
        p = subprocess.Popen(self.args(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             env=self.env(TALOS_GMSH=g), start_new_session=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        limite = time.monotonic() + 120
        while not (self.t / "pid").exists() or not (self.t / "pid").read_text().strip():
            self.assertLess(time.monotonic(), limite, "gmsh no llega a arrancar")
            self.assertIsNone(p.poll(), "acabó antes de mallar")
            time.sleep(0.05)
        p.send_signal(senal)
        p.communicate(timeout=30)
        pid = int((self.t / "pid").read_text())
        limite = time.monotonic() + 10
        while vivo(pid):
            self.assertLess(time.monotonic(), limite, "gmsh sigue vivo")
            time.sleep(0.05)
        return p

    def test_parado_no_deja_nada_y_lo_que_habia_sigue_igual(self):
        self.sims.mkdir()
        (self.sims / ID).mkdir()
        antes = {"formato": "talos-simulacion/1", "conjunto": "conjunto", "pieza": "tibia", "tipo": "elementos_finitos"}
        (self.sims / ID / "simulacion.json").write_text(json.dumps(antes))
        for senal in (signal.SIGTERM, signal.SIGINT):
            (self.t / "pid").unlink(missing_ok=True)
            p = self.parar(senal)
            self.assertEqual(128 + senal, p.returncode)
            self.nada_a_medias()
            self.assertEqual([ID], os.listdir(self.sims))
            self.assertEqual(antes, json.loads((self.sims / ID / "simulacion.json").read_text()))

    def test_matado_de_golpe_muere_todo_y_el_siguiente_recoge_sus_restos(self):
        self.parar(signal.SIGKILL)
        self.assertEqual((1, 1), (len(ocultas(self.sims)), len(os.listdir(self.temporal))))
        self.correr(self.args(), TALOS_GMSH=self.falso("exit 1"))
        self.nada_a_medias()

    def test_si_el_calculo_muere_se_dice(self):
        rc, x, _ = self.correr(self.args(), TALOS_GMSH=self.falso("kill -9 $PPID; sleep 5"))
        self.assertEqual((1, "cortado"), (rc, x[-1]["fallo"]["codigo"]))
        self.assertFalse(self.sims.exists())

    # -- nombres y cambio ------------------------------------------------------------------------------------------
    def test_el_id_nunca_pisa_la_simulacion_de_otro(self):
        def ocupar(ident, **x):
            (self.sims / ident).mkdir(parents=True)
            (self.sims / ident / "simulacion.json").write_text(json.dumps({"tipo": "elementos_finitos", **x}))
        ef = "elementos_finitos"
        self.assertEqual(ID, M.elegir_id(self.p, "conjunto", "tibia", ef))
        ocupar(ID, conjunto="conjunto", pieza="tibia")
        self.assertEqual(ID, M.elegir_id(self.p, "conjunto", "tibia", ef))
        self.assertEqual("de_pie_tibia_elementos_finitos", M.elegir_id(self.p, "de_pie", "tibia", ef))
        self.assertEqual("conjunto_tibia_elementos_finitos", M.elegir_id(self.p, "conjunto", "Tibia", ef))
        ocupar("conjunto_tibia_elementos_finitos", conjunto="conjunto", pieza="TIBIA")
        with self.assertRaises(Fallo):
            M.elegir_id(self.p, "conjunto", "Tibia", ef)
        self.assertRegex(M.elegir_id(self.p, "c", "eje ñ.2", ef), "^[a-z0-9_-]{1,64}$")
        with self.assertRaises(Fallo):
            M.elegir_id(self.p, "c", "x" * 60, ef)

    def test_el_cambio_sustituye_entera_la_de_antes(self):
        for con_cambio in (True, False):
            with self.subTest(con_cambio):
                base = self.t / str(con_cambio)
                (base / ID).mkdir(parents=True)
                (base / ID / "vieja").write_text("x")
                (base / ".n").mkdir()
                (base / ".n" / "nueva").write_text("y")
                with mock.patch.object(M, "_cambiar", M._cambiar if con_cambio else lambda a, b: False):
                    M.poner(base / ".n", base / ID)
                self.assertEqual([ID], os.listdir(base))
                self.assertEqual(["nueva"], os.listdir(base / ID))

    def hijo_de_mentira(self, al_acabar=None):
        """`_hijo` sin calcular: deja un simulacion.json con lo que lleva el de verdad y hace `al_acabar`."""
        def hijo(args):
            _, conjunto, pieza, ident, _, nueva, _ = args
            (Path(nueva) / "simulacion.json").write_text(json.dumps(
                {"id": ident, "conjunto": conjunto, "pieza": pieza, "tipo": "elementos_finitos"}), encoding="utf-8")
            if al_acabar is not None:
                al_acabar()
        return mock.patch.object(M, "_hijo", hijo)

    def en_proceso(self, *args) -> list:
        """Las líneas de `main`, corrido aquí mismo con un gmsh que no hace nada."""
        antes = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
        salida = io.StringIO()
        try:
            with mock.patch.object(M, "_gmsh", lambda: "gmsh"), contextlib.redirect_stdout(salida), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.rc = M.main(self.args(*args)[3:])
        finally:
            for s, f in antes.items():
                signal.signal(s, f)
        return [json.loads(x) for x in salida.getvalue().splitlines()]

    def test_dos_a_la_vez_de_la_misma_pieza_de_dos_conjuntos_quedan_las_dos(self):
        (self.p / "de_pie.json").write_bytes((self.p / "conjunto.json").read_bytes())
        otra = []

        def mientras():                                            # acaba la de «de_pie» mientras se calcula la otra
            with self.hijo_de_mentira():
                otra.extend(self.en_proceso("tibia", "elementos_finitos", "de_pie"))
        with self.hijo_de_mentira(mientras):
            esta = self.en_proceso("tibia", "elementos_finitos", "conjunto")
        self.assertEqual([{"hecho": {"id": ID}}], otra)
        self.assertEqual([{"hecho": {"id": f"conjunto_{ID}"}}], esta)
        for ident, conjunto in ((ID, "de_pie"), (f"conjunto_{ID}", "conjunto")):
            x = json.loads((self.sims / ident / "simulacion.json").read_text(encoding="utf-8"))
            self.assertEqual((ident, conjunto), (x["id"], x["conjunto"]))
        self.assertEqual([], ocultas(self.sims))

    def test_mientras_otro_guarda_se_espera_y_no_para_siempre(self):
        self.sims.mkdir()
        with M._turno(self.sims), mock.patch.object(M, "TURNO_S", 0.2), self.hijo_de_mentira():
            self.assertEqual("ocupado", self.en_proceso()[-1]["fallo"]["codigo"])
        with self.hijo_de_mentira():
            self.assertEqual([{"hecho": {"id": ID}}], self.en_proceso())

    def test_un_disco_que_falla_contesta_siempre_con_su_linea(self):
        for error, codigo in ((errno.EROFS, "sin_permiso"), (errno.EACCES, "sin_permiso"), (errno.ENOSPC, "sin_sitio"),
                              (errno.EIO, "interno")):
            with self.subTest(codigo, error=error), self.hijo_de_mentira(), \
                    mock.patch.object(M.tempfile, "mkdtemp", side_effect=OSError(error, "x")):
                x = self.en_proceso()
                self.assertEqual((1, codigo), (self.rc, x[-1]["fallo"]["codigo"]))
                self.assertFalse(self.sims.exists())

    # -- entero ----------------------------------------------------------------------------------------------------
    @requiere_gmsh
    def test_genera_la_tibia_como_la_lee_la_ventana_y_repetir_la_sustituye(self):
        self.sims.mkdir()
        (self.sims / ID).mkdir()
        (self.sims / ID / "simulacion.json").write_text(json.dumps(
            {"conjunto": "conjunto", "pieza": "tibia", "tipo": "elementos_finitos"}))
        (self.sims / ID / "sobra.bin").write_text("x")
        rc, x, err = self.correr(self.args())
        self.assertEqual(0, rc, err + json.dumps(x[-1], ensure_ascii=False))
        self.assertEqual({"hecho": {"id": ID}}, x[-1])
        self.assertEqual(list(range(len(x) - 1)), [y["hecho"] for y in x[:-1]])
        self.assertEqual({len(x) - 1}, {y["total"] for y in x[:-1]})
        self.assertTrue(all(y["fase"] for y in x[:-1]))
        self.nada_a_medias()
        c = self.sims / ID
        s = json.loads((c / "simulacion.json").read_text(encoding="utf-8"))
        self.assertEqual([], AC.errores_de_esquema(s, ESQUEMA))
        self.assertNotIn(str(self.p), json.dumps(s))                 # ninguna ruta de este equipo
        self.assertFalse((c / "sobra.bin").exists())
        self.assertEqual((ID, "conjunto", "tibia"), (s["id"], s["conjunto"], s["pieza"]))
        self.assertEqual(huella((self.p / "piezas/tibia.step").read_bytes()), s["pieza_sha256"])
        self.assertEqual({r: huella((self.p / r).read_bytes()) for r in (
            "conjunto.json", "cargas.json", SIMULA, "fichas/xl330-m288-t.json", "piezas/muslo.step", "piezas/tibia.step",
            "medidas/muslo.medir.json", "medidas/tibia.medir.json", "recibos/muslo.se_imprime.json",
            "recibos/tibia.se_imprime.json")}, {e["ruta"]: e["sha256"] for e in s["entradas"]})
        m = s["malla"]
        v = np.fromfile(c / m["vertices"], "<f4").reshape(-1, 3)
        t = np.fromfile(c / m["triangulos"], "<u4").reshape(-1, 3)
        self.assertEqual((m["n_vertices"], m["n_triangulos"]), (len(v), len(t)))
        self.assertEqual(len(v), t.max() + 1)
        a = v[t].astype(float)                                       # cerrada y con las normales hacia fuera
        volumen = np.einsum("ij,ij->i", a[:, 0], np.cross(a[:, 1], a[:, 2])).sum() / 6
        medida = json.loads((self.p / "medidas/tibia.medir.json").read_bytes())["datos"]
        self.assertAlmostEqual(1, volumen / medida["volumen_mm3"], delta=0.005)
        for k in s["campos"]:
            d = np.fromfile(c / k["fichero"], "<f4").reshape(len(v), k["componentes"]).astype(float)
            modulo = np.linalg.norm(d, axis=1)
            self.assertAlmostEqual(k["min"], modulo.min(), places=6)
            self.assertAlmostEqual(k["max"], modulo.max(), places=6)
        self.assertEqual(2, len(s["apoyos"]))
        for ap in s["apoyos"]:
            b = np.fromfile(c / ap["vertices"], np.uint8)
            self.assertEqual((len(v), {0, 1}), (len(b), set(b.tolist())))
        self.assertIn("iguales y contrarios a las cargas", s["comprobacion"]["texto"])
        self.assertNotIn("NO converge", s["comprobacion"]["texto"])
        self.assertLess(s["comprobacion"]["error_pct"], 10)
        self.assertTrue(all(len(y["texto"]) <= 200 for y in s["cargas"] + s["apoyos"]))
        # La ventana aparta entera una simulación con una carga que no sea «fuerza»: los pares van con los números.
        self.assertEqual({"fuerza"}, {c["tipo"] for c in s["cargas"]})
        self.assertIn("N·m", [n["unidad"] for n in s["numeros"]])


def vivo(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


if __name__ == "__main__":
    unittest.main()
