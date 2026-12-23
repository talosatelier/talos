"""Lo común de la puerta: versión, nombres de las órdenes, el error de la puerta, la hora (reloj inyectable, con
zona), la escritura atómica, las rutas del recibo y el formato de los números."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import __version__
from ..gcode_fino import ruta_para_recibo

VERSION = __version__
VERSION_ORIGEN = "puerta 2.5.0"
ORDEN = "python -m talos_trabajadores.puerta"
ORDEN_ANALISIS = "python -m talos_trabajadores.gcode_fino"
ZONA = ZoneInfo("Europe/Madrid")
TOPE = 8000                       # caracteres de la salida estándar (resumen y consulta)
ABREV = {"paredes": "pa", "huecos": "hu", "detalle": "de", "detalle_z": "dz", "sobra": "so", "anchos": "an"}
REGLAS = tuple(ABREV)
NO_EVALUABLE_PARCIAL = "no evaluable (análisis parcial)"
CADUCA_SI = ("expires if the geometry or orientation of any piece, any process rule or any slicing setting changes")


class Error(Exception):
    pass


def reloj_local() -> datetime:
    """La hora de ahora en la zona de la puerta."""
    return datetime.now(ZONA)


def hoy(reloj=None) -> str:
    """Fecha y hora de negocio, una sola función, con zona horaria. `reloj`: función sin argumentos que devuelve un
    datetime con zona (por defecto, reloj_local); uno sin zona es un error."""
    t = (reloj or reloj_local)()
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("the clock of the gate has to give the time with a time zone")
    return t.isoformat(timespec="seconds")


def escribir_atomico(ruta: Path, texto: str):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(f".{ruta.name}.{os.getpid()}.tmp")
    with open(tmp, "w") as f:
        f.write(texto)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ruta)


def mostrar(ruta, base) -> str | None:
    """Cómo se nombra una ruta en el recibo, el resumen y los mensajes (D-020): relativa a `base` si cae dentro; si
    no (o sin base), solo el nombre del fichero."""
    return None if ruta is None else ruta_para_recibo(ruta, None if base is None else Path(base))


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    return str(v)


# Values the receipt stores in Spanish because they are keys (they are compared, or they go into an id or a fingerprint)
# → how they are written inside a sentence
_EN = {"rasgo": "feature", "pared": "wall", "alargado (línea media)": "elongated (centerline)",
       "compacto (círculo inscrito)": "compact (inscribed circle)", "abierto": "open", "soldado": "fused",
       "soldado_parcial": "partly fused", "cama": "bed", "opción": "option", "más exigente": "stricter",
       "relajada": "relaxed", "aceptada": "accepted", "sin aceptar": "not accepted", "grupo": "group",
       "familia": "family", "regla": "rule", "geometría": "geometry", "proceso": "process",
       "ajustes de laminado": "slicing settings", NO_EVALUABLE_PARCIAL: "not evaluable (partial analysis)",
       "aceptada caducada (otro valor)": "accepted but expired (another value)"}
_CADUCADA = "aceptada caducada ("


def _en(v):
    """The stored value in English, for a sentence; what is not in the table stays as it is."""
    if isinstance(v, str) and v not in _EN and v.startswith(_CADUCADA):
        return "accepted but expired (" + " and ".join(_en(x) for x in v[len(_CADUCADA):-1].split(" y ")) + ")"
    return _EN.get(v, v) if isinstance(v, str) else v


def _num(v) -> str:
    return _fmt(v).replace(".", ",") if isinstance(v, (int, float)) and not isinstance(v, bool) else _fmt(v)


def _redondea(x, paso):
    return None if x is None else round(round(x / paso) * paso, 3)
