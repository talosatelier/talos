"""Ajustes pedidos (project_settings.config del proyecto, con los cambios) frente a la cabecera `; clave = valor` del
G-code que dejó Bambu Studio: qué llegó igual, qué difiere solo en cómo se escribe o por una causa medida, y qué no
llegó. Una clave sin explicación medida sigue siendo `diferencias` (o `sin_causa`): no se inventan reglas."""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path


def cabecera_gcode(ruta_3mf: Path) -> dict:
    """{clave: valor tal cual} del bloque `; CONFIG_BLOCK_START` … `; CONFIG_BLOCK_END` del G-code del 3MF laminado (se
    lee solo hasta ahí: el G-code de una pieza grande son cientos de MB)."""
    cab, dentro = {}, False
    with zipfile.ZipFile(ruta_3mf) as z:
        n = next((x for x in z.namelist() if re.match(r"Metadata/plate_\d+\.gcode$", x)), None)
        if n is None:
            return cab
        with z.open(n) as f:
            for ln in io.TextIOWrapper(f, encoding="utf-8", errors="replace"):
                ln = ln.rstrip("\r\n")
                if ln.startswith("; CONFIG_BLOCK_START"):
                    dentro = True
                elif ln.startswith("; CONFIG_BLOCK_END"):
                    break
                elif dentro:
                    m = re.match(r"; (\w+) = ?(.*)$", ln)
                    if m:
                        cab[m.group(1)] = m.group(2)
    return cab


# Claves del proyecto que la cabecera no lleva y no son un ajuste perdido
SIN_CABECERA = {
    "name": "nombre del fichero de ajustes del proyecto («project_settings»), no es un ajuste de impresión",
    "from": "origen del fichero de ajustes («project»), no es un ajuste de impresión",
    "version": "versión de Bambu Studio que guardó el proyecto, no es un ajuste de impresión",
}
# Claves cuyo valor pone el laminador, no el proyecto
LAS_PONE_EL_LAMINADOR = {
    "filament_map": "extrusor de cada filamento: lo elige el laminador (filament_map_mode «Auto For Flush»); medido "
                    "1 → 2 en una impresora de dos extrusores, también laminando desde la interfaz",
    "filament_nozzle_map": "boquilla (desde 0) del extrusor elegido; va con filament_map: proyecto 1 → cabecera 0 con "
                           "perfiles de serie de un extrusor",
    "filament_map_2": "valor por defecto que escribe la exportación por línea de órdenes (también sin ningún perfil); "
                      "cambia igual que filament_nozzle_map: proyecto 1 → cabecera 0 con perfiles de serie",
    "extruder_ams_count": "AMS por extrusor (estado de la impresora): la cabecera lleva el de cada extrusor, p. ej. "
                          "«1#0|4#0», «1#0|4#1» → «1#0|4#1;1#0|4#1» en una impresora de dos extrusores",
}
# Claves que el laminador calcula de otras: {clave: cuándo} (_deriva)
LA_DERIVA_EL_LAMINADOR = {
    "has_scarf_joint_seam": "proyecto 0 → cabecera 1 si la cabecera trae seam_slope_type ≠ none o algún "
                            "filament_scarf_seam_type ≠ none (costura en bisel); medido el 29-11-2026 con el neutro X1C: "
                            "seam_slope_type all y external y filament_scarf_seam_type all → 1, sin nada → 0, y pedido 1 "
                            "sin costura en bisel → 1 (es un O, no la pone siempre el laminador)",
}
# Claves que difieren y cuya causa no se conoce: NO cambian el código de salida (no consta que sea un ajuste perdido),
# pero se nombran siempre (resultado `ajustes.sin_causa`, mensaje y stderr de la orden).
SIN_CAUSA = {
    "filament_prime_volume": "proyecto 30 (perfil de serie del filamento) → cabecera 45 (valor por defecto del "
                             "programa), también con el extrusor fijado a mano. Con más de un filamento, o sin saber "
                             "cuántos, causa sin verificar (con uno: la_ignora_la_linea_de_ordenes)",
}
# Claves cuyo valor del proyecto la línea de órdenes no usa y que, en lo medido, no cambian el G-code: {clave: valor
# que escribe siempre en la cabecera}. Solo con UN filamento en el proyecto (filament_settings_id de un elemento).
LA_IGNORA_LA_LINEA_DE_ORDENES = {"filament_prime_volume": "45"}
MOTIVOS = {
    "escrito_distinto": "mismo valor escrito como Bambu escribe la cabecera: saltos de línea como \\n, listas de "
                        "textos con «;» y comillas, grupos de puntos con «#»",
    "recorte_por_boquilla": "lista con un valor por variante de boquilla recortada a la variante que usa cada extrusor "
                            "o filamento según print_extruder_variant / printer_extruder_variant / "
                            "filament_extruder_variant de la cabecera",
    "recorte_por_boquilla_en_pares": "como recorte_por_boquilla con dos valores por variante (límites de máquina: normal "
                                     "y silencioso); el orden de los pares no se ha podido medir: sin verificar",
    "nil": "lista de «nil» = el filamento no tiene valor propio y manda el de la impresora: Bambu no la escribe",
    "nil_en_la_variante": "lista por variante de boquilla cuyo valor para la variante en uso es «nil»: el filamento no "
                          "tiene valor propio para ella y manda la impresora; Bambu no la escribe (medido: "
                          "filament_retraction_length [nil, 0.4] con «Direct Drive Standard» → la cabecera trae "
                          "retraction_length 0.8 de la impresora y el G-code retrae 0,8)",
    "lista_vacia": "lista vacía [] en el proyecto que la cabecera no trae: no hay ningún valor que pudiera llegar",
    "la_ignora_la_linea_de_ordenes": "filament_prime_volume (purga en la torre al cambiar de filamento) con un solo "
                                     "filamento: Bambu Studio 02.08.02.61 por línea de órdenes escribe 45 sea cual sea "
                                     "el valor del proyecto (medido con 15, 30, 60 y 500 en el proyecto neutro X1C: "
                                     "bloque de ajustes del G-code igual byte a byte y 45 también en el 3MF laminado; "
                                     "con 0 se niega a laminar, así que lo lee y lo valida) y el G-code no cambia (las "
                                     "mismas variantes que sin tocarlo, sin «; FEATURE: Prime tower»: con un filamento "
                                     "no hay torre)",
    "mismo_numero": "clave pedida en `cambios` con el mismo número escrito de otra forma: «0.10» = «0.1», 3.0 = «3», "
                    "«03» = «3», «20.0%» = «20%», «15» = «15%» en una clave de porcentaje, también en listas «a,b»",
    "la_deriva_el_laminador": "ver LA_DERIVA_EL_LAMINADOR",
    "sin_cabecera": "ver SIN_CABECERA",
    "la_pone_el_laminador": "ver LAS_PONE_EL_LAMINADOR",
}


_NUMERO = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?%?")


def numeros(v) -> list | None:
    """Los números de un valor de ajuste: un número, un texto «N», «N%» o «a,b,…», o una lista de ellos (el «%» se
    quita: «15» y «15%» de una misma clave son el mismo valor). None si alguna parte no es un número."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return [float(v)]
    partes = v if isinstance(v, list) else str(v).split(",") if isinstance(v, str) else None
    if not partes:
        return None
    out = []
    for x in partes:
        s = x.strip() if isinstance(x, str) else repr(x) if isinstance(x, (int, float)) and not isinstance(x, bool) \
            else None
        if s is None or not _NUMERO.fullmatch(s):
            return None
        out.append(float(s.rstrip("%")))
    return out


def _deriva(k: str, v, cab: dict) -> bool:
    """¿La clave la deriva el laminador de otras de la cabecera (LA_DERIVA_EL_LAMINADOR)?"""
    if k == "has_scarf_joint_seam":
        return v == "0" and cab.get(k) == "1" and (cab.get("seam_slope_type", "none") != "none" or any(
            x != "none" for x in _textos(cab.get("filament_scarf_seam_type", "none"))))
    return False


def _desescapa(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\r", "t": "\t"}.get(m.group(1), m.group(1)), s)


def _textos(h: str) -> list:
    """Lista de textos como la escribe Bambu en la cabecera: separados por «;» fuera de comillas, cada uno entre
    comillas o no, con \\n, \\" y \\\\ escapados."""
    out, cur, comillas, i = [], [], False, 0
    while i < len(h):
        c = h[i]
        if c == "\\" and i + 1 < len(h):
            cur.append(h[i:i + 2])
            i += 2
            continue
        if c == '"':
            comillas = not comillas
        elif c == ";" and not comillas:
            out.append(_desescapa("".join(cur)))
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append(_desescapa("".join(cur)))
    return out


def _misma_lista(e: list, h: str) -> bool:
    if _textos(h) == e or h.split(",") == e or h.split("#") == e:
        return True
    return any(sep.join(e) in (h, _desescapa(h)) for sep in (",", ";", "#"))


def _variantes(cfg: dict, cab: dict) -> list:
    """[(nº de variantes, [posición usada por cada extrusor o filamento])] para las listas por variante de boquilla:
    la variante de cada uno la dice la cabecera (p. ej. «"Direct Drive Standard";"Direct Drive Standard"»)."""
    out = []
    for clave, num in (("print_extruder_variant", "print_extruder_id"),
                       ("printer_extruder_variant", "printer_extruder_id"),
                       ("filament_extruder_variant", "filament_self_index")):
        var, ids = cfg.get(clave), cfg.get(num)
        if not (isinstance(var, list) and isinstance(ids, list) and len(var) == len(ids) and clave in cab):
            continue
        pos = []
        for e, v in enumerate(_textos(cab[clave]), 1):
            i = next((i for i in range(len(var)) if ids[i] == str(e) and var[i] == v), None)
            if i is None:
                pos = []
                break
            pos.append(i)
        if pos and (len(var), pos) not in out:
            out.append((len(var), pos))
    return out


def _corto(v):
    t = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    return t if len(t) <= 300 else t[:300] + f"… ({len(t)} caracteres)"


def _motivo_sin_cabecera(k: str, v, variantes: list) -> str | None:
    """Por qué una clave del proyecto que la cabecera no trae no es un ajuste perdido, o None."""
    if k in SIN_CABECERA:
        return "sin_cabecera"
    if not isinstance(v, list):
        return None
    if not v:
        return "lista_vacia"
    if all(x == "nil" for x in v):
        return "nil"
    for n, pos in variantes:
        if len(v) == n and all(v[i] == "nil" for i in pos):
            return "nil_en_la_variante"
    return None


def comparar_ajustes(cfg: dict, cab: dict, pedidas=()) -> dict:
    """Ajustes pedidos (project_settings.config con los cambios) frente a la cabecera del G-code. `diferencias` = claves
    del proyecto cuyo valor efectivo no llegó al G-code; `explicadas` = {clave: motivo} de las que difieren solo en
    cómo se escriben, que pone el laminador, que la línea de órdenes ignora sin efecto medido o que no tienen valor que
    pudiera llegar (MOTIVOS, SIN_CABECERA, LAS_PONE_EL_LAMINADOR, LA_IGNORA_LA_LINEA_DE_ORDENES); `sin_causa` = las de
    SIN_CAUSA que difieren (no son `diferencias`, pero hay que decirlas). `pedidas`: las claves de `cambios`; en ellas,
    dos valores que son los mismos números (numeros()) son el mismo valor (mismo_numero)."""
    variantes = _variantes(cfg, cab)
    iguales, explicadas, diferencias = 0, {}, {}
    for k in sorted(cfg):
        v = cfg[k]
        if k not in cab:
            motivo = _motivo_sin_cabecera(k, v, variantes)
            if motivo:
                explicadas[k] = motivo
            else:
                diferencias[k] = {"proyecto": _corto(v), "cabecera": None}
            continue
        h = cab[k]
        if k in LAS_PONE_EL_LAMINADOR:
            explicadas[k] = "la_pone_el_laminador"
            continue
        if _deriva(k, v, cab):
            explicadas[k] = "la_deriva_el_laminador"
            continue
        if isinstance(v, str):
            if h == v:
                iguales += 1
            elif _desescapa(h) == v or _textos(h) == [v]:
                explicadas[k] = "escrito_distinto"
            elif k in pedidas and numeros(v) is not None and numeros(v) == numeros(h):
                explicadas[k] = "mismo_numero"
            else:
                diferencias[k] = {"proyecto": _corto(v), "cabecera": _corto(h)}
            continue
        e = [str(x) for x in v] if isinstance(v, list) else [json.dumps(v)]
        if h == ",".join(e):
            iguales += 1
            continue
        if _misma_lista(e, h):
            explicadas[k] = "escrito_distinto"
            continue
        if k in pedidas and numeros(e) is not None and numeros(e) == numeros(h):
            explicadas[k] = "mismo_numero"
            continue
        motivo = None
        for n, pos in variantes:
            if len(e) == n and _misma_lista([e[i] for i in pos], h):
                motivo = "recorte_por_boquilla"
            elif len(e) == 2 * n and _misma_lista([e[j] for i in pos for j in (2 * i, 2 * i + 1)], h):
                motivo = "recorte_por_boquilla_en_pares"
            if motivo:
                break
        if motivo:
            explicadas[k] = motivo
        else:
            diferencias[k] = {"proyecto": _corto(v), "cabecera": _corto(h)}
    un_filamento = isinstance(cfg.get("filament_settings_id"), list) and len(cfg["filament_settings_id"]) == 1
    for k in [k for k in diferencias if k in LA_IGNORA_LA_LINEA_DE_ORDENES]:
        if un_filamento and cab.get(k) == LA_IGNORA_LA_LINEA_DE_ORDENES[k]:
            del diferencias[k]
            explicadas[k] = "la_ignora_la_linea_de_ordenes"
    sin_causa = {k: dict(diferencias.pop(k), motivo=SIN_CAUSA[k]) for k in list(diferencias) if k in SIN_CAUSA}
    return {"claves_proyecto": len(cfg), "claves_cabecera": len(cab), "iguales": iguales,
            "diferencias": diferencias, "sin_causa": sin_causa, "explicadas": explicadas,
            "motivos": {m: MOTIVOS[m] for m in sorted(set(explicadas.values()))},
            "las_pone_el_laminador": {k: LAS_PONE_EL_LAMINADOR[k] for k in explicadas if k in LAS_PONE_EL_LAMINADOR},
            "las_deriva_el_laminador": {k: LA_DERIVA_EL_LAMINADOR[k] for k, m in explicadas.items()
                                        if m == "la_deriva_el_laminador"},
            "solo_en_cabecera": sorted(set(cab) - set(cfg))}
