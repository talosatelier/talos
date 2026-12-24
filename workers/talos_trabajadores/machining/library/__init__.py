"""Parametric parts of a two-legged robot, drawn by us. What they are and their limits, in catalog.py (without CadQuery); their shape, in
shapes.py; thumbnails and times, in computed.json, which `python -m talos_trabajadores.machining.library.build` writes again."""

from __future__ import annotations

import functools
import json
import math
from pathlib import Path

from ...comun.demostracion import PeticionMala
from ..model import Notice, Text
from .catalog import PARTS

VERSION = 3                        # goes up when a shape or its limits change: the fingerprints of the plans made with it stop matching
COMPUTED = Path(__file__).with_name("computed.json")
WHOLE = {"teeth"}                  # parameters that only take whole numbers


def _bad(en: str, es: str) -> PeticionMala:
    e = PeticionMala("peticion_mala", es)
    e.text = Text(en, es)
    return e


@functools.lru_cache(maxsize=1)
def _computed() -> dict:
    try:
        x = json.loads(COMPUTED.read_text(encoding="utf-8"))
        return x["parts"] if x["version"] == VERSION else {}
    except (OSError, ValueError, KeyError):
        return {}


def entries() -> list:
    """What `que-se-puede` says of each part, without loading CadQuery."""
    return [{**{k: v for k, v in p.items() if k != "sources"}, "needs": needs(p["id"], {}),
             **_computed().get(p["id"], {"minutes": None, "thumb": {"size": [1, 1], "paths": [], "texts": []}})} for p in PARTS]


def entry(ident: str) -> dict:
    for p in PARTS:
        if p["id"] == ident:
            return p
    raise _bad("That part is not in the library.", "Esa pieza no está en el catálogo.")


def checked(ident: str, params: dict) -> dict:
    """All its parameters as numbers, the missing ones with their default; PeticionMala if one is not its own or out of its limits."""
    known = {p["id"]: p for p in entry(ident)["params"]}
    if not isinstance(params, dict) or set(params) - set(known):
        raise _bad("This part does not have one of the measures asked for.", "Esta pieza no tiene alguna de las medidas pedidas.")
    out = {}
    for k, p in known.items():
        v = params.get(k, p["default"])
        name = p["name"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise _bad(f"{name.en}: a number is needed.", f"{name.es}: hace falta un número.")
        if not p["min"] - 1e-9 <= v <= p["max"] + 1e-9:
            low, high = f"{p['min']:g}", f"{p['max']:g}"
            raise _bad(f"{name.en}: from {low} to {high}.", f"{name.es}: de {low.replace('.', ',')} a {high.replace('.', ',')}.")
        if k in WHOLE and v != int(v):
            raise _bad(f"{name.en}: a whole number is needed.", f"{name.es}: hace falta un número entero.")
        out[k] = float(v)
    return out


def needs(ident: str, params: dict) -> str:
    """The machine it takes with those measures: `router3`, or `axis4` for a gear whose teeth a 3 mm end mill does not fit between."""
    if ident == "spur_gear":
        from .gear import root_radius
        p = checked(ident, params)
        return "router3" if root_radius(p["module"], p["teeth"])[1] else "axis4"
    return entry(ident)["needs"]


def notices(ident: str, params: dict) -> list:
    if needs(ident, params) != "axis4":
        return []
    return [Notice("needs_axis4", "warning", Text(
        "A 3 mm end mill does not fit between these teeth: use a larger module, or cut them with a gear cutter on a fourth axis.",
        "Entre estos dientes no cabe una fresa de 3 mm: usa un módulo mayor, o tállalos con fresa de módulo en un cuarto eje."))]


def make(ident: str, params: dict) -> tuple:
    """(TopoDS_Solid, {(x, y, z): {"thread" | "fit"}}) with those measures."""
    p = checked(ident, params)
    from ...comun.solido import un_solido
    from .shapes import MAKERS
    part = MAKERS[ident](**p)
    return un_solido(part.made().wrapped), part.declared
