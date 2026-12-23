"""Lo común de los ficheros auxiliares de los casos (reglas, aceptados, proyecto truncado, pieza en STEP): escribir
sin dejar nada a medias (`.parcial` y cambio de nombre) y el fichero de reglas de serie con unas reglas cambiadas.

Como las probetas, cada auxiliar es un guion `test_parts/<name>.py` con `generar(carpeta, …) -> list[Path]`, `FICHA` y
la orden `--output DIR`; el fichero que escribe se llama como la última parte de la ruta que le da su caso
(`AUXILIARES` en test_parts/__init__.py)."""

from __future__ import annotations

import json
import os
from pathlib import Path

if __package__:
    from . import _malla
else:
    import _malla


def escribir(carpeta: Path, nombre: str, datos: bytes) -> Path:
    carpeta = _malla.carpeta_de_salida(carpeta)
    ruta = carpeta / nombre
    parcial = ruta.with_name(f".{nombre}.parcial")
    try:
        parcial.write_bytes(datos)
        os.replace(parcial, ruta)
    except OSError as e:
        parcial.unlink(missing_ok=True)
        raise _malla.ErrorProbeta(f"cannot write {nombre} in {carpeta}: {e.strerror or e}") from e
    return ruta


def reglas(cambios: dict) -> bytes:
    """Fichero de reglas (formato de gcode_fino.proceso) con las de serie que no salen del 3MF y `cambios` aplicados."""
    from talos_trabajadores.gcode_fino import proceso as PR

    lista = [r for r in PR.generar({}) if r["rule"] not in PR.DEL_3MF]
    faltan = sorted(set(cambios) - {r["rule"] for r in lista})
    if faltan:
        raise _malla.ErrorProbeta(f"rules that do not exist: {', '.join(faltan)}")
    for r in lista:
        if r["rule"] in cambios:
            r["value"] = cambios[r["rule"]]
            r["origin"] = f"test part: {r['rule']} changed to {cambios[r['rule']]!r}"
            r["status"] = "unverified"
    return (json.dumps({"format": PR.FORMATO, "rules": lista}, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
