"""Lo que hay de HOY en la carpeta del proyecto para calcular las tensiones de una pieza: el conjunto, sus sólidos y
fichas, las cargas que dejó `simula` y los recibos de donde salen la masa y el material. Nada se supone: cada cosa se
sigue por las huellas de los recibos, y lo que falta o ya no es de hoy para con la prueba que hay que pasar antes.

La cadena (los recibos, por sus entradas y no por su nombre):
    recibo de `simula` de este conjunto, con todas sus entradas como hoy
      → su fichero de cargas (por su huella) y los recibos de `measure` que usó
          → el recibo de `prints` que pesó cada pieza (material, paredes, relleno)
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
CONJUNTO, CARGAS, RECIBO = "talos-assembly/1", "talos-loads/1", "talos-receipt/1"
TOPE_JSON = 16 << 20               # bytes: un recibo o un conjunto mayor no se lee
FICHEROS_MAX = 2000                # los *.json que se miran buscando las cargas
# Cómo se llama cada prueba en la ventana (app/src/dominio/pruebas.ts)
ROTULO = {"prints": "Prints", "measure": "Size and mass", "simulate": "Stands", "holds": "Holds"}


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
    entradas: list = field(default_factory=list)       # [Entrada] con la forma de lo que recibe `holds`

    def trabajo(self) -> dict:
        """La petición de `holds` (talos-job/1) con estas entradas, para leerlas por su mismo camino."""
        return {"format": "talos-job/1", "command": "holds", "command_version": "generate", "thresholds": {},
                "parameters": {}, "inputs": [{"role": e.papel, "path": e.ruta, "sha256": e.sha256, "bytes": e.bytes}
                                               for e in self.entradas]}


class Carpeta:
    """La carpeta del proyecto, con las huellas ya sacadas."""

    def __init__(self, raiz: Path):
        self.raiz = Path(raiz)
        if not self.raiz.is_dir():
            raise PeticionMala("project_not_found", "The project folder does not exist.")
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
            subs[:] = sorted(s for s in subs if not s.startswith(".") and s not in ("receipts", "simulations", "exported"))
            rel = os.path.relpath(carpeta, self.raiz)
            out += [os.path.normpath(os.path.join(rel, n)) for n in sorted(nombres) if n.endswith(".json")]
            if len(out) > FICHEROS_MAX:
                break
        return out[:FICHEROS_MAX]

    def recibos(self) -> list:
        """[(ruta, recibo)] de `receipts/` y sus subcarpetas, el más reciente primero."""
        out = []
        for carpeta, subs, nombres in os.walk(self.raiz / "receipts"):
            subs[:] = sorted(s for s in subs if not s.startswith("."))
            for n in sorted(nombres):
                if n.endswith(".json"):
                    ruta = os.path.relpath(os.path.join(carpeta, n), self.raiz)
                    r = self.json(ruta)
                    if r is not None and r.get("format") == RECIBO and isinstance(r.get("data"), dict):
                        out.append((ruta, r))
        return sorted(out, key=lambda x: str((x[1].get("context") or {}).get("generated_at") or "")
                      if isinstance(x[1].get("context"), dict) else "", reverse=True)

    def cambiadas(self, recibo: dict) -> list:
        """Las rutas de las entradas del recibo que ya no son las de hoy."""
        return [str(e.get("path")) for e in entradas(recibo)
                if (self.huella(e.get("path")) or (None,))[0] != e.get("sha256")]


def entradas(recibo: dict, papel: str | None = None) -> list:
    xs = recibo.get("inputs")
    xs = [e for e in xs if isinstance(e, dict)] if isinstance(xs, list) else []
    return [e for e in xs if papel is None or e.get("role") == papel]


def leer_conjunto(carpeta: Carpeta, ident: str) -> tuple:
    """(ruta, conjunto) del conjunto `ident` (el nombre de su fichero en la raíz, sin `.json`)."""
    if not isinstance(ident, str) or not ID.fullmatch(ident):
        raise PeticionMala("assembly_not_found", "That assembly is not in the project.")
    ruta = f"{ident}.json"
    c = carpeta.json(ruta)
    if c is None or c.get("format") != CONJUNTO:
        raise PeticionMala("assembly_not_found", f"The assembly {ident} is not in the project.")
    return ruta, c


def _igual(a, b) -> bool:
    return isinstance(a, str) and isinstance(b, str) and K.normal(a) == K.normal(b)


def reunir(raiz: Path, conjunto: str, pieza: str | None) -> Datos:
    """Todo lo que hace falta para calcular `pieza`, o Fallo con lo que hay que hacer antes."""
    carpeta = Carpeta(raiz)
    ruta, c = leer_conjunto(carpeta, conjunto)
    ids = [p.get("id") for p in c.get("parts", []) if isinstance(p, dict)] if isinstance(c.get("parts"), list) else []
    if pieza is None:
        raise PeticionMala("missing_part", "Choose a part: stresses are calculated one part at a time.")
    if pieza not in ids:
        raise PeticionMala("part_not_found", f"The part {pieza} is not in that assembly.")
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
            raise Fallo("missing_file", f"A file of the project is missing: {r}.")
        d.entradas.append(Entrada(papel, r, *h))
    for e in entradas(simula[1]):
        if e.get("role") in ("assembly", "solid", "datasheet", "measure_receipt"):
            mas(e["role"], e["path"])
    for e in entradas(simula[1], "measure_receipt"):
        mas("print_receipt", _impresion(carpeta, recibos, e["path"]))
    mas("loads", _cargas(carpeta, recibos, simula))
    mas("simulate_receipt", simula[0])
    tabla = _materiales(carpeta, recibos, d)
    if tabla is not None:
        mas("materials", tabla)
    return d


def _simula(carpeta: Carpeta, recibos: list, ruta_conjunto: str, para: str = "the forces come from it") -> tuple:
    """(ruta, recibo) de la última `simula` de este conjunto con cargas y con todo como hoy. `para`: lo que se dice que sale
    de ella si falta."""
    suyos = [(r, x) for r, x in recibos if x.get("command") == "simulate"
             and any(_igual(e.get("path"), ruta_conjunto) for e in entradas(x, "assembly"))
             and isinstance(x["data"].get("loads"), dict)]
    if not suyos:
        raise Fallo("missing_loads", f"First run “{ROTULO['simulate']}”: {para}.")
    viejas = None
    for r, x in suyos:
        cambiadas = carpeta.cambiadas(x)
        if not cambiadas:
            return r, x
        viejas = viejas or cambiadas
    otras = f" and {len(viejas) - 1} more" if len(viejas) > 1 else ""
    raise Fallo("outdated_loads", f"{viejas[0]}{otras} changed: run “{ROTULO['simulate']}” again first.")


def _impresion(carpeta: Carpeta, recibos: list, ruta_medida: str) -> str:
    """Dónde está, por su huella, el recibo de `prints` con que se pesó la pieza de ese recibo de `measure`. Tiene que ser
    de esa misma pieza; el proyecto del laminador puede haber cambiado (los números son los de aquel laminado)."""
    medida = carpeta.json(ruta_medida) or {}
    de, solido = entradas(medida, "print_receipt"), entradas(medida, "solid")
    que = solido[0].get("path") if solido else ruta_medida
    if len(de) != 1 or len(solido) != 1:
        raise Fallo("missing_print_receipt", f"First run “{ROTULO['prints']}” and “{ROTULO['measure']}” for {que}: the "
                                       "material comes from them.")
    for r in [de[0].get("path")] + [r for r, x in recibos if x.get("command") == "prints"]:
        if (carpeta.huella(r) or (None,))[0] == de[0].get("sha256"):
            pieza = entradas(carpeta.json(r) or {}, "part")
            if [e.get("sha256") for e in pieza] == [solido[0].get("sha256")]:
                return r
    raise Fallo("outdated_print_receipt", f"The print of {que} is out of date: run “{ROTULO['prints']}” and "
                                   f"“{ROTULO['measure']}” again.")


def _cargas(carpeta: Carpeta, recibos: list, simula: tuple) -> str:
    """Dónde está el fichero de cargas de esa `simula`, por su huella: donde lo nombre otro recibo o en cualquier carpeta del
    proyecto. Si nadie lo copió al proyecto (lo pide skill/SKILL.md), no se busca fuera de él."""
    huella = simula[1]["data"]["loads"].get("sha256")
    for r in [e.get("path") for _, x in recibos for e in entradas(x, "loads")] + carpeta.jsons():
        if (carpeta.huella(r) or (None,))[0] == huella and (carpeta.json(r) or {}).get("format") == CARGAS:
            return r
    raise Fallo("lost_loads", f"The loads file of “{ROTULO['simulate']}” is not in the project: run it again and "
                                   "copy the file to its folder.")


def _materiales(carpeta: Carpeta, recibos: list, d: Datos) -> str | None:
    """La tabla de materiales que usó la última «Aguanta» de este conjunto con estas cargas, si llevaba una propia."""
    mias = {e.sha256 for e in d.entradas if e.papel == "loads"}
    for _, r in recibos:
        if r.get("command") == "holds" and {e.get("sha256") for e in entradas(r, "loads")} & mias \
                and not carpeta.cambiadas(r):
            t = entradas(r, "materials")
            return t[0]["path"] if t and isinstance(t[0].get("path"), str) else None
    return None
