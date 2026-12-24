"""El fichero de ejecutores de ejemplo (workers/ejecutores.ejemplo.json) y el trabajador lanzado por el núcleo de
verdad con él: `talos submit` desde la carpeta base, con `<repo>/.venv/bin` delante en el PATH (el `argv` es
`python -m …`, sin rutas), `TALOS_EXECUTORS` = el ejemplo y una `TALOS_STATE` propia de cada prueba.

El binario: `TALOS_BIN` o, si no está, core/target/debug/talos desde la raíz. Sin binario, las que lo usan se saltan
con el motivo «falta el binario talos (TALOS_BIN o core/target/debug/talos)» y workers/probar.sh las cuenta
aparte. Si el núcleo responde `limit_not_available` (sin systemd de usuario o sin cgroup v2), se saltan con ese motivo.

- Sin Bambu Studio: una pieza en STEP sin ningún sólido → `rechazado / invalid_solid`, salida 2 (la operación lo
  decide al sacar la malla del STEP, antes de abrir el proyecto o buscar el laminador); y, por la orden genérica
  (`talos prints arguments.json`, la cara de un agente), el caso `pieza-no-existe` de la tabla → error
  `unreadable_input`, salida 3, sin trabajo.
- Con Bambu Studio (solo con BAMBU_APPIMAGE): hueco_0_20 → `falla / failures_in_gcode`, salida 1, con el recibo publicado
  contra contracts/, por `lanzar` y por la orden genérica; la misma petición dos veces → mismo trabajo, sin relanzar;
  la cadena nueva por la orden genérica, `prints` del STEP de bloque_sano_step → `measure` con su recibo → «medido»
  (los dos trabajadores como procesos del núcleo, con sus topes), comparada con `prints` de bloque_sano en STL; y
  cancelar a mitad de un laminado real → `cancelado`, sin procesos del trabajo ni `jobs/<id>/tmp`.

Fallo esperado (del núcleo, para la ventana A): al cancelar, el núcleo mata el grupo con SIGKILL sin dar antes SIGTERM
al trabajador; el AppImage de Bambu Studio no llega a desmontar su imagen y queda un montaje FUSE muerto en
`jobs/<id>/output/slicing/.bambu_tmp_*/.mount_*` («Transport endpoint is not connected»). La prueba lo desmonta al
acabar (`fusermount -u -z`)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator
from laminado import _comun as LC

from . import _comun as C

EJEMPLO = C.RAIZ / "workers" / "ejecutores.ejemplo.json"
ESQUEMA_EJECUTORES = json.loads((C.CONTRATOS / "core" / "executors.schema.json").read_text(encoding="utf-8"))
SIN_BINARIO = "falta el binario talos (TALOS_BIN o core/target/debug/talos)"
SIN_TOPE = ("el núcleo respondió limit_not_available: este equipo no tiene systemd de usuario o cgroup v2 para el tope "
            "de memoria")
ESPERA_MAX = 120         # s por trabajo: hueco_0_20 tarda ~1 s por el núcleo (medido el 29-11-2026)
ESPERA_LAMINANDO = 60    # s hasta ver a Bambu Studio laminando la placa (la etapa 2 empieza a ~0,3 s del lanzar)
ESPERA_MUERTOS = 20      # s hasta que no quede ningún proceso del trabajo tras cancelar (`cancel` espera ≤ 10 s)


def binario() -> Path | None:
    ruta = os.environ.get("TALOS_BIN")
    p = (C.RAIZ / ruta) if ruta else C.RAIZ / "core" / "target" / "debug" / "talos"
    return p if p.is_file() and os.access(p, os.X_OK) else None


requiere_talos = unittest.skipUnless(binario(), SIN_BINARIO)


def bin_del_entorno() -> str:
    """La carpeta del Python con talos_trabajadores instalado: <repo>/.venv/bin (la que va delante en el PATH)."""
    venv = C.RAIZ / ".venv" / "bin"
    return str(venv if (venv / "python").exists() else Path(sys.executable).parent)


def arranque(pid: int) -> str | None:
    """Hora de arranque del proceso (campo 22 de /proc/<pid>/stat), o None si ya no existe: distingue un PID reusado."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def procesos_del_ambito(ambito: Path) -> dict:
    """{pid: (arranque, orden)} de todo lo que hay en el ámbito del trabajo y sus subgrupos."""
    vivos = {}
    if not ambito.is_dir():
        return vivos
    for f in ambito.rglob("cgroup.procs"):
        try:
            pids = f.read_text().split()
        except OSError:
            continue
        for pid in map(int, pids):
            try:
                orden = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            except OSError:
                continue
            vivos[pid] = (arranque(pid), orden)
    return vivos


def procesos_que_nombran(ruta: Path) -> list:
    """PID de los procesos cuya orden lleva `ruta` (recorre /proc: no se encuentra a sí mismo como pgrep -f)."""
    out, aguja = [], str(ruta).encode()
    for d in Path("/proc").iterdir():
        if d.name.isdigit() and int(d.name) != os.getpid():
            try:
                if aguja in (d / "cmdline").read_bytes():
                    out.append(int(d.name))
            except OSError:
                continue
    return out


def montajes_bajo(ruta: Path) -> list:
    pre = str(ruta) + os.sep
    out = []
    for linea in Path("/proc/mounts").read_text().splitlines():
        punto = linea.split()[1].encode().decode("unicode_escape")
        if punto.startswith(pre):
            out.append(punto)
    return out


def desmontar_bajo(ruta: Path):
    orden = shutil.which("fusermount3") or shutil.which("fusermount")
    for punto in sorted(montajes_bajo(ruta), key=len, reverse=True):
        if orden:
            subprocess.run([orden, "-u", "-z", punto], capture_output=True, timeout=30)


class Ejemplo(unittest.TestCase):
    def setUp(self):
        self.ejemplo = json.loads(EJEMPLO.read_text(encoding="utf-8"))
        self.orden = self.ejemplo["commands"]["prints"]

    def test_el_ejemplo_cumple_el_esquema_de_ejecutores(self):
        errores = [f"{'/'.join(map(str, e.absolute_path)) or '(raíz)'}: {e.message}"
                   for e in Draft202012Validator(ESQUEMA_EJECUTORES).iter_errors(self.ejemplo)]
        self.assertEqual([], errores)

    def test_la_version_del_ejemplo_es_la_de_la_declaracion_de_la_orden(self):
        self.assertEqual(self.orden["version"], C.DECLARACION["version"],
                         "D-028: sube la versión de workers/ejecutores.ejemplo.json a la de "
                         "contracts/commands/prints.json")

    def test_el_argv_no_lleva_rutas_absolutas_ni_la_carpeta_personal(self):
        casa, usuario = str(Path.home()), Path.home().name
        for arg in self.orden["argv"]:
            with self.subTest(arg=arg):
                self.assertFalse(os.path.isabs(arg) or arg.startswith("~"), arg)
                self.assertNotIn(casa, arg)
                self.assertNotIn(usuario, Path(arg).parts)

    def test_pasa_bambu_appimage_al_trabajador(self):
        self.assertIn("BAMBU_APPIMAGE", self.orden["env"])


@requiere_talos
class PorElNucleo(unittest.TestCase):
    """t/base (desde donde se lanza) y t/status (TALOS_STATE), nuevas en cada prueba."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="se_imprime_nucleo_", ignore_cleanup_errors=True)
        self.t = Path(self._tmp.name)
        self.base, self.estado = self.t / "base", self.t / "status"
        self.base.mkdir()
        self.estado.mkdir()
        self.addCleanup(self._limpiar)

    def _limpiar(self):
        desmontar_bajo(self.t)
        for raiz, dirs, ficheros in os.walk(self.t):
            for n in dirs + ficheros:
                p = os.path.join(raiz, n)
                if not os.path.islink(p):
                    os.chmod(p, 0o700)
        self._tmp.cleanup()

    def talos(self, *args, sin_bambu: bool = False, timeout: float = ESPERA_MAX) -> tuple:
        env = {**os.environ, "TALOS_STATE": str(self.estado), "TALOS_EXECUTORS": str(EJEMPLO),
               "PATH": bin_del_entorno() + os.pathsep + os.environ.get("PATH", "")}
        if sin_bambu:
            env.pop("BAMBU_APPIMAGE", None)
        r = subprocess.run([str(binario()), *args], cwd=self.base, env=env, capture_output=True, text=True,
                           timeout=timeout)
        try:
            salida = json.loads(r.stdout)
        except ValueError:
            self.fail(f"talos {' '.join(args)} no dio JSON (código {r.returncode}): {r.stdout[:500]} {r.stderr[:500]}")
        return r.returncode, salida

    def peticion(self, pieza: str, proyecto: str = "project.3mf") -> str:
        (self.base / "request.json").write_text(json.dumps(
            {"format": "talos-request/1", "command": "prints",
             "inputs": [{"role": "part", "path": pieza}, {"role": "project", "path": proyecto}],
             "thresholds": {}, "parameters": {}}), encoding="utf-8")
        return "request.json"

    def lanzar(self, **kw) -> tuple:
        rc, s = self.talos("submit", "request.json", **kw)
        if s.get("code") == "limit_not_available":
            self.skipTest(SIN_TOPE)
        self.assertIn(rc, (0, 1, 2), s)
        self.assertIn("job_id", s, s)
        return rc, s

    def esperar(self, ident: str, **kw) -> tuple:
        fin = time.monotonic() + ESPERA_MAX
        while True:
            rc, s = self.talos("status", ident, "--wait", "30", **kw)
            if rc != 75 or time.monotonic() > fin:
                return rc, s

    def neutro(self):
        from test_parts import proyecto_neutro

        proyecto_neutro.generar(C.appimage(), self.base / "project.3mf", trabajo=str(self.t / "neutro"))

    def orden_generica(self, argumentos: dict, orden: str = "prints", **kw) -> tuple:
        """`talos <orden> arguments.json --until-done` desde la base (la cara que usa un agente por terminal: los
        argumentos son los de la `entrada` de contracts/commands/<command>.json) → (código de salida, JSON)."""
        (self.base / "arguments.json").write_text(json.dumps(argumentos), encoding="utf-8")
        rc, s = self.talos(orden, "arguments.json", "--until-done", **kw)
        if s.get("code") == "limit_not_available":
            self.skipTest(SIN_TOPE)
        return rc, s

    def test_el_caso_pieza_no_existe_por_la_orden_generica_es_el_error_de_la_tabla_sin_trabajo(self):
        caso = next(c for c in C.CASOS if c["id"] == "pieza-no-existe")
        LC.proyecto(self.base / "project.3mf")
        rc, s = self.orden_generica({"parts": caso["request"]["parts"], "project": "project.3mf"}, sin_bambu=True)
        e = caso["expected"]
        self.assertEqual((s.get("format"), s.get("status"), s.get("code"), rc),
                         ("talos-status/1", "error", e["error"], e["exit_code"]), s)
        self.assertIsNone(s.get("job_id"))
        self.assertIn("no/existe.stl", s["message"])
        self.assertFalse((self.estado / "jobs").exists() and any((self.estado / "jobs").iterdir()))

    @C.requiere_bambu
    def test_hueco_0_20_por_la_orden_generica_es_falla_con_salida_1(self):
        from test_parts import hueco_0_20

        hueco_0_20.generar(self.base)
        self.neutro()
        rc, rec = self.orden_generica({"parts": ["hueco_0_20.stl"], "project": "project.3mf"})
        self.assertEqual((rec.get("verdict"), rec.get("code"), rc), ("fails", "failures_in_gcode", 1),
                         json.dumps(rec, ensure_ascii=False)[:2000])
        self.assertEqual((rec["command"], rec["command_version"]), ("prints", C.VERSION))
        self.assertEqual([(e["role"], e["path"]) for e in rec["inputs"]],
                         [("part", "hueco_0_20.stl"), ("project", "project.3mf")])
        self.assertTrue((self.estado / "jobs" / rec["job_id"] / "receipt.json").is_file())

    def test_una_pieza_en_step_sin_solido_se_rechaza_sin_bambu_studio_con_salida_2(self):
        from test_parts import pieza_step

        pieza_step.generar(self.base)
        LC.proyecto(self.base / "project.3mf")
        self.peticion("pieza.step")
        rc, s = self.lanzar(sin_bambu=True)
        rc, rec = self.esperar(s["job_id"], sin_bambu=True)
        self.assertEqual((rec.get("verdict"), rec.get("code"), rc), ("rejected", "invalid_solid", 2),
                         json.dumps(rec, ensure_ascii=False)[:2000])
        self.assertEqual(rec["command_version"], C.VERSION)

    @C.requiere_bambu
    def test_hueco_0_20_es_falla_con_salida_1_y_el_recibo_publicado_cumple_el_contrato(self):
        from test_parts import hueco_0_20

        hueco_0_20.generar(self.base)
        self.neutro()
        self.peticion("hueco_0_20.stl")
        rc, s = self.lanzar()
        ident = s["job_id"]
        self.assertIs(s.get("without_limit"), False, s)
        rc, rec = self.esperar(ident)
        self.assertEqual((rec.get("verdict"), rec.get("code"), rc), ("fails", "failures_in_gcode", 1),
                         json.dumps(rec, ensure_ascii=False)[:2000])
        carpeta = self.estado / "jobs" / ident
        self.assertEqual(rec["job_id"], ident)
        self.assertEqual(rec["context"]["base_folder"], str(self.base))
        self.assertEqual(Path(rec["context"]["detail_path"]), carpeta)
        self.assertEqual([(e["role"], e["path"], e["sha256"]) for e in rec["inputs"]],
                         [(papel, ruta, C.huella((self.base / ruta).read_bytes()))
                          for papel, ruta in (("part", "hueco_0_20.stl"), ("project", "project.3mf"))])
        self.assertEqual(rec, json.loads((carpeta / "receipt.json").read_text(encoding="utf-8")))
        # Lo que escribió el trabajador frente a contracts/ (como en _comun.errores_de_contrato, que ya busca las
        # rutas de la base, de output/, de la carpeta personal y del repo): sin job_id, contexto ni entradas
        trabajo = {"job_id": ident, "base_folder": str(self.base), "command": "prints",
                   "command_version": C.VERSION, "inputs": rec["inputs"], "thresholds": {}}
        suyo = {k: v for k, v in rec.items() if k not in ("job_id", "context", "inputs")}
        self.assertEqual([], C.errores_de_contrato(suyo, trabajo, carpeta / "output"))
        texto = json.dumps(suyo, ensure_ascii=False)
        for ruta in (carpeta, self.estado, self.t):
            self.assertNotIn(str(ruta), texto)

    @C.requiere_bambu
    def test_la_cadena_se_imprime_de_un_step_y_medir_con_su_recibo_da_medido_por_el_nucleo(self):
        from test_parts import bloque_sano, bloque_sano_step

        bloque_sano.generar(self.base)
        bloque_sano_step.generar(self.base)
        self.neutro()
        rc_stl, stl = self.orden_generica({"parts": ["bloque_sano.stl"], "project": "project.3mf"})
        rc, step = self.orden_generica({"parts": ["bloque_sano.step"], "project": "project.3mf"})
        for r, x in ((rc_stl, stl), (rc, step)):
            self.assertEqual((x.get("verdict"), x.get("code"), r), ("passes", "ready", 0),
                             json.dumps(x, ensure_ascii=False)[:2000])
        [m] = step["data"]["meshes"]
        self.assertEqual(m["part"], "bloque_sano.step")
        # toda ruta de detalle del recibo (laminado, puerta, mallas) se sigue desde context.detail_path (C7, D)
        for x in (stl, step):
            rutas = C.rutas_de_detalle(x)
            self.assertGreaterEqual(len(rutas), 5, rutas)
            for ruta in rutas:
                self.assertTrue((Path(x["context"]["detail_path"]) / ruta).is_file(), ruta)
        (self.base / "receipts").mkdir()
        (self.base / "receipts" / "bloque.prints.json").write_text(json.dumps(step, ensure_ascii=False))
        rc_m, med = self.orden_generica({"solid": "bloque_sano.step", "print_receipt": "receipts/bloque.prints.json"},
                                        orden="measure")
        self.assertEqual((med.get("verdict"), med.get("code"), rc_m), ("passes", "measured", 0),
                         json.dumps(med, ensure_ascii=False)[:2000])
        self.assertEqual(med["data"]["mass"]["value_g"], step["data"]["slicing"]["part_g"])
        huella = {e["role"]: e["sha256"] for e in med["inputs"]}
        self.assertEqual(huella["solid"], next(e["sha256"] for e in step["inputs"] if e["role"] == "part"))
        self.assertTrue((Path(med["context"]["detail_path"]) / med["data"]["mesh"]["path"]).is_file())
        print(f"\n[núcleo] prints bloque_sano: STL {stl['context']['seconds']:.2f} s "
              f"({stl['data']['slicing']['part_g']} g), STEP {step['context']['seconds']:.2f} s "
              f"({step['data']['slicing']['part_g']} g, {m['triangles']} triángulos); medir con el recibo "
              f"{med['context']['seconds']:.2f} s", file=sys.stderr)

    @C.requiere_bambu
    def test_la_misma_peticion_dos_veces_es_el_mismo_trabajo_y_no_se_relanza(self):
        from test_parts import hueco_0_20

        hueco_0_20.generar(self.base)
        self.neutro()
        self.peticion("hueco_0_20.stl")
        _, s = self.lanzar()
        rc1, rec1 = self.esperar(s["job_id"])
        rc2, otra = self.lanzar()
        self.assertEqual(otra.get("job_id"), s["job_id"])
        self.assertEqual((rc2, otra), (rc1, rec1), "la segunda vez tiene que devolver el recibo guardado")
        self.assertEqual([p.name for p in (self.estado / "jobs").iterdir()], [s["job_id"]])
        registro = (self.estado / "jobs" / s["job_id"] / "log.txt").read_text(encoding="utf-8")
        self.assertEqual(registro.count("started in slot"), 1, registro)


@requiere_talos
@C.requiere_bambu
class CancelarLaminando(unittest.TestCase):
    """`talos cancel` mientras Bambu Studio lamina placa_muchos_rasgos de 30 × 20 celdas (lamina ~3,7 s y la
    puerta tarda ~110 s más; medido el 29-11-2026): se cancela en cuanto Bambu Studio está en el ámbito del trabajo."""

    @classmethod
    def setUpClass(cls):
        from test_parts import placa_muchos_rasgos

        p = PorElNucleo("setUp")
        p.setUp()
        cls.p, cls.t = p, p.t
        try:
            placa_muchos_rasgos.generar(p.base)
            p.neutro()
            p.peticion("placa_muchos_rasgos.stl")
            _, s = p.lanzar()
            cls.ident = s["job_id"]
            cls.carpeta = p.estado / "jobs" / cls.ident
            cls.ambito = Path((cls.carpeta / "ambito").read_text(encoding="utf-8").strip())
            fin = time.monotonic() + ESPERA_LAMINANDO
            while True:
                _, e = p.talos("status", cls.ident)
                cls.antes = procesos_del_ambito(cls.ambito)
                bambu = [pid for pid, (_, orden) in cls.antes.items() if "BambuStudio" in orden]
                if (e.get("progress") or {}).get("stage") == 2 and bambu:
                    break
                if e.get("format") == "talos-receipt/1" or time.monotonic() > fin:
                    raise AssertionError(f"no se vio a Bambu Studio laminando: {json.dumps(e)[:1000]}")
                time.sleep(0.05)
            cls.bambu = bambu
            cls.rc_cancelar, cls.cancelado = p.talos("cancel", cls.ident)
            cls.rc, cls.rec = p.esperar(cls.ident)
            fin = time.monotonic() + ESPERA_MUERTOS
            while time.monotonic() < fin and (cls.quedan() or procesos_que_nombran(cls.carpeta)):
                time.sleep(0.1)
        except BaseException:
            p.doCleanups()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.p.doCleanups()

    @classmethod
    def quedan(cls) -> dict:
        """De los procesos que había en el ámbito antes de cancelar, los que siguen vivos (mismo PID y arranque)."""
        return {pid: orden for pid, (inicio, orden) in cls.antes.items() if inicio and arranque(pid) == inicio}

    def test_cancelar_a_mitad_del_laminado_da_cancelado_y_no_deja_procesos_ni_tmp(self):
        self.assertTrue(self.bambu)
        self.assertEqual((self.cancelado.get("code"), self.rc_cancelar), ("canceled", 2), self.cancelado)
        self.assertEqual((self.rec.get("verdict"), self.rec.get("code"), self.rc), ("not_evaluable", "canceled", 2),
                         self.rec)
        progreso = [json.loads(ln) for ln in (self.carpeta / "progress.jsonl").read_text().splitlines()]
        self.assertEqual(progreso[-1]["stage"], 2, "el trabajo pasó del laminado antes de cancelarlo")
        self.assertEqual({}, self.quedan())
        self.assertEqual({}, procesos_del_ambito(self.ambito))
        self.assertEqual([], procesos_que_nombran(self.carpeta))
        self.assertFalse((self.carpeta / "tmp").exists())

    def test_cancelar_a_mitad_del_laminado_no_deja_montada_la_imagen_de_bambu_studio(self):
        # Hasta el 29-11-2026 el núcleo cancelaba con SIGKILL (cgroup.kill) sin SIGTERM antes y quedaba un FUSE muerto
        # en output/slicing/.bambu_tmp_*/.mount_*. Desde D-036 (SIGTERM, gracia y después cgroup.kill; desmontar al
        # cerrar) no queda: medido con Bambu Studio 02.08.02.61 por la ventana A.
        self.assertEqual([], [str(Path(m).relative_to(self.carpeta)) for m in montajes_bajo(self.carpeta)])


if __name__ == "__main__":
    unittest.main()
