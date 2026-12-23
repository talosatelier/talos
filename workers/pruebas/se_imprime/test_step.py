"""Piezas en STEP (se_imprime 0.5.0), con un laminador falso: un STEP se pasa a malla con el mismo código y las mismas
constantes que medir (los mismos bytes que saca medir del mismo STEP), esa malla se escribe en salida/malla/, se lamina
y se mira como un STL, y el recibo dice cuál fue (`datos.mallas`, la tolerancia en `umbrales`, `alcance`). Un STEP que
no es un sólido cerrado se rechaza con `solido_no_valido` sin laminar; lo que no es STL ni STEP, con
`formato_no_admitido`. Laminar un STL no importa cadquery; sin cadquery, un STEP no da recibo."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from laminado import _comun as LC
from medir import _comun as MC

from test_parts import pieza_step

from .test_codigos import ConHecho

ALTO = 0.2 * 12                     # el del cubo sintético de puerta._comun.cubo_3mf (12 capas)


def falso_del_cubo(t: Path, hecho: Path) -> Path:
    """Laminador falso que deja el 3MF laminado sintético `hecho` (el del cubo)."""
    return MC.SC.falso_que_deja(t, hecho)


def cubo_step(destino: Path, z0: float = 0.0, lado: float = 10.0) -> Path:
    """El cubo del laminado sintético (10 × 10 × 2,4 en 0…10, 0…10) en STEP, con su base en z0."""
    return MC.step(MC.caja(0, 0, z0, lado, lado, z0 + ALTO), destino)


class Step(ConHecho):
    def con_step(self, ruta: str = "cubo.step", **kw) -> tuple:
        """(recibo, trabajo, salida) de laminar el STEP del cubo con el laminado sintético del cubo."""
        hecho = self.hecho()
        cubo_step(self.lanzar / ruta, **kw)
        proy = self.proyecto()
        return self.correr([("pieza", ruta), ("proyecto", proy)], appimage=falso_del_cubo(self.t, hecho[0]),
                           nombre=f"step_{ruta.replace('/', '_')}")

    def test_un_step_del_cubo_se_lamina_como_su_stl_y_el_recibo_dice_su_malla(self):
        t0 = time.monotonic()
        stl = self.lamina(self.hecho())[0]
        t_stl = time.monotonic() - t0
        t0 = time.monotonic()
        rec, trabajo, salida = self.con_step()
        t_step = time.monotonic() - t0
        print(f"\n[se_imprime] con laminador falso: STL {t_stl:.2f} s, STEP {t_step:.2f} s", file=sys.stderr)
        self.assertEqual((rec["veredicto"], rec["codigo"], rec["mensaje"]), (stl["veredicto"], stl["codigo"],
                                                                             stl["mensaje"]))
        self.assertEqual(rec["codigo"], "listo")
        [m] = rec["datos"]["mallas"]
        self.assertEqual(set(m), {"pieza", "ruta", "sha256", "triangulos", "tolerancia_mm"})
        self.assertEqual((m["pieza"], m["ruta"], m["tolerancia_mm"]), ("cubo.step", "salida/malla/cubo.stl", 0.01))
        f = salida.parent / m["ruta"]                         # contexto.ruta_detalle = la carpeta de salida/
        crudo = f.read_bytes()
        self.assertEqual(int.from_bytes(crudo[80:84], "little"), m["triangulos"])
        self.assertEqual(m["triangulos"], 12)
        self.assertEqual(m["sha256"], MC.SC.huella(crudo))
        self.assertEqual([p.name for p in f.parent.iterdir()], ["cubo.stl"])          # sin temporales
        self.assertEqual(rec["datos"]["laminado"]["piezas"], ["cubo.step"])
        self.assertNotIn("mallas", stl["datos"])
        u = rec["umbrales"]["tolerancia_malla_mm"]
        self.assertEqual((u["valor"], u["unidad"], u["origen"]), (0.01, "mm", "decision_herramienta"))
        self.assertEqual(rec["umbrales"]["tolerancia_angular_malla_rad"]["valor"], 0.1)
        self.assertNotIn("tolerancia_malla_mm", stl["umbrales"])
        sobre = rec["alcance"]["medido_sobre"]
        self.assertIn("cubo.step", sobre)
        self.assertIn("the mesh made from the STEP with OCCT was sliced and checked (tolerance 0.01 mm", sobre)
        self.assertTrue(any(x.startswith("the part between the mesh and the STEP") for x in rec["alcance"]["no_cubre"]))
        self.assertEqual(trabajo["entradas"][0]["papel"], "pieza")

    def test_la_malla_es_la_que_saca_medir_del_mismo_step_byte_a_byte(self):
        rec, _, salida = self.con_step()
        base = self.t / "medir" / "entradas"
        base.mkdir(parents=True)
        trabajo = MC.montar(self.lanzar, base, [("solido", "cubo.step")])
        med = MC.medir(trabajo, base, self.t / "medir" / "salida")
        m = rec["datos"]["mallas"][0]
        self.assertEqual(med["datos"]["malla"]["sha256"], m["sha256"])
        self.assertEqual((self.t / "medir" / med["datos"]["malla"]["ruta"]).read_bytes(),
                         (salida.parent / m["ruta"]).read_bytes())

    def test_un_step_bajo_la_cama_no_apoya_y_uno_mayor_que_la_cama_no_cabe_sin_laminar(self):
        LC.proyecto(self.lanzar / "proyecto.3mf")
        cubo_step(self.lanzar / "hundido.step", z0=-1.0)
        cubo_step(self.lanzar / "enorme.stp", lado=400.0)
        for ruta, codigo in (("hundido.step", "pieza_no_apoya"), ("enorme.stp", "pieza_no_cabe")):
            with self.subTest(pieza=ruta):
                rec = self.sin_laminar([("pieza", ruta), ("proyecto", "proyecto.3mf")], nombre=ruta)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("falla", codigo), rec["mensaje"])
                self.assertEqual([x["pieza"] for x in rec["datos"]["mallas"]], [ruta])
        self.assertIn("z = −1", self.sin_laminar([("pieza", "hundido.step"), ("proyecto", "proyecto.3mf")],
                                                 nombre="otra")["mensaje"])

    def test_un_step_que_no_es_un_solido_cerrado_es_solido_no_valido_sin_laminar(self):
        LC.proyecto(self.lanzar / "proyecto.3mf")
        pieza_step.generar(self.lanzar)                               # cabecera ISO 10303-21 sin geometría
        entero = cubo_step(self.lanzar / "entero.step").read_bytes()
        (self.lanzar / "cortado.step").write_bytes(entero[:len(entero) // 2])
        MC.stl(MC.cubo(), self.lanzar / "stl_con_otro_nombre.step")
        MC.step(MC.cq.Shell.makeShell(MC.cubo().Faces()[:5]), self.lanzar / "abierto.step")
        MC.step(MC.cq.Compound.makeCompound([MC.cubo(), MC.caja(30, 0, 0, 40, 10, 10)]), self.lanzar / "dos.STEP")
        motivos = {"pieza.step": "OCCT", "cortado.step": "cut short", "stl_con_otro_nombre.step": "header",
                   "abierto.step": "it has no solid", "dos.STEP": "it has 2 solids"}
        for ruta, motivo in motivos.items():
            with self.subTest(pieza=ruta):
                rec = self.sin_laminar([("pieza", ruta), ("proyecto", "proyecto.3mf")], nombre=ruta)
                self.assertEqual((rec["veredicto"], rec["codigo"]), ("rechazado", "solido_no_valido"), rec["mensaje"])
                self.assertTrue(rec["mensaje"].startswith(f"The part {ruta} is not a valid STEP solid: "),
                                rec["mensaje"])
                self.assertIn(motivo, rec["mensaje"])
                self.assertEqual(rec["que_si_funcionaria"], MC.SC.DECLARADOS["solido_no_valido"]["que_si_funcionaria"])
                self.assertEqual(rec["datos"], {"laminado": None, "puerta": None})
                self.assertEqual(list((self.t / ruta / "salida").rglob("*.stl")), [])

    def test_lo_que_no_es_stl_ni_step_es_formato_no_admitido(self):
        LC.proyecto(self.lanzar / "proyecto.3mf")
        for ruta in ("pieza.obj", "pieza", "pieza.3mf"):
            with self.subTest(pieza=ruta):
                (self.lanzar / ruta).write_bytes(b"v 0 0 0\n")
                rec = self.sin_laminar([("pieza", ruta), ("proyecto", "proyecto.3mf")], nombre=ruta.replace(".", "_"))
                self.assertEqual((rec["veredicto"], rec["codigo"], rec["mensaje"]),
                                 ("rechazado", "formato_no_admitido", f"The part {ruta} is neither an STL nor a STEP."))
                self.assertEqual(rec["que_si_funcionaria"], "Export the part to STEP (one solid) or to STL.")

    def test_un_stl_y_dos_step_del_mismo_nombre_son_partes_y_cada_step_lleva_su_malla(self):
        hecho = self.hecho()
        cubo_step(self.lanzar / "a" / "parte.step")
        cubo_step(self.lanzar / "b" / "parte.step")
        rec, _, salida = self.correr([("pieza", hecho[1]), ("pieza", "a/parte.step"), ("pieza", "b/parte.step"),
                                      ("proyecto", self.proyecto())], appimage=falso_del_cubo(self.t, hecho[0]))
        self.assertEqual(rec["datos"]["laminado"]["piezas"], [hecho[1], "a/parte.step", "b/parte.step"])
        self.assertEqual([(m["pieza"], m["ruta"]) for m in rec["datos"]["mallas"]],
                         [("a/parte.step", "salida/malla/a/parte.stl"), ("b/parte.step", "salida/malla/b/parte.stl")])
        for m in rec["datos"]["mallas"]:
            self.assertTrue((salida.parent / m["ruta"]).is_file(), m["ruta"])
        self.assertIn(f"{hecho[1]}, a/parte.step, b/parte.step", rec["alcance"]["medido_sobre"])


class Cadquery(ConHecho):
    def peticion_en_disco(self, entradas: list) -> tuple:
        base, salida = self.t / "trabajo" / "entradas", self.t / "trabajo" / "salida"
        base.mkdir(parents=True)
        trabajo = MC.SC.montar(self.lanzar, base, entradas)
        (self.t / "peticion.json").write_text(json.dumps(trabajo))
        return self.t / "peticion.json", salida

    def test_laminar_un_stl_no_importa_cadquery(self):
        hecho = self.hecho()
        pet, salida = self.peticion_en_disco([("pieza", hecho[1]), ("proyecto", self.proyecto())])
        falso = falso_del_cubo(self.t, hecho[0])
        guion = ("import json, sys; from pathlib import Path; from talos_trabajadores.se_imprime import se_imprime; "
                 "t = json.loads(Path(sys.argv[1]).read_text()); "
                 "r = se_imprime(t, Path(t['carpeta_base']), Path(sys.argv[2]), appimage=sys.argv[3]); "
                 "print(json.dumps([r['codigo'], sorted(m for m in sys.modules if m.split('.')[0] in "
                 "('cadquery', 'OCP'))]))")
        r = subprocess.run([sys.executable, "-c", guion, str(pet), str(salida), str(falso)], capture_output=True,
                           text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), ["listo", []])

    def test_sin_cadquery_un_step_no_da_recibo_y_el_trabajador_sale_con_2_y_una_linea(self):
        cubo_step(self.lanzar / "cubo.step")
        pet, salida = self.peticion_en_disco([("pieza", "cubo.step"), ("proyecto", self.proyecto())])
        sin = ("import runpy, sys; sys.modules['cadquery'] = None; sys.modules['OCP'] = None; "
               "sys.argv = ['se_imprime'] + sys.argv[1:]; "
               "runpy.run_module('talos_trabajadores.se_imprime', run_name='__main__')")
        env = {"PATH": "/usr/bin:/bin", "BAMBU_APPIMAGE": str(LC.falso_que_lamina(self.t)), "HOME": str(self.t),
               "LANG": "C.UTF-8"}
        r = subprocess.run([sys.executable, "-c", sin, str(pet), str(salida)], capture_output=True, text=True,
                           timeout=300, env=env)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn("cadquery is missing", r.stderr)
        self.assertFalse((salida / "recibo.json").exists())
        self.assertEqual(LC.llamadas(self.t), [])


if __name__ == "__main__":
    import unittest

    unittest.main()
