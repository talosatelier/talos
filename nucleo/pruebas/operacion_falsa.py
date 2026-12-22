#!/usr/bin/env python3
"""Operación falsa para probar el núcleo de TALOS. Solo biblioteca estándar.

Protocolo del trabajador (nucleo/README.md):
    operacion_falsa.py <ruta de peticion.json> <carpeta de salida>
Lee `parametros.modo` y escribe en la carpeta de salida `recibo.json` (sin `id_trabajo` ni `contexto`) y
`progreso.jsonl` (una línea JSON por avance: etapa, de, texto).

Modos (`parametros.modo`):
    tarda           duerme `segundos` en `pasos` pasos, informa de cada paso y acaba con veredicto `pasa`
    a_mirar         acaba con veredicto `a_mirar` (código `hecho_con_a_mirar`)
    falla           acaba con veredicto `falla`
    sin_medir       acaba con veredicto `no_evaluable` (código `sin_medir`)
    come_memoria    reserva 10 MiB por paso sin fin
    senal           se mata con la señal `senal` (por defecto KILL)
    nieto           lanza un nieto en otra sesión que duerme y se queda; el trabajador duerme `segundos`
    recibo_invalido escribe un recibo que no cumple el esquema (`variante`: campo_de_mas, veredicto_inventado,
                    no_json, con_id, orden_ajena, ruta_absoluta, pasa_incompleto, codigo_con_guiones)
    excepcion       lanza una excepción de Python (sale con código 1 sin recibo)
    sin_recibo      sale con código 0 sin escribir recibo
    lee_entrada     espera `antes` s, lee la primera entrada desde `carpeta_base` y deja su huella en `datos.sha_leido`
    entorno         deja en `datos.entorno` los nombres de las variables de entorno que ve
    forja           escribe él mismo `recibo.json` en la carpeta del trabajo (o un enlace a `enlace`) y sale con `rc`
    recibo_y_sale   escribe un recibo válido y sale con `rc`
    recibo_y_espera escribe un recibo válido y duerme `segundos` antes de salir con 0
    enlace_recibo   deja `recibo.json` como enlace a `destino` (por defecto /dev/zero) y sale con 0
    fifo_recibo     deja `recibo.json` como FIFO y sale con 0
    recibo_grande   escribe un recibo válido de `mb` MiB
    fifo_progreso   deja `progreso.jsonl` como FIFO y duerme `segundos`
    progreso_largo  escribe `mb` MiB de progreso y una última línea «ULTIMA»
    stdout          escribe por la salida estándar «PRINCIPIO», `mb` MiB de relleno y «FINAL»
    reserva         reserva `mb` MiB, los toca y acaba con `pasa`
    falla_una_vez   espera `antes` s; la primera vez (sin el fichero `marca`) lo crea y se mata con KILL; después, `pasa`
    escribe_entradas  pone `entradas` en su recibo (las pone el núcleo)
    umbral_cambiado escribe sus umbrales con el valor del primero cambiado (o sin él, con `quitar`)
    codigo_ajeno    escribe un recibo válido `no_evaluable` con un código del núcleo (`codigo`, por defecto caida)
    tmpdir          escribe `mb` MiB en un fichero de su carpeta temporal, deja allí además `ficheros` vacíos (0) y da esa
                    carpeta en `datos.tmpdir`
    atrapa_term     con SIGTERM escribe el fichero `marca` y sale con 0; si no, duerme `segundos` (deja trabajador.pid)
    recibo_en_term  con SIGTERM escribe un recibo `pasa` válido y sale con 0 (vuelca lo que tiene); si no, duerme
                    `segundos` (deja trabajador.pid). D-041: tras cancelar o tiempo agotado, ese recibo no se publica
    hijo_ignora     lanza un hijo en su MISMO grupo de procesos que ignora SIGTERM; él muere con SIGTERM (por defecto)
                    y duerme `segundos` (deja trabajador.pid e hijo.pid)
    nieto_limpia    lanza un nieto en otra sesión que, con SIGTERM, tarda `limpia` s (0,5), deja `marca` y sale; él muere
                    con SIGTERM (deja trabajador.pid cuando el nieto ya escucha)
    subgrupo        como nieto_limpia, pero el hijo (sin limpiar: deja `marca` al momento) va a un subgrupo de control
                    `sub/` dentro del suyo (deja trabajador.pid cuando el hijo ya escucha)
    ignora_term     ignora SIGTERM y duerme `segundos`; con `nieto` = true lanza un nieto en otra sesión que también lo
                    ignora (deja trabajador.pid y nieto.pid)
    monta_fuse      monta un sistema FUSE mínimo (sin bibliotecas: el protocolo a mano, por `fusermount`, que es la ruta
                    o el nombre de `fusermount3`) en `salida/montaje`, deja la ruta en `salida/montado` y duerme
                    `segundos`; al morir sin desmontar queda un montaje muerto, como el de un AppImage
Con `parametros.contador` (ruta), añade una línea a ese fichero al empezar: así una prueba cuenta cuántas veces corrió.
Si hay entradas con papel `probeta` y alguna no empieza por «solid», acaba con `rechazado` (`probeta_no_valida`)
sin mirar el modo. Los códigos de los modos de arriba son los de `nucleo/pruebas/ordenes/operacion_falsa.json`.
Con `parametros.recibo` = true, el modo `nieto` escribe un recibo `pasa` tras dormir.
Con la opción `--arreglado` delante de los dos argumentos, `recibo_invalido` escribe un recibo válido.
"""

import hashlib
import json
import os
import platform
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

VERSION = "0.1.0"


def progreso(salida, etapa, de, texto):
    with open(os.path.join(salida, "progreso.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"etapa": etapa, "de": de, "texto": texto}, ensure_ascii=False) + "\n")


def escribir_recibo(salida, recibo):
    ruta = os.path.join(salida, "recibo.json")
    with open(ruta + ".tmp", "w", encoding="utf-8") as f:
        f.write(recibo if isinstance(recibo, str) else json.dumps(recibo, ensure_ascii=False, indent=2))
    os.replace(ruta + ".tmp", ruta)


def recibo(trabajo, veredicto, codigo, mensaje, datos):
    return {
        "formato": "talos-recibo/1",
        "orden": trabajo["orden"],
        "version_orden": trabajo["version_orden"],
        "veredicto": veredicto,
        "codigo": codigo,
        "mensaje": mensaje,
        "completo": True,
        "herramientas": [
            {"nombre": "operacion_falsa", "version": VERSION},
            {"nombre": "python", "version": platform.python_version()},
        ],
        "umbrales": trabajo["umbrales"],
        "alcance": {
            "medido_sobre": "nada: operación falsa de pruebas del núcleo",
            "no_cubre": ["todo: no mide ninguna pieza"],
        },
        "datos": datos,
    }


def tarda(trabajo, salida, p):
    segundos = float(p.get("segundos", 0))
    pasos = max(1, int(p.get("pasos", max(1, round(segundos)))))
    inicio = time.time()
    for i in range(pasos):
        progreso(salida, i, pasos, f"paso {i + 1} de {pasos}")
        time.sleep(segundos / pasos)
    progreso(salida, pasos, pasos, "hecho")
    fin = time.time()
    datos = {"etiqueta": p.get("etiqueta", ""), "inicio": inicio, "fin": fin, "pid": os.getpid()}
    escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", f"Hecho en {fin - inicio:.2f} s.", datos))


def come_memoria(salida):
    trozos = []
    while True:
        trozos.append(b"\x01" * (10 << 20))
        if len(trozos) % 10 == 0:
            progreso(salida, len(trozos), 0, f"{len(trozos) * 10} MiB reservados")


def nieto(salida, p):
    hijo = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(600)"],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with open(os.path.join(salida, "nieto.pid"), "w", encoding="utf-8") as f:
        f.write(str(hijo.pid))
    with open(os.path.join(salida, "trabajador.pid"), "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    progreso(salida, 1, 1, "nieto lanzado")
    time.sleep(float(p.get("segundos", 600)))
    if p.get("recibo"):
        escribir_recibo(salida, recibo(p["_trabajo"], "pasa", "hecho", "Hecho.", {"nieto": hijo.pid}))


def recibo_invalido(trabajo, salida, p):
    variante = p.get("variante", "campo_de_mas")
    r = recibo(trabajo, "pasa", "hecho", "Hecho.", {})
    if variante == "campo_de_mas":
        r["sobra"] = 1
    elif variante == "veredicto_inventado":
        r["veredicto"] = "casi"
    elif variante == "con_id":
        r["id_trabajo"] = "0" * 64
    elif variante == "orden_ajena":
        r["orden"] = "otra_orden"
    elif variante == "ruta_absoluta":
        r["entradas"] = [{"papel": "pieza", "ruta": "/tmp/pieza.stl", "sha256": "0" * 64, "bytes": 0}]
    elif variante == "pasa_incompleto":
        r["completo"] = False
    elif variante == "codigo_con_guiones":
        r["codigo"] = "hecho-a-medias"
    elif variante == "no_json":
        escribir_recibo(salida, '{"formato": "talos-recibo/1", "orden": ')
        return
    else:
        raise SystemExit(f"variante desconocida: {variante}")
    escribir_recibo(salida, r)


def montar_fuse(punto, fusermount):
    """Monta `punto` como hace libfuse sin privilegios: `fusermount` abre /dev/fuse, monta y pasa el descriptor por
    un par de sockets (`_FUSE_COMMFD`). Devuelve el descriptor de la conexión."""
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    os.set_inheritable(b.fileno(), True)
    pid = os.fork()
    if pid == 0:
        a.close()
        os.environ["_FUSE_COMMFD"] = str(b.fileno())
        os.execvp(fusermount, [fusermount, "-o", "ro,nosuid,nodev,fsname=talosprueba,subtype=talosprueba",
                               "--", punto])
    b.close()
    _, fds, _, _ = socket.recv_fds(a, 16, 1)
    os.waitpid(pid, 0)
    if not fds:
        raise SystemExit(f"{fusermount} no pasó el descriptor de /dev/fuse")
    return fds[0]


def servir_fuse(fd):
    """Contesta INIT (7.31) y, a todo lo demás, ENOSYS; FORGET y BATCH_FORGET no llevan respuesta."""
    while True:
        try:
            peticion = os.read(fd, 1 << 17)
        except OSError:
            return
        if len(peticion) < 40:
            return
        _, opcode, unico = struct.unpack_from("<IIQ", peticion, 0)
        if opcode == 26:
            cuerpo = struct.pack("<IIIIHHIIHHI28x", 7, 31, 0, 0, 0, 0, 4096, 0, 0, 0, 0)
            os.write(fd, struct.pack("<IiQ", 16 + len(cuerpo), 0, unico) + cuerpo)
        elif opcode not in (2, 42):
            os.write(fd, struct.pack("<IiQ", 16, -38, unico))


LIMPIA = (
    "import os, signal, sys, time\n"
    "def h(*_):\n"
    "    time.sleep(float(sys.argv[2]))\n"
    "    open(sys.argv[1], 'w').write('limpio')\n"
    "    os._exit(0)\n"
    "signal.signal(signal.SIGTERM, h)\n"
    "open(sys.argv[3], 'w').write('1')\n"
    "time.sleep(600)\n"
)


def hijo_que_limpia(salida, p, sesion_nueva):
    """Un hijo que, con SIGTERM, tarda `limpia` s, deja `marca` y sale. Vuelve cuando ya escucha."""
    listo = os.path.join(salida, "hijo.listo")
    hijo = subprocess.Popen([sys.executable, "-c", LIMPIA, p["marca"], str(p.get("limpia", 0.5)), listo],
                            start_new_session=sesion_nueva, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while not os.path.exists(listo):
        time.sleep(0.01)
    return hijo


def otros_modos(trabajo, salida, p, modo):
    """Modos para atacar al núcleo. Devuelve False si el modo no es de estos."""
    if modo == "lee_entrada":
        time.sleep(float(p.get("antes", 0)))
        e = trabajo["entradas"][0]
        with open(os.path.join(trabajo["carpeta_base"], e["ruta"]), "rb") as f:
            leido = hashlib.sha256(f.read()).hexdigest()
        datos = {"sha_leido": leido, "carpeta_base": trabajo["carpeta_base"]}
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Leída.", datos))
    elif modo == "entorno":
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Entorno.", {"entorno": sorted(os.environ)}))
    elif modo == "forja":
        r = recibo(trabajo, "pasa", "hecho", "Forjado.", {"forjado": True})
        r["id_trabajo"] = trabajo["id_trabajo"]
        r["entradas"] = []
        r["contexto"] = {"generado": "1999-01-01T00:00:00+00:00", "segundos": 0}
        publicado = os.path.join(os.path.dirname(sys.argv[-2]), "recibo.json")
        if p.get("enlace"):
            os.symlink(p["enlace"], publicado)
        else:
            with open(publicado, "w", encoding="utf-8") as f:
                json.dump(r, f)
        sys.exit(int(p.get("rc", 1)))
    elif modo == "recibo_y_sale":
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Hecho.", {}))
        sys.exit(int(p.get("rc", 1)))
    elif modo == "recibo_y_espera":
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Hecho.", {"ok": 1}))
        time.sleep(float(p.get("segundos", 3)))
    elif modo == "enlace_recibo":
        os.symlink(p.get("destino", "/dev/zero"), os.path.join(salida, "recibo.json"))
    elif modo == "fifo_recibo":
        os.mkfifo(os.path.join(salida, "recibo.json"))
    elif modo == "recibo_grande":
        a, b = json.dumps(recibo(trabajo, "pasa", "hecho", "Hecho.", {"relleno": "@@"})).split('"@@"')
        trozo = "z" * (1 << 20)
        with open(os.path.join(salida, "recibo.json"), "w", encoding="utf-8") as f:
            f.write(a + '"')
            for _ in range(int(p.get("mb", 2))):
                f.write(trozo)
            f.write('"' + b)
    elif modo == "fifo_progreso":
        os.mkfifo(os.path.join(salida, "progreso.jsonl"))
        time.sleep(float(p.get("segundos", 300)))
    elif modo == "progreso_largo":
        linea = (json.dumps({"etapa": 1, "de": 2, "texto": "y" * 1000}) + "\n").encode()
        with open(os.path.join(salida, "progreso.jsonl"), "ab") as f:
            for _ in range((int(p.get("mb", 8)) << 20) // len(linea)):
                f.write(linea)
            f.write((json.dumps({"etapa": 2, "de": 2, "texto": "ULTIMA"}) + "\n").encode())
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Hecho.", {}))
    elif modo == "stdout":
        sys.stdout.buffer.write(b"PRINCIPIO\n")
        trozo = b"x" * (1 << 20)
        for _ in range(int(p.get("mb", 3))):
            sys.stdout.buffer.write(trozo)
        sys.stdout.buffer.write(b"\nFINAL\n")
        sys.stdout.flush()
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Hecho.", {}))
    elif modo == "reserva":
        bloque = bytearray(int(p.get("mb", 150)) << 20)
        for i in range(0, len(bloque), 4096):
            bloque[i] = 1
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Reservado.", {}))
    elif modo == "falla_una_vez":
        time.sleep(float(p.get("antes", 0)))
        if not os.path.exists(p["marca"]):
            open(p["marca"], "w").close()
            os.kill(os.getpid(), signal.SIGKILL)
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "A la segunda.", {}))
    elif modo == "escribe_entradas":
        r = recibo(trabajo, "pasa", "hecho", "Hecho.", {})
        r["entradas"] = trabajo["entradas"]
        escribir_recibo(salida, r)
    elif modo == "codigo_ajeno":
        r = recibo(trabajo, "no_evaluable", p.get("codigo", "caida"), "Código del núcleo puesto por la operación.", {})
        r["completo"] = False
        r["que_si_funcionaria"] = "Nada: es una prueba."
        escribir_recibo(salida, r)
    elif modo == "tmpdir":
        with tempfile.NamedTemporaryFile(delete=False) as f:
            for _ in range(int(p.get("mb", 1))):
                f.write(b"t" * (1 << 20))
        for i in range(int(p.get("ficheros", 0))):
            open(os.path.join(tempfile.gettempdir(), f"vacio-{i}"), "wb").close()
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Hecho.", {"tmpdir": tempfile.gettempdir()}))
    elif modo == "atrapa_term":
        def limpiar(_senal, _marco):
            with open(p["marca"], "w", encoding="utf-8") as f:
                f.write("limpio\n")
            os._exit(0)

        signal.signal(signal.SIGTERM, limpiar)
        with open(os.path.join(salida, "trabajador.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        time.sleep(float(p.get("segundos", 600)))
    elif modo == "recibo_en_term":
        def volcar(_senal, _marco):
            escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Hecho (interrumpido).", {"parcial": True}))
            os._exit(0)

        signal.signal(signal.SIGTERM, volcar)
        with open(os.path.join(salida, "trabajador.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        time.sleep(float(p.get("segundos", 600)))
    elif modo == "nieto_limpia":
        hijo_que_limpia(salida, p, True)
        with open(os.path.join(salida, "trabajador.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        time.sleep(float(p.get("segundos", 600)))
    elif modo == "subgrupo":
        p = dict(p, limpia=0)
        hijo = hijo_que_limpia(salida, p, False)
        propio = open("/proc/self/cgroup", encoding="utf-8").read().split("::", 1)[1].strip()
        sub = os.path.join("/sys/fs/cgroup", propio.lstrip("/"), "sub")
        os.makedirs(sub, exist_ok=True)
        with open(os.path.join(sub, "cgroup.procs"), "w", encoding="utf-8") as f:
            f.write(str(hijo.pid))
        with open(os.path.join(salida, "trabajador.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        time.sleep(float(p.get("segundos", 600)))
    elif modo == "hijo_ignora":
        hijo = subprocess.Popen(
            [sys.executable, "-c",
             "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(600)"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with open(os.path.join(salida, "hijo.pid"), "w", encoding="utf-8") as f:
            f.write(str(hijo.pid))
        with open(os.path.join(salida, "trabajador.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        time.sleep(float(p.get("segundos", 600)))
    elif modo == "ignora_term":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if p.get("nieto"):
            hijo = subprocess.Popen(
                [sys.executable, "-c",
                 "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(600)"],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            with open(os.path.join(salida, "nieto.pid"), "w", encoding="utf-8") as f:
                f.write(str(hijo.pid))
        with open(os.path.join(salida, "trabajador.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        time.sleep(float(p.get("segundos", 600)))
    elif modo == "monta_fuse":
        punto = os.path.join(salida, "montaje")
        os.makedirs(punto, exist_ok=True)
        fd = montar_fuse(punto, p.get("fusermount", "fusermount3"))
        threading.Thread(target=servir_fuse, args=(fd,), daemon=True).start()
        with open(os.path.join(salida, "trabajador.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        with open(os.path.join(salida, "montado"), "w", encoding="utf-8") as f:
            f.write(os.path.abspath(punto))
        time.sleep(float(p.get("segundos", 600)))
    elif modo == "umbral_cambiado":
        r = recibo(trabajo, "pasa", "hecho", "Hecho.", {})
        primero = sorted(r["umbrales"])[0]
        if p.get("quitar"):
            del r["umbrales"][primero]
        else:
            r["umbrales"][primero]["valor"] = 12345
        escribir_recibo(salida, r)
    else:
        return False
    return True


def main():
    args = sys.argv[1:]
    arreglado = bool(args) and args[0] == "--arreglado"
    if arreglado:
        args = args[1:]
    if len(args) != 2:
        raise SystemExit("uso: operacion_falsa.py [--arreglado] <peticion.json> <carpeta de salida>")
    with open(args[0], encoding="utf-8") as f:
        trabajo = json.load(f)
    salida = args[1]
    p = trabajo["parametros"]
    p["_trabajo"] = trabajo
    if "contador" in p:
        with open(p["contador"], "a", encoding="utf-8") as f:
            f.write(f"{os.getpid()}\n")
    modo = p.get("modo", "tarda")
    for e in trabajo["entradas"]:
        if e["papel"] != "probeta":
            continue
        with open(os.path.join(trabajo["carpeta_base"], e["ruta"]), "rb") as f:
            if not f.read(5) == b"solid":
                r = recibo(trabajo, "rechazado", "probeta_no_valida",
                           f"La probeta {e['ruta']} no empieza por «solid».", {})
                r["completo"] = False
                r["que_si_funcionaria"] = "Una probeta de texto que empiece por «solid»."
                escribir_recibo(salida, r)
                return
    if modo == "tarda":
        tarda(trabajo, salida, p)
    elif modo == "falla":
        escribir_recibo(salida, recibo(trabajo, "falla", "falla_simulada", "Falla a propósito.", {}))
    elif modo == "a_mirar":
        escribir_recibo(salida, recibo(trabajo, "a_mirar", "hecho_con_a_mirar", "Hecho, con 1 cosas a mirar.",
                                       {"a_mirar": 1}))
    elif modo == "sin_medir":
        r = recibo(trabajo, "no_evaluable", "sin_medir", "No se pudo medir: modo de pruebas.", {})
        r["completo"] = False
        r["que_si_funcionaria"] = "Repetir con el modo tarda: esta es una operación de pruebas."
        escribir_recibo(salida, r)
    elif modo == "come_memoria":
        come_memoria(salida)
    elif modo == "senal":
        time.sleep(float(p.get("segundos", 0)))
        os.kill(os.getpid(), getattr(signal, "SIG" + p.get("senal", "KILL")))
    elif modo == "nieto":
        nieto(salida, p)
    elif modo == "recibo_invalido" and arreglado:
        escribir_recibo(salida, recibo(trabajo, "pasa", "hecho", "Arreglado.", {}))
    elif modo == "recibo_invalido":
        recibo_invalido(trabajo, salida, p)
    elif modo == "excepcion":
        raise RuntimeError("excepción a propósito")
    elif modo == "sin_recibo":
        return
    elif not otros_modos(trabajo, salida, p, modo):
        raise SystemExit(f"modo desconocido: {modo}")


if __name__ == "__main__":
    main()
