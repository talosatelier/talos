#!/usr/bin/env python3
"""Recorre las cinco pruebas del ejemplo por MCP, como un agente sin modelo: lo usa `probar-en-limpio.sh`.

    python3 instalacion/cliente_mcp.py --servidor <talos-mcp> --proyecto <carpeta de «talos ejemplo»>

Habla con `talos-mcp` por su entrada y salida, sin TALOS_EJECUTORES: los pone `talos preparar`. Copia cada recibo a recibos/ y las
cargas de simula a cargas.json, como manda la habilidad. Sale con 0 si las cinco dan recibo y ninguna falla. Solo biblioteca
estándar."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

CADENA = (("muslo", "se_imprime"), ("tibia", "se_imprime"), ("muslo", "medir"), ("tibia", "medir"),
          ("conjunto", "encaja"), ("conjunto", "simula"), ("conjunto", "aguanta"))


class Servidor:
    def __init__(self, orden: list[str]):
        self.p = subprocess.Popen(orden, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.n = 0
        self.pedir("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "probar-en-limpio", "version": "1"}})
        self.mandar({"method": "notifications/initialized"})

    def mandar(self, m: dict):
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", **m}) + "\n")
        self.p.stdin.flush()

    def pedir(self, metodo: str, params: dict) -> dict:
        self.n += 1
        self.mandar({"id": self.n, "method": metodo, "params": params})
        for linea in self.p.stdout:
            r = json.loads(linea)
            if r.get("id") == self.n:
                if "error" in r:
                    sys.exit(f"{metodo}: {r['error']}")
                return r["result"]
        sys.exit(f"{metodo}: el servidor se ha cerrado (código {self.p.wait()})")

    def herramienta(self, nombre: str, argumentos: dict) -> dict:
        return self.pedir("tools/call", {"name": nombre, "arguments": argumentos})["structuredContent"]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--servidor", required=True)
    p.add_argument("--proyecto", type=Path, required=True)
    a = p.parse_args()
    base = a.proyecto.resolve()
    s = Servidor([a.servidor, "--raiz", str(base)])
    print("herramientas:", ", ".join(h["name"] for h in s.pedir("tools/list", {})["tools"]))
    mal = 0
    for que, orden in CADENA:
        t0 = time.monotonic()
        args = json.loads((base / "args" / f"{que}.{orden}.json").read_text(encoding="utf-8"))
        r = s.herramienta(orden, {**args, "carpeta_base": str(base)})
        while "veredicto" not in r and r.get("estado") in ("lanzando", "en_cola", "corriendo"):
            r = s.herramienta("estado", {"id_trabajo": r["id_trabajo"], "esperar_s": 25})
        print(f"{orden:10} {que:9} {r.get('veredicto', r.get('estado'))!s:13} {time.monotonic() - t0:4.0f} s  "
              f"{r.get('mensaje', '')}", flush=True)
        if r.get("veredicto") not in ("pasa", "a_mirar"):
            mal = 1
        if "recibo" not in r:
            print(json.dumps(r, ensure_ascii=False)[:800])
            continue
        ruta = Path(r["recibo"]["ruta"])
        shutil.copyfile(ruta, base / "recibos" / f"{que}.{orden}.json")
        if orden == "simula" and (ruta.parent / "salida" / "cargas.json").is_file():
            shutil.copyfile(ruta.parent / "salida" / "cargas.json", base / "cargas.json")
    s.p.stdin.close()
    codigo = s.p.wait(30)
    print("Las cinco pruebas han corrido por MCP y ninguna falla." if not mal else "Algo ha fallado.", f"(servidor: {codigo})")
    return mal


if __name__ == "__main__":
    sys.exit(main())
