"""Validar un JSON contra un esquema de contracts/ sin jsonschema (solo está en el entorno de pruebas): el subconjunto
de JSON Schema 2020-12 que usan `cargas.schema.json` y `materiales.schema.json` (type, const, enum, required,
properties, additionalProperties, items, minItems, maxItems, minProperties, minLength, pattern, minimum,
exclusiveMinimum, anyOf y $ref locales). Una palabra clave que no conoce → ValueError (así un esquema nuevo no se
valida a medias). Las pruebas lo comparan con jsonschema sobre los dos esquemas y sus mutaciones."""

from __future__ import annotations

import json
import math
import re
import sys
from importlib import resources

IGNORADAS = {"$schema", "$id", "title", "description", "$defs"}
CONOCIDAS = {"type", "const", "enum", "required", "properties", "additionalProperties", "items", "minItems",
             "maxItems", "minProperties", "minLength", "pattern", "minimum", "exclusiveMinimum", "anyOf", "$ref"}


def cargar(nombre: str) -> dict:
    """Un esquema que viaja con el paquete (copia del de contracts/; una prueba mira que es el mismo)."""
    return json.loads(resources.files(__package__).joinpath(nombre).read_text(encoding="utf-8"))


def _tipo(v, t: str) -> bool:
    if t == "object":
        return isinstance(v, dict)
    if t == "array":
        return isinstance(v, list)
    if t == "string":
        return isinstance(v, str)
    if t == "boolean":
        return isinstance(v, bool)
    if t == "null":
        return v is None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    if t == "number":
        return abs(v) <= sys.float_info.max                        # math.isfinite fails with a huge int
    if t == "integer":
        return isinstance(v, int) or (math.isfinite(v) and float(v).is_integer())
    raise ValueError(f"tipo de esquema desconocido: {t}")


def errores(v, esquema: dict, raiz: dict | None = None, donde: str = "") -> list:
    """Lista de errores («donde: motivo»), vacía si `v` cumple `esquema`."""
    raiz = esquema if raiz is None else raiz
    sitio = donde or "(raíz)"
    desconocidas = set(esquema) - CONOCIDAS - IGNORADAS
    if desconocidas:
        raise ValueError(f"palabras clave de esquema sin validar: {sorted(desconocidas)}")
    if "$ref" in esquema:
        ref = esquema["$ref"]
        if not ref.startswith("#/"):
            raise ValueError(f"$ref no local: {ref}")
        destino = raiz
        for parte in ref[2:].split("/"):
            destino = destino[parte]
        out = errores(v, destino, raiz, donde)
        if out:
            return out
    if "anyOf" in esquema:
        if not any(not errores(v, s, raiz, donde) for s in esquema["anyOf"]):
            return [f"{sitio}: no cumple ninguna de las opciones"]
    if "type" in esquema:
        tipos = esquema["type"] if isinstance(esquema["type"], list) else [esquema["type"]]
        if not any(_tipo(v, t) for t in tipos):
            return [f"{sitio}: tiene que ser {' o '.join(tipos)}"]
    if "const" in esquema and not _igual(v, esquema["const"]):
        return [f"{sitio}: tiene que valer {esquema['const']!r}"]
    if "enum" in esquema and not any(_igual(v, x) for x in esquema["enum"]):
        return [f"{sitio}: tiene que ser uno de {esquema['enum']!r}"]
    out = []
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in esquema and v < esquema["minimum"]:
            out.append(f"{sitio}: tiene que ser ≥ {esquema['minimum']}")
        if "exclusiveMinimum" in esquema and v <= esquema["exclusiveMinimum"]:
            out.append(f"{sitio}: tiene que ser > {esquema['exclusiveMinimum']}")
    if isinstance(v, str):
        if "minLength" in esquema and len(v) < esquema["minLength"]:
            out.append(f"{sitio}: vacío")
        if "pattern" in esquema and not re.search(esquema["pattern"], v):
            out.append(f"{sitio}: no cumple el patrón {esquema['pattern']}")
    if isinstance(v, list):
        if "minItems" in esquema and len(v) < esquema["minItems"]:
            out.append(f"{sitio}: tiene que tener al menos {esquema['minItems']} elementos")
        if "maxItems" in esquema and len(v) > esquema["maxItems"]:
            out.append(f"{sitio}: tiene que tener como mucho {esquema['maxItems']} elementos")
        if "items" in esquema:
            for i, x in enumerate(v):
                out += errores(x, esquema["items"], raiz, f"{donde}[{i}]")
    if isinstance(v, dict):
        for k in esquema.get("required", []):
            if k not in v:
                out.append(f"{sitio}: falta «{k}»")
        if "minProperties" in esquema and len(v) < esquema["minProperties"]:
            out.append(f"{sitio}: tiene que tener al menos {esquema['minProperties']} claves")
        props = esquema.get("properties", {})
        extra = esquema.get("additionalProperties", True)
        for k, x in v.items():
            sub = f"{donde}.{k}" if donde else k
            if k in props:
                out += errores(x, props[k], raiz, sub)
            elif extra is False:
                out.append(f"{sitio}: clave no admitida «{k}»")
            elif isinstance(extra, dict):
                out += errores(x, extra, raiz, sub)
    return out


def _igual(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    return a == b
