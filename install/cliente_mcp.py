#!/usr/bin/env python3
"""Recorre las cinco pruebas del ejemplo por MCP, como un agente sin modelo: lo usa `probar-en-limpio.sh`.

    python3 install/cliente_mcp.py --server <talos-mcp> --project <carpeta de «talos example»>

Habla con `talos-mcp` por su entrada y salida, sin TALOS_EXECUTORS: los pone `talos setup`. Copia cada recibo a receipts/ y las
cargas de simula a loads.json, como manda la habilidad. Sale con 0 si las cinco dan recibo y ninguna falla. Solo biblioteca
estándar."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

CADENA = (("muslo", "prints"), ("tibia", "prints"), ("muslo", "measure"), ("tibia", "measure"),
          ("assembly", "fits"), ("assembly", "simulate"), ("assembly", "holds"))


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
        sys.exit(f"{metodo}: the server has closed (code {self.p.wait()})")

    def herramienta(self, nombre: str, argumentos: dict) -> dict:
        return self.pedir("tools/call", {"name": nombre, "arguments": argumentos})["structuredContent"]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--server", dest="servidor", metavar="SERVER", required=True)
    p.add_argument("--project", dest="proyecto", metavar="PROJECT", type=Path, required=True)
    a = p.parse_args()
    base = a.proyecto.resolve()
    s = Servidor([a.servidor, "--root", str(base)])
    print("tools:", ", ".join(h["name"] for h in s.pedir("tools/list", {})["tools"]))
    mal = 0
    for que, orden in CADENA:
        t0 = time.monotonic()
        args = json.loads((base / "args" / f"{que}.{orden}.json").read_text(encoding="utf-8"))
        r = s.herramienta(orden, {**args, "base_folder": str(base)})
        while "verdict" not in r and r.get("status") in ("starting", "queued", "running"):
            r = s.herramienta("status", {"job_id": r["job_id"], "wait_s": 25})
        print(f"{orden:10} {que:9} {r.get('verdict', r.get('status'))!s:13} {time.monotonic() - t0:4.0f} s  "
              f"{r.get('message', '')}", flush=True)
        if r.get("verdict") not in ("passes", "to_review"):
            mal = 1
        if "receipt" not in r:
            print(json.dumps(r, ensure_ascii=False)[:800])
            continue
        ruta = Path(r["receipt"]["path"])
        shutil.copyfile(ruta, base / "receipts" / f"{que}.{orden}.json")
        if orden == "simulate" and (ruta.parent / "output" / "loads.json").is_file():
            shutil.copyfile(ruta.parent / "output" / "loads.json", base / "loads.json")
    s.p.stdin.close()
    codigo = s.p.wait(30)
    print("The five checks have run through MCP and none fails." if not mal else "Something has failed.", f"(server: {codigo})")
    return mal


if __name__ == "__main__":
    sys.exit(main())
