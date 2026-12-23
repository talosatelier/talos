"""Lectura del 3MF laminado y de su G-code: cabecera de ajustes, capas, etiquetas de tipo de línea y tramos con
extrusión."""

from __future__ import annotations

import hashlib
import math
import re
import zipfile
import zlib
from pathlib import Path

from .metodo import FIN_OBJ, INICIO_OBJ, NO_PIEZA, SEP_OBJ, SOPORTE, TIPOS_CONOCIDOS


class NoEvaluable(Exception):
    pass


def sha256(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def leer_laminado(ruta: Path, mostrar: str | None = None) -> dict:
    """Lo que el análisis usa del 3MF laminado. `mostrar`: cómo se nombra la ruta en los mensajes (sin rutas del
    equipo); si falta, la ruta tal cual."""
    ruta = Path(ruta)
    if not ruta.is_file():
        raise NoEvaluable(f"the 3MF {mostrar if mostrar is not None else ruta} does not exist")
    crudo = ruta.read_bytes()
    try:
        with zipfile.ZipFile(ruta) as z:
            nombres = z.namelist()
            gs = sorted(n for n in nombres if re.fullmatch(r"Metadata/plate_\d+\.gcode", n))
            if not gs:
                raise NoEvaluable(f"{ruta.name} has no G-code (Metadata/plate_N.gcode): it is not sliced")
            if len(gs) > 1:
                raise NoEvaluable(f"{ruta.name} has {len(gs)} sliced plates ({', '.join(gs)}); only one is checked")
            gb = z.read(gs[0])
            md5 = z.read(gs[0] + ".md5").decode().strip() if gs[0] + ".md5" in nombres else None
            if "3D/3dmodel.model" not in nombres:
                raise NoEvaluable(f"{ruta.name} has no 3D/3dmodel.model: the parts cannot be matched")
            modelos = {n: z.read(n).decode(errors="replace") for n in nombres
                       if n.startswith("3D/") and n.endswith(".model")}
            ajustes_modelo = (z.read("Metadata/model_settings.config").decode(errors="replace")
                              if "Metadata/model_settings.config" in nombres else "")
            perfil_capas = (z.read("Metadata/layer_heights_profile.txt").decode(errors="replace")
                            if "Metadata/layer_heights_profile.txt" in nombres else None)
    except NoEvaluable:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, KeyError, ValueError) as e:
        raise NoEvaluable(f"{ruta.name} is damaged or truncated: it does not open as a 3MF ({type(e).__name__}: {e})") from e
    try:
        g = gb.decode("utf-8")
    except UnicodeDecodeError as e:
        raise NoEvaluable(f"the G-code of {ruta.name} is not UTF-8 text ({e})") from e
    return {"ruta": ruta, "sha256": sha256(crudo), "gcode": g, "gcode_nombre": gs[0], "gcode_sha256": sha256(gb),
            "gcode_bytes": len(gb), "md5_3mf": md5,
            "md5_coincide": None if md5 is None else md5.lower() == hashlib.md5(gb).hexdigest(),
            "modelos": modelos, "ajustes_modelo": ajustes_modelo, "perfil_capas": perfil_capas}


def objetos_placa(lam: dict, cab: dict) -> dict:
    """{objeto: {etiqueta (identify_id del G-code), altura_capa}} de los objetos de la placa (model_settings.config).
    Varios objetos con distinta altura de capa (propia del objeto o perfil variable) → NoEvaluable: Bambu Studio
    intercala sus capas y la cabecera «; LAYER_HEIGHT:» de cada capa deja de ser la de cada pieza (medido: 0,0099 en
    una capa de 0,17)."""
    ms = lam["ajustes_modelo"]
    inst = re.findall(r'<model_instance>\s*<metadata key="object_id" value="(\d+)"/>.*?'
                      r'<metadata key="identify_id" value="(\d+)"/>', ms, re.S)
    alto = {}
    for mo in re.finditer(r'<object id="(\d+)">(.*?)</object>', ms, re.S):
        cab_obj = re.sub(r"<part .*?</part>", "", mo.group(2), flags=re.S)
        mh = re.search(r'<metadata key="layer_height" value="([^"]+)"', cab_obj)
        alto[mo.group(1)] = float(mh.group(1)) if mh else None
    glob = _mm(cab, "layer_height", None)
    out = {o: {"etiqueta": e, "altura_capa": alto.get(o) or glob} for o, e in inst}
    if len(out) > 1:
        alturas = sorted({v["altura_capa"] for v in out.values()}, key=lambda x: (x is None, x))
        if len(alturas) > 1:
            raise NoEvaluable("different layer height per object (" + ", ".join(
                f"object {o}: {v['altura_capa']}" for o, v in out.items()) + "): not supported yet (the layers "
                                                                             "interleave and “; LAYER_HEIGHT:” is no "
                                                                             "longer that of each part)")
        if lam.get("perfil_capas") and lam["perfil_capas"].strip():
            raise NoEvaluable(f"variable layer height profile with {len(out)} objects on the plate: not supported "
                              "yet (the layers interleave)")
    return out


_META = re.compile(r'<metadata key="([^"]+)" value="([^"]*)"\s*/>')


def ajustes_de_la_pieza(cab: dict, ajustes_modelo: str) -> tuple:
    """Los ajustes que se aplicaron a la pieza: la cabecera del G-code (`cab`, los globales) con lo que la placa y los
    objetos del 3MF laminado (Metadata/model_settings.config) ponen por encima, el objeto después de la placa. Solo
    cuentan las claves que también están en la cabecera. (ajustes, {"fuentes": {clave: "objeto" | "placa"},
    "dudosas": {clave: motivo}}).

    Medido con Bambu Studio 02.08.02.61 (revisión C7-R, 30-11-2026): un objeto con wall_loops 6 y relleno 0 % deja la
    cabecera en 2 y 15 % (el G-code es el mismo que con esos valores globales). Lo que no se puede resolver con
    seguridad va a «» (como si la cabecera no lo trajera) y a `dudosas`: una clave que cambia una parte del objeto (el
    G-code de esa parte va con otro valor) o que dos objetos de la placa llevan distinta."""
    import html

    out, fuentes, dudosas = dict(cab), {}, {}
    m = re.search(r"<plate>(.*?)</plate>", ajustes_modelo, re.S)
    if m:
        for k, v in _META.findall(re.sub(r"<model_instance>.*?</model_instance>", "", m.group(1), flags=re.S)):
            if k in cab:
                out[k], fuentes[k] = html.unescape(v), "placa"
    objetos = []
    for mo in re.finditer(r"<object [^>]*>(.*?)</object>", ajustes_modelo, re.S):
        cuerpo = mo.group(1)
        objetos.append({k: html.unescape(v) for k, v in _META.findall(re.sub(r"<part .*?</part>", "", cuerpo,
                                                                             flags=re.S)) if k in cab})
        for mp in re.finditer(r"<part [^>]*>(.*?)</part>", cuerpo, re.S):
            meta = dict(_META.findall(mp.group(1)))
            for k in meta:
                if k in cab and k != "name":
                    dudosas.setdefault(k, f"the piece “{html.unescape(meta.get('name', '?'))}” changes it just for "
                                          f"itself ({html.unescape(meta[k])}): per-piece setting, not supported yet")
    for k in sorted(set().union(*objetos) if objetos else ()):
        valores = {o.get(k) for o in objetos}
        if len(valores) > 1:
            dudosas.setdefault(k, "the objects on the plate have different values for it (" + ", ".join(
                str(o.get(k, "that of the plate or the header")) for o in objetos) + ")")
        else:
            out[k], fuentes[k] = valores.pop(), "objeto"
    for k in dudosas:
        out[k] = ""
        fuentes.pop(k, None)
    return out, {"fuentes": fuentes, "dudosas": dudosas}


def anotar_objetos(g: str) -> tuple:
    """Si el G-code etiqueta el plástico por objeto («; start/stop printing object, unique label id: N»), pone el
    objeto en cada «; FEATURE:» (tipo@obj:N) para que `tramos` lo lleve en el tipo del tramo, y repite la etiqueta al
    empezar y acabar cada objeto. (texto, {etiquetas})."""
    if INICIO_OBJ not in g:
        return g, set()
    out, ids, obj, feat = [], set(), "", None
    for ln in g.split("\n"):
        if ln.startswith(INICIO_OBJ) or ln.startswith(FIN_OBJ):
            obj = ln.rsplit(":", 1)[1].strip() if ln.startswith(INICIO_OBJ) else ""
            if obj:
                ids.add(obj)
            out.append(ln)
            if feat is not None:
                out.append(f"; FEATURE: {feat}{SEP_OBJ}{obj}")
            continue
        if ln.startswith("; FEATURE:"):
            feat = ln[10:].strip()
            out.append(f"; FEATURE: {feat}{SEP_OBJ}{obj}")
            continue
        out.append(ln)
    return "\n".join(out), ids


def cabecera(g: str) -> dict:
    i0 = g.find("; CONFIG_BLOCK_START")
    i1 = g.find("; CONFIG_BLOCK_END", i0 + 1)
    if i0 < 0 or i1 < 0:
        raise NoEvaluable("the G-code does not have the settings block (; CONFIG_BLOCK_START … ; CONFIG_BLOCK_END)")
    cab = dict(re.findall(r"^; ([A-Za-z0-9_]+) = (.*)$", g[i0:i1], re.M))
    m = re.search(r"^; total layer number: (\d+)", g[:i0], re.M)
    cab["_total_layer_number"] = m.group(1) if m else None
    m = re.search(r"^; (BambuStudio|OrcaSlicer) ([\d.]+)", g[:i0], re.M)
    cab["_laminador"] = f"{m.group(1)} {m.group(2)}" if m else None
    return cab


def _mm(cab: dict, clave: str, boquilla: float | None) -> float | None:
    v = cab.get(clave)
    if v is None or v.strip() in ("", "nil"):
        return None
    v = v.split(",")[0].strip()
    try:
        if v.endswith("%"):
            return None if boquilla is None else round(float(v[:-1]) / 100.0 * boquilla, 6)
        return float(v)
    except ValueError:
        return None


def desplazamiento_extrusor(cab: dict) -> tuple | None:
    """(x, y) en mm de «; extruder_offset» (uno por extrusor, «XxY» separados por comas), o None si la cabecera no lo
    trae. Bambu Studio escribe el G-code en cama − extruder_offset (medido en 02.08.02.61 con X1C y P1S de serie, 0x2:
    todos los cordones salen 2,000 mm más abajo en y que la malla del 3MF, en todas las capas). Extrusores con distinto
    desplazamiento → NoEvaluable: el G-code no dice aquí qué extrusor imprime cada tramo."""
    v = cab.get("extruder_offset")
    if v is None or v.strip() in ("", "nil"):
        return None
    pares = set()
    for p in v.split(","):
        xy = p.strip().split("x")
        try:
            if len(xy) != 2:
                raise ValueError(p)
            pares.add((float(xy[0]), float(xy[1])))
        except ValueError as e:
            raise NoEvaluable(f"unreadable extruder_offset in the header (“{v.strip()}”)") from e
    if len(pares) > 1:
        raise NoEvaluable(f"extruders with different extruder_offset (“{v.strip()}”): not supported yet (there is no "
                          "way to know which extruder prints each segment)")
    return pares.pop()


def leer_capas(g: str, cab: dict) -> list:
    """[{n, z, h, zmid}] en el orden del G-code: «; CHANGE_LAYER» seguido de «; Z_HEIGHT:» y «; LAYER_HEIGHT:»."""
    pos = [m.start() for m in re.finditer(r"^; CHANGE_LAYER\s*$", g, re.M)]
    if not pos:
        raise NoEvaluable("the G-code has no “; CHANGE_LAYER”: the layers cannot be separated")
    capas = []
    for k, p in enumerate(pos):
        trozo = g[p:p + 600]
        mz = re.search(r"^; Z_HEIGHT: ([-+\d.eE]+)", trozo, re.M)
        mh = re.search(r"^; LAYER_HEIGHT: ([-+\d.eE]+)", trozo, re.M)
        if not mz or not mh:
            raise NoEvaluable(f"layer {k + 1}: “; Z_HEIGHT:” or “; LAYER_HEIGHT:” is missing after “; CHANGE_LAYER”")
        z, h = float(mz.group(1)), float(mh.group(1))
        if h <= 0:
            raise NoEvaluable(f"layer {k + 1}: layer height {h}")
        capas.append({"n": k + 1, "z": round(z, 3), "h": h, "zmid": z - h / 2})
    if len({c["z"] for c in capas}) != len(capas):
        raise NoEvaluable("two layers with the same “; Z_HEIGHT:”")
    tot = cab.get("_total_layer_number")
    if tot is not None and int(tot) != len(capas):
        raise NoEvaluable(f"the header says {tot} layers and the G-code has {len(capas)} “; CHANGE_LAYER” (G-code "
                          "cut short or edited)")
    return capas


def tipos_con_extrusion(g: str) -> dict:
    """{z de la capa (redondeada a 3 decimales, como en `tramos`): {tipos de línea con algún movimiento G0–G3 con XY y
    E > 0}}. Las capas sin extrusión no están."""
    out: dict = {}
    z, tipo = None, None
    for ln in g.splitlines():
        if not ln:
            continue
        if ln[0] == ";":
            if ln.startswith("; Z_HEIGHT:"):
                try:
                    z = round(float(ln[11:]), 3)
                except ValueError:
                    z = None
            elif ln.startswith("; FEATURE:"):
                tipo = ln[10:].strip()
            continue
        if z is None or ln[:3] not in ("G0 ", "G1 ", "G2 ", "G3 ") or " E" not in ln:
            continue
        cmd = ln.split(";", 1)[0]
        m = re.search(r" E([-+]?\d*\.?\d+)", cmd)
        if m and float(m.group(1)) > 0 and (" X" in cmd or " Y" in cmd):
            out.setdefault(z, set()).add(tipo)
    return out


def _de_pieza(tipos) -> bool:
    return any(t not in NO_PIEZA for t in tipos)


PUENTE = {"Bridge", "Internal Bridge"}      # su cordón va con el alto del puente, no con el de la capa


def altos_por_capa(g: str) -> dict:
    """{z de la capa (como en `tramos`): {tipo de línea: alto del cordón más bajo con extrusión}}: el alto con el que
    Bambu Studio extruye cada tipo en esa capa. Así lo escribe Bambu Studio 02.08.02.61 (medido el 30-11-2026 en ~100
    laminados de la revisión C7-R): tras «; CHANGE_LAYER» y «; Z_HEIGHT:», un «; LAYER_HEIGHT:» con la distancia a la
    capa anterior del G-code (sea de lo que sea, también de solo soporte), que pasa a ser el alto en curso; dentro de
    la capa, otro «; LAYER_HEIGHT:» cada vez que el alto de un cordón cambia. Tras un hueco de solo soporte, la primera
    capa de pieza trae en la cabecera 0,4 o 3,2 y dentro 0,2."""
    out: dict = {}
    z, tipo, alto = None, None, None
    for ln in g.splitlines():
        if not ln:
            continue
        if ln[0] == ";":
            if ln.startswith("; Z_HEIGHT:"):
                try:
                    z = round(float(ln[11:]), 3)
                except ValueError:
                    z = None
            elif ln.startswith("; LAYER_HEIGHT:"):
                try:
                    alto = float(ln[15:])
                except ValueError:
                    alto = None
            elif ln.startswith("; FEATURE:"):
                tipo = ln[10:].strip()
            continue
        if z is None or alto is None or ln[:3] not in ("G0 ", "G1 ", "G2 ", "G3 ") or " E" not in ln:
            continue
        cmd = ln.split(";", 1)[0]
        m = re.search(r" E([-+]?\d*\.?\d+)", cmd)
        if m and float(m.group(1)) > 0 and (" X" in cmd or " Y" in cmd):
            d = out.setdefault(z, {})
            d[tipo] = min(d.get(tipo, alto), alto)
    return out


def _alto_pieza(altos: dict) -> float | None:
    """El alto de la capa de pieza: el del cordón de pieza más bajo, sin contar los puentes (van con su propio alto);
    None si en la capa solo hay puentes o nada de pieza."""
    v = [h for t, h in altos.items() if t not in NO_PIEZA and (t or "").split(SEP_OBJ)[0] not in PUENTE]
    return min(v) if v else None


def _cimas_de_balsa(capas: list, altos: dict, n: int) -> set:
    """Las z posibles de la capa de arriba de una balsa de `n` capas: cadenas de capas de solo soporte que empiezan en la
    primera del G-code (su alto es su z) y en las que cada capa extruye su soporte con un alto igual a la distancia a la
    anterior de la cadena (así va la balsa en Bambu Studio 02.08.02.61, con las capas de soporte normal metidas en
    medio con su propio alto: 0,2 / 0,44 / 0,5 con la balsa en 0,2 y 0,5)."""
    def alt(c):
        return {h for t, h in altos.get(c["z"], {}).items() if t in SOPORTE}

    if not capas or not any(abs(h - capas[0]["z"]) < 1e-3 for h in alt(capas[0])):
        return set()
    cimas, pila = set(), [(0, 1)]
    while pila:
        i, k = pila.pop()
        if k == n:
            cimas.add(capas[i]["z"])
            continue
        for j in range(i + 1, len(capas)):
            if any(abs(capas[j]["z"] - h - capas[i]["z"]) < 1e-3 for h in alt(capas[j])):
                pila.append((j, k + 1))
    return cimas


def capas_de_pieza(capas: list, tipos: dict, cab: dict, altos: dict | None = None) -> tuple:
    """Las capas del G-code que son de la pieza, en el sistema del CAD, y las que no lo son. (capas, info).

    `altos`: {z: {tipo: alto}} de `altos_por_capa`; sin él, el de la cabecera de cada capa para todos sus tipos.

    Lo que no es pieza no se compara con el CAD (B14, medido con Bambu Studio 02.08.02.61 el 29 y el 30-11-2026):
    - Balsa (`raft_layers` > 0): Bambu Studio sube la pieza; su suelo queda en la z de la capa de arriba de la balsa
      más `raft_contact_distance`. La capa de arriba de la balsa sale de las cadenas de `_cimas_de_balsa`. El suelo
      vale si la primera capa de pieza (su z menos el alto con que se extruye) cae en una cima + contacto; si no casa
      con ninguna y la cima es una sola, el suelo es esa cima + contacto siempre que la pieza empiece por encima y a un
      número entero de layer_height (la parte de abajo no se laminó: pie fino); en otro caso NoEvaluable (no se adivina
      dónde empieza la pieza). Todas las capas de debajo de la primera de pieza (balsa y soporte entre balsa y pieza)
      se quitan, y a las de pieza se les resta ese suelo.
    - Capas de solo soporte por encima de la primera de pieza (soporte normal con independent_support_layer_height = 1
      las mete entre las de la pieza; un hueco de la pieza en z deja capas de solo soporte con cualquier soporte): se
      quitan. La capa de pieza que viene detrás de una que no es de pieza mide el alto con que el G-code extruye su
      pieza (`altos`), no la cabecera de la capa (la distancia a la de soporte: 0,13, 0,4 o 3,2 tras un hueco) ni la
      distancia a la capa de pieza anterior; un alto mayor que esa distancia → NoEvaluable.
    Una capa se quita solo si todo lo que extruye es soporte (Support, Support interface, Support transition); una sin
    extrusión, o con algo que no es soporte, se queda. Sin balsa, una capa de solo soporte por debajo de la primera de
    pieza se queda (la pieza tiene que apoyar en z = 0). Cada capa que queda lleva `z_gcode` (la del G-code) si se
    movió o se le cambió el alto; las que no se tocan quedan iguales.
    info = {"balsa": [n…], "solo_soporte": [n…], "suelo_pieza_gcode_mm": z del suelo de la pieza en el G-code}."""
    try:
        balsa = int(float(str(cab.get("raft_layers") or "0").strip()))
    except ValueError as e:
        raise NoEvaluable(f"unreadable raft_layers in the header (“{cab.get('raft_layers')}”)") from e
    if altos is None:
        altos = {c["z"]: {t: c["h"] for t in tipos.get(c["z"], set())} for c in capas}
    info = {"balsa": [], "solo_soporte": [], "suelo_pieza_gcode_mm": 0.0}

    def solo_soporte(c):
        t = tipos.get(c["z"], set())
        return bool(t) and t <= SOPORTE

    def alto_de(c):
        h = _alto_pieza(altos.get(c["z"], {}))
        if h is None or h <= 0:
            raise NoEvaluable(f"layer {c['n']} (z {c['z']:g} of the G-code): it comes after layers that are not of "
                              "the part and the G-code does not say at what height it extrudes the part (only "
                              "bridges or no “; LAYER_HEIGHT:”)")
        return h

    i0 = next((i for i, c in enumerate(capas) if _de_pieza(tipos.get(c["z"], set()))), None)
    if i0 is None:
        return list(capas), info
    suelo = 0.0
    if balsa > 0:
        try:
            contacto = float(str(cab["raft_contact_distance"]).strip())
            alto = float(str(cab["layer_height"]).strip())
        except (KeyError, ValueError) as e:
            raise NoEvaluable("with a raft (raft_layers > 0), raft_contact_distance and layer_height are needed in "
                              "the header to know where the part starts") from e
        fondo = capas[i0]["z"] - alto_de(capas[i0])
        cimas = sorted(_cimas_de_balsa(capas[:i0], altos, balsa))
        casan = [c for c in cimas if abs(c + contacto - fondo) < 1e-3]
        k = (fondo - (cimas[0] + contacto)) / alto if len(cimas) == 1 and alto > 0 else -1
        if len(casan) == 1:
            suelo = round(casan[0] + contacto, 4)
        elif not casan and k > 0.5 and abs(k - round(k)) < 1e-3:
            suelo = round(cimas[0] + contacto, 4)
        else:
            raise NoEvaluable(
                f"with a raft: the bottom of the part (z {capas[i0]['z']:g} − height of its layer = {fondo:g}) does "
                f"not match the top layer of the raft + raft_contact_distance ({contacto:g}); layers that could be "
                f"the top one of a raft of {balsa}: {', '.join(f'{c:g}' for c in cimas) or 'none'}: there is no way "
                "to know where the part starts")
        info["balsa"] = [c["n"] for c in capas[:i0]]
        info["suelo_pieza_gcode_mm"] = suelo
        previas, abajo = [], None
    else:
        previas, abajo = list(capas[:i0]), None
    out = previas
    saltada = i0 > 0
    for c in capas[i0:]:
        if solo_soporte(c):
            info["solo_soporte"].append(c["n"])
            saltada = True
            continue
        if saltada or suelo:
            z = round(c["z"] - suelo, 3)
            h = round(alto_de(c), 6) if saltada else c["h"]
            if abajo is not None and h > c["z"] - abajo + 1e-3:
                raise NoEvaluable(f"layer {c['n']}: the G-code extrudes it with height {h:g} and the previous part "
                                  f"layer is {c['z'] - abajo:g} below")
            if (z, h) != (c["z"], c["h"]):
                c = {**c, "z": z, "h": h, "zmid": z - h / 2, "z_gcode": c["z"]}
        out.append(c)
        abajo = c.get("z_gcode", c["z"])
        saltada = False
    return out, info


def validar_etiquetas(g: str, cab: dict, capas: list):
    nombres = set(x.strip() for x in re.findall(r"^; FEATURE: (.*)$", g, re.M))
    if not nombres:
        raise NoEvaluable("the G-code has no “; FEATURE:”: there is no way to know what is part, support or brim")
    raras = sorted(nombres - TIPOS_CONOCIDOS)
    if raras:
        raise NoEvaluable("unknown “; FEATURE:” labels: " + ", ".join(f"“{x}”" for x in raras))
    if "; LINE_WIDTH:" not in g:
        raise NoEvaluable("the G-code has no “; LINE_WIDTH:”: the width of the beads is unknown")
    if cab.get("use_relative_e_distances", "1").strip() != "1":
        raise NoEvaluable("absolute extrusion (use_relative_e_distances = 0): gcode_fino reads relative E")
    p0 = g.find("; CHANGE_LAYER")
    modos = re.findall(r"^(M8[23])\b", g[:p0], re.M)
    if modos and modos[-1] == "M82":
        raise NoEvaluable("the G-code switches to absolute extrusion (M82) before the first layer: gcode_fino reads "
                          "relative E")
    m82 = re.search(r"^M82\b", g[p0:], re.M)
    if m82:
        n = g.count("\n", 0, p0 + m82.start()) + 1
        raise NoEvaluable(f"“M82” (absolute extrusion) in line {n} of the G-code, within the layers: gcode_fino "
                          "reads relative E")
    me = re.search(r"^G[123] [^;\n]*[XY][^;\n]*E\.?\d|^G[123] [^;\n]*E\.?\d[^;\n]*[XY]", g[p0:], re.M)
    if me:
        antes = g[:p0 + me.start()]
        if antes.rfind("; LINE_WIDTH:") < 0 or antes.rfind("; FEATURE:") < 0:
            raise NoEvaluable("there is extrusion before the first “; LINE_WIDTH:” or “; FEATURE:”")


def tramos(gcode: str, capas_pedidas: set | None = None) -> dict:
    """Recorre los movimientos con extrusión. Devuelve {z_capa: [(x0, y0, x1, y1, ancho, tipo)]} de las capas pedidas
    (todas si None). Arcos G2/G3 en tramos de ≤ 5°."""
    x = y = 0.0
    z_capa = None
    ancho = 0.42
    tipo = None
    capas: dict = {}
    absoluto = True
    for ln in gcode.splitlines():
        if not ln:
            continue
        c0 = ln[0]
        if c0 == ";":
            if ln.startswith("; Z_HEIGHT:"):
                z_capa = round(float(ln[11:]), 3)
            elif ln.startswith("; FEATURE:"):
                tipo = ln[10:].strip()
            elif ln.startswith("; LINE_WIDTH:"):
                ancho = float(ln[13:])
            continue
        if c0 != "G":
            continue
        cmd = ln.split(";", 1)[0].split()
        if not cmd:
            continue
        g = cmd[0]
        if g == "G90":
            absoluto = True
            continue
        if g == "G91":
            absoluto = False
            continue
        if g not in ("G0", "G1", "G2", "G3"):
            continue
        par = {}
        for t in cmd[1:]:
            try:
                par[t[0]] = float(t[1:])
            except ValueError:
                pass
        nx = par.get("X", x if absoluto else 0.0) + (0.0 if absoluto else x)
        ny = par.get("Y", y if absoluto else 0.0) + (0.0 if absoluto else y)
        e = par.get("E", 0.0)
        extruye = e > 0 and ("X" in par or "Y" in par)
        quiero = extruye and z_capa is not None and (capas_pedidas is None or z_capa in capas_pedidas)
        if g in ("G2", "G3") and ("I" in par or "J" in par):
            cx, cy = x + par.get("I", 0.0), y + par.get("J", 0.0)
            r = math.hypot(x - cx, y - cy)
            a0, a1 = math.atan2(y - cy, x - cx), math.atan2(ny - cy, nx - cx)
            if g == "G2":
                while a1 >= a0:
                    a1 -= 2 * math.pi
            else:
                while a1 <= a0:
                    a1 += 2 * math.pi
            n = max(2, int(abs(a1 - a0) / math.radians(5)) + 1)
            pts = [(cx + r * math.cos(a0 + (a1 - a0) * k / n), cy + r * math.sin(a0 + (a1 - a0) * k / n))
                   for k in range(n + 1)]
            pts[-1] = (nx, ny)
        else:
            pts = [(x, y), (nx, ny)]
        if quiero:
            lst = capas.setdefault(z_capa, [])
            for (xa, ya), (xb, yb) in zip(pts[:-1], pts[1:]):
                lst.append((xa, ya, xb, yb, ancho, tipo))
        x, y = nx, ny
    return capas
