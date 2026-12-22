"""Leer y validar lo que recibe el trabajador (`talos-trabajo/1`, contratos/nucleo/trabajo.schema.json): entradas por
papel (pieza, proyecto, reglas, aceptados), con su huella, y parámetros (cambios, capas).

Lo que no tiene la forma de la orden (papel o parámetro desconocido, falta el proyecto, `capas` que no es un par de
enteros…) no tiene código en el contrato: PeticionMal, y el trabajador sale sin recibo. También una entrada anotada
cuya copia no está en la carpeta de entradas: el núcleo copia cada una antes de arrancar al trabajador (lo que no
existe lo corta él, `entrada_ilegible`), así que es un fallo interno, no un código de la orden (`pieza_no_existe` está
retirado). Lo que sí tiene código (pieza que no es STL ni STEP, `capas` con desde > hasta, cambio de un tipo que no
vale, umbrales en la petición) para la operación con él (codigos.Parada). Que un STEP sea un sólido lo mira la
operación al sacar su malla."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..comun.peticion import Entrada, PeticionMal, entradas_por_papel
from ..laminado.ajustes import _corto
from .codigos import ORDEN, Parada

PAPELES = {"pieza": (1, None), "proyecto": (1, 1), "reglas": (0, 1), "aceptados": (0, 1)}      # (mínimo, máximo)
PARAMETROS = ("cambios", "capas")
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
    cambio_invalido."""
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return repr(v)
    if isinstance(v, list) and v and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in v):
        return [x if isinstance(x, str) else repr(x) for x in v]
    raise Parada("cambio_invalido", clave=clave, valor=_corto(v))


def leer(trabajo: dict, carpeta_base: Path) -> Peticion:
    """Peticion de un `talos-trabajo/1`. Comprueba, por este orden: la forma (PeticionMal), que cada entrada exista
    y que su huella y su tamaño sean los anotados (PeticionMal: falta la copia o no es la que pesó el núcleo), que cada
    pieza sea un .stl, un .step o un .stp (formato_no_admitido), los parámetros (`capas` con desde > hasta:
    capas_invalidas) y que no vengan umbrales (la orden toma las reglas de su fichero `reglas`: reglas_invalidas)."""
    por_papel, umbrales, parametros = entradas_por_papel(trabajo, carpeta_base, ORDEN, PAPELES)
    for e in por_papel["pieza"]:
        if Path(e.ruta).suffix.lower() not in EXTENSIONES_STL + EXTENSIONES_STEP:
            raise Parada("formato_no_admitido", ruta=e.ruta)
    desconocidos = sorted(set(parametros) - set(PARAMETROS))
    if desconocidos:
        raise PeticionMal(f"parámetros desconocidos: {', '.join(desconocidos)} (la orden admite "
                          f"{', '.join(PARAMETROS)})")
    cambios = parametros.get("cambios", {})
    if not isinstance(cambios, dict):
        raise PeticionMal("«cambios» tiene que ser un objeto clave → valor")
    capas = parametros.get("capas")
    if capas is not None:
        if not (isinstance(capas, list) and len(capas) == 2
                and all(isinstance(c, int) and not isinstance(c, bool) and c >= 0 for c in capas)):
            raise PeticionMal(f"«capas» tiene que ser [desde, hasta], enteros ≥ 0 (llegó {capas!r:.60})")
        if capas[0] > capas[1]:
            raise Parada("capas_invalidas", motivo=f"desde ({capas[0]}) es mayor que hasta ({capas[1]})")
        capas = (capas[0], capas[1])
    if umbrales:
        raise Parada("reglas_invalidas", motivo="la petición trae umbrales (" + ", ".join(sorted(umbrales)) + "); esta "
                      "orden toma las reglas de su fichero `reglas`")

    return Peticion(piezas=por_papel["pieza"], proyecto=por_papel["proyecto"][0],
                    reglas=(por_papel["reglas"] or [None])[0], aceptados=(por_papel["aceptados"] or [None])[0],
                    cambios={k: _valor_de_cambio(k, v) for k, v in cambios.items()}, capas=capas, umbrales=umbrales)
