"""La ficha de un componente comprado (`talos-ficha/1`, contracts/ficha.schema.json) y su sólido: leerla, construir con
OCCT un sólido por parte (`cuerpo`, `salida`, `apoyo`: la unión de sus formas, en el sistema del componente) y colocar
un sólido con una `colocacion` del conjunto. Lo usarán encaja, simula y aguanta.

El paquete no lee el repo, así que el esquema no llega aquí: `leer_ficha` comprueba a mano la forma de lo que usa este
módulo (formato y formas) y para con `ficha_invalida` (el código de las tres órdenes) y un motivo llano. El resto de la
ficha lo valida el esquema en las pruebas de contracts/. OCCT se importa solo al construir o colocar: leer una ficha no
paga su arranque."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from .codigos import Parada

FORMATO = "talos-ficha/1"
PARTES = ("cuerpo", "salida", "apoyo")


def _mal(ruta: str, motivo: str) -> Parada:
    return Parada("ficha_invalida", ruta=ruta, motivo=motivo)


def _numero(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) <= sys.float_info.max   # math.isfinite fails with a huge int


def _vec3(forma: dict, clave: str, donde: str) -> str | None:
    v = forma.get(clave)
    if not (isinstance(v, list) and len(v) == 3 and all(_numero(x) for x in v)):
        return f"{donde}.{clave} no son tres números"
    return None


def _motivo_de_forma(forma, donde: str) -> str | None:
    """Por qué la forma no vale para construirla, o None."""
    if not isinstance(forma, dict):
        return f"{donde} no es un objeto"
    if forma.get("parte") not in PARTES:
        return f"{donde}.parte «{forma.get('parte')!s:.40}» no es {', '.join(PARTES)}"
    tipo = forma.get("tipo")
    if tipo == "caja":
        motivo = _vec3(forma, "min", donde) or _vec3(forma, "max", donde)
        if motivo:
            return motivo
        if not all(a < b for a, b in zip(forma["min"], forma["max"])):
            return f"{donde}: la caja no tiene min < max en los tres ejes"
        return None
    if tipo == "cilindro":
        motivo = _vec3(forma, "centro", donde) or _vec3(forma, "eje", donde)
        if motivo:
            return motivo
        if not any(forma["eje"]):
            return f"{donde}.eje es nulo"
        for clave in ("radio", "largo"):
            if not (_numero(forma.get(clave)) and forma[clave] > 0):
                return f"{donde}.{clave} no es un número mayor que 0"
        return None
    return f"{donde}.tipo «{tipo!s:.40}» no es caja ni cilindro"


def leer_ficha(camino, ruta: str | None = None) -> dict:
    """La ficha de `camino`, o Parada("ficha_invalida", ruta, motivo) si no se lee o no tiene la forma que usa este
    módulo. `ruta`: cómo se nombra en el mensaje (la de la petición); sin ella, solo el nombre del fichero, para no
    llevar al recibo una ruta del equipo."""
    camino = Path(camino)
    ruta = ruta or camino.name
    try:
        datos = camino.read_bytes()
    except FileNotFoundError:
        raise _mal(ruta, "el fichero no existe") from None
    except OSError as e:
        raise _mal(ruta, f"no se puede leer ({type(e).__name__})") from None
    try:
        ficha = json.loads(datos.decode("utf-8"))
    except UnicodeDecodeError:
        raise _mal(ruta, "no es texto UTF-8") from None
    except json.JSONDecodeError as e:
        raise _mal(ruta, f"no es JSON (línea {e.lineno}, columna {e.colno}: {e.msg})") from None
    if not isinstance(ficha, dict) or ficha.get("formato") != FORMATO:
        formato = ficha.get("formato") if isinstance(ficha, dict) else None
        raise _mal(ruta, f"no es una {FORMATO} (formato «{formato!s:.40}»)")
    formas = ficha.get("formas")
    if not isinstance(formas, list) or not formas:
        raise _mal(ruta, "no trae formas (hace falta una lista con al menos una)")
    for i, forma in enumerate(formas):
        motivo = _motivo_de_forma(forma, f"formas[{i}]")
        if motivo:
            raise _mal(ruta, motivo)
    return ficha


def _solido_de_forma(forma: dict):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    if forma["tipo"] == "caja":
        return BRepPrimAPI_MakeBox(gp_Pnt(*map(float, forma["min"])), gp_Pnt(*map(float, forma["max"]))).Shape()
    ejes = gp_Ax2(gp_Pnt(*map(float, forma["centro"])), gp_Dir(*map(float, forma["eje"])))
    return BRepPrimAPI_MakeCylinder(ejes, float(forma["radio"]), float(forma["largo"])).Shape()


def _unir(formas: list):
    """La unión de los sólidos; si queda un solo sólido, ese sólido (no un compuesto que lo lleva)."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    union = formas[0]
    for otra in formas[1:]:
        fusion = BRepAlgoAPI_Fuse(union, otra)
        if not fusion.IsDone():
            raise RuntimeError("OCCT no unió las formas de una parte de la ficha")
        union = fusion.Shape()
    solidos, e = [], TopExp_Explorer(union, TopAbs_SOLID)
    while e.More():
        solidos.append(e.Current())
        e.Next()
    return TopoDS.Solid_s(solidos[0]) if len(solidos) == 1 else union


def solidos_de_ficha(ficha: dict) -> dict:
    """{parte: sólido de OCCT} de las partes que nombran las formas de la ficha (la que devuelve `leer_ficha`), en el
    sistema del componente. Cada parte es la unión de sus formas."""
    partes = {}
    for parte in PARTES:
        formas = [_solido_de_forma(f) for f in ficha["formas"] if f["parte"] == parte]
        if formas:
            partes[parte] = _unir(formas)
    return partes


def transformacion(colocacion: dict):
    """La gp_Trsf de `colocacion` (conjunto.schema.json): primero el giro (`eje`, `grados`, mano derecha) alrededor del
    origen del cuerpo, después el traslado `posicion_mm`. ValueError si el eje del giro es nulo. La misma para un
    sólido (`colocar`) y para una pieza en malla (encaja/malla.py)."""
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    traslado = gp_Trsf()
    traslado.SetTranslation(gp_Vec(*map(float, colocacion["posicion_mm"])))
    giro = colocacion.get("giro")
    if giro:
        if not any(giro["eje"]):
            raise ValueError("el eje del giro de la colocación es nulo")
        rotacion = gp_Trsf()
        rotacion.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(*map(float, giro["eje"]))), math.radians(giro["grados"]))
        traslado = traslado.Multiplied(rotacion)          # traslado ∘ giro: el giro se aplica primero
    return traslado


def colocar(forma, colocacion: dict):
    """Una copia de `forma` colocada como dice `colocacion` (`transformacion`). ValueError si el eje del giro es
    nulo."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

    return BRepBuilderAPI_Transform(forma, transformacion(colocacion), True).Shape()
