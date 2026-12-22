"""El fichero de ejecutores de ejemplo (trabajadores/ejecutores.ejemplo.json) y el trabajador lanzado por el núcleo de
verdad con él: `talos lanzar` desde la carpeta base, con `<repo>/.venv/bin` delante en el PATH (el `argv` es
`python -m …`, sin rutas), `TALOS_EJECUTORES` = el ejemplo y una `TALOS_ESTADO` propia de cada prueba.

El binario: `TALOS_BIN` o, si no está, nucleo/target/debug/talos desde la raíz. Sin binario, las que lo usan se saltan
con el motivo «falta el binario talos (TALOS_BIN o nucleo/target/debug/talos)» y trabajadores/probar.sh las cuenta
aparte. Si el núcleo responde `tope_no_disponible` (sin systemd de usuario o sin cgroup v2), se saltan con ese motivo.

- Sin Bambu Studio: una pieza en STEP sin ningún sólido → `rechazado / solido_no_valido`, salida 2 (la operación lo
  decide al sacar la malla del STEP, antes de abrir el proyecto o buscar el laminador); y, por la orden genérica
  (`talos se-imprime argumentos.json`, la cara de un agente), el caso `pieza-no-existe` de la tabla → error
  `entrada_ilegible`, salida 3, sin trabajo.
- Con Bambu Studio (solo con BAMBU_APPIMAGE): hueco_0_20 → `falla / fallas_en_gcode`, salida 1, con el recibo publicado
  contra contratos/, por `lanzar` y por la orden genérica; la misma petición dos veces → mismo trabajo, sin relanzar;
  la cadena nueva por la orden genérica, `se_imprime` del STEP de bloque_sano_step → `medir` con su recibo → «medido»
  (los dos trabajadores como procesos del núcleo, con sus topes), comparada con `se_imprime` de bloque_sano en STL; y
  cancelar a mitad de un laminado real → `cancelado`, sin procesos del trabajo ni `trabajos/<id>/tmp`.

Fallo esperado (del núcleo, para la ventana A): al cancelar, el núcleo mata el grupo con SIGKILL sin dar antes SIGTERM
al trabajador; el AppImage de Bambu Studio no llega a desmontar su imagen y queda un montaje FUSE muerto en
`trabajos/<id>/salida/laminado/.bambu_tmp_*/.mount_*` («Transport endpoint is not connected»). La prueba lo desmonta al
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

EJEMPLO = C.RAIZ / "trabajadores" / "ejecutores.ejemplo.json"
ESQUEMA_EJECUTORES = json.loads((C.CONTRATOS / "nucleo" / "ejecutores.schema.json").read_text(encoding="utf-8"))
SIN_BINARIO = "falta el binario talos (TALOS_BIN o nucleo/target/debug/talos)"
SIN_TOPE = ("el núcleo respondió tope_no_disponible: este equipo no tiene systemd de usuario o cgroup v2 para el tope "
            "de memoria")
ESPERA_MAX = 120         # s por trabajo: hueco_0_20 tarda ~1 s por el núcleo (medido el 29-11-2026)
ESPERA_LAMINANDO = 60    # s hasta ver a Bambu Studio laminando la placa (la etapa 2 empieza a ~0,3 s del lanzar)
ESPERA_MUERTOS = 20      # s hasta que no quede ningún proceso del trabajo tras cancelar (`cancelar` espera ≤ 10 s)


def binario() -> Path | None:
    ruta = os.environ.get("TALOS_BIN")
    p = (C.RAIZ / ruta) if ruta else C.RAIZ / "nucleo" / "target" / "debug" / "talos"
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
        self.orden = self.ejemplo["ordenes"]["se_imprime"]

    def test_el_ejemplo_cumple_el_esquema_de_ejecutores(self):
        errores = [f"{'/'.join(map(str, e.absolute_path)) or '(raíz)'}: {e.message}"
                   for e in Draft202012Validator(ESQUEMA_EJECUTORES).iter_errors(self.ejemplo)]
        self.assertEqual([], errores)

    def test_la_version_del_ejemplo_es_la_de_la_declaracion_de_la_orden(self):
        self.assertEqual(self.orden["version"], C.DECLARACION["version"],
                         "D-028: sube la versión de trabajadores/ejecutores.ejemplo.json a la de "
                         "contratos/ordenes/se_imprime.json")

    def test_el_argv_no_lleva_rutas_absolutas_ni_la_carpeta_personal(self):
        casa, usuario = str(Path.home()), Path.home().name
        for arg in self.orden["argv"]:
            with self.subTest(arg=arg):
                self.assertFalse(os.path.isabs(arg) or arg.startswith("~"), arg)
                self.assertNotIn(casa, arg)
                self.assertNotIn(usuario, Path(arg).parts)

    def test_pasa_bambu_appimage_al_trabajador(self):
        self.assertIn("BAMBU_APPIMAGE", self.orden["entorno"])


@requiere_talos
class PorElNucleo(unittest.TestCase):
    """t/base (desde donde se lanza) y t/estado (TALOS_ESTADO), nuevas en cada prueba."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="se_imprime_nucleo_", ignore_cleanup_errors=True)
        self.t = Path(self._tmp.name)
        self.base, self.estado = self.t / "base", self.t / "estado"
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
        env = {**os.environ, "TALOS_ESTADO": str(self.estado), "TALOS_EJECUTORES": str(EJEMPLO),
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

    def peticion(self, pieza: str, proyecto: str = "proyecto.3mf") -> str:
        (self.base / "peticion.json").write_text(json.dumps(
            {"formato": "talos-peticion/1", "orden": "se_imprime",
             "entradas": [{"papel": "pieza", "ruta": pieza}, {"papel": "proyecto", "ruta": proyecto}],
             "umbrales": {}, "parametros": {}}), encoding="utf-8")
        return "peticion.json"

    def lanzar(self, **kw) -> tuple:
        rc, s = self.talos("lanzar", "peticion.json", **kw)
        if s.get("codigo") == "tope_no_disponible":
            self.skipTest(SIN_TOPE)
        self.assertIn(rc, (0, 1, 2), s)
        self.assertIn("id_trabajo", s, s)
        return rc, s

    def esperar(self, ident: str, **kw) -> tuple:
        fin = time.monotonic() + ESPERA_MAX
        while True:
            rc, s = self.talos("estado", ident, "--esperar", "30", **kw)
            if rc != 75 or time.monotonic() > fin:
                return rc, s

    def neutro(self):
        from probetas import proyecto_neutro

        proyecto_neutro.generar(C.appimage(), self.base / "proyecto.3mf", trabajo=str(self.t / "neutro"))

    def orden_generica(self, argumentos: dict, orden: str = "se-imprime", **kw) -> tuple:
        """`talos <orden> argumentos.json --hasta-acabar` desde la base (la cara que usa un agente por terminal: los
        argumentos son los de la `entrada` de contratos/ordenes/<orden>.json) → (código de salida, JSON)."""
        (self.base / "argumentos.json").write_text(json.dumps(argumentos), encoding="utf-8")
        rc, s = self.talos(orden, "argumentos.json", "--hasta-acabar", **kw)
        if s.get("codigo") == "tope_no_disponible":
            self.skipTest(SIN_TOPE)
        return rc, s

    def test_el_caso_pieza_no_existe_por_la_orden_generica_es_el_error_de_la_tabla_sin_trabajo(self):
        caso = next(c for c in C.CASOS if c["id"] == "pieza-no-existe")
        LC.proyecto(self.base / "proyecto.3mf")
        rc, s = self.orden_generica({"piezas": caso["peticion"]["piezas"], "proyecto": "proyecto.3mf"}, sin_bambu=True)
        e = caso["espera"]
        self.assertEqual((s.get("formato"), s.get("estado"), s.get("codigo"), rc),
                         ("talos-estado/1", "error", e["error"], e["salida"]), s)
        self.assertIsNone(s.get("id_trabajo"))
        self.assertIn("no/existe.stl", s["mensaje"])
        self.assertFalse((self.estado / "trabajos").exists() and any((self.estado / "trabajos").iterdir()))

    @C.requiere_bambu
    def test_hueco_0_20_por_la_orden_generica_es_falla_con_salida_1(self):
        from probetas import hueco_0_20

        hueco_0_20.generar(self.base)
        self.neutro()
        rc, rec = self.orden_generica({"piezas": ["hueco_0_20.stl"], "proyecto": "proyecto.3mf"})
        self.assertEqual((rec.get("veredicto"), rec.get("codigo"), rc), ("falla", "fallas_en_gcode", 1),
                         json.dumps(rec, ensure_ascii=False)[:2000])
        self.assertEqual((rec["orden"], rec["version_orden"]), ("se_imprime", C.VERSION))
        self.assertEqual([(e["papel"], e["ruta"]) for e in rec["entradas"]],
                         [("pieza", "hueco_0_20.stl"), ("proyecto", "proyecto.3mf")])
        self.assertTrue((self.estado / "trabajos" / rec["id_trabajo"] / "recibo.json").is_file())

    def test_una_pieza_en_step_sin_solido_se_rechaza_sin_bambu_studio_con_salida_2(self):
        from probetas import pieza_step

        pieza_step.generar(self.base)
        LC.proyecto(self.base / "proyecto.3mf")
        self.peticion("pieza.step")
        rc, s = self.lanzar(sin_bambu=True)
        rc, rec = self.esperar(s["id_trabajo"], sin_bambu=True)
        self.assertEqual((rec.get("veredicto"), rec.get("codigo"), rc), ("rechazado", "solido_no_valido", 2),
                         json.dumps(rec, ensure_ascii=False)[:2000])
        self.assertEqual(rec["version_orden"], C.VERSION)

    @C.requiere_bambu
    def test_hueco_0_20_es_falla_con_salida_1_y_el_recibo_publicado_cumple_el_contrato(self):
        from probetas import hueco_0_20

        hueco_0_20.generar(self.base)
        self.neutro()
        self.peticion("hueco_0_20.stl")
        rc, s = self.lanzar()
        ident = s["id_trabajo"]
        self.assertIs(s.get("sin_tope"), False, s)
        rc, rec = self.esperar(ident)
        self.assertEqual((rec.get("veredicto"), rec.get("codigo"), rc), ("falla", "fallas_en_gcode", 1),
                         json.dumps(rec, ensure_ascii=False)[:2000])
        carpeta = self.estado / "trabajos" / ident
        self.assertEqual(rec["id_trabajo"], ident)
        self.assertEqual(rec["contexto"]["carpeta_base"], str(self.base))
        self.assertEqual(Path(rec["contexto"]["ruta_detalle"]), carpeta)
        self.assertEqual([(e["papel"], e["ruta"], e["sha256"]) for e in rec["entradas"]],
                         [(papel, ruta, C.huella((self.base / ruta).read_bytes()))
                          for papel, ruta in (("pieza", "hueco_0_20.stl"), ("proyecto", "proyecto.3mf"))])
        self.assertEqual(rec, json.loads((carpeta / "recibo.json").read_text(encoding="utf-8")))
        # Lo que escribió el trabajador frente a contratos/ (como en _comun.errores_de_contrato, que ya busca las
        # rutas de la base, de salida/, de la carpeta personal y del repo): sin id_trabajo, contexto ni entradas
        trabajo = {"id_trabajo": ident, "carpeta_base": str(self.base), "orden": "se_imprime",
                   "version_orden": C.VERSION, "entradas": rec["entradas"], "umbrales": {}}
        suyo = {k: v for k, v in rec.items() if k not in ("id_trabajo", "contexto", "entradas")}
        self.assertEqual([], C.errores_de_contrato(suyo, trabajo, carpeta / "salida"))
        texto = json.dumps(suyo, ensure_ascii=False)
        for ruta in (carpeta, self.estado, self.t):
            self.assertNotIn(str(ruta), texto)

    @C.requiere_bambu
    def test_la_cadena_se_imprime_de_un_step_y_medir_con_su_recibo_da_medido_por_el_nucleo(self):
        from probetas import bloque_sano, bloque_sano_step

        bloque_sano.generar(self.base)
        bloque_sano_step.generar(self.base)
        self.neutro()
        rc_stl, stl = self.orden_generica({"piezas": ["bloque_sano.stl"], "proyecto": "proyecto.3mf"})
        rc, step = self.orden_generica({"piezas": ["bloque_sano.step"], "proyecto": "proyecto.3mf"})
        for r, x in ((rc_stl, stl), (rc, step)):
            self.assertEqual((x.get("veredicto"), x.get("codigo"), r), ("pasa", "listo", 0),
                             json.dumps(x, ensure_ascii=False)[:2000])
        [m] = step["datos"]["mallas"]
        self.assertEqual(m["pieza"], "bloque_sano.step")
        # toda ruta de detalle del recibo (laminado, puerta, mallas) se sigue desde contexto.ruta_detalle (C7, D)
        for x in (stl, step):
            rutas = C.rutas_de_detalle(x)
            self.assertGreaterEqual(len(rutas), 5, rutas)
            for ruta in rutas:
                self.assertTrue((Path(x["contexto"]["ruta_detalle"]) / ruta).is_file(), ruta)
        (self.base / "recibos").mkdir()
        (self.base / "recibos" / "bloque.se_imprime.json").write_text(json.dumps(step, ensure_ascii=False))
        rc_m, med = self.orden_generica({"solido": "bloque_sano.step", "impresion": "recibos/bloque.se_imprime.json"},
                                        orden="medir")
        self.assertEqual((med.get("veredicto"), med.get("codigo"), rc_m), ("pasa", "medido", 0),
                         json.dumps(med, ensure_ascii=False)[:2000])
        self.assertEqual(med["datos"]["masa"]["valor_g"], step["datos"]["laminado"]["gramos_pieza"])
        huella = {e["papel"]: e["sha256"] for e in med["entradas"]}
        self.assertEqual(huella["solido"], next(e["sha256"] for e in step["entradas"] if e["papel"] == "pieza"))
        self.assertTrue((Path(med["contexto"]["ruta_detalle"]) / med["datos"]["malla"]["ruta"]).is_file())
        print(f"\n[núcleo] se_imprime bloque_sano: STL {stl['contexto']['segundos']:.2f} s "
              f"({stl['datos']['laminado']['gramos_pieza']} g), STEP {step['contexto']['segundos']:.2f} s "
              f"({step['datos']['laminado']['gramos_pieza']} g, {m['triangulos']} triángulos); medir con el recibo "
              f"{med['contexto']['segundos']:.2f} s", file=sys.stderr)

    @C.requiere_bambu
    def test_la_misma_peticion_dos_veces_es_el_mismo_trabajo_y_no_se_relanza(self):
        from probetas import hueco_0_20

        hueco_0_20.generar(self.base)
        self.neutro()
        self.peticion("hueco_0_20.stl")
        _, s = self.lanzar()
        rc1, rec1 = self.esperar(s["id_trabajo"])
        rc2, otra = self.lanzar()
        self.assertEqual(otra.get("id_trabajo"), s["id_trabajo"])
        self.assertEqual((rc2, otra), (rc1, rec1), "la segunda vez tiene que devolver el recibo guardado")
        self.assertEqual([p.name for p in (self.estado / "trabajos").iterdir()], [s["id_trabajo"]])
        registro = (self.estado / "trabajos" / s["id_trabajo"] / "registro.log").read_text(encoding="utf-8")
        self.assertEqual(registro.count("arrancado en el turno"), 1, registro)


@requiere_talos
@C.requiere_bambu
class CancelarLaminando(unittest.TestCase):
    """`talos cancelar` mientras Bambu Studio lamina placa_muchos_rasgos de 30 × 20 celdas (lamina ~3,7 s y la
    puerta tarda ~110 s más; medido el 29-11-2026): se cancela en cuanto Bambu Studio está en el ámbito del trabajo."""

    @classmethod
    def setUpClass(cls):
        from probetas import placa_muchos_rasgos

        p = PorElNucleo("setUp")
        p.setUp()
        cls.p, cls.t = p, p.t
        try:
            placa_muchos_rasgos.generar(p.base)
            p.neutro()
            p.peticion("placa_muchos_rasgos.stl")
            _, s = p.lanzar()
            cls.ident = s["id_trabajo"]
            cls.carpeta = p.estado / "trabajos" / cls.ident
            cls.ambito = Path((cls.carpeta / "ambito").read_text(encoding="utf-8").strip())
            fin = time.monotonic() + ESPERA_LAMINANDO
            while True:
                _, e = p.talos("estado", cls.ident)
                cls.antes = procesos_del_ambito(cls.ambito)
                bambu = [pid for pid, (_, orden) in cls.antes.items() if "BambuStudio" in orden]
                if (e.get("progreso") or {}).get("etapa") == 2 and bambu:
                    break
                if e.get("formato") == "talos-recibo/1" or time.monotonic() > fin:
                    raise AssertionError(f"no se vio a Bambu Studio laminando: {json.dumps(e)[:1000]}")
                time.sleep(0.05)
            cls.bambu = bambu
            cls.rc_cancelar, cls.cancelado = p.talos("cancelar", cls.ident)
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
        self.assertEqual((self.cancelado.get("codigo"), self.rc_cancelar), ("cancelado", 2), self.cancelado)
        self.assertEqual((self.rec.get("veredicto"), self.rec.get("codigo"), self.rc), ("no_evaluable", "cancelado", 2),
                         self.rec)
        progreso = [json.loads(ln) for ln in (self.carpeta / "progreso.jsonl").read_text().splitlines()]
        self.assertEqual(progreso[-1]["etapa"], 2, "el trabajo pasó del laminado antes de cancelarlo")
        self.assertEqual({}, self.quedan())
        self.assertEqual({}, procesos_del_ambito(self.ambito))
        self.assertEqual([], procesos_que_nombran(self.carpeta))
        self.assertFalse((self.carpeta / "tmp").exists())

    def test_cancelar_a_mitad_del_laminado_no_deja_montada_la_imagen_de_bambu_studio(self):
        # Hasta el 29-11-2026 el núcleo cancelaba con SIGKILL (cgroup.kill) sin SIGTERM antes y quedaba un FUSE muerto
        # en salida/laminado/.bambu_tmp_*/.mount_*. Desde D-036 (SIGTERM, gracia y después cgroup.kill; desmontar al
        # cerrar) no queda: medido con Bambu Studio 02.08.02.61 por la ventana A.
        self.assertEqual([], [str(Path(m).relative_to(self.carpeta)) for m in montajes_bajo(self.carpeta)])


if __name__ == "__main__":
    unittest.main()
