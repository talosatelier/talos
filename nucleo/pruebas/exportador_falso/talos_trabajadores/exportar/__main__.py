"""El programa que exporta, de mentira, para las pruebas de `talos exportar` (nucleo/talos/tests/exportar.rs). Contesta como el
de verdad (trabajadores/talos_trabajadores/exportar) y se porta según cómo se llame el conjunto. Deja en el proyecto
`llamada.json`: con qué se le ha llamado, y los procesos que haya."""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

FASES = ("leyendo", "mallando", "escribiendo", "comprobando", "guardando")
PAINT = "\x1b[31mred\x9b1m \u202edrawkcab\u202c\u2028"       # C0, C1, direction and line: the real one also prints them as they are


def decir(x):
    print(json.dumps(x, ensure_ascii=False), flush=True)


def fase(n):
    decir({"fase": FASES[n], "hecho": n, "total": len(FASES)})


def main():
    a = argparse.ArgumentParser()
    a.add_argument("orden", choices=["hacer"])
    a.add_argument("--proyecto", type=Path, required=True)
    a.add_argument("--conjunto", required=True)
    a.add_argument("--formato", default="mjcf")
    a.add_argument("--sin-cargas", action="store_true")
    x = a.parse_args()
    como, pids = x.conjunto, [os.getpid()]

    def hijo(**mas):
        """Otro proceso que no hace caso de SIGTERM y tiene cogida esta salida."""
        orden = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(flush=True); time.sleep(120)"
        h = subprocess.Popen([sys.executable, "-c", orden], stderr=subprocess.PIPE, **mas)
        time.sleep(0.5)
        pids.append(h.pid)

    def parar(_s, _m):
        (x.proyecto / "limpio").write_text("")
        sys.exit(143)
    signal.signal(signal.SIGTERM, signal.SIG_IGN if como in ("sordo", "guardando") else parar)
    if como in ("espera", "sordo", "deja"):
        hijo()
    if como == "suelta":
        hijo(start_new_session=True)
    if como == "together":
        # A child that takes SIGTERM and says so; the program waits for it, and does not pass it on.
        orden = "import signal, sys, time; signal.signal(signal.SIGTERM, lambda *_: sys.exit(open(sys.argv[1], 'w').close())); " \
                "print(flush=True); time.sleep(120)"
        child = subprocess.Popen([sys.executable, "-c", orden, str(x.proyecto / "told")], stdout=subprocess.PIPE)
        child.stdout.readline()
        pids.append(child.pid)

        def wait_for_it(_s, _m):
            try:
                child.wait(4)
            finally:
                os._exit(143)
        signal.signal(signal.SIGTERM, wait_for_it)
    llamada = {"args": sys.argv[1:], "carpeta": os.getcwd(), "pids": pids, "entorno": sorted(os.environ),
               "stdin": os.readlink("/proc/self/fd/0")}
    (x.proyecto / "llamada.parcial").write_text(json.dumps(llamada), encoding="utf-8")
    os.rename(x.proyecto / "llamada.parcial", x.proyecto / "llamada.json")

    fase(0)
    print("ruido de una biblioteca", file=sys.stderr)
    if como.startswith("fallo-"):
        decir({"fallo": {"codigo": como[6:], "texto": f"No se puede por {como[6:]}."}})
        sys.exit(1)
    if como == "muere":
        print("Traceback: se ha roto por aquí", file=sys.stderr)
        sys.exit(1)
    if como == "no-library":
        import a_library_that_is_not_there  # noqa: F401
    if como == "unfinished":
        sys.stdout.write('{"fase": "mallando"}')
        sys.exit(1)
    if como == "fails-painting":
        print('{"fallo":\r', json.dumps({"codigo": "sin_sitio", "texto": f"No room: {PAINT}."}, ensure_ascii=False), "}", flush=True)
        sys.exit(1)
    if como == "paints":
        decir({"fase": PAINT})
    if como in ("espera", "sordo", "together"):
        time.sleep(120)
    if como == "sinfin":
        while True:
            sys.stdout.write("x" * 65536)
    if como == "guardando":
        time.sleep(1.5)
    for n in range(1, 5):
        fase(n)
    ident = "../fuera" if como == "raro" else f"{x.conjunto}_{x.formato}"
    sitio = x.proyecto / "exportado" / ident
    sitio.mkdir(parents=True)
    avisos = ["la malla va gruesa", "con \x1b[31mcolor\x07 dentro"] if como == "avisos" else []
    muchos = [f"aviso {n}" for n in range(25)] if como == "muchos" else []
    datos = {"formato": "talos-exportado/1", "avisos": avisos + muchos, "no_cubre": ["amortiguación: no lleva", "cables"],
             "cargas": {"lista": ["pie"] if como == "avisos" else [], "texto": "Dentro: pie (100 g)."}}
    if como == "paints":
        datos["cargas"] = {"lista": ["foot"], "texto": f"Inside: {PAINT}."}
    if como == "other-format":
        datos["formato"] = "something-else/1"
    (sitio / "exportado.json").write_text("{" if como == "ilegible" else json.dumps(datos), encoding="utf-8")
    apartada = {"apartada": f"{ident}_1", "aside-outside": "../x"}.get(como)
    decir({"hecho": {"id": ident, **({"apartada": apartada} if apartada else {})}})
    if como == "miente":
        sys.exit(1)


main()
