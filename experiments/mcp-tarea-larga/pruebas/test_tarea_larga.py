"""Pruebas de control del experimento B3 (D-008): una llamada MCP larga en dos caras.

Cada prueba arranca el binario `tarea-larga` de verdad y le habla por stdio con
el cliente crudo de `cliente_crudo.py`. Todo lo que escriben (carpeta de estado,
registro, salidas de error) queda en una carpeta temporal propia que se borra al
acabar; los procesos se buscan y se matan por PID.

Umbrales de tiempo holgados: la máquina va cargada.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from cliente_crudo import (
    BINARIO,
    EXT_TAREAS,
    VERSION_ANTIGUA,
    VERSION_NUEVA,
    Servidor,
    Sesion,
    campos_stat,
    es_error_de_herramienta,
    esperar_que_muera,
    matar_pid,
    pids_con_entorno,
    pids_con_marca,
    texto_json,
    vivo,
)

HORA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")
ID_TRABAJO = re.compile(r"^[0-9a-f]{16}$")
# rmcp 3.12.0 espera hasta 5 s a las llamadas en curso tras el fin de entrada
# (`serve_inner`, `drain_timeout` de `QuitReason::Closed`).
ESPERA_DE_RMCP_AL_CERRAR_S = 5


class Base(unittest.TestCase):
    MODO = "nuevo"

    def setUp(self):
        if not BINARIO.exists():
            self.fail(f"the binary {BINARIO} is missing: build it first with `cargo build --locked`")
        self.tmp = Path(tempfile.mkdtemp(prefix="talos-tarea-larga-"))
        self.estado = self.tmp / "estado"
        self.registro = self.tmp / "registro.jsonl"
        self.servidores = []
        self.addCleanup(self._limpiar)

    def _limpiar(self):
        for servidor in self.servidores:
            servidor.matar()
        restos = pids_con_marca(str(self.tmp))
        for pid in restos:
            matar_pid(pid)
        for pid in restos:
            esperar_que_muera(pid, 5)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def arrancar(self, con_estado=True, con_registro=True, prefijo=()):
        args = []
        if con_estado:
            args += ["--estado", str(self.estado)]
        if con_registro:
            args += ["--registro", str(self.registro)]
        servidor = Servidor(args, self.tmp, f"servidor-{len(self.servidores) + 1}", prefijo=prefijo)
        self.servidores.append(servidor)
        sesion = Sesion(servidor, self.MODO)
        self.saludo = sesion.arrancar()
        return sesion

    def lineas_del_registro(self):
        return [json.loads(linea) for linea in self.registro.read_text().splitlines() if linea.strip()]

    def estado_en_disco(self, id_trabajo):
        return json.loads((self.estado / "trabajos" / id_trabajo / "estado.json").read_text())

    def esperar_pid_del_trabajo(self, id_trabajo, plazo=10):
        limite = time.monotonic() + plazo
        while time.monotonic() < limite:
            try:
                pid = self.estado_en_disco(id_trabajo).get("pid")
            except (OSError, ValueError):
                pid = None
            if isinstance(pid, int):
                return pid
            time.sleep(0.05)
        self.fail(f"the job {id_trabajo} did not write its pid in {plazo} s")

    def lanzar(self, sesion, segundos, paso_s=1):
        respuesta, _, tardanza = sesion.llamar("lanzar", {"segundos": segundos, "paso_s": paso_s})
        self.assertNotIn("error", respuesta)
        self.assertFalse(es_error_de_herramienta(respuesta), respuesta)
        lanzado = texto_json(respuesta)
        self.assertRegex(lanzado["id"], ID_TRABAJO)
        self.assertEqual(lanzado["estado"], "en_cola")
        return lanzado["id"], tardanza


class Comunes:
    """Pruebas que valen igual con el saludo nuevo (2026-07-28) y con el antiguo (initialize)."""

    TOKEN = "control-3"

    def test_anuncia_las_cuatro_herramientas_con_sus_esquemas(self):
        sesion = self.arrancar()
        respuesta, _, _ = sesion.pedir("tools/list", {})
        herramientas = {h["name"]: h for h in respuesta["result"]["tools"]}
        self.assertEqual(set(herramientas), {"tarea_falsa", "lanzar", "estado", "diagnostico"})
        self.assertTrue(herramientas["diagnostico"].get("description"))
        self.assertEqual(herramientas["diagnostico"]["inputSchema"].get("properties", {}), {})
        campos = {
            "tarea_falsa": {"segundos", "paso_s"},
            "lanzar": {"segundos", "paso_s"},
            "estado": {"id", "esperar_s"},
        }
        for nombre, esperados in campos.items():
            with self.subTest(herramienta=nombre):
                herramienta = herramientas[nombre]
                self.assertTrue(herramienta.get("description"))
                esquema = herramienta["inputSchema"]
                self.assertEqual(esquema["type"], "object")
                self.assertEqual(set(esquema["properties"]), esperados)
        propiedades = herramientas["tarea_falsa"]["inputSchema"]["properties"]
        self.assertEqual(propiedades["segundos"].get("default"), 300)
        self.assertEqual(propiedades["paso_s"].get("default"), 5)
        self.assertEqual(herramientas["estado"]["inputSchema"]["properties"]["esperar_s"].get("default"), 0)
        self.assertEqual(herramientas["estado"]["inputSchema"].get("required"), ["id"])
        self.assertNotIn("segundos", herramientas["tarea_falsa"]["inputSchema"].get("required", []))

    def test_tarea_falsa_sin_token_responde_al_acabar_y_sin_avisos_de_progreso(self):
        sesion = self.arrancar()
        respuesta, avisos, tardanza = sesion.llamar("tarea_falsa", {"segundos": 3, "paso_s": 1}, plazo=30)
        self.assertNotIn("error", respuesta)
        self.assertGreaterEqual(tardanza, 2.5)
        self.assertLess(tardanza, 15)
        self.assertEqual([a for a in avisos if a.get("method") == "notifications/progress"], [])
        resultado = texto_json(respuesta)
        self.assertEqual(resultado["cara"], "A")
        self.assertEqual(resultado["modo"], "bloqueante")
        self.assertEqual(resultado["segundos"], 3)
        self.assertEqual(resultado["pasos"], 3)
        self.assertEqual(resultado["pid"], sesion.servidor.pid)
        self.assertRegex(resultado["inicio"], HORA_ISO)
        self.assertRegex(resultado["fin"], HORA_ISO)

    def test_con_progress_token_llegan_avisos_crecientes_antes_del_resultado(self):
        sesion = self.arrancar()
        respuesta, avisos, _ = sesion.llamar(
            "tarea_falsa", {"segundos": 3, "paso_s": 1}, token=self.TOKEN, plazo=30)
        self.assertNotIn("error", respuesta)
        progreso = [a["params"] for a in avisos if a.get("method") == "notifications/progress"]
        self.assertGreaterEqual(len(progreso), 2, avisos)
        self.assertTrue(all(p["progressToken"] == self.TOKEN for p in progreso), progreso)
        valores = [p["progress"] for p in progreso]
        self.assertTrue(all(a < b for a, b in zip(valores, valores[1:])), valores)
        self.assertTrue(all(p["total"] == 3 for p in progreso), progreso)
        self.assertEqual([p["message"] for p in progreso], [f"step {int(v)} of 3" for v in valores])
        self.assertEqual(texto_json(respuesta)["modo"], "bloqueante")

    def test_lanzar_responde_al_momento_y_estado_espera_hasta_que_acaba(self):
        sesion = self.arrancar()
        lanzado_en = time.monotonic()
        id_trabajo, tardanza = self.lanzar(sesion, segundos=4)
        self.assertLess(tardanza, 1.0)
        pid = self.esperar_pid_del_trabajo(id_trabajo)
        _, padre, sesion_del_trabajo = campos_stat(pid)
        self.assertNotEqual(padre, sesion.servidor.pid, "the job is a child of the server")
        self.assertEqual(sesion_del_trabajo, pid, "the job is not in its own session")

        respuesta, _, _ = sesion.llamar("estado", {"id": id_trabajo, "esperar_s": 30}, plazo=60)
        transcurrido = time.monotonic() - lanzado_en
        self.assertFalse(es_error_de_herramienta(respuesta), respuesta)
        final = texto_json(respuesta)
        self.assertEqual(final["estado"], "hecho")
        self.assertGreaterEqual(transcurrido, 3.5)
        self.assertLess(transcurrido, 20)
        self.assertLess(final["esperado_s"], 25)
        self.assertEqual(final["esperar_s_aplicado"], 30)
        self.assertEqual(final["paso"], final["pasos"])
        self.assertEqual(final["pid"], pid)
        self.assertEqual(final["resultado"]["cara"], "B")
        self.assertEqual(final["resultado"]["segundos"], 4)
        self.assertEqual(final["resultado"]["pasos"], 4)
        self.assertEqual(final["resultado"]["pid"], pid)
        for campo in ("inicio", "actualizado", "fin"):
            self.assertRegex(final[campo], HORA_ISO)
        self.assertTrue(esperar_que_muera(pid, 10), "the job is still alive after finishing")

    def test_estado_de_un_id_que_no_existe_es_error_de_herramienta(self):
        sesion = self.arrancar()
        for id_trabajo in ("0123456789abcdef", "../../no-existe", ""):
            with self.subTest(id=id_trabajo):
                respuesta, _, _ = sesion.llamar("estado", {"id": id_trabajo})
                self.assertNotIn("error", respuesta)
                self.assertTrue(es_error_de_herramienta(respuesta), respuesta)
                self.assertEqual(texto_json(respuesta)["codigo"], "trabajo_desconocido")

    def test_sin_carpeta_de_estado_lanzar_y_estado_son_error_de_herramienta(self):
        sesion = self.arrancar(con_estado=False)
        for herramienta, argumentos in (("lanzar", {"segundos": 2}), ("estado", {"id": "0123456789abcdef"})):
            with self.subTest(herramienta=herramienta):
                respuesta, _, _ = sesion.llamar(herramienta, argumentos)
                self.assertNotIn("error", respuesta)
                self.assertTrue(es_error_de_herramienta(respuesta), respuesta)
                self.assertEqual(texto_json(respuesta)["codigo"], "sin_carpeta_de_estado")

    def test_registro_anota_token_tareas_version_y_fin_de_entrada(self):
        sesion = self.arrancar()
        sesion.llamar("tarea_falsa", {"segundos": 2, "paso_s": 1}, token=self.TOKEN, plazo=30)
        sesion.llamar("tarea_falsa", {"segundos": 2, "paso_s": 1}, plazo=30)
        sesion.servidor.cerrar_entrada()
        self.assertEqual(sesion.servidor.esperar_salida(15), 0)

        lineas = self.lineas_del_registro()
        for linea in lineas:
            self.assertRegex(linea["hora"], HORA_ISO)
            self.assertEqual(linea["pid"], sesion.servidor.pid)
        self.assertEqual(lineas[0]["hecho"], "arranque")
        self.assertTrue(lineas[0]["version"])
        self.assertIn("--registro", lineas[0]["argumentos"])

        llamadas = [l for l in lineas if l["hecho"] == "peticion" and l["metodo"] == "tools/call"]
        self.assertEqual([l["con_progress_token"] for l in llamadas], [True, False])
        self.assertEqual(llamadas[0]["progress_token"], self.TOKEN)
        self.assertEqual([l["extension_tareas"] for l in llamadas], [False, False])
        self.assertEqual([l["herramienta"] for l in llamadas], ["tarea_falsa", "tarea_falsa"])
        if self.MODO == "nuevo":
            self.assertEqual([l["version_declarada"] for l in llamadas], [VERSION_NUEVA] * 2)
            self.assertEqual([l["version_sesion"] for l in llamadas], [None, None])
        else:
            saludo = [l for l in lineas if l["hecho"] == "peticion" and l["metodo"] == "initialize"]
            self.assertEqual([l["version_declarada"] for l in saludo], [VERSION_ANTIGUA])
            self.assertEqual([l["version_sesion"] for l in llamadas], [VERSION_ANTIGUA] * 2)

        pasos = [l for l in lineas if l["hecho"] == "paso"]
        self.assertEqual([(l["via"], l["envio_ok"]) for l in pasos],
                         [("progreso", True)] * 2 + [("ninguna", None)] * 2)
        respuestas = [l for l in lineas if l["hecho"] == "respuesta" and l.get("metodo") == "tools/call"]
        self.assertEqual([l["entregada"] for l in respuestas], [True, True])
        self.assertTrue(all(l["duracion_s"] >= 1.5 for l in respuestas), respuestas)
        hechos = [l["hecho"] for l in lineas]
        self.assertIn("fin_de_entrada", hechos)
        self.assertEqual(hechos[-1], "salida")


class SaludoNuevo(Comunes, Base):
    MODO = "nuevo"


class SaludoAntiguo(Comunes, Base):
    MODO = "antiguo"
    TOKEN = 42


class Tareas(Base):
    """La extensión io.modelcontextprotocol/tasks solo existe con el saludo nuevo."""

    def test_anuncia_la_extension_de_tareas_y_la_version_nueva(self):
        self.arrancar()
        self.assertIn(EXT_TAREAS, self.saludo["capabilities"].get("extensions", {}))
        self.assertIn(VERSION_NUEVA, self.saludo["supportedVersions"])

    def consultar_hasta_terminar(self, sesion, id_tarea, plazo):
        mensajes = []
        limite = time.monotonic() + plazo
        while True:
            respuesta, _, _ = sesion.pedir("tasks/get", {"taskId": id_tarea}, tareas=True)
            self.assertNotIn("error", respuesta)
            tarea = respuesta["result"]
            mensajes.append(tarea.get("statusMessage"))
            if tarea["status"] != "working":
                return tarea, mensajes
            if time.monotonic() > limite:
                self.fail(f"the task is still running after {plazo} s: {tarea}")
            time.sleep(0.3)

    def test_con_extension_de_tareas_devuelve_tarea_y_tasks_get_da_el_resultado(self):
        sesion = self.arrancar()
        respuesta, _, tardanza = sesion.llamar("tarea_falsa", {"segundos": 3, "paso_s": 1}, tareas=True)
        self.assertNotIn("error", respuesta)
        self.assertLess(tardanza, 2.0)
        tarea = respuesta["result"]
        self.assertEqual(tarea["resultType"], "task")
        self.assertEqual(tarea["status"], "working")
        self.assertEqual(tarea["ttlMs"], (3 + 600) * 1000)

        final, mensajes = self.consultar_hasta_terminar(sesion, tarea["taskId"], plazo=30)
        self.assertEqual(final["status"], "completed")
        resultado = json.loads(final["result"]["content"][0]["text"])
        self.assertEqual(resultado["cara"], "A")
        self.assertEqual(resultado["modo"], "tarea")
        self.assertEqual(resultado["pasos"], 3)
        self.assertEqual(resultado["pid"], sesion.servidor.pid)
        self.assertTrue(any(m and re.fullmatch(r"step [0-3] of 3", m) for m in mensajes), mensajes)

    def test_tasks_cancel_deja_cancelada_una_tarea_en_curso(self):
        sesion = self.arrancar()
        respuesta, _, _ = sesion.llamar("tarea_falsa", {"segundos": 6, "paso_s": 1}, tareas=True)
        id_tarea = respuesta["result"]["taskId"]
        time.sleep(1)
        respuesta, _, _ = sesion.pedir("tasks/cancel", {"taskId": id_tarea}, tareas=True)
        self.assertNotIn("error", respuesta)
        final, _ = self.consultar_hasta_terminar(sesion, id_tarea, plazo=10)
        self.assertEqual(final["status"], "cancelled")
        self.assertNotIn("result", final)


class TrabajoAparte(Base):
    def test_estado_sin_espera_de_un_trabajo_en_curso_vuelve_al_momento(self):
        sesion = self.arrancar()
        id_trabajo, _ = self.lanzar(sesion, segundos=4)
        self.esperar_pid_del_trabajo(id_trabajo)
        respuesta, _, tardanza = sesion.llamar("estado", {"id": id_trabajo, "esperar_s": 0})
        self.assertLess(tardanza, 1.0)
        estado = texto_json(respuesta)
        self.assertEqual(estado["estado"], "trabajando")
        self.assertLess(estado["esperado_s"], 1.0)
        self.assertEqual(estado["esperar_s_aplicado"], 0)
        self.assertIsNone(estado["resultado"])

    def comprobar_que_sobrevive(self, matar, codigo_esperado):
        sesion = self.arrancar()
        lanzado_en = time.monotonic()
        id_trabajo, _ = self.lanzar(sesion, segundos=6)
        pid = self.esperar_pid_del_trabajo(id_trabajo)
        time.sleep(max(0.0, 1.0 - (time.monotonic() - lanzado_en)))
        matar(sesion.servidor)
        self.assertEqual(sesion.servidor.esperar_salida(15), codigo_esperado)
        self.assertFalse(vivo(sesion.servidor.pid))
        self.assertTrue(vivo(pid), "the job died with the server")
        self.assertEqual(self.estado_en_disco(id_trabajo)["estado"], "trabajando")

        nueva = self.arrancar()
        respuesta, _, _ = nueva.llamar("estado", {"id": id_trabajo, "esperar_s": 30}, plazo=60)
        final = texto_json(respuesta)
        self.assertEqual(final["estado"], "hecho")
        self.assertEqual(final["resultado"]["pid"], pid)
        self.assertTrue(esperar_que_muera(pid, 10))

    def test_el_trabajo_sobrevive_a_que_se_cierre_la_entrada_del_servidor(self):
        self.comprobar_que_sobrevive(lambda s: s.cerrar_entrada(), 0)

    def test_el_trabajo_sobrevive_a_sigterm_al_servidor(self):
        self.comprobar_que_sobrevive(lambda s: s.senal(signal.SIGTERM), -signal.SIGTERM)

    def test_el_trabajo_sobrevive_a_sigkill_al_servidor(self):
        self.comprobar_que_sobrevive(lambda s: s.senal(signal.SIGKILL), -signal.SIGKILL)


class CaraANoSobrevive(Base):
    def comprobar_que_no_sobrevive(self, matar, segundos, codigo_esperado, plazo_salida):
        sesion = self.arrancar()
        id_peticion = sesion.enviar_sin_esperar(
            "tools/call", {"name": "tarea_falsa", "arguments": {"segundos": segundos, "paso_s": 1}})
        time.sleep(1)
        matar(sesion.servidor)
        self.assertEqual(sesion.servidor.esperar_salida(plazo_salida), codigo_esperado)
        self.assertTrue(sesion.servidor.leer_hasta_el_final(5))
        self.assertEqual([m for m in sesion.servidor.recibidos if m.get("id") == id_peticion], [])
        self.assertFalse(vivo(sesion.servidor.pid))
        self.assertEqual(pids_con_marca(str(self.tmp)), [])
        self.assertFalse((self.estado / "trabajos").exists())
        entregadas = [l for l in self.lineas_del_registro()
                      if l["hecho"] == "respuesta" and l.get("metodo") == "tools/call"]
        self.assertEqual(entregadas, [])
        return self.lineas_del_registro()

    def test_la_cara_a_no_sobrevive_a_que_se_cierre_la_entrada(self):
        # 10 s y no 6: tras el fin de entrada rmcp aún deja 5 s a la llamada en curso;
        # con 6 s la llamada y esa espera acabarían a la vez.
        segundos = 1 + ESPERA_DE_RMCP_AL_CERRAR_S + 4
        lineas = self.comprobar_que_no_sobrevive(
            lambda s: s.cerrar_entrada(), segundos, 0, plazo_salida=ESPERA_DE_RMCP_AL_CERRAR_S + 10)
        hechos = [l["hecho"] for l in lineas]
        self.assertIn("fin_de_entrada", hechos)
        self.assertEqual(hechos[-1], "salida")

    def test_la_cara_a_no_sobrevive_a_sigterm(self):
        lineas = self.comprobar_que_no_sobrevive(
            lambda s: s.senal(signal.SIGTERM), 6, -signal.SIGTERM, plazo_salida=10)
        self.assertIn(("senal", "SIGTERM"), [(l["hecho"], l.get("senal")) for l in lineas])

    def test_la_cara_a_no_sobrevive_a_sigkill(self):
        self.comprobar_que_no_sobrevive(lambda s: s.senal(signal.SIGKILL), 6, -signal.SIGKILL, plazo_salida=10)


NAMESPACES = ("pid", "mnt", "net", "user", "ipc", "uts", "cgroup")
VARIABLE_MARCA = "TALOS_DIAGNOSTICO_MARCA"
CLAVES_DIAGNOSTICO = {
    "pid", "ppid", "orden_del_padre", "status", "ns", "cgroup", "bus_de_usuario", "systemd_run", "escritura",
    "superviviente",
}


def namespaces_propios():
    return {ns: os.readlink(f"/proc/self/ns/{ns}") for ns in NAMESPACES}


def systemd_run_scope_funciona_aqui():
    try:
        return subprocess.run(
            ["systemd-run", "--user", "--scope", "--quiet", "--", "true"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=10,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class Diagnostico(Base):
    """B10: la herramienta `diagnostico` distingue un servidor fuera de un aislamiento de uno dentro de `bwrap`."""

    def diagnosticar(self, prefijo=()):
        sesion = self.arrancar(prefijo=prefijo)
        respuesta, _, _ = sesion.llamar("diagnostico", {}, plazo=30)
        self.assertNotIn("error", respuesta)
        self.assertFalse(es_error_de_herramienta(respuesta), respuesta)
        informe = texto_json(respuesta)
        self.assertEqual(set(informe), CLAVES_DIAGNOSTICO)
        self.assertEqual(set(informe["status"]), {"Seccomp", "Seccomp_filters", "NoNewPrivs", "CapEff"})
        self.assertEqual(set(informe["ns"]), set(NAMESPACES))
        self.assertEqual(set(informe["bus_de_usuario"]),
                         {"XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "bus", "systemd_private"})
        self.assertIn("ms", informe["systemd_run"])
        self.assertEqual(set(informe["escritura"]), {"estado", "tmp"})
        marca = informe["superviviente"]["marca"]
        self.addCleanup(lambda: [matar_pid(pid) for pid in pids_con_entorno(VARIABLE_MARCA, marca)])
        self.assertIsInstance(informe["superviviente"]["pid"], int, informe["superviviente"])
        anotados = [l for l in self.lineas_del_registro() if l["hecho"] == "diagnostico"]
        self.assertEqual([l["informe"] for l in anotados], [informe])
        return sesion, informe

    def test_fuera_de_aislamiento_systemd_run_da_0_y_los_ns_son_los_de_la_prueba(self):
        if not systemd_run_scope_funciona_aqui():
            self.skipTest("`systemd-run --user --scope` does not work in the test process")
        sesion, informe = self.diagnosticar()
        self.assertEqual(informe["pid"], sesion.servidor.pid)
        self.assertEqual(informe["ppid"], os.getpid())
        self.assertEqual(informe["ns"], namespaces_propios())
        self.assertEqual(informe["systemd_run"]["codigo"], 0, informe["systemd_run"])
        self.assertTrue(informe["escritura"]["estado"]["escribe"], informe["escritura"])
        self.assertTrue(informe["escritura"]["tmp"]["escribe"], informe["escritura"])
        sleep = informe["superviviente"]["pid"]
        self.assertEqual(pids_con_entorno(VARIABLE_MARCA, informe["superviviente"]["marca"]), [sleep])
        sesion.servidor.senal(signal.SIGKILL)
        sesion.servidor.esperar_salida(10)
        self.assertTrue(vivo(sleep), "the released `sleep` died with the server")

    @unittest.skipUnless(shutil.which("bwrap"), "bwrap is not installed: the isolated case cannot be tested")
    def test_dentro_de_bwrap_systemd_run_falla_y_el_ns_pid_es_otro(self):
        prefijo = [
            "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--ro-bind", str(BINARIO.parent), str(BINARIO.parent), "--bind", str(self.tmp), str(self.tmp),
            "--unshare-net", "--unshare-pid", "--die-with-parent", "--",
        ]
        sesion, informe = self.diagnosticar(prefijo)
        propios = namespaces_propios()
        self.assertNotEqual(informe["ns"]["pid"], propios["pid"])
        self.assertNotEqual(informe["ns"]["net"], propios["net"])
        self.assertNotEqual(informe["systemd_run"].get("codigo"), 0, informe["systemd_run"])
        self.assertTrue(informe["escritura"]["estado"]["escribe"], informe["escritura"])
        marca = informe["superviviente"]["marca"]
        self.assertEqual(len(pids_con_entorno(VARIABLE_MARCA, marca)), 1)
        sesion.servidor.senal(signal.SIGKILL)
        sesion.servidor.esperar_salida(10)
        limite = time.monotonic() + 10
        while pids_con_entorno(VARIABLE_MARCA, marca) and time.monotonic() < limite:
            time.sleep(0.05)
        self.assertEqual(pids_con_entorno(VARIABLE_MARCA, marca), [], "the `sleep` survived the isolation")


class Senales(Base):
    def test_registro_anota_cada_senal_y_sale_por_ella(self):
        for nombre in ("SIGINT", "SIGTERM", "SIGHUP"):
            with self.subTest(senal=nombre):
                numero = getattr(signal, nombre)
                sesion = self.arrancar()
                sesion.servidor.senal(numero)
                self.assertEqual(sesion.servidor.esperar_salida(10), -numero)
                propias = [l for l in self.lineas_del_registro() if l["pid"] == sesion.servidor.pid]
                self.assertIn(("senal", nombre), [(l["hecho"], l.get("senal")) for l in propias])
                self.assertEqual(propias[-1]["hecho"], "salida")


if __name__ == "__main__":
    unittest.main()
