#!/usr/bin/env python3
"""The dossier of a design on one page, in a single HTML file.

It holds the TALOS receipts cross-checked, the numbers that matter, what is left to review and the sheets of the assembly.

Uso:
    python3 scripts/informe_proyecto.py PROYECTO --output expediente.html [--state CARPETA_DE_ESTADO]
        [--assembly assembly.json] [--receipts receipts/] [--title "…"] [--angles 0 60 -60] [--joint ID]
        [--without-drawings] [--date "2026-12-01T12:00+01:00"] [--full-paths] [--partial]

- PROYECTO: la carpeta base del diseño (de ella cuelgan las rutas de las entradas de los recibos). `--assembly` y
  `--receipts` son relativas a ella (de serie, `assembly.json` y todos los `*.json` de `receipts/`, sin subcarpetas).
- `--state`: la carpeta de estado del núcleo (la que tiene `jobs/`). Con ella, cada recibo se coteja con el que
  publicó la orden (`jobs/<job_id>/receipt.json`) por contenido (el JSON leído; la terminal escribe las claves
  ordenadas), `loads.json` con el `output/loads.json` del trabajo de `simulate` y se leen los argumentos de cada
  petición. Sin ella, el expediente lo dice arriba.
- Lo que pasa de una orden a otra (D-065), reconocido por su contenido y no por el nombre o el papel: toda entrada que
  es un `talos-receipt/1` tiene que ser el publicado (con `--state`) y el que el expediente enseña para esa orden y
  pieza (el mismo fichero o el mismo contenido); toda entrada que es un `talos-loads/1`, tener la huella
  `datos.cargas.sha256` de un recibo de `simulate` del expediente y (con `--state`) ser igual a su `output/loads.json`.
  Si no, «EXPEDIENTE NO FIABLE».
- La cadena de un conjunto: `prints` y `measure` de cada pieza, y `fits`, `simulate` y `holds` de ESE conjunto
  (su entrada `conjunto`). Si falta alguno, «INCOMPLETO: faltan …» y sale con 1; `--partial` lo pide a propósito
  (salvedad y 0). Un recibo de `fits`, `simulate` o `holds` de otro conjunto es un fallo del cotejo.
- El expediente se enseña fuera del equipo: de serie, de las carpetas del proyecto y del estado solo sale su nombre, y
  la carpeta personal se escribe «~» en todo lo demás (la orden, textos de los recibos). `--full-paths`, tal cual.
- Las láminas las dibuja `dibujar_conjunto.py` (importado): hace falta el Python de .venv (CadQuery y matplotlib);
  sin él, el expediente sale igual y lo dice. De serie, la junta a 0° y en sus dos límites.

Sale con 0 si ningún recibo da «falla», «no evaluable» ni «rechazado», el cotejo está bien (o no se pidió) y la
cadena está entera (o se pidió `--partial`); con 1 si alguno lo da, el cotejo falla o falta un recibo; con 2 si el
proyecto no se puede leer (con el motivo). Escribe una línea de
resumen. Solo biblioteca estándar. Misma entrada, mismo HTML salvo la fecha de generación (`--date` la fija).
No añade ninguna comprobación propia salvo el cotejo: todo lo demás sale de los recibos."""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime
import hashlib
import html
import io
import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

CADENA = ("prints", "measure", "fits", "simulate", "holds")
QUE_HACE = {
    "prints": "slices the part with the slicer project and compares the G-code with it",
    "measure": "volume, centre of mass and mass of the part (the grams from slicing)",
    "fits": "collisions as assembled and when turning, clearances, screws and the assembly sequence step by step",
    "simulate": "whether the servo has enough torque for the weight in the worst pose, and the loads that go through each connection",
    "holds": "whether connections and sections hold those loads, calculated by formula",
}
ETIQUETA = {"passes": "passes", "to_review": "to review", "fails": "fails", "not_evaluable": "not evaluable",
            "rejected": "rejected"}
CLASE = {"passes": "pasa", "to_review": "mirar", "fails": "mal", "not_evaluable": "gris", "rejected": "gris"}
GRAVEDAD = {"passes": 0, "to_review": 1, "fails": 2, "not_evaluable": 3, "rejected": 4}   # desconocido: 5
NO_VALE = ("fails", "not_evaluable", "rejected")
NO_QUITA = ("datasheet_not_measured", "hole_not_checked", "assumed_mass", "thread_without_data", "unverified_material",
            "part_not_held_anywhere")
QUE_ES = {   # una línea llana por tipo de «a mirar» conocido; los demás salen con su nombre
    "datasheet_not_measured": "values in the datasheet of the bought component not measured with the component in hand",
    "hole_not_checked": "screws on a bought component whose hole or space for the head is not checked: "
                             "to clear it, declare in its datasheet the clearance hole, measured, and that space",
    "assumed_mass": "assumed masses, neither weighed nor taken from slicing",
    "thread_without_data": "screws that thread into the component, whose material the datasheet does not give: whether they "
                      "pull out is not calculated",
    "unverified_material": "material properties from the manufacturer's datasheet, without test parts printed and broken",
    "part_not_held_anywhere": "parts for which the assembly does not say where they are held: their sections are not calculated",
    "connection_with_gap": "screws that close a gap when tightened: they bend the part and that stress is not calculated",
    "assumed_zone_invaded": "places the component needs free (connector, cable), with assumed measurements, that "
                              "are occupied",
    "tight_step": "very tight assembly steps",
    "different_axes": "screws of the same connection that are not parallel",
    "slicing": "slicing findings (the G-code compared with the part), with their layer and their measurement",
}
RE_ID = re.compile(r"[0-9a-f]{16,64}")
RAYA = "—"


class NoSePuede(Exception):
    pass


# ------------------------------------------------------------------------------------------------------------------
# Lectura tolerante
# ------------------------------------------------------------------------------------------------------------------
def g(o, *claves, defecto=None):
    """o[c1][c2]… o `defecto` si falta algo, es null o no es del tipo que toca."""
    for c in claves:
        if isinstance(c, int):
            if not isinstance(o, list) or not -len(o) <= c < len(o):
                return defecto
        elif not isinstance(o, dict) or c not in o:
            return defecto
        o = o[c]
    return defecto if o is None else o


def lista(o) -> list:
    return o if isinstance(o, list) else []


def es_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def datos(r) -> dict:
    """`datos` del recibo si es un objeto; si no (falta, null, un número, una lista…), vacío."""
    D = r.d.get("data")
    return D if isinstance(D, dict) else {}


def sino(v, si: str, no: str) -> str:
    """`si` para true, `no` para false y «—» para cualquier otra cosa (1 no es true)."""
    return si if v is True else no if v is False else RAYA


def num(v, dec: int = 2, unidad: str = "") -> str:
    """Número con punto decimal y `dec` decimales; «—» si no es un número."""
    if not es_num(v):
        return RAYA
    t = f"{v:.{dec}f}"
    return f"{t} {unidad}" if unidad and unidad not in ("×",) else t + unidad


def _sin_repetidas(pares: list) -> dict:
    d = {}
    for k, v in pares:
        if k in d:
            raise ValueError(f"repeated key: {k}")
        d[k] = v
    return d


def canonico(b: bytes) -> str | None:
    """El contenido JSON de `b` escrito de una sola manera (claves ordenadas, sin espacios), o None si no es JSON o
    repite una clave (cada lector se puede quedar con una). Dos ficheros con el mismo contenido y distinta escritura
    (la terminal ordena las claves y acaba en salto de línea) dan lo mismo; 1, 1.0 y true no."""
    try:
        return json.dumps(json.loads(b.decode("utf-8"), object_pairs_hook=_sin_repetidas), sort_keys=True,
                          ensure_ascii=False, separators=(",", ":"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None


def sha256(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for trozo in iter(lambda: fh.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


CASA = None      # la carpeta personal que se cambia por «~» al escribir (None con --full-paths)


def ocultar(t: str) -> str:
    """El texto con la carpeta personal cambiada por «~» (el expediente se enseña fuera del equipo)."""
    if not CASA or CASA == "/":
        return t
    return re.sub(re.escape(CASA.rstrip("/")) + r"(?=/|$|[^\w.-])", "~", t)


def e(x) -> str:
    """Todo lo que viene de un fichero pasa por aquí: escapado y sin la carpeta personal."""
    return html.escape(ocultar("" if x is None else str(x)), quote=True)


def fecha_corta(t) -> str:
    if not isinstance(t, str):
        return RAYA
    m = re.match(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})", t)
    return f"{m.group(1)} {m.group(2)}" if m else t


# ------------------------------------------------------------------------------------------------------------------
# Leer el proyecto
# ------------------------------------------------------------------------------------------------------------------
def leer(a) -> SimpleNamespace:
    proyecto = Path(a.proyecto)
    if not proyecto.is_dir():
        raise NoSePuede(f"the project folder {proyecto} does not exist")
    proyecto = proyecto.resolve()
    f_conjunto = proyecto / a.conjunto
    if not f_conjunto.is_file():
        raise NoSePuede(f"the assembly {f_conjunto} is missing")
    try:
        conjunto = json.loads(f_conjunto.read_text(encoding="utf-8"))
    except (OSError, ValueError) as x:
        raise NoSePuede(f"cannot read the assembly {f_conjunto}: {x}") from None
    if not isinstance(conjunto, dict):
        raise NoSePuede(f"the assembly {f_conjunto} is not a JSON object")
    d_recibos = proyecto / a.recibos
    if not d_recibos.is_dir():
        raise NoSePuede(f"the receipts folder {d_recibos} does not exist")
    estado = None
    if a.estado is not None:
        estado = Path(a.estado).resolve()
        if not (estado / "jobs").is_dir():
            raise NoSePuede(f"{estado} is not a TALOS state folder: it has no jobs/")
    recibos, no_recibos = [], []
    for f in sorted(d_recibos.glob("*.json")):
        if not f.is_file():
            continue
        b = f.read_bytes()
        try:
            d = json.loads(b.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            no_recibos.append((f.name, "not JSON"))
            continue
        if not isinstance(d, dict) or d.get("format") != "talos-receipt/1":
            no_recibos.append((f.name, "not a talos-receipt/1"))
            continue
        recibos.append(SimpleNamespace(nombre=f.name, ruta=f.resolve(), bytes=b, d=d, canon=canonico(b),
                                       orden=str(d.get("command")), veredicto=str(d.get("verdict"))))
    if not recibos:
        raise NoSePuede(f"there is no TALOS receipt in {d_recibos}")
    recibos.sort(key=lambda r: (CADENA.index(r.orden) if r.orden in CADENA else len(CADENA), r.orden,
                                quien(r), r.nombre))
    diario = proyecto / "PROGRESS.md"
    return SimpleNamespace(proyecto=proyecto, conjunto=conjunto, f_conjunto=f_conjunto.resolve(),
                           d_recibos=d_recibos, estado=estado, recibos=recibos, no_recibos=no_recibos,
                           parcial=bool(getattr(a, "parcial", False)),
                           cargas=proyecto / "loads.json",
                           diario=diario.read_text(encoding="utf-8", errors="replace") if diario.is_file() else None)


def quien(r) -> str:
    """Pieza o conjunto del recibo, sacado de sus entradas."""
    return quien_d(r.d)


def quien_d(d: dict) -> str:
    """Pieza o conjunto de un recibo leído (un dict), sacado de sus entradas."""
    ent = [x for x in lista(d.get("inputs")) if isinstance(x, dict)]
    if any(x.get("role") == "assembly" for x in ent):
        return "assembly"
    piezas = [Path(str(x.get("path"))).stem for x in ent if x.get("role") in ("part", "solid")]
    return ", ".join(dict.fromkeys(piezas)) or RAYA


# ------------------------------------------------------------------------------------------------------------------
# Cotejo
# ------------------------------------------------------------------------------------------------------------------
def dentro(proyecto: Path, ruta) -> Path | None:
    """El fichero de la entrada si su ruta es relativa y queda dentro del proyecto; si no, None."""
    if not isinstance(ruta, str) or not ruta or ruta.startswith(("/", "~")) or "\\" in ruta or ":" in ruta:
        return None
    if ".." in Path(ruta).parts:
        return None
    f = (proyecto / ruta).resolve()
    try:
        f.relative_to(proyecto)
    except ValueError:
        return None
    return f


def igual_a(pub: bytes, b: bytes, si: str, no: str) -> tuple:
    """(«bien», si) si `b` es igual a `pub` (los bytes o, si no, el contenido JSON); si no, («mal», no)."""
    if pub == b:
        return ("bien", si)
    c = canonico(pub)
    if c is not None and c == canonico(b):
        return ("bien", si + " (same content; not the same bytes: another order of keys or spaces)")
    return ("mal", no)


def publicado(P, idt, b: bytes) -> tuple:
    """El recibo de bytes `b` frente al que publicó el trabajo `idt` en la carpeta de estado."""
    if P.estado is None:
        return ("sin", "not cross-checked with the state folder")
    if not isinstance(idt, str) or RE_ID.fullmatch(idt) is None:
        return ("mal", "job identifier not valid: it cannot be looked up in the state folder")
    f = P.estado / "jobs" / idt / "receipt.json"
    if not f.is_file():
        return ("mal", "not in the state folder")
    return igual_a(f.read_bytes(), b, "same as the published one", "DIFFERENT from the published one")


def json_de(f: Path, cache: dict) -> tuple:
    """(bytes, objeto) del fichero si es JSON (se mira el contenido, no el nombre); (None, None) si no."""
    if f not in cache:
        res = (None, None)
        try:
            with f.open("rb") as fh:
                cabeza = fh.read(256)
            if cabeza.lstrip()[:1] == b"{" and f.stat().st_size <= 64 << 20:
                b = f.read_bytes()
                try:
                    res = (b, json.loads(b.decode("utf-8")))
                except (UnicodeDecodeError, ValueError, RecursionError):
                    pass
        except OSError:
            pass
        cache[f] = res
    return cache[f]


def de_quien(q: str) -> str:
    return "of the assembly" if q == "assembly" else f"of {q}"


def recibo_pasado(P, r, papel, ruta, f: Path, b: bytes, obj: dict, por_ruta: dict) -> tuple:
    """Un recibo que la orden de `r` usó como entrada: tiene que ser el publicado y el que enseña el expediente para
    esa orden y pieza. (estado, texto, problema o None)."""
    que = f"{r.orden} used as {papel}"
    mostrado = por_ruta.get(f)
    if mostrado is not None:                    # es uno de los recibos del expediente: su cotejo ya está hecho
        if mostrado.cotejo.publicado[0] == "mal":
            return ("mal", f"it is {mostrado.nombre}, which is not the published one", None)
        return ("bien", f"input up to date; it is {mostrado.nombre}, the receipt shown in the dossier", None)
    if P.estado is not None:
        pub = publicado(P, obj.get("job_id"), b)
        if pub[0] != "bien":
            return ("mal", f"a receipt that is not the published one ({pub[1]})",
                    f"{que} a receipt that is not the published one ({ruta})")
    orden, pieza = str(obj.get("command")), quien_d(obj)
    mismos = [s for s in P.recibos if s.orden == orden and quien(s) == pieza]
    cb = canonico(b)
    igual = next((s for s in mismos if s.canon is not None and s.canon == cb), None)
    cola = ", and the same as the published one" if P.estado is not None else ""
    if igual is not None:
        return ("bien", f"input up to date; same content as {igual.nombre}, the {orden} receipt {de_quien(pieza)} "
                        f"shown in the dossier{cola}", None)
    if mismos:
        txt = f"a {orden} receipt {de_quien(pieza)} that is not the one shown in this dossier"
        return ("mal", txt, f"{que} {txt} ({ruta})")
    return ("ojo", f"a {orden} receipt {de_quien(pieza)} that this dossier does not show"
                   + ("; same as the published one" if P.estado is not None else "; not cross-checked with the state folder"), None)


def cargas_pasadas(P, r, papel, ruta, huella, b: bytes, sims: list) -> tuple:
    """Un fichero de cargas que la orden de `r` usó como entrada: tiene que ser el que dejó `simulate` (su huella, y
    con el estado, igual a su `output/loads.json`). (estado, texto, problema o None)."""
    que = f"{r.orden} used as {papel} a loads file"
    if not sims:
        txt = "a loads file with no simulate receipt in the dossier that claims it"
        return ("mal", txt, f"{que} ({ruta}) and the dossier has no simulate receipt that claims it")
    suyas = [s for s in sims if g(datos(s), "loads", "sha256") == huella]
    if not suyas:
        return ("mal", "a loads file that is not the one simulate left: its fingerprint is not the one in the simulate receipt",
                f"{que} that is not the one simulate left ({ruta}): its fingerprint is not the one in the simulate receipt")
    if P.estado is None:
        return ("bien", f"input up to date; it is the loads file simulate left (same fingerprint as "
                        f"{suyas[0].nombre})", None)
    for s in suyas:
        idt = s.d.get("job_id")
        if not isinstance(idt, str) or RE_ID.fullmatch(idt) is None:
            continue
        pub = P.estado / "jobs" / idt / "output" / "loads.json"
        if pub.is_file():
            est = igual_a(pub.read_bytes(), b, f"input up to date; it is the loads file simulate left (same "
                                               f"fingerprint as {s.nombre}) and the same as the one it published in the state "
                                               "folder", "")
            if est[0] == "bien":
                return (*est, None)
    txt = "a loads file that is not the same as the one simulate published in the state folder"
    return ("mal", txt, f"{r.orden} used as {papel} {txt} ({ruta})")


def cotejar(P) -> SimpleNamespace:
    problemas, notas = [], []
    huellas = {}                                     # ruta → {sha: [recibo, …]}
    n_igual = n_ent = n_ent_bien = 0
    args_fuera = []
    cache = {}                                       # fichero → (bytes, JSON) de las entradas
    pasados, cargas_ent = [], []                     # [(recibo, ruta, estado)] de lo que pasa de una orden a otra
    por_ruta = {r.ruta: r for r in P.recibos}
    sims = [r for r in P.recibos if r.orden == "simulate"]
    # (a) cada recibo, el publicado (por contenido: la terminal escribe las claves ordenadas)
    for r in P.recibos:
        c = r.cotejo = SimpleNamespace(publicado=None, entradas=[], cargas=[], peticion=None)
        c.publicado = publicado(P, r.d.get("job_id"), r.bytes)
        if c.publicado[0] == "bien":
            n_igual += 1
        elif c.publicado[0] == "mal":
            problemas.append(f"{r.nombre} ({r.orden}): {c.publicado[1]}"
                             + (" in the state folder" if c.publicado[1] == "DIFFERENT from the published one" else ""))
    for r in P.recibos:
        c = r.cotejo
        idt = r.d.get("job_id")
        id_ok = isinstance(idt, str) and RE_ID.fullmatch(idt) is not None
        trabajo = P.estado / "jobs" / idt if P.estado is not None and id_ok else None
        # (b) cada entrada, la del fichero actual; y si es un recibo o unas cargas, el publicado y el que se enseña
        for x in lista(r.d.get("inputs")):
            ruta, huella, papel = g(x, "path"), g(x, "sha256"), g(x, "role")
            n_ent += 1
            f = dentro(P.proyecto, ruta)
            if f is None:
                est = ("mal", f"the input {ruta} points outside the project")
            elif not f.is_file():
                est = ("mal", f"the file {ruta} is missing")
            elif sha256(f) != huella:
                est = ("mal", f"the input {ruta} has changed since this receipt")
            else:
                est = None
            problema = None if est is None else f"{r.nombre} ({r.orden}): {est[1]}"
            if est is None:
                est = ("bien", "input up to date")
                n_ent_bien += 1
                b, obj = json_de(f, cache)
                if isinstance(obj, dict) and obj.get("format") == "talos-receipt/1":
                    *est, problema = recibo_pasado(P, r, papel, ruta, f, b, obj, por_ruta)
                    pasados.append((r, ruta, tuple(est)))
                elif isinstance(obj, dict) and obj.get("format") == "talos-loads/1":
                    *est, problema = cargas_pasadas(P, r, papel, ruta, huella, b, sims)
                    cargas_ent.append((r, ruta, tuple(est)))
                est = tuple(est)
            c.entradas.append((papel, ruta, huella, est))
            if problema is not None:
                problemas.append(problema)
            huellas.setdefault(str(ruta), {}).setdefault(str(huella), []).append(r.nombre)
        # (c) el loads.json del proyecto, el que dejó simula
        if r.orden == "simulate" and P.cargas.is_file():
            h_rec = g(datos(r), "loads", "sha256")
            if not isinstance(h_rec, str):
                est = ("mal", "the simulate receipt does not give the fingerprint of its loads file: there is no way to "
                              "know whether loads.json is its own")
            elif sha256(P.cargas) != h_rec:
                est = ("mal", "loads.json is NOT the one simulate left: its fingerprint is not the one in the receipt")
            else:
                est = ("bien", "loads.json is the one simulate left (same fingerprint as in its receipt)")
            c.cargas.append(est)
            if trabajo is not None:
                pub = trabajo / "output" / "loads.json"
                if not pub.is_file():
                    est2 = ("mal", "the state folder does not have simulate's loads.json")
                else:
                    est2 = igual_a(pub.read_bytes(), P.cargas.read_bytes(),
                                   "loads.json is the same as the one simulate published in the state folder",
                                   "loads.json is DIFFERENT from the one simulate published in the state folder")
                c.cargas.append(est2)
            for est in c.cargas:
                if est[0] == "mal":
                    problemas.append(f"{r.nombre} (simulate): {est[1]}")
        # argumentos de la petición
        if trabajo is not None:
            f = trabajo / "request.json"
            try:
                pet = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError, RecursionError):
                c.peticion = ("sin", "its request in the state folder could not be read")
            else:
                fuera = {k: pet.get(k) for k in ("thresholds", "parameters") if pet.get(k)} if isinstance(pet, dict) \
                    else {}
                if fuera:
                    c.peticion = ("ojo", "arguments that are not the defaults: "
                                  + json.dumps(fuera, ensure_ascii=False, sort_keys=True))
                    args_fuera.append(f"{r.nombre} ({r.orden}): {json.dumps(fuera, ensure_ascii=False, sort_keys=True)}")
                else:
                    c.peticion = ("bien", "with the default arguments")
    hay_simula = bool(sims)
    if P.cargas.is_file() and not hay_simula:
        problemas.append("there is a loads.json in the project and no simulate receipt that claims it")
    distintos = []
    for ruta, por_huella in sorted(huellas.items()):
        if len(por_huella) > 1:
            distintos.append(ruta)
            problemas.append(f"the receipts do not refer to the same {ruta}: it has {len(por_huella)} different fingerprints ("
                             + "; ".join(f"{h[:12]} in {', '.join(rs)}" for h, rs in sorted(por_huella.items()))
                             + ")")
    # Los recibos del conjunto: los de otro conjunto no cuentan y se dicen
    rel = str(P.f_conjunto.relative_to(P.proyecto)) if P.f_conjunto.is_relative_to(P.proyecto) else str(P.f_conjunto)

    def conjuntos(r) -> list:
        return [g(x, "path") for x in lista(r.d.get("inputs")) if g(x, "role") == "assembly"]

    del_conjunto = set()
    for r in P.recibos:
        rutas = conjuntos(r)
        if any(dentro(P.proyecto, x) == P.f_conjunto for x in rutas):
            del_conjunto.add(id(r))
        elif rutas and r.orden in ("fits", "simulate", "holds"):
            problemas.append(f"{r.nombre} ({r.orden}) is from another assembly ({', '.join(map(str, rutas))}), not from {rel}")
    # Cadena: lo que falta
    faltan = []
    for p in lista(P.conjunto.get("parts")):
        sol = g(p, "solid")
        f_sol = dentro(P.proyecto, sol)

        def es_la_pieza(x, papel):
            if g(x, "role") != papel:
                return False
            return dentro(P.proyecto, g(x, "path")) == f_sol if f_sol is not None else g(x, "path") == sol
        for orden, papel in (("prints", "part"), ("measure", "solid")):
            if not any(r.orden == orden and any(es_la_pieza(x, papel) for x in lista(r.d.get("inputs")))
                       for r in P.recibos):
                faltan.append(f"{orden} of {g(p, 'id', defecto=sol)} ({sol})")
    for orden in ("fits", "simulate", "holds"):
        if not any(r.orden == orden and id(r) in del_conjunto for r in P.recibos):
            faltan.append(f"{orden} of the assembly")
    # Resumen
    n = len(P.recibos)
    lineas = []
    if P.estado is None:
        lineas.append(("mirar", "Receipts: not cross-checked with the state folder (it was not given): nothing guarantees "
                                "that they are the ones the commands published, and it could not be checked that the "
                                "receipts some commands pass to others are the published ones."))
    else:
        lineas.append(("pasa" if n_igual == n else "mal",
                       f"Receipts: {n_igual} of {n} receipts the same as the published one in the state folder."))
    lineas.append(("pasa" if n_ent_bien == n_ent else "mal",
                   f"Inputs: {n_ent_bien} of {n_ent} inputs up to date (the fingerprint of each file each command "
                   "used is that of the project's current file)."))
    if pasados:
        k = sum(1 for *_, est in pasados if est[0] == "bien")
        cls = "mal" if any(est[0] == "mal" for *_, est in pasados) else "mirar" if k < len(pasados) else "pasa"
        lineas.append((cls, f"Receipts passed from one command to another: {k} of {len(pasados)} are "
                            + ("the published ones and " if P.estado is not None else "")
                            + "the ones shown in this dossier"
                            + ("" if P.estado is not None else " (without the state folder there is no way to "
                                                               "know whether they are the published ones)")
                            + ("." if cls == "pasa" else " (see the cross-check receipt by receipt).")))
    ests_c = [est for r in sims for est in r.cotejo.cargas]
    if cargas_ent:
        usados = " and ".join(dict.fromkeys(f"{r.orden} ({ruta})" for r, ruta, _ in cargas_ent))
        bien = all(est[0] == "bien" for *_, est in cargas_ent) and all(est[0] == "bien" for est in ests_c)
        lineas.append(("pasa", f"Loads file: the one used by {usados} is the one simulate left (same fingerprint as in its "
                               "receipt" + (" and the same as the one in the state folder)." if P.estado else ").")) if bien else
                      ("mal", f"Loads file: the one used by {usados} is NOT the one simulate left (see above)."))
    elif hay_simula and P.cargas.is_file():
        bien = all(est[0] == "bien" for est in ests_c)
        lineas.append(("pasa" if bien else "mal",
                       "Loads file: loads.json is the one simulate left"
                       + (" (same fingerprint as in its receipt" + (" and the same as the one in the state folder)." if P.estado
                                                             else ").") if bien else ": NO (see below).")))
    elif hay_simula:
        lineas.append(("gris", "Loads file: no command used a loads file and there is no loads.json in the "
                               "project."))
    lineas.append(("mal" if distintos else "pasa",
                   "Same files: " + ("all the commands refer to the same files." if not distintos
                                          else "NO: " + ", ".join(distintos) + " with different fingerprints.")))
    if P.estado is None:
        lineas.append(("mirar", "Arguments: not checked (the state folder is needed)."))
    elif args_fuera:
        lineas.append(("mirar", f"Arguments: {len(args_fuera)} request(s) with arguments that are not the defaults: "
                                + " · ".join(args_fuera) + "."))
    else:
        sin_pet = sum(1 for r in P.recibos if r.cotejo.peticion and r.cotejo.peticion[0] == "sin")
        lineas.append(("pasa" if not sin_pet else "mirar",
                       "Arguments: all the requests that were read use the default arguments"
                       + (f" ({sin_pet} without a readable request in the state folder)." if sin_pet else ".")))
    for nombre, motivo in P.no_recibos:
        lineas.append(("mirar", f"{nombre}: not a receipt ({motivo}); it does not count."))
    grupos = {}
    for r in P.recibos:
        grupos.setdefault((r.orden, quien(r)), []).append(r)
    for (orden, q), rs in grupos.items():
        if len(rs) > 1:
            lineas.append(("mirar", f"{len(rs)} {orden} receipts {de_quien(q)}: "
                                    + ", ".join(f"{r.nombre} ({ETIQUETA.get(r.veredicto, r.veredicto)})" for r in rs)
                                    + "; the dossier shows them all and the worst one counts."))
    if faltan and P.parcial:
        lineas.append(("mirar", f"Partial dossier (asked for with --partial): receipts of the chain missing, "
                                f"{len(faltan)}: " + "; ".join(faltan) + "."))
    elif faltan:
        lineas.append(("mal", f"INCOMPLETE: receipts of the chain missing, {len(faltan)}: " + "; ".join(faltan) + "."))
    return SimpleNamespace(problemas=problemas, lineas=lineas, faltan=faltan, n_igual=n_igual, n_ent=n_ent,
                           n_ent_bien=n_ent_bien, args_fuera=args_fuera, notas=notas)


# ------------------------------------------------------------------------------------------------------------------
# Lo que queda a mirar
# ------------------------------------------------------------------------------------------------------------------
def capas(t) -> str:
    if not isinstance(t, str):
        return RAYA
    a, _, b = t.partition("–")
    return f"layer {a}" if not b or a == b else f"layers {a}–{b}"


def a_mirar(P) -> list:
    """[(orden, tipo, texto, cuenta)] de todos los recibos."""
    out = []
    for r in P.recibos:
        antes = len(out)
        for x in lista(g(r.d, "data", "to_review")):
            out.append((r.orden, str(g(x, "type", defecto="no type")), g(x, "text", defecto=RAYA), 1))
        if r.orden == "prints":
            pieza = quien(r)
            peores = [p for p in lista(g(r.d, "data", "gate", "worst")) if g(p, "level") == "to_review"]
            vistos = 0
            for p in peores:
                k = g(p, "n_findings")
                k = k if isinstance(k, int) and k > 0 else 1
                vistos += k
                txt = f"{pieza}: {g(p, 'measurement', defecto=RAYA)}, {capas(g(p, 'layers'))}" + \
                      (f" ({k} findings)" if k > 1 else "") + f" [{g(p, 'check', defecto=RAYA)}]"
                out.append((r.orden, "slicing", txt, k))
            total = sum(g(t, "counting") for t in lista(g(r.d, "data", "gate", "table"))
                        if g(t, "level") == "to_review" and isinstance(g(t, "counting"), int))
            if total > vistos:
                out.append((r.orden, "slicing", f"{pieza}: more findings, only in the job's detail (the receipt "
                                                 f"does not carry them): {total - vistos}", total - vistos))
            vacias = g(r.d, "data", "skins", "n_empty_layers")
            if isinstance(vacias, int) and vacias > 0:
                out.append((r.orden, "slicing", f"{pieza}: layers with empty infill: {vacias}", 1))
        if r.veredicto == "to_review" and len(out) == antes:
            out.append((r.orden, str(r.d.get("code")), f"{quien(r)}: {r.d.get('message', RAYA)}", 1))
    return out


def veredicto(P, cot, cosas) -> tuple:
    """(clase, frase, peor) del expediente."""
    peor = max(P.recibos, key=lambda r: GRAVEDAD.get(r.veredicto, 5)).veredicto
    n = sum(k for *_, k in cosas)
    if GRAVEDAD.get(peor, 5) >= 2:
        malos = [f"{r.orden} {de_quien(quien(r))}: {ETIQUETA.get(r.veredicto, r.veredicto)}" for r in P.recibos
                 if GRAVEDAD.get(r.veredicto, 5) >= 2]
        clase, frase = "mal", "NOT valid as it is (" + "; ".join(malos) + ")."
    elif peor == "to_review":
        clase, frase = "mirar", f"Nothing fails; things left to review: {n}."
    else:
        clase, frase = "pasa", "Everything passes."
    if cot.faltan and P.parcial:
        frase += f" Partial dossier (asked for with --partial): receipts of the chain missing: {len(cot.faltan)}."
    elif cot.faltan:
        clase, frase = "mal", f"INCOMPLETE: missing {'; '.join(cot.faltan)}. {frase}"
    if cot.problemas:
        k = len(cot.problemas)
        clase, frase = "mal", (f"DOSSIER NOT RELIABLE: {cot.problemas[0]}"
                               + (f" (and {k - 1} more in the cross-check)" if k > 1 else "") + ". " + frase)
    return clase, frase, peor


# ------------------------------------------------------------------------------------------------------------------
# Láminas
# ------------------------------------------------------------------------------------------------------------------
def laminas(P, a) -> tuple:
    """([(pie, png)], motivo): las láminas de dibujar_conjunto o el motivo por el que no salen."""
    juntas = [j for j in lista(P.conjunto.get("joints")) if isinstance(j, dict)]
    junta = a.junta or (g(juntas, 0, "id") if juntas else None)
    if a.angulos is not None:
        angulos = list(a.angulos)
    else:
        j = next((x for x in juntas if x.get("id") == junta), None)
        lim = [v for v in lista(g(j, "limits_deg")) if es_num(v)]
        angulos = [0.0] + [float(v) for v in lim[:2]]
    angulos = list(dict.fromkeys(float(x) for x in angulos)) if junta is not None else [0.0]
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import dibujar_conjunto as D
    except Exception as x:                                       # noqa: BLE001 — sin numpy, cualquier cosa
        return [], f"this Python cannot load the drawing script ({type(x).__name__}: {x}); the one in .venv is needed"
    argv = [str(P.f_conjunto), str(P.proyecto), "", "--angles", *[f"{x:g}" for x in angulos]]
    if junta is not None:
        argv += ["--joint", str(junta)]
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory(prefix="talos-laminas-") as tmp:
        argv[2] = tmp
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = D.principal(argv)
        except ImportError as x:
            return [], f"this Python does not have {x.name or x} (the sheets need CadQuery and matplotlib: the Python " \
                       "in .venv)"
        except (Exception, SystemExit) as x:                     # noqa: BLE001 — el dibujo no tumba el expediente
            return [], f"the drawing failed ({type(x).__name__}: {x})"
        if rc != 0:
            return [], err.getvalue().strip().removeprefix("dibujar_conjunto: ") or f"the drawing exited with {rc}"
        rutas = [Path(x) for x in out.getvalue().splitlines() if x.strip()]
        pies = [f"{P.conjunto.get('name', RAYA)}" + (f": joint {junta} at {x:g}°" if junta is not None else "")
                for x in angulos]
        if len(pies) != len(rutas):
            pies = [r.stem for r in rutas]
        return [(pie, r.read_bytes()) for pie, r in zip(pies, rutas)], None


# ------------------------------------------------------------------------------------------------------------------
# HTML
# ------------------------------------------------------------------------------------------------------------------
ESTILO = """
:root { --texto: #1b1b1b; --suave: #555; --linea: #d4d4d4; --fondo-th: #f2f2f2;
  --ok: #1d6b30; --ok-f: #e5f3e8; --mirar: #7a5200; --mirar-f: #fff3d1; --mal: #a8231b; --mal-f: #fde7e4;
  --gris: #4a4a4a; --gris-f: #ececec; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; background: #fff; color: var(--texto);
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
main { max-width: 900px; margin: 0 auto; padding: 24px 16px 40px; }
h1 { font-size: 1.55em; line-height: 1.25; margin: 0 0 .25em; }
h2 { font-size: 1.2em; margin: 1.8em 0 .5em; padding-bottom: .2em; border-bottom: 1px solid var(--linea); }
h3 { font-size: 1em; margin: 1.2em 0 .4em; }
p { margin: .4em 0; }
.suave { color: var(--suave); }
.peq { font-size: .85em; }
code { font-family: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace; font-size: .88em;
  overflow-wrap: anywhere; }
table { width: 100%; border-collapse: collapse; font-size: .86em; margin: .4em 0 1em; }
th, td { text-align: left; vertical-align: top; padding: 4px 6px; border-bottom: 1px solid var(--linea);
  overflow-wrap: break-word; }
td.nw, th.nw { white-space: nowrap; }
ul.mirar { font-size: .92em; }
th { background: var(--fondo-th); font-weight: 600; }
td.n, th.n { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
tbody.receipt tr.message td { color: var(--suave); border-bottom: 1px solid #9a9a9a; padding-top: 0; }
tbody.receipt tr.cab td { border-bottom: none; }
.et { display: inline-block; padding: 0 .45em; border: 1px solid; border-radius: 3px; font-weight: 600;
  font-size: .9em; white-space: nowrap; }
.et.pasa { color: var(--ok); background: var(--ok-f); }
.et.mirar { color: var(--mirar); background: var(--mirar-f); }
.et.mal { color: var(--mal); background: var(--mal-f); }
.et.gris { color: var(--gris); background: var(--gris-f); }
.caja { border: 2px solid; border-radius: 4px; padding: 10px 14px; margin: 12px 0; }
.caja.pasa { border-color: var(--ok); background: var(--ok-f); }
.caja.mirar { border-color: var(--mirar); background: var(--mirar-f); }
.caja.mal { border-color: var(--mal); background: var(--mal-f); color: var(--mal); }
.caja.mal ul { color: var(--texto); }
.verdict { font-size: 1.15em; font-weight: 700; margin: 0; }
ul.cross_check { list-style: none; padding: 0; margin: .3em 0; }
ul.cross_check li { margin: .2em 0; }
ul.nocubre { columns: 2; column-gap: 28px; font-size: .86em; padding-left: 1.1em; }
ul.nocubre li { break-inside: avoid; margin-bottom: .25em; }
figure { margin: 0 0 1.2em; }
figure img { display: block; width: 100%; height: auto; border: 1px solid var(--linea); }
figcaption { font-size: .85em; color: var(--suave); margin-top: .2em; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; font-size: .82em; background: #f6f6f6; padding: 10px;
  border: 1px solid var(--linea); }
details summary { cursor: pointer; font-weight: 600; }
footer { margin-top: 2.5em; padding-top: .6em; border-top: 1px solid var(--linea); font-size: .82em;
  color: var(--suave); }
@media (max-width: 640px) { ul.nocubre { columns: 1; } }
@page { size: A4; margin: 14mm 12mm; }
@media print {
  body { font-size: 10pt; }
  main { max-width: none; padding: 0; }
  thead { display: table-header-group; }
  tr, tbody.receipt, figure, .caja, li { break-inside: avoid; page-break-inside: avoid; }
  h2, h3 { break-after: avoid; page-break-after: avoid; }
  figure { break-before: auto; }
  figure img { width: 100%; max-width: 100%; }
  a { color: inherit; text-decoration: none; }
  details.imprimir::details-content { content-visibility: visible; display: block; height: auto; }
  details.imprimir > summary { display: none; }
}
"""


def et(v) -> str:
    v = str(v)
    return f'<span class="et {CLASE.get(v, "gris")}">{e(ETIQUETA.get(v, v))}</span>'


def marca(est) -> str:
    """Una frase de cotejo con su señal en texto (no solo color)."""
    cls = {"bien": "pasa", "mal": "mal", "sin": "mirar", "ojo": "mirar"}.get(est[0], "gris")
    signo = {"bien": "ok", "mal": "WRONG", "sin": "to review", "ojo": "to review"}.get(est[0], "")
    return f'<span class="et {cls}">{signo}</span> {e(est[1])}'


def tabla(id_, cabeza, filas, numericas=()) -> str:
    """Tabla con `cabeza` y `filas` ya escapadas; las columnas `numericas`, a la derecha."""
    def n(i):
        return ' class="n"' if i in numericas else ""
    th = "".join(f"<th{n(i)}>{c}</th>" for i, c in enumerate(cabeza))
    cuerpo = "".join("<tr>" + "".join(f"<td{n(i)}>{c}</td>" for i, c in enumerate(f)) + "</tr>" for f in filas)
    return f'<table id="{id_}"><thead><tr>{th}</tr></thead><tbody>{cuerpo}</tbody></table>'


def postura(p) -> str:
    if not isinstance(p, dict) or not p:
        return RAYA
    return ", ".join(f"{e(k)} at {num(v, 0) if es_num(v) and float(v).is_integer() else num(v, 1)}°"
                     for k, v in p.items())


def seccion_numeros(P) -> list:
    H = ['<h2 id="numbers">The numbers that matter</h2>',
         '<p class="suave peq">Copied from the receipts. A dash (—) means that the receipt does not carry that value.</p>']
    por = {o: [r for r in P.recibos if r.orden == o] for o in CADENA}
    # medir
    H.append("<h3>Mass of each part <span class=\"suave peq\">(measure)</span></h3>")
    filas = []
    for r in por["measure"]:
        D = datos(r)
        origen = g(D, "mass", "origin")
        filas.append([e(quien(r)), num(g(D, "mass", "value_g"), 2, "g"),
                      e({"slicing": "grams from slicing", "not_sliced": "not sliced: no mass"}.get(origen, origen)
                        if isinstance(origen, str) else RAYA if origen is None else origen),
                      num(g(D, "volume_mm3"), 1, "mm³")])
    H.append(tabla("masses", ["Part", "Mass", "Where it comes from", "Volume of the solid"], filas, (1, 3))
             if filas else "<p>No measure receipt.</p>")
    # simula
    H.append("<h3>Torque at each joint <span class=\"suave peq\">(simulate)</span></h3>")
    filas = []
    for r in por["simulate"]:
        for j in lista(g(r.d, "data", "joints")):
            filas.append([e(g(j, "id", defecto=RAYA)), num(g(j, "max_torque_nm"), 3, "N·m"),
                          num(g(j, "stall_torque_nm"), 3, "N·m"), num(g(j, "margin"), 2, "×"),
                          postura(g(j, "pose"))])
        if es_num(g(r.d, "data", "total_mass_g")):
            H.append(f"<p>Total mass of the assembly: {num(g(r.d, 'data', 'total_mass_g'), 1, 'g')}.</p>")
    H.append(tabla("joints", ["Joint", "Torque needed to hold it up", "Stall torque of the servo",
                              "Margin (stall ÷ needed)", "Worst pose"], filas, (1, 2, 3))
             if filas else "<p>No simulate receipt, or no joints in it.</p>")
    # aguanta
    H.append("<h3>Strength <span class=\"suave peq\">(holds)</span></h3>")
    for r in por["holds"]:
        D = datos(r)
        minimo = g(r.d, "thresholds", "min_safety_factor", "value")
        H.append(f"<p>Lowest safety factor: <b>{num(g(D, 'min_safety_factor'), 3)}</b> at {e(g(D, 'where', defecto=RAYA))}"
                 f" (required: {num(minimo, 2)}).</p>")
        entero = f"<code>{e(g(D, 'all_rows', 'path', defecto=RAYA))}</code>"
        if g(r.d, "code") == "result_too_large":
            H.append("<p>The receipt does not fit whole, so this page does not show the connections, the sections, what is left to "
                     "review, or the zones that may govern and cannot be calculated (that safety factor does not count them). "
                     f"Everything is in {entero}, in the output of its job.</p>")
            continue
        zonas = lista(g(D, "zones_not_calculated"))
        if zonas:
            H.append("<p>Zones that may govern and cannot be calculated: the safety factors below do not count them.</p><ul>"
                     + "".join(f"<li>{e(g(z, 'part', defecto=RAYA))}, from {num(g(z, 'from_mm'), 1)} to "
                               f"{num(g(z, 'to_mm'), 1)} mm: {e(g(z, 'reason', defecto=RAYA))}</li>" for z in zonas) + "</ul>")
        filas = []
        for u in lista(g(D, "connections")):
            if es_num(g(u, "safety_factor")):
                filas.append((g(u, "safety_factor"), ["connection " + e(g(u, "connection", defecto=RAYA)),
                                                    e(g(u, "mode", defecto=RAYA)), e(g(u, "part", defecto=RAYA)),
                                                    e(g(u, "case", defecto=RAYA))]))
        for s in lista(g(D, "sections")):
            if es_num(g(s, "safety_factor")):
                filas.append((g(s, "safety_factor"), ["section of " + e(g(s, "part", defecto=RAYA)),
                                                    e(g(s, "section", defecto=RAYA)), e(g(s, "part", defecto=RAYA)),
                                                    e(g(s, "case", defecto=RAYA))]))
        filas.sort(key=lambda x: x[0])
        # desde aguanta 0.7.0, la peor de cada unión y, si no caben, también la de cada pieza, con cuántas tenía
        cortas = [cual for k, cual in (("connections", "of each connection"), ("sections", "of each part"))
                  if any("rows" in x for x in lista(g(D, k)) if isinstance(x, dict))]
        H.append("<p class=\"suave peq\">The ten lowest safety factors of connections and sections (how many times the "
                 "load fits in what the material or the screw can take)"
                 + (f"; {' and '.join(cortas)}, only the worst (all of them, in {entero})" if cortas else "") + ":</p>")
        H.append(tabla("safety-factors", ["#", "What", "Mode", "Part", "Case", "Safety factor"],
                       [[str(i)] + f + [num(c, 3)] for i, (c, f) in enumerate(filas[:10], 1)], (0, 5))
                 if filas else "<p>The receipt carries no safety factors.</p>")
    if not por["holds"]:
        H.append("<p>No holds receipt.</p>")
    # encaja
    H.append("<h3>Fit and assembly <span class=\"suave peq\">(fits)</span></h3>")
    for r in por["fits"]:
        D = datos(r)
        filas = [[e(g(h, "name", defecto=RAYA)), e(" – ".join(map(str, lista(g(h, "between")))) or RAYA),
                  num(g(h, "measured_mm"), 2, "mm"), num(g(h, "min_mm"), 2, "mm"),
                  (num(g(h, "angle"), 1) + "°") if es_num(g(h, "angle")) else RAYA,
                  sino(g(h, "met"), "yes", "NO")] for h in lista(g(D, "clearances"))]
        H.append(tabla("clearances", ["Clearance", "Between", "Measured", "Minimum", "At the angle", "Met"], filas,
                       (2, 3, 4)) if filas else "<p>Clearances: —</p>")
        filas = [[e(g(b, "joint", defecto=RAYA)),
                  e(" to ".join(f"{v:g}°" for v in lista(g(b, "limits_deg")) if es_num(v)) or RAYA),
                  (f"{num(g(b, 'free_from_deg'), 1)}° to {num(g(b, 'free_to_deg'), 1)}°"
                   if es_num(g(b, "free_from_deg")) and es_num(g(b, "free_to_deg")) else RAYA),
                  e(g(b, "angles_checked", defecto=RAYA))] for b in lista(g(D, "sweep"))]
        H.append(tabla("sweep", ["Joint", "Limits", "Free range of the sweep", "Angles checked"], filas, (3,))
                 if filas else "<p>Sweep: —</p>")
        filas = [[e(g(m, "step", defecto=RAYA)), num(g(m, "min_air_gap_mm"), 2, "mm"),
                  e(g(m, "air_gap_against", defecto=RAYA)), sino(g(m, "free"), "yes", "NO")]
                 for m in lista(g(D, "assembly_steps"))]
        H.append(tabla("assembly-steps", ["Assembly step", "Minimum gap", "Against", "Free"], filas, (1,))
                 if filas else "<p>Assembly steps: —</p>")
        uniones = [u for u in lista(g(D, "connections")) if isinstance(u, dict)]
        con_hueco = [u for u in uniones if "gap_mm" in u]
        huecos = [u for u in con_hueco if es_num(u.get("gap_mm"))]
        if not con_hueco:
            txt = RAYA + " (this receipt does not carry it)"
        elif not huecos:
            txt = RAYA
        else:
            u = max(huecos, key=lambda x: x["gap_mm"])
            txt = f"{num(u['gap_mm'], 2, 'mm')} ({e(g(u, 'connection', defecto=RAYA))})"
        H.append(f"<p>Largest gap that a screw closes when tightened: {txt}.</p>")
        if "zones" not in D:
            H.append(f"<p>Zones the component needs free: {RAYA} (this receipt does not carry them).</p>")
        elif not isinstance(D["zones"], list):
            H.append(f"<p>Zones the component needs free: {RAYA}.</p>")
        else:
            filas = [[e(g(z, "zone", defecto=RAYA)), e(g(z, "component", defecto=RAYA)),
                      e(g(z, "type", defecto=RAYA)), e(g(z, "status", defecto=RAYA)),
                      sino(g(z, "invaded"), "YES", "no"), num(g(z, "min_air_gap_mm"), 2, "mm"),
                      e(g(z, "air_gap_against", defecto=RAYA))] for z in lista(D.get("zones"))]
            H.append(tabla("zones", ["Zone", "Component", "Type", "Value status", "Invaded", "Minimum gap", "Against"],
                           filas, (5,)) if filas else "<p>Zones the component needs free: none.</p>")
    if not por["fits"]:
        H.append("<p>No fits receipt.</p>")
    # se_imprime
    H.append("<h3>Slicing <span class=\"suave peq\">(prints)</span></h3>")
    filas = []
    for r in por["prints"]:
        pu = g(datos(r), "gate", defecto={})
        for p in lista(g(pu, "worst")):
            filas.append([e(quien(r)), e(g(p, "check", defecto=RAYA)), et(g(p, "level", defecto=RAYA)),
                          e(capas(g(p, "layers"))), e(g(p, "measurement", defecto=RAYA)),
                          e(g(p, "n_findings", defecto=RAYA))])
        for z in lista(g(pu, "zones")):
            filas.append([e(quien(r)), "zone that fails: " + e(", ".join(map(str, lista(g(z, "checks"))))),
                          et("fails"), e(capas(g(z, "layers"))), "box " + e(json.dumps(g(z, "box"), ensure_ascii=False))
                          + " mm (" + e(g(z, "frame", defecto=RAYA)) + ")", e(g(z, "fails_not_accepted", defecto=RAYA))])
        if not lista(g(pu, "worst")) and not lista(g(pu, "zones")):
            filas.append([e(quien(r)), RAYA, et(r.veredicto), RAYA, "no findings in the receipt", RAYA])
    H.append(tabla("slicing", ["Part", "Check", "Level", "Layer", "Measurement", "Findings"], filas, (5,))
             if filas else "<p>No prints receipt.</p>")
    return H


def seccion_a_mirar(cosas) -> list:
    n = sum(k for *_, k in cosas)
    H = [f'<h2 id="to-review">What is left to review ({n})</h2>',
         '<p class="suave peq">None of these counts as «fails»: they are things a person has to look at, or values not '
         'confirmed. Grouped by command and by type, with the text of each receipt.</p>']
    bloques = (("What the design cannot remove today", "They depend on data that does not exist today (datasheets not "
                "measured or without their holes, assumed masses, material without test parts): changing the design "
                "does not remove them.", True),
               ("The rest", "They belong to the design: they are removed by changing it if possible; if not, they stay "
                "stated here with their number.", False))
    for titulo, expl, no_quita in bloques:
        sel = [c for c in cosas if (c[1] in NO_QUITA) == no_quita]
        H.append(f"<h3>{titulo} ({sum(k for *_, k in sel)})</h3><p class=\"suave peq\">{expl}</p>")
        if not sel:
            H.append("<p>None.</p>")
            continue
        grupos = {}
        for orden, tipo, texto, k in sel:
            grupos.setdefault((orden, tipo), []).append((texto, k))
        for (orden, tipo), xs in grupos.items():
            que = QUE_ES.get(tipo)
            H.append(f"<p><b>{e(orden)}</b> · <code>{e(tipo)}</code>{' — ' + e(que) if que else ''} "
                     f"({sum(k for _, k in xs)})</p><ul class=\"mirar\">" + "".join(f"<li>{e(t)}</li>" for t, _ in xs)
                     + "</ul>")
    return H


def figura(pie: str, png: bytes) -> str:
    return (f'<figure><img alt="{e(pie)}" src="data:image/png;base64,{base64.b64encode(png).decode()}">'
            f"<figcaption>{e(pie)}</figcaption></figure>")


def escribir_html(P, a, cot, cosas, ver, lams, motivo_lams, orden_txt) -> str:
    clase, frase, peor = ver
    titulo = a.titulo or f"Dossier of {P.conjunto.get('name', P.proyecto.name)}"

    def carpeta(p: Path) -> str:
        """De serie, solo el nombre de la carpeta; con --full-paths, la ruta entera."""
        return str(p) if a.rutas_completas else p.name

    # (1) Título y qué es un recibo
    H = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width, initial-scale=1">',
         f"<title>{e(titulo)}</title><style>{ESTILO}</style></head><body><main>",
         f"<h1>{e(titulo)}</h1>",
         f'<p class="suave">Design in <code>{e(carpeta(P.proyecto))}</code> · {len(P.recibos)} receipt(s) · generated '
         f"on {e(a.fecha)}</p>",
         "<p>TALOS checks designs of parts to be made. Each TALOS command answers with a receipt: what it looked at, "
         "with which files and with what result. This dossier brings together the receipts of this design, "
         "cross-checks that they are the ones the commands published and that they refer to the current files, and "
         "copies what they say.</p>"]
    # (2) Veredicto (con el cotejo por delante si falla)
    H.append(f'<div class="caja {clase}"><p class="verdict">{e(frase)}</p>')
    if cot.problemas:
        H.append("<p>What fails in the cross-check:</p><ul>" + "".join(f"<li>{e(x)}</li>" for x in cot.problemas) + "</ul>")
    H.append("</div>")
    # (3) Cotejo, en corto
    sal = [x for x in cot.lineas if x[0] in ("mirar",)]
    if sal and not cot.problemas:
        H.append('<div class="caja mirar"><p><b>Caveats</b></p><ul>' + "".join(f"<li>{e(t)}</li>" for _, t in sal)
                 + "</ul></div>")
    H.append('<p><b>Cross-check</b> <span class="suave peq">(the only thing this dossier checks on its own)</span>'
             '</p><ul class="cross_check">' + "".join(f"<li>{marca(({'pasa': 'bien', 'mal': 'mal'}.get(c, 'sin'), t))}</li>"
                                               for c, t in cot.lineas) + "</ul>")
    nocubre = {}
    for r in P.recibos:
        for x in lista(g(r.d, "scope", "does_not_cover")):
            nocubre.setdefault(str(x), []).append(r.orden)
    H.append(f"<p>Things the receipts declare that TALOS does not check: {len(nocubre)}; "
             '<a href="#not-covered">they are at the end</a>.</p>')
    # (4) Láminas
    H.append('<h2 id="sheets">Sheets of the assembly</h2>')
    if lams:
        H.append('<p class="suave peq">Drawn with the same geometry that fits measures: four views per angle '
                 "(isometric from the front and from the back, front view and side view), measurements in mm.</p>")
        H.append(figura(*lams[0]))
        if len(lams) > 1:
            H.append(f'<p class="suave peq">The other sheets, {len(lams) - 1} (the remaining angles), are in '
                     '<a href="#more-sheets">«More sheets»</a>.</p>')
    else:
        H.append(f"<p>{e(motivo_lams)}</p>")
    # (5) Tabla de recibos
    H.append('<h2 id="receipts">The receipts</h2><p class="suave peq">In the order of the chain. What each command looks at: '
             + "; ".join(f"<b>{o}</b>, {QUE_HACE[o]}" for o in CADENA) + ".</p>")
    H.append('<table id="receipts-table"><thead><tr><th>Command</th><th>Part or assembly</th><th>Verdict</th>'
             '<th class="nw">Version</th><th>Job</th><th>Cross-check</th><th>Date</th></tr>'
             '<tr><th colspan="7" class="suave">Code and message of the receipt (and its file)</th></tr></thead>')
    for r in P.recibos:
        c = r.cotejo
        malas = [x[3][1] for x in c.entradas if x[3][0] == "mal"] + [x[1] for x in c.cargas if x[0] == "mal"]
        ok_ent = sum(1 for x in c.entradas if x[3][0] == "bien")
        cot_txt = e(c.publicado[1]) + "; " + (e("; ".join(malas)) if malas else
                                               f"inputs up to date: {ok_ent}")
        cls = "mal" if c.publicado[0] == "mal" or malas else ("mirar" if c.publicado[0] == "sin" else "pasa")
        idt = r.d.get("job_id")
        H.append(f'<tbody class="receipt"><tr class="cab"><td class="nw"><b>{e(r.orden)}</b></td>'
                 f"<td>{e(quien(r))}</td><td>{et(r.veredicto)}</td>"
                 f'<td class="nw">{e(r.d.get("command_version", RAYA))}</td>'
                 f'<td class="nw"><code>{e(idt[:12] if isinstance(idt, str) else RAYA)}</code></td>'
                 f'<td><span class="et {cls}">{ {"mal": "WRONG", "mirar": "to review", "pasa": "ok"}[cls] }</span> '
                 f"{cot_txt}</td><td class=\"n\">{e(fecha_corta(g(r.d, 'context', 'generated_at')))}</td></tr>"
                 f'<tr class="message"><td colspan="7"><code>{e(r.d.get("code", RAYA))}</code> · '
                 f'{e(r.d.get("message", RAYA))} <span class="peq">({e(r.nombre)})</span></td></tr></tbody>')
    H.append("</table>")
    # (6) Números y (7) lo que queda a mirar
    H += seccion_numeros(P)
    H += seccion_a_mirar(cosas)
    if len(lams) > 1:
        H.append('<h2 id="more-sheets">More sheets</h2>' + "".join(figura(pie, png) for pie, png in lams[1:]))
    # (8) Lo que no cubre: completo, plegado (abierto al imprimir)
    H.append(f'<h2 id="not-covered">What TALOS does not check ({len(nocubre)})</h2>'
             '<p class="suave peq">The receipts themselves declare it (each one in its <code>scope.does_not_cover</code>), '
             "without repeats; none of this is covered. In brackets, which command says so.</p>"
             f"<details class=\"imprimir\"><summary>Show all {len(nocubre)}</summary><ul class=\"nocubre\">"
             + "".join(f"<li>{e(t)} <span class=\"suave\">({e(', '.join(dict.fromkeys(os)))})</span></li>"
                       for t, os in nocubre.items()) + "</ul></details>")
    # (9) Design files and fingerprints, y el cotejo recibo a recibo
    disenio = {}
    recibos_rutas = {r.ruta.resolve() for r in P.recibos}
    rutas = [str(P.f_conjunto.relative_to(P.proyecto)) if P.f_conjunto.is_relative_to(P.proyecto)
             else str(P.f_conjunto)]
    rutas += [str(ruta) for r in P.recibos for _, ruta, _, _ in r.cotejo.entradas]
    for ruta in rutas:
        f = dentro(P.proyecto, ruta)
        if f is not None and f in recibos_rutas:
            continue
        disenio[ruta] = f
    filas = []
    for ruta in sorted(disenio):
        f = disenio[ruta]
        if f is None or not f.is_file():
            filas.append([f"<code>{e(ruta)}</code>", RAYA, "missing" if f is not None else "outside the project"])
        else:
            filas.append([f"<code>{e(ruta)}</code>", e(f.stat().st_size), f"<code>{sha256(f)}</code>"])
    H.append('<h2 id="files">Design files and fingerprints</h2>'
             "<p>Fingerprint (SHA-256) of each design file, today:</p>"
             + tabla("fingerprints", ["File", "Bytes", "SHA-256"], filas, (1,)))
    H.append('<h3 id="cross_check">The cross-check, receipt by receipt</h3><table id="cross-check-detail"><thead><tr><th>Receipt</th>'
             "<th>What was cross-checked</th><th>Result</th></tr></thead><tbody>")
    for r in P.recibos:
        c = r.cotejo
        filas = [("bytes of the receipt", marca(c.publicado))]
        filas += [(f"{e(p)}: <code>{e(ruta)}</code>", marca(est)) for p, ruta, _, est in c.entradas]
        filas += [("loads file", marca(est)) for est in c.cargas]
        if c.peticion:
            filas.append(("request", marca(c.peticion)))
        for i, (q, res) in enumerate(filas):
            H.append(f"<tr><td>{'<b>' + e(r.nombre) + '</b><br>' + e(r.orden) if i == 0 else ''}</td><td>{q}</td>"
                     f"<td>{res}</td></tr>")
    H.append("</tbody></table>")
    # (10) Diario
    if P.diario is not None:
        H.append('<h2 id="design-log">The design log</h2><details><summary>PROGRESS.md, exactly as the designer '
                 f"left it</summary><pre>{e(P.diario)}</pre></details>")
    # Pie
    versiones = {}
    for r in P.recibos:
        versiones.setdefault(r.orden, []).append(str(r.d.get("command_version")))
    H.append(f"<footer><p>Generated on {e(a.fecha)}. Generated by TALOS from the receipts; it adds no check "
             "of its own except the cross-check.</p>")
    H.append("<p>Version of each command: " + ", ".join(f"{e(o)} {e(', '.join(dict.fromkeys(v)))}"
                                                     for o, v in versiones.items()) + ".</p>")
    H.append(f"<p>Project: <code>{e(carpeta(P.proyecto))}</code>"
             + (f" · state: <code>{e(carpeta(P.estado))}</code>" if P.estado else "") + "</p>")
    H.append(f"<p>Command: <code>{e(orden_txt)}</code></p></footer>")
    H.append("</main></body></html>\n")
    return "\n".join(H)


# ------------------------------------------------------------------------------------------------------------------
def principal(argv=None) -> int:
    prog = "scripts/informe_proyecto.py" if argv is not None else sys.argv[0]
    argv = list(sys.argv[1:] if argv is None else argv)
    p = argparse.ArgumentParser(prog="informe_proyecto.py", description=__doc__.splitlines()[0])
    p.add_argument("proyecto", metavar="project")
    p.add_argument("--output", dest="salida", metavar="OUTPUT", required=True, type=Path)
    p.add_argument("--state", dest="estado", metavar="STATE", default=None)
    p.add_argument("--assembly", dest="conjunto", metavar="ASSEMBLY", default="assembly.json")
    p.add_argument("--receipts", dest="recibos", metavar="RECEIPTS", default="receipts")
    p.add_argument("--title", dest="titulo", metavar="TITLE", default=None)
    p.add_argument("--angles", dest="angulos", metavar="ANGLES", type=float, nargs="+", default=None)
    p.add_argument("--joint", dest="junta", metavar="JOINT", default=None)
    p.add_argument("--without-drawings", dest="sin_laminas", action="store_true")
    p.add_argument("--partial", dest="parcial", action="store_true",
                   help="dossier with fewer commands than the chain, on purpose: what is missing comes out as a caveat")
    p.add_argument("--date", dest="fecha", metavar="DATE", default=None, help="generation date to write (by default, now)")
    p.add_argument("--full-paths", dest="rutas_completas", action="store_true",
                   help="write this computer's absolute paths (by default, only the folder name and ~)")
    a = p.parse_args(argv)
    global CASA
    CASA = None if a.rutas_completas else os.path.expanduser("~")
    if a.fecha is None:
        a.fecha = datetime.datetime.now().astimezone().isoformat(timespec="minutes")
    try:
        P = leer(a)
    except NoSePuede as x:
        print(f"informe_proyecto: {x}", file=sys.stderr)
        return 2
    cot = cotejar(P)
    cosas = a_mirar(P)
    ver = veredicto(P, cot, cosas)
    if a.sin_laminas:
        lams, motivo = [], "sheets left out (--without-drawings)."
    else:
        lams, motivo = laminas(P, a)
        if not lams:
            motivo = f"sheets not generated: {motivo or 'the drawing left none'}."
    texto = escribir_html(P, a, cot, cosas, ver, lams, motivo, shlex.join([prog, *argv]))
    a.salida.parent.mkdir(parents=True, exist_ok=True)
    parcial = a.salida.with_name(a.salida.name + ".parcial")
    parcial.write_text(texto, encoding="utf-8")
    parcial.replace(a.salida)
    peor = ver[2]
    if P.estado is None:
        cot_txt = "not cross-checked with the state folder" + (f", FAILS ({len(cot.problemas)})" if cot.problemas else "")
    else:
        cot_txt = f"FAILS (problems: {len(cot.problemas)})" if cot.problemas else \
            f"ok ({cot.n_igual} the same as the published one, {cot.n_ent_bien} of {cot.n_ent} inputs up to date)"
    cadena = (f" · {'partial' if P.parcial else 'INCOMPLETE'}: receipts of the chain missing: {len(cot.faltan)}"
              if cot.faltan else "")
    print(f"informe_proyecto: {len(P.recibos)} receipt(s) · worst verdict: {ETIQUETA.get(peor, peor)} · "
          f"cross-check: {cot_txt}{cadena} · {a.salida}")
    incompleto = bool(cot.faltan) and not P.parcial
    return 1 if cot.problemas or incompleto or peor not in ("passes", "to_review") else 0


if __name__ == "__main__":
    sys.exit(principal())
