"""Cliente MCP crudo para las pruebas de control del experimento B3.

Habla JSON-RPC por stdio con el binario `tarea-larga`, una línea por mensaje.
A propósito no usa `rmcp` ni el SDK de Python: el control no puede compartir
biblioteca con lo que prueba. Solo biblioteca estándar (Python 3.10).
"""

import json
import os
import queue
import signal
import subprocess
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
BINARIO = Path(os.environ.get("TAREA_LARGA_BIN", RAIZ / "servidor" / "target" / "debug" / "tarea-larga"))

VERSION_NUEVA = "2026-07-28"
VERSION_ANTIGUA = "2025-11-25"
EXT_TAREAS = "io.modelcontextprotocol/tasks"
CLAVE_VERSION = "io.modelcontextprotocol/protocolVersion"
CLAVE_CAPACIDADES = "io.modelcontextprotocol/clientCapabilities"
CLAVE_CLIENTE = "io.modelcontextprotocol/clientInfo"
CLIENTE = {"name": "control-crudo", "version": "0.1.0"}

FIN = object()


class SinRespuesta(AssertionError):
    pass


class Servidor:
    """El proceso del servidor y sus tuberías. Un hilo lee stdout línea a línea."""

    def __init__(self, args, carpeta, nombre, prefijo=()):
        """`prefijo`: orden que envuelve al binario (p. ej. `bwrap … --`)."""
        self.ruta_stderr = Path(carpeta) / f"{nombre}.stderr"
        with open(self.ruta_stderr, "wb") as salida_de_error:
            self.proc = subprocess.Popen(
                [*prefijo, str(BINARIO), *args],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=salida_de_error,
            )
        self.pid = self.proc.pid
        self.recibidos = []
        self._cola = queue.Queue()
        self._apartados = {}
        self._siguiente_id = 0
        self._fin_de_salida = False
        self._hilo = threading.Thread(target=self._leer, daemon=True)
        self._hilo.start()

    def _leer(self):
        for linea in self.proc.stdout:
            try:
                mensaje = json.loads(linea)
            except ValueError:
                mensaje = {"_no_es_json": linea.decode("utf-8", "replace")}
            self._cola.put((time.monotonic(), mensaje))
        self._cola.put((time.monotonic(), FIN))

    def enviar(self, mensaje):
        self.proc.stdin.write((json.dumps(mensaje) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def pedir(self, metodo, params=None):
        self._siguiente_id += 1
        mensaje = {"jsonrpc": "2.0", "id": self._siguiente_id, "method": metodo}
        if params is not None:
            mensaje["params"] = params
        self.enviar(mensaje)
        return self._siguiente_id

    def notificar(self, metodo, params=None):
        mensaje = {"jsonrpc": "2.0", "method": metodo}
        if params is not None:
            mensaje["params"] = params
        self.enviar(mensaje)

    def _tomar(self, plazo):
        """Siguiente mensaje de stdout, FIN al cerrarse, o None si vence el plazo."""
        if self._fin_de_salida:
            return FIN
        try:
            _, mensaje = self._cola.get(timeout=max(plazo, 0))
        except queue.Empty:
            return None
        if mensaje is FIN:
            self._fin_de_salida = True
        else:
            self.recibidos.append(mensaje)
        return mensaje

    def esperar_respuesta(self, id_peticion, plazo):
        """Devuelve (respuesta, notificaciones llegadas antes que ella)."""
        if id_peticion in self._apartados:
            return self._apartados.pop(id_peticion), []
        notificaciones = []
        limite = time.monotonic() + plazo
        while True:
            mensaje = self._tomar(limite - time.monotonic())
            if mensaje is None:
                raise SinRespuesta(f"sin respuesta a la petición {id_peticion} en {plazo} s")
            if mensaje is FIN:
                raise SinRespuesta(f"stdout cerrado sin respuesta a la petición {id_peticion}")
            if "id" in mensaje and "method" not in mensaje:
                if mensaje["id"] == id_peticion:
                    return mensaje, notificaciones
                self._apartados[mensaje["id"]] = mensaje
            else:
                notificaciones.append(mensaje)

    def leer_hasta_el_final(self, plazo):
        """Lee stdout hasta EOF; devuelve si llegó a EOF dentro del plazo."""
        limite = time.monotonic() + plazo
        while True:
            mensaje = self._tomar(limite - time.monotonic())
            if mensaje is FIN:
                return True
            if mensaje is None:
                return False

    def cerrar_entrada(self):
        self.proc.stdin.close()

    def senal(self, numero):
        os.kill(self.pid, numero)

    def esperar_salida(self, plazo):
        return self.proc.wait(timeout=plazo)

    def matar(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)
        for tuberia in (self.proc.stdin, self.proc.stdout):
            try:
                tuberia.close()
            except (OSError, ValueError):
                pass


class Sesion:
    """Un cliente sobre un `Servidor`, con el saludo nuevo (2026-07-28) o el antiguo (initialize)."""

    def __init__(self, servidor, modo):
        if modo not in ("nuevo", "antiguo"):
            raise ValueError(modo)
        self.servidor = servidor
        self.modo = modo

    def arrancar(self, plazo=15):
        if self.modo == "nuevo":
            respuesta, _, _ = self.pedir("server/discover", {}, plazo=plazo)
        else:
            respuesta, _, _ = self.pedir("initialize", {
                "protocolVersion": VERSION_ANTIGUA,
                "capabilities": {},
                "clientInfo": CLIENTE,
            }, plazo=plazo)
            self.servidor.notificar("notifications/initialized")
        if "error" in respuesta:
            raise AssertionError(f"el saludo falló: {respuesta}")
        return respuesta["result"]

    def meta(self, tareas=False, token=None):
        meta = {}
        if self.modo == "nuevo":
            capacidades = {"extensions": {EXT_TAREAS: {}}} if tareas else {}
            meta = {CLAVE_VERSION: VERSION_NUEVA, CLAVE_CAPACIDADES: capacidades, CLAVE_CLIENTE: CLIENTE}
        if token is not None:
            meta["progressToken"] = token
        return meta

    def pedir(self, metodo, params=None, tareas=False, token=None, plazo=15):
        """Devuelve (respuesta, notificaciones previas, segundos que tardó)."""
        params = dict(params or {})
        meta = self.meta(tareas=tareas, token=token)
        if meta:
            params["_meta"] = meta
        inicio = time.monotonic()
        id_peticion = self.servidor.pedir(metodo, params)
        respuesta, notificaciones = self.servidor.esperar_respuesta(id_peticion, plazo)
        return respuesta, notificaciones, time.monotonic() - inicio

    def enviar_sin_esperar(self, metodo, params=None, tareas=False, token=None):
        params = dict(params or {})
        meta = self.meta(tareas=tareas, token=token)
        if meta:
            params["_meta"] = meta
        return self.servidor.pedir(metodo, params)

    def llamar(self, herramienta, argumentos, **opciones):
        return self.pedir("tools/call", {"name": herramienta, "arguments": argumentos}, **opciones)


def texto_json(respuesta):
    """El JSON del primer bloque de texto de un resultado de herramienta."""
    resultado = respuesta["result"]
    return json.loads(resultado["content"][0]["text"])


def es_error_de_herramienta(respuesta):
    return "result" in respuesta and respuesta["result"].get("isError") is True


def vivo(pid):
    """Por PID, leyendo /proc: un zombi cuenta como muerto."""
    try:
        datos = Path(f"/proc/{pid}/stat").read_text()
    except (FileNotFoundError, ProcessLookupError):
        return False
    return datos.rsplit(")", 1)[1].split()[0] != "Z"


def campos_stat(pid):
    """(estado, ppid, sesion) de /proc/<pid>/stat."""
    campos = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return campos[0], int(campos[1]), int(campos[3])


def pids_con_marca(marca):
    """PID de los procesos cuya línea de orden contiene `marca`, sin contar este."""
    propios = {os.getpid()}
    encontrados = []
    for entrada in Path("/proc").iterdir():
        if not entrada.name.isdigit() or int(entrada.name) in propios:
            continue
        try:
            orden = (entrada / "cmdline").read_bytes()
        except OSError:
            continue
        if marca.encode() in orden and vivo(int(entrada.name)):
            encontrados.append(int(entrada.name))
    return encontrados


def pids_con_entorno(variable, valor):
    """PID de los procesos vivos con `variable=valor` en su entorno (se lee desde fuera de cualquier aislamiento)."""
    buscado = f"{variable}={valor}".encode()
    encontrados = []
    for entrada in Path("/proc").iterdir():
        if not entrada.name.isdigit():
            continue
        try:
            entorno = (entrada / "environ").read_bytes().split(b"\0")
        except OSError:
            continue
        if buscado in entorno and vivo(int(entrada.name)):
            encontrados.append(int(entrada.name))
    return encontrados


def esperar_que_muera(pid, plazo):
    limite = time.monotonic() + plazo
    while time.monotonic() < limite:
        if not vivo(pid):
            return True
        time.sleep(0.05)
    return not vivo(pid)


def matar_pid(pid):
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
