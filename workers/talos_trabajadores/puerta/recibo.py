"""El recibo completo a disco: leerlo (solo recibos de esta versión; uno de otra versión se vuelve a mirar) y guardarlo
con su proceso.json al lado. Las rutas que se guardan van relativas a la carpeta base (D-020)."""

from __future__ import annotations

import json
from pathlib import Path

from ..gcode_fino import proceso as PR
from .comun import ORDEN, VERSION, Error, escribir_atomico, hoy, mostrar


def leer_recibo(ruta: Path, base: Path | None = None) -> dict:
    """Recibo gcode_fino.json escrito por `guardar` con esta versión. Otro fichero, uno roto o uno de otra versión =
    Error (nunca se vuelven a poner niveles a un recibo de otra versión: se vuelve a mirar)."""
    nombre = mostrar(ruta, base)
    try:
        res = json.loads(Path(ruta).read_text())
    except (OSError, ValueError) as e:
        que = e.strerror if isinstance(e, OSError) and e.strerror else e
        raise Error(f"the receipt {nombre} cannot be read ({type(e).__name__}: {que})") from e
    if not isinstance(res, dict) or res.get("modulo") != "gcode_fino":
        raise Error(f"{nombre} is not a gcode_fino receipt")
    vp = (res.get("puerta") or {}).get("version") if isinstance(res.get("puerta"), dict) else None
    if res.get("version") != VERSION or vp != VERSION:
        raise Error(f"the receipt {nombre} is of version {res.get('version')} (gate {vp}) and this command only "
                    f"reads {VERSION} receipts: check again with `{ORDEN} mirar`")
    res["_ruta_recibo"] = nombre
    return res


def guardar(res: dict, salida: Path, *, base: Path | None = None, reloj=None) -> Path:
    """Escribe salida/gcode_fino.json (atómico) y salida/proceso.json con las reglas usadas. puerta.recibo = la ruta
    del recibo relativa a `base` (o solo su nombre)."""
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    rec = salida / "gcode_fino.json"
    res["puerta"]["recibo"] = mostrar(rec, base)
    res["_ruta_recibo"] = res["puerta"]["recibo"]
    if res.get("proceso", {}).get("reglas"):
        PR.guardar(salida / "proceso.json", res["proceso"]["reglas"],
                   {"generado": hoy(reloj), "fuente": res["proceso"].get("fuente"),
                    "3mf": res["entradas"]["3mf"].get("ruta"), "sobrescritas": res["proceso"].get("sobrescritas")})
    escribir_atomico(rec, json.dumps({k: v for k, v in res.items() if k != "_ruta_recibo"}, indent=1,
                                     ensure_ascii=False, default=str))
    return rec
