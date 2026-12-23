#!/usr/bin/env python3
"""Un disco que deja de contestar, de verdad: un sistema de ficheros FUSE montado sin permisos de administrador.

    python3 disco-parado.py <carpeta vacía> raiz|nada [terco]

- «raiz»: contesta a los atributos de su raíz (que el núcleo guarda) y a nada más. `test -d` dice que sí al momento, y
  leer la carpeta no acaba nunca: lo de un disco de red que se cae después de haberlo mirado.
- «nada»: ni siquiera eso.
- De serie deja las preguntas sin recoger: quien espera se puede matar. Con «terco» las recoge y no contesta: quien espera
  no sale ni con SIGKILL (estado D) hasta que el disco se va.

Escribe «montado» cuando está listo. Desmonta y sale al cerrarle la entrada o con SIGTERM (quien esperaba recibe un error).
"""
import os
import select
import signal
import socket
import struct
import subprocess
import sys

GETATTR, INIT = 3, 26


def montar(carpeta):
    aqui, alli = socket.socketpair()
    programa = next(p for p in ('fusermount3', 'fusermount') if any(os.access(os.path.join(d, p), os.X_OK) for d in os.environ['PATH'].split(':')))
    subprocess.run([programa, '-o', 'fsname=talos-disco-parado', '--', carpeta], check=True, pass_fds=[alli.fileno()],
                   env={**os.environ, '_FUSE_COMMFD': str(alli.fileno())})
    _, fds, _, _ = socket.recv_fds(aqui, 16, 1)
    return programa, fds[0]


def main():
    carpeta, modo = sys.argv[1:3]
    terco = 'terco' in sys.argv[3:]
    programa, fuse = montar(carpeta)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        listo = contestar = False
        while True:
            mirar = [sys.stdin.buffer, fuse] if not listo or contestar or terco else [sys.stdin.buffer]
            hay, _, _ = select.select(mirar, [], [])
            if sys.stdin.buffer in hay:
                return
            b = os.read(fuse, 1 << 20)
            _, orden, unico, nodo = struct.unpack_from('<IIQQ', b)
            cuerpo = None
            if orden == INIT:
                mayor, menor, lectura, _ = struct.unpack_from('<IIII', b, 40)
                cuerpo = struct.pack('<IIIIHHIIHHI28x', mayor, min(menor, 31), lectura, 0, 12, 9, 1 << 17, 1, 0, 0, 0)
            elif orden == GETATTR and nodo == 1 and modo == 'raiz':
                attr = struct.pack('<QQQQQQIIIIIIIIII', 1, 0, 0, 0, 0, 0, 0, 0, 0, 0o40755, 2, os.getuid(), os.getgid(), 0, 4096, 0)
                cuerpo = struct.pack('<QII', 3600, 0, 0) + attr
            if cuerpo is not None:
                os.write(fuse, struct.pack('<IiQ', 16 + len(cuerpo), 0, unico) + cuerpo)
            if orden == INIT:
                listo, contestar = True, modo == 'raiz'
                if contestar:
                    # Una primera mirada, para que el núcleo guarde los atributos de la raíz.
                    primera = subprocess.Popen(['test', '-d', carpeta])
                else:
                    print('montado', flush=True)
            elif contestar and cuerpo is not None:
                primera.wait()
                contestar = False
                print('montado', flush=True)
    finally:
        # Al cerrar /dev/fuse el núcleo corta la conexión: quien esperaba sigue, con un error.
        os.close(fuse)
        subprocess.run([programa, '-u', '-z', '--', carpeta], check=False)


main()
