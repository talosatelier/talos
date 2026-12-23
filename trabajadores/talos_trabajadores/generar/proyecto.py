"""Lo que hay de HOY en la carpeta del proyecto para calcular las tensiones de una pieza: el conjunto, sus sólidos y
fichas, las cargas que dejó `simula` y los recibos de donde salen la masa y el material. Nada se supone: cada cosa se
sigue por las huellas de los recibos, y lo que falta o ya no es de hoy para con la prueba que hay que pasar antes.

La cadena (los recibos, por sus entradas y no por su nombre):
    recibo de `simula` de este conjunto, con todas sus entradas como hoy
      → su fichero de cargas (por su huella) y los recibos de `medir` que usó
          → el recibo de `se_imprime` que pesó cada pieza (material, paredes, relleno)
Límite: los recibos del proyecto no van firmados (D-065) y aquí no se cotejan con el estado de TALOS."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..comun.peticion import PeticionMal, dentro, sha256
from ..encaja import conjunto as K
from .fallos import Fallo, PeticionMala

ID = re.compile(r"[A-Za-z0-9_-]+")
CONJUNTO, CARGAS, RECIBO = "talos-conjunto/1", "talos-cargas/1", "talos-recibo/1"
TOPE_JSON = 16 << 20               # bytes: un recibo o un conjunto mayor no se lee
FICHEROS_MAX = 2000                # los *.json que se miran buscando las cargas
# Cómo se llama cada prueba en la ventana (ventana/src/dominio/pruebas.ts)
ROTULO = {"se_imprime": "Se imprime", "medir": "Medidas y masa", "simula": "Se sostiene", "aguanta": "Aguanta"}


@dataclass
class Entrada:
    papel: str
    ruta: str
    sha256: str
    bytes: int


@dataclass
class Datos:
    """Lo que hace falta, con la huella de hoy de cada fichero."""
    raiz: Path
    conjunto_id: str
    conjunto: dict
    entradas: list = field(default_factory=list)       # [Entrada] con la forma de lo que recibe `aguanta`

    def trabajo(self) -> dict:
        """La petición de `aguanta` (talos-trabajo/1) con estas entradas, para leerlas por su mismo camino."""
        return {"formato": "talos-trabajo/1", "orden": "aguanta", "version_orden": "generar", "umbrales": {},
                "parametros": {}, "entradas": [{"papel": e.papel, "ruta": e.ruta, "sha256": e.sha256, "bytes": e.bytes}
                                               for e in self.entradas]}


class Carpeta:
    """La carpeta del proyecto, con las huellas ya sacadas."""

    def __init__(self, raiz: Path):
        self.raiz = Path(raiz)
        if not self.raiz.is_dir():
            raise PeticionMala("proyecto_no_existe", "No existe la carpeta del proyecto.")
        self._huellas: dict = {}

    def camino(self, ruta) -> Path | None:
        """Dentro del proyecto y sin salir por un enlace; None si no vale."""
        try:
            return dentro(self.raiz, ruta)
        except PeticionMal:
            return None

    def huella(self, ruta) -> tuple | None:
        """(sha256, bytes) de hoy, o None si no está o no se puede leer."""
        if not isinstance(ruta, str):
            return None
        if ruta not in self._huellas:
            c = self.camino(ruta)
            try:
                self._huellas[ruta] = sha256(c) if c is not None and c.is_file() else None
            except OSError:
                self._huellas[ruta] = None
        return self._huellas[ruta]

    def json(self, ruta):
        c = self.camino(ruta)
        try:
            if c is None or not c.is_file() or c.stat().st_size > TOPE_JSON:
                return None
            x = json.loads(c.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            return None
        return x if isinstance(x, dict) else None

    def jsons(self) -> list:
        """Los `*.json` del proyecto (la raíz primero), sin las carpetas ocultas, los recibos, las simulaciones ni lo exportado."""
        out = []
        for carpeta, subs, nombres in os.walk(self.raiz):
            subs[:] = sorted(s for s in subs if not s.startswith(".") and s not in ("recibos", "simulaciones", "exportado"))
            rel = os.path.relpath(carpeta, self.raiz)
            out += [os.path.normpath(os.path.join(rel, n)) for n in sorted(nombres) if n.endswith(".json")]
            if len(out) > FICHEROS_MAX:
                break
        return out[:FICHEROS_MAX]

    def recibos(self) -> list:
        """[(ruta, recibo)] de `recibos/` y sus subcarpetas, el más reciente primero."""
        out = []
        for carpeta, subs, nombres in os.walk(self.raiz / "recibos"):
            subs[:] = sorted(s for s in subs if not s.startswith("."))
            for n in sorted(nombres):
                if n.endswith(".json"):
                    ruta = os.path.relpath(os.path.join(carpeta, n), self.raiz)
                    r = self.json(ruta)
                    if r is not None and r.get("formato") == RECIBO and isinstance(r.get("datos"), dict):
                        out.append((ruta, r))
        return sorted(out, key=lambda x: str((x[1].get("contexto") or {}).get("generado") or "")
                      if isinstance(x[1].get("contexto"), dict) else "", reverse=True)

    def cambiadas(self, recibo: dict) -> list:
        """Las rutas de las entradas del recibo que ya no son las de hoy."""
        return [str(e.get("ruta")) for e in entradas(recibo)
                if (self.huella(e.get("ruta")) or (None,))[0] != e.get("sha256")]


def entradas(recibo: dict, papel: str | None = None) -> list:
    xs = recibo.get("entradas")
    xs = [e for e in xs if isinstance(e, dict)] if isinstance(xs, list) else []
    return [e for e in xs if papel is None or e.get("papel") == papel]


def leer_conjunto(carpeta: Carpeta, ident: str) -> tuple:
    """(ruta, conjunto) del conjunto `ident` (el nombre de su fichero en la raíz, sin `.json`)."""
    if not isinstance(ident, str) or not ID.fullmatch(ident):
        raise PeticionMala("conjunto_no_existe", "Ese conjunto no está en el proyecto.")
    ruta = f"{ident}.json"
    c = carpeta.json(ruta)
    if c is None or c.get("formato") != CONJUNTO:
        raise PeticionMala("conjunto_no_existe", f"El conjunto {ident} no está en el proyecto.")
    return ruta, c


def _igual(a, b) -> bool:
    return isinstance(a, str) and isinstance(b, str) and K.normal(a) == K.normal(b)


def reunir(raiz: Path, conjunto: str, pieza: str | None) -> Datos:
    """Todo lo que hace falta para calcular `pieza`, o Fallo con lo que hay que hacer antes."""
    carpeta = Carpeta(raiz)
    ruta, c = leer_conjunto(carpeta, conjunto)
    ids = [p.get("id") for p in c.get("piezas", []) if isinstance(p, dict)] if isinstance(c.get("piezas"), list) else []
    if pieza is None:
        raise PeticionMala("falta_pieza", "Elige una pieza: las tensiones se calculan de una en una.")
    if pieza not in ids:
        raise PeticionMala("pieza_no_existe", f"La pieza {pieza} no está en ese conjunto.")
    recibos = carpeta.recibos()
    simula = _simula(carpeta, recibos, ruta)
    d = Datos(Path(raiz), conjunto, c)
    vistas = set()

    def mas(papel: str, r: str):
        if (papel, K.normal(r)) in vistas:
            return
        vistas.add((papel, K.normal(r)))
        h = carpeta.huella(r)
        if h is None:
            raise Fallo("falta_fichero", f"Falta un fichero del proyecto: {r}.")
        d.entradas.append(Entrada(papel, r, *h))
    for e in entradas(simula[1]):
        if e.get("papel") in ("conjunto", "solido", "ficha", "medida"):
            mas(e["papel"], e["ruta"])
    for e in entradas(simula[1], "medida"):
        mas("impresion", _impresion(carpeta, recibos, e["ruta"]))
    mas("cargas", _cargas(carpeta, recibos, simula))
    mas("simulacion", simula[0])
    tabla = _materiales(carpeta, recibos, d)
    if tabla is not None:
        mas("materiales", tabla)
    return d


def _simula(carpeta: Carpeta, recibos: list, ruta_conjunto: str, para: str = "de ahí salen las fuerzas") -> tuple:
    """(ruta, recibo) de la última `simula` de este conjunto con cargas y con todo como hoy. `para`: lo que se dice que sale
    de ella si falta."""
    suyos = [(r, x) for r, x in recibos if x.get("orden") == "simula"
             and any(_igual(e.get("ruta"), ruta_conjunto) for e in entradas(x, "conjunto"))
             and isinstance(x["datos"].get("cargas"), dict)]
    if not suyos:
        raise Fallo("faltan_cargas", f"Primero pasa «{ROTULO['simula']}»: {para}.")
    viejas = None
    for r, x in suyos:
        cambiadas = carpeta.cambiadas(x)
        if not cambiadas:
            return r, x
        viejas = viejas or cambiadas
    otras = f" y {len(viejas) - 1} más" if len(viejas) > 1 else ""
    raise Fallo("cargas_viejas", f"Ha cambiado {viejas[0]}{otras}: pasa otra vez «{ROTULO['simula']}» antes.")


def _impresion(carpeta: Carpeta, recibos: list, ruta_medida: str) -> str:
    """Dónde está, por su huella, el recibo de `se_imprime` con que se pesó la pieza de ese recibo de `medir`. Tiene que ser
    de esa misma pieza; el proyecto del laminador puede haber cambiado (los números son los de aquel laminado)."""
    medida = carpeta.json(ruta_medida) or {}
    de, solido = entradas(medida, "impresion"), entradas(medida, "solido")
    que = solido[0].get("ruta") if solido else ruta_medida
    if len(de) != 1 or len(solido) != 1:
        raise Fallo("falta_impresion", f"Primero pasa «{ROTULO['se_imprime']}» y «{ROTULO['medir']}» de {que}: de ahí "
                                       "sale el material.")
    for r in [de[0].get("ruta")] + [r for r, x in recibos if x.get("orden") == "se_imprime"]:
        if (carpeta.huella(r) or (None,))[0] == de[0].get("sha256"):
            pieza = entradas(carpeta.json(r) or {}, "pieza")
            if [e.get("sha256") for e in pieza] == [solido[0].get("sha256")]:
                return r
    raise Fallo("impresion_vieja", f"La impresión de {que} no es de hoy: pasa otra vez «{ROTULO['se_imprime']}» y "
                                   f"«{ROTULO['medir']}».")


def _cargas(carpeta: Carpeta, recibos: list, simula: tuple) -> str:
    """Dónde está el fichero de cargas de esa `simula`, por su huella: donde lo nombre otro recibo o en cualquier carpeta del
    proyecto. Si nadie lo copió al proyecto (lo pide habilidad/SKILL.md), no se busca fuera de él."""
    huella = simula[1]["datos"]["cargas"].get("sha256")
    for r in [e.get("ruta") for _, x in recibos for e in entradas(x, "cargas")] + carpeta.jsons():
        if (carpeta.huella(r) or (None,))[0] == huella and (carpeta.json(r) or {}).get("formato") == CARGAS:
            return r
    raise Fallo("cargas_perdidas", f"El fichero de cargas de «{ROTULO['simula']}» no está en el proyecto: pásala otra vez "
                                   "y cópialo a su carpeta.")


def _materiales(carpeta: Carpeta, recibos: list, d: Datos) -> str | None:
    """La tabla de materiales que usó la última «Aguanta» de este conjunto con estas cargas, si llevaba una propia."""
    mias = {e.sha256 for e in d.entradas if e.papel == "cargas"}
    for _, r in recibos:
        if r.get("orden") == "aguanta" and {e.get("sha256") for e in entradas(r, "cargas")} & mias \
                and not carpeta.cambiadas(r):
            t = entradas(r, "materiales")
            return t[0]["ruta"] if t and isinstance(t[0].get("ruta"), str) else None
    return None
