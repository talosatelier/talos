"""Leer y validar lo que recibe el trabajador (`talos-job/1`, contracts/core/job.schema.json): entradas por
papel (pieza, proyecto, reglas, aceptados), con su huella, y parámetros (cambios, capas).

Lo que no tiene la forma de la orden (papel o parámetro desconocido, falta el proyecto, `capas` que no es un par de
enteros…) no tiene código en el contrato: PeticionMal, y el trabajador sale sin recibo. También una entrada anotada
cuya copia no está en la carpeta de entradas: el núcleo copia cada una antes de arrancar al trabajador (lo que no
existe lo corta él, `unreadable_input`), así que es un fallo interno, no un código de la orden (`part_not_found` está
retirado). Lo que sí tiene código (pieza que no es STL ni STEP, `capas` con desde > hasta, cambio de un tipo que no
vale, umbrales en la petición) para la operación con él (codigos.Parada). Que un STEP sea un sólido lo mira la
operación al sacar su malla."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..comun.peticion import Entrada, PeticionMal, entradas_por_papel
from ..laminado.ajustes import _corto
from .codigos import ORDEN, Parada

PAPELES = {"part": (1, None), "project": (1, 1), "rules": (0, 1), "accepted": (0, 1)}      # (mínimo, máximo)
PARAMETROS = ("overrides", "layers")
EXTENSIONES_STL = (".stl",)
EXTENSIONES_STEP = (".step", ".stp")          # sin distinguir mayúsculas, como en medir


@dataclass
class Peticion:
    piezas: list
    proyecto: Entrada
    reglas: Entrada | None = None
    aceptados: Entrada | None = None
    cambios: dict = field(default_factory=dict)
    capas: tuple | None = None
    umbrales: dict = field(default_factory=dict)


def _valor_de_cambio(clave: str, v):
    """Texto (o lista de textos) para project_settings.config; un tipo que no se puede escribir ahí es
    invalid_override."""
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return repr(v)
    if isinstance(v, list) and v and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in v):
        return [x if isinstance(x, str) else repr(x) for x in v]
    raise Parada("invalid_override", key=clave, value=_corto(v))


def leer(trabajo: dict, carpeta_base: Path) -> Peticion:
    """Peticion de un `talos-job/1`. Comprueba, por este orden: la forma (PeticionMal), que cada entrada exista
    y que su huella y su tamaño sean los anotados (PeticionMal: falta la copia o no es la que pesó el núcleo), que cada
    pieza sea un .stl, un .step o un .stp (unsupported_format), los parámetros (`capas` con desde > hasta:
    invalid_layers) y que no vengan umbrales (la orden toma las reglas de su fichero `reglas`: invalid_rules)."""
    por_papel, umbrales, parametros = entradas_por_papel(trabajo, carpeta_base, ORDEN, PAPELES)
    for e in por_papel["part"]:
        if Path(e.ruta).suffix.lower() not in EXTENSIONES_STL + EXTENSIONES_STEP:
            raise Parada("unsupported_format", path=e.ruta)
    desconocidos = sorted(set(parametros) - set(PARAMETROS))
    if desconocidos:
        raise PeticionMal(f"unknown parameters: {', '.join(desconocidos)} (the command takes {', '.join(PARAMETROS)})")
    cambios = parametros.get("overrides", {})
    if not isinstance(cambios, dict):
        raise PeticionMal("`overrides` has to be an object of key → value")
    capas = parametros.get("layers")
    if capas is not None:
        if not (isinstance(capas, list) and len(capas) == 2
                and all(isinstance(c, int) and not isinstance(c, bool) and c >= 0 for c in capas)):
            raise PeticionMal(f"`layers` has to be [from, to], integers ≥ 0 (got {capas!r:.60})")
        if capas[0] > capas[1]:
            raise Parada("invalid_layers", reason=f"from ({capas[0]}) is greater than to ({capas[1]})")
        capas = (capas[0], capas[1])
    if umbrales:
        raise Parada("invalid_rules", reason="the request has thresholds (" + ", ".join(sorted(umbrales)) + "); this "
                      "command takes its rules from its `rules` file")

    return Peticion(piezas=por_papel["part"], proyecto=por_papel["project"][0],
                    reglas=(por_papel["rules"] or [None])[0], aceptados=(por_papel["accepted"] or [None])[0],
                    cambios={k: _valor_de_cambio(k, v) for k, v in cambios.items()}, capas=capas, umbrales=umbrales)
