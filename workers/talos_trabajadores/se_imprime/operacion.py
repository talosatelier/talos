"""La operación «se_imprime»: lo que recibe el trabajador (`talos-job/1`) → su recibo (`talos-receipt/1` sin
`job_id`, `contexto` ni `entradas`, que pone el núcleo). No sabe quién la llamó y no escribe fuera de `salida`:
deja en output/mesh/ la malla de cada pieza que llegó en STEP, en output/slicing/ el 3MF laminado, su registro y
result.json, y en output/gate/ el recibo completo de la puerta (fine_gcode.json) y process.json. Ninguna ruta del
equipo en el recibo.

Orden de las comprobaciones (la primera que para, para; los rechazos no concurren):
1. Forma de la petición (peticion.leer): PeticionMal, sin recibo; también una entrada cuya copia falta en la carpeta
   de entradas (fallo interno: por el núcleo no pasa, lo corta antes con `unreadable_input`).
2. Pieza que no es .stl, .step ni .stp: unsupported_format. `capas` con desde > hasta: invalid_layers. Umbrales en
   la petición: invalid_rules. Cambio de un tipo que no vale: invalid_override.
3. Fichero de reglas (también min_printable_gap > min_gap): invalid_rules. Fichero de aceptados:
   invalid_accepted.
3b. Cada pieza en STEP se lee y se pasa a malla en output/mesh/<su ruta>.stl con el código y las constantes de medir
   (comun.solido; cadquery se importa solo aquí): sin la cabecera ISO-10303-21, ilegible, sin un sólido cerrado o con
   varios, invalid_solid. Sin cadquery: SinCadquery, sin recibo. Desde aquí, esa malla hace de la pieza: todo lo
   que sigue la mira a ella.
4. Laminado (laminado.laminar_proyecto), todo antes de lanzar Bambu Studio: invalid_project · unsupported_project ·
   unknown_setting · invalid_override · unsupported_format (STL ilegible) · part_larger_than_bed (falla) · part_not_on_bed
   (falla: el punto más bajo de las piezas no está en z = 0, PiezaNoApoya). Sin laminador, o uno que no arranca
   (código 126 o 127, carpeta de trabajo que su AppImage no aguanta): SinLaminador, sin recibo (es la instalación, no
   la petición: el núcleo lo cierra como «caida» y se puede reintentar). Bambu Studio muerto por una señal o sin sitio
   en disco: LaminadoPasajero, sin recibo (lo mismo). Bambu Studio que no termina: invalid_override si dice que un
   valor pedido en `cambios` está fuera de su rango, no_layers (falla) si dice que no sacó ninguna capa, y si no
   slicing_failed.
5. La puerta sobre el G-code (puerta.mirar). Después, todos los códigos que aplican (los del laminado y los de la
   puerta) se juntan y gana uno: codigos.PRECEDENCIA. Un aviso de laminado de Bambu Studio (voladizos o partes en el
   aire sin soporte, o uno que esta orden no conoce) aplica slicer_warning: nunca pasa ni to_review. La balsa y las
   capas de solo soporte no se comparan con el CAD (gcode_fino.lectura.capas_de_pieza). Tapas y relleno se miran en
   el G-code (gcode_fino.tapas, sin `capas`): una cara sin capa maciza aplica missing_skin (también con el recibo
   incompleto: es un «no se imprime» medido); una pieza entera vacía por dentro, empty_infill.
6. datos.impresion: los ajustes de la cabecera del G-code (impresion.py), siempre que hay laminado."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .. import puerta as PU
from ..comun.peticion import SALIDA, sha256
from ..gcode_fino import REGLAS
from ..gcode_fino.analisis import donde_sin_gcode
from ..gcode_fino.lectura import NoEvaluable, ajustes_de_la_pieza, cabecera, leer_laminado
from ..gcode_fino import proceso as PR
from ..laminado import ErrorLaminado, LaminadorNoDisponible, bambu, laminar_proyecto, limpiar_restos
from ..laminado import errores as LE
from ..laminado.ajustes import _corto
from ..laminado.laminar import TIEMPO_MAX
from ..laminado.orden import escribir_atomico
from ..laminado.proyecto import CLAVES_DE_MAQUINA, ajustes_proyecto, aplicar_cambios, leer_malla, volumen_util
from ..medir import recibo as MR
from ..medir.operacion import CABECERA_STEP, SinCadquery, _solido
from ..puerta.comun import _fmt as _num
from . import peticion, recibo
from .impresion import impresion as _impresion
from .codigos import CODIGOS, Parada, ganador, mensaje

ETAPAS = 4
LAMINADO = "slicing"                  # subcarpetas de `salida`
PUERTA = "gate"
MALLA = "mesh"
_LADO = {"top": "top", "bottom": "bottom"}      # the `lado` of a cover, in words
FUERA_DE_RANGO = re.compile(r"Param values in 3mf/config error:\s*(\w+): (?:(.*?) not in range|invalid value (.*))")
TIPOS_DESCONOCIDOS = re.compile(r"unknown “; FEATURE:” labels: (.*?)\.?$")
# Bambu Studio 02.08.02.61 sin ninguna capa (medido por la ventana B el 29-11-2026: sale con 156 y result.json dice
# return_code -100; igual con una lámina de 0,05 mm, lamina_0_05, que con un STL con un vértice NaN)
SIN_CAPAS = re.compile(r"No layers were detected\.?[^\n]*")


class SinLaminador(RuntimeError):
    """No hay Bambu Studio (ni argumento ni BAMBU_APPIMAGE) o no arranca (código 126 o 127, carpeta de trabajo que su
    AppImage no aguanta): fallo de instalación, sin recibo."""


class LaminadoPasajero(RuntimeError):
    """Bambu Studio murió por una señal o sin sitio en disco: fallo pasajero, sin recibo (el núcleo lo cierra como
    «caida», que se puede reintentar; `slicing_failed` queda para lo que Bambu Studio rechaza con su código)."""


class ErrorInterno(RuntimeError):
    """Fallo nuestro (el análisis del G-code acabó con una traza): sin recibo."""


def se_imprime(trabajo: dict, carpeta_base: Path, salida: Path, *, appimage=None, reloj=None, progreso=None,
               tiempo_max_laminado: float = TIEMPO_MAX, procesos: int = 1) -> dict:
    """Valida la petición, lamina (proyecto + piezas + `cambios`), mira el G-code con la puerta (STL, `reglas`,
    `aceptados`, `capas`) y devuelve el recibo. `progreso(etapa, de, texto)`: una llamada por etapa (validar, laminar,
    mirar, recibo). `reloj`: el de la puerta (hora con zona). PeticionMal, SinLaminador, SinCadquery, LaminadoPasajero,
    ErrorInterno y KeyboardInterrupt salen sin recibo (con KeyboardInterrupt, Bambu Studio ya parado y sin nada a medias
    en `salida`)."""
    avisa = progreso or (lambda etapa, de, texto: None)
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    estado = {"pet": None, "slicing": None, "lam": None, "res": None, "summary": None, "bed": None, "stl": None,
              "meshes": None, "print_settings": None,
              "roots": sorted({str(r) for c in (Path(carpeta_base), salida) for r in (c, c.resolve())}, key=len,
                               reverse=True)}
    avisa(1, ETAPAS, "checking the request")
    try:
        try:
            estado["pet"] = pet = peticion.leer(trabajo, Path(carpeta_base))
            _validar_reglas_y_aceptados(pet)
            _mallas_de_step(pet, salida, estado)
            avisa(2, ETAPAS, "slicing with Bambu Studio")
            _laminar(pet, salida, appimage, tiempo_max_laminado, estado)
            avisa(3, ETAPAS, "checking the G-code")
            _mirar(pet, salida, estado, reloj, procesos)
        except Parada as p:
            avisa(4, ETAPAS, "writing the receipt")
            return _recibo(trabajo, {p.codigo: p.valores}, False, estado)
        aplican, completo = _codigos(estado)
        avisa(4, ETAPAS, "writing the receipt")
        return _recibo(trabajo, aplican, completo, estado)
    except KeyboardInterrupt:
        _borrar_a_medias(salida)
        raise


# ------------------------------------------------------------------------------------------------------------------
# Antes de laminar
# ------------------------------------------------------------------------------------------------------------------
def _validar_reglas_y_aceptados(pet):
    """Reglas (cargar + las reglas efectivas, que comprueban la coherencia sin necesitar el G-code) y aceptados."""
    if pet.reglas is not None:
        try:
            PR.cargar(pet.reglas.camino, pet.reglas.ruta)
            PR.efectivas({}, pet.reglas.camino, None, mostrar=pet.reglas.ruta)
        except PR.ProcesoRoto as e:
            raise Parada("invalid_rules", reason=str(e)) from e
    if pet.aceptados is not None:
        try:
            PU.leer_aceptados(pet.aceptados.camino, pet.aceptados.ruta)
        except PU.Error as e:
            raise Parada("invalid_accepted", reason=str(e)) from e


def _mallas_de_step(pet, salida: Path, estado: dict):
    """estado["stl"]: la malla de cada pieza, en su orden (la del STL tal cual; la de un STEP, sacada aquí con el código
    y las constantes de medir en output/mesh/<su ruta con .stl>, o <su ruta>.stl si dos dan el mismo nombre) y
    estado["meshes"]: lo que va a datos.mallas por cada STEP. Un STEP que no es un sólido cerrado: invalid_solid."""
    estado["stl"] = [p.camino for p in pet.piezas]
    pasos = [(i, p) for i, p in enumerate(pet.piezas) if Path(p.ruta).suffix.lower() in peticion.EXTENSIONES_STEP]
    if not pasos:
        return
    S = _solido()
    estado["meshes"], usadas = [], set()
    for i, p in pasos:
        rel = Path(p.ruta).with_suffix(".stl")
        if rel in usadas:
            rel = Path(p.ruta + ".stl")
        usadas.add(rel)
        destino = salida / MALLA / rel
        S.exportar_stl(_solido_de(S, p), destino, MR.TOLERANCIA_MALLA, MR.ANGULAR_MALLA)
        estado["stl"][i] = destino
        estado["meshes"].append({"part": p.ruta, "path": f"{SALIDA}/{MALLA}/{rel.as_posix()}",
                                 "sha256": sha256(destino)[0],
                                 "triangles": S.resumen_malla(S.leer_stl(destino, destino.name))["triangles"],
                                 "tolerance_mm": MR.TOLERANCIA_MALLA})


def _solido_de(S, p):
    """El único sólido cerrado del STEP de la pieza `p`, o Parada("invalid_solid") con lo que le pasa (los paros
    de medir: unreadable_solid, several_solids y solid_not_closed, con su motivo)."""
    with open(p.camino, "rb") as f:
        cabeza = f.read(64).lstrip(b"\xef\xbb\xbf \t\r\n")
    try:
        if not cabeza.startswith(CABECERA_STEP):
            raise Parada("unreadable_solid", reason="it does not start with the “ISO-10303-21” header of a STEP file")
        return S.un_solido(S.leer_step(p.camino))
    except Parada as e:
        motivo = f"it has {e.valores['n']} solids" if e.codigo == "several_solids" else e.valores["reason"]
        raise Parada("invalid_solid", path=p.ruta, reason=motivo) from e


# ------------------------------------------------------------------------------------------------------------------
# Laminar
# ------------------------------------------------------------------------------------------------------------------
def _rel(ruta, salida: Path) -> str:
    """La ruta de un fichero de detalle como va en el recibo: relativa a context.detail_path (la carpeta del
    trabajo, encima de `salida`), con el prefijo output/."""
    return f"{SALIDA}/{PU.comun.mostrar(ruta, salida)}"


def _cama(pet) -> dict | None:
    """Cama del proyecto con los cambios (volumen_util), o None si no se lee."""
    try:
        return volumen_util(aplicar_cambios(ajustes_proyecto(pet.proyecto.camino), pet.cambios)[0])
    except (ErrorLaminado, KeyError, ValueError, TypeError, IndexError):
        return None


def _laminar(pet, salida: Path, appimage, tiempo_max: float, estado: dict):
    carpeta = salida / LAMINADO
    destino = carpeta / "sliced.3mf"
    limpiar_restos(carpeta)          # lo que dejó un trabajador anterior muerto con SIGKILL en esta misma salida
    try:
        d = laminar_proyecto(pet.proyecto.camino, destino, carpeta, pet.cambios, estado["stl"],
                             appimage=appimage, tiempo_max=tiempo_max, fijas=CLAVES_DE_MAQUINA)
    except LaminadorNoDisponible as e:
        for f in carpeta.glob("*__input.3mf"):
            f.unlink()
        raise SinLaminador(str(e)) from e
    except LE.LaminadorCaido as e:
        for f in carpeta.glob("*__input.3mf"):
            f.unlink()
        raise LaminadoPasajero(_sin_rutas(str(e), estado["roots"])) from e
    except ErrorLaminado as e:
        for f in carpeta.glob("*__input.3mf"):
            f.unlink()
        log = getattr(e, "log", None)
        estado["slicing"] = {"error": type(e).__name__, "reason": str(e),
                              **({"log": _rel(log, salida)} if log else {})}
        raise _parada_del_laminado(e, pet, log, estado) from e
    if d["input"] != d["project"]:
        (carpeta / d["input"]).unlink(missing_ok=True)          # copia de trabajo del proyecto: voluminosa
        d["input"] += " (deleted)"
    d.update({k: f"{SALIDA}/{LAMINADO}/{d[k]}" for k in ("3mf", "log", "input")})
    d.update(project=pet.proyecto.ruta, parts=[p.ruta for p in pet.piezas],
             result=f"{SALIDA}/{LAMINADO}/result.json")
    escribir_atomico(carpeta / "result.json", json.dumps(d, indent=1, ensure_ascii=False, default=str))
    estado["lam"], estado["slicing"], estado["bed"] = d, recibo.laminado_para_datos(d), _cama(pet)
    estado["lam3mf"] = destino
    estado["print_settings"] = _impresion(*_ajustes_de(destino))


def _ajustes_de(lam3mf: Path) -> tuple:
    """(ajustes que se aplicaron a la pieza, {"fuentes", "dudosas"}): la cabecera del G-code del 3MF laminado con lo que
    su objeto y su placa ponen por encima (gcode_fino.lectura.ajustes_de_la_pieza). ({}, None) si no se lee:
    datos.impresion sale con todo a null y lo dice en `faltan`."""
    try:
        lam = leer_laminado(lam3mf)
        return ajustes_de_la_pieza(cabecera(lam["gcode"]), lam["model_settings"])
    except (NoEvaluable, OSError, KeyError, ValueError):
        return {}, None


def _parada_del_laminado(e: ErrorLaminado, pet, log, estado: dict) -> Parada:
    if isinstance(e, LE.PiezaNoCabe):
        estado["bed"] = _cama(pet)
        return Parada("part_larger_than_bed")
    if isinstance(e, LE.PiezaNoApoya):
        estado["bed"] = _cama(pet)
        return Parada("part_not_on_bed", reason=str(e).partition("(it is not moved): ")[2] or str(e))
    if isinstance(e, LE.PiezaNoExiste):          # peticion.leer ya miró que estén: la copia desapareció después
        raise ErrorInterno(f"a part disappeared from the input folder halfway through the job: {e}") from e
    if isinstance(e, LE.FormatoNoAdmitido):
        return Parada("unsupported_format", path=_pieza_ilegible(pet, estado["stl"]) or str(e))
    if isinstance(e, LE.ProyectoNoAdmitido):
        return Parada("unsupported_project", reason=str(e))
    if isinstance(e, LE.ProyectoInvalido):
        return Parada("invalid_project", reason=str(e))
    if isinstance(e, LE.AjusteDesconocido):
        cfg = ajustes_proyecto(pet.proyecto.camino)
        return Parada("unknown_setting", key=", ".join(k for k in pet.cambios if k not in cfg))
    if isinstance(e, LE.CambioInvalido):
        clave = next((k for k in pet.cambios if str(e).startswith((f"{k}:", f"{k} "))), "")
        return Parada("invalid_override", key=clave, value=_texto(pet.cambios.get(clave)))
    texto = Path(log).read_text(encoding="utf-8", errors="replace") if log and Path(log).is_file() else ""
    m = FUERA_DE_RANGO.search(texto)
    if m and m.group(1) in pet.cambios:
        return Parada("invalid_override", key=m.group(1), value=_texto(pet.cambios[m.group(1)]))
    capas = SIN_CAPAS.search(texto)
    if capas:
        return Parada("no_layers", reason=f"Bambu Studio says “{capas.group(0).strip()}” (it does the same with a "
                                          "part thinner than one layer and with a broken mesh)")
    return Parada("slicing_failed", reason=str(e) + (f" (“{m.group(1)}: {m.group(2) or m.group(3)} out of range” "
                                                       "according to Bambu Studio)" if m else ""))


def _pieza_ilegible(pet, stl: list) -> str | None:
    for p, camino in zip(pet.piezas, stl):
        try:
            leer_malla(camino)
        except LE.FormatoNoAdmitido:
            return p.ruta
    return None


def _texto(v) -> str:
    """El valor pedido como texto, recortado (un valor de 1 MB no cabe en el recibo)."""
    return _corto(v)


# ------------------------------------------------------------------------------------------------------------------
# Mirar
# ------------------------------------------------------------------------------------------------------------------
def _mirar(pet, salida: Path, estado: dict, reloj, procesos: int):
    lam3mf = estado["lam3mf"]
    try:
        res = PU.mirar(lam3mf, estado["stl"], base=salida,
                       aceptados=pet.aceptados.camino if pet.aceptados else None,
                       proceso=pet.reglas.camino if pet.reglas else None, capas=pet.capas, procesos=procesos,
                       reloj=reloj)
    except PU.Error as e:                     # aceptados que se rompen entre la validación y aquí
        raise Parada("invalid_accepted", reason=str(e)) from e
    if res.get("trace"):
        raise ErrorInterno(f"the G-code analysis ended with an unexpected error: {res['message']}\n{res['trace']}")
    PU.guardar(res, salida / PUERTA, base=salida, reloj=reloj)
    estado["res"], estado["summary"] = res, json.loads(PU.resumen_json(res))
    _rutas_con_salida(estado["summary"], salida)


def _rutas_con_salida(r: dict, salida: Path):
    """Todas las rutas de fichero del resumen de la puerta, relativas a context.detail_path (output/…), como las del
    laminado: `recibo`, `proceso`, `input.3mf`, las órdenes de `next_commands` y el fichero de reglas de
    `changed_rules` (C7-R hallazgo 9: algunas quedaban relativas a output/)."""
    viejas = {}
    for k in ("receipt", "process"):
        if isinstance(r.get(k), str):
            # process.json solo se escribe si el análisis llegó a las reglas: sin él, la ruta no se nombra
            existe = (salida / r[k]).is_file()
            viejas[r[k]] = f"{SALIDA}/{r[k]}" if existe else None
            r[k] = viejas[r[k]]
    e = r.get("input") or {}
    if isinstance(e.get("3mf"), str) and (salida / e["3mf"]).is_file():
        e["3mf"] = f"{SALIDA}/{e['3mf']}"
    cambio = {v: n for v, n in viejas.items() if n}
    if cambio:
        patron = re.compile(r"(?<![\w./-])(" + "|".join(re.escape(v) for v in cambio) + r")(?![\w/])")
        r["next_commands"] = [patron.sub(lambda m: cambio[m.group(1)], c) for c in r.get("next_commands") or []]
    if isinstance(r.get("changed_rules"), str) and r.get("process"):
        r["changed_rules"] = re.sub(r"\((" + re.escape(Path(r["process"]).name) + r");",
                                       lambda m: f"({r['process']};", r["changed_rules"])


# ------------------------------------------------------------------------------------------------------------------
# Códigos que aplican
# ------------------------------------------------------------------------------------------------------------------
def _sin_mirar(res: dict) -> list:
    """Comprobaciones que no se miraron enteras, con su motivo (como evaluar() de la puerta)."""
    out = []
    for r in REGLAS:
        c = res["checks"][r]
        if c.get("verdict") == "not_evaluated":
            out.append(f"{r} ({c.get('reason') or 'no reason given'})")
        elif c.get("layers_with_error"):
            out.append(f"{r} ({len(c['layers_with_error'])} layers with an error)")
    sin_min = sum(1 for h in res["checks"]["gaps"].get("findings", [])
                  if (h.get("detail") or {}).get("status") == "open"
                  and "min_gap_width_mm" not in (h.get("detail") or {}))
    if sin_min:
        out.append(f"gaps ({sin_min} open gaps with no minimum width)")
    t = res.get("skins")
    if t is not None and not t.get("checked") and not t.get("partial"):
        out.append(f"covers and infill ({t.get('reason') or 'no reason given'})")
    return out


def _aviso_del_laminador(avisos: list) -> str:
    """«avisos» de los avisos de laminado de Bambu Studio (bambu.AVISO_DE_LAMINADO), o "" si no hay: cada uno con su
    texto entre comillas y qué es, voladizo o parte en el aire (bambu.AVISOS_VOLADIZO) o uno que esta orden no conoce
    (uno nuevo, de otra versión de Bambu Studio, no pasa en silencio). Esta orden no mira voladizos: con uno de ellos
    el recibo no es pasa ni to_review."""
    out = []
    for a in avisos or []:
        m = bambu.AVISO_DE_LAMINADO.search(a)
        if not m:
            continue
        texto = m.group(1).strip()
        out.append(f"“{texto}” (" + ("overhang or region in mid-air without support"
                                     if bambu.AVISOS_VOLADIZO.search(texto)
                                     else "a warning this command does not know") + ")")
    return "; ".join(out)


def _con_aviso(aplican: dict, aviso: str) -> dict:
    """`aplican` con el aviso del laminador en su código, slicer_warning."""
    if aviso:
        aplican["slicer_warning"] = {"warnings": aviso}
    return aplican


def _peor(resumen: dict) -> str:
    p = next((x for x in resumen.get("worst") or [] if x.get("level") == "fails"), None)
    if p is not None:
        return f"{p['check']} in layers {p['layers']}: {p['measurement']}"
    z = (resumen.get("zones") or [None])[0]
    return f"zone {z['id']} in layers {z['layers']}" if z else "see data.gate"


def _sin_gcode(res: dict) -> str:
    """Lo que el CAD pasa de la primera o la última capa del G-code, mirado como capas sin plástico (o "")."""
    c = res["layers"]
    return "".join(f"; the CAD goes on {donde_sin_gcode(s['side'])} (out of {c['total']}): layers "
                   f"{s['layers'][0]}–{s['layers'][1]} (z {_num(s['z'][0])}–{_num(s['z'][1])} mm) are not in the G-code"
                   for s in c.get("without_gcode", []))


def _sin_macizas(m: dict) -> str:
    lado = _LADO[m["side"]]
    return (f"the mesh faces that point {'up' if lado == 'top' else 'down'} ({_num(m['mesh_area_mm2'])} mm²): with "
            f"{m['setting']} it gets no solid layers at the {lado}"
            + ("" if m["lines"] else f" and the G-code has no {lado} surface lines"))


def _cara(c: dict) -> str:
    """La cara sin tapa como va en el mensaje."""
    return (f"the {_LADO[c['side']]} one in layer {c['layer']}, {_num(c['area_mm2'])} mm² with "
            f"{_num(round(c['covered'] * 100))}% plastic")


def _tiempo(s) -> str:
    if s is None:
        return "time —"
    s = int(round(s))
    return f"{s // 3600} h {s % 3600 // 60:02d} min" if s >= 3600 else f"{s // 60} min {s % 60:02d} s"


def _codigos(estado: dict) -> tuple:
    """({código: valores} de todo lo que aplica, completo)."""
    lam, res, resumen = estado["lam"], estado["res"], estado["summary"]
    P = res["gate"]
    aplican: dict = {}
    if lam["settings"]["differences"]:
        aplican["setting_not_applied"] = {"n": len(lam["settings"]["differences"])}
    if lam["settings"]["unexplained"]:
        aplican["unexplained_settings"] = {"n": len(lam["settings"]["unexplained"])}
    aviso = _aviso_del_laminador(lam.get("warnings"))
    if "layers" not in res:                     # el análisis paró antes de mirar ninguna capa
        m = TIPOS_DESCONOCIDOS.search(res["message"])
        if m:
            aplican["unknown_line_type"] = {"type": m.group(1)}
        else:
            aplican["check_not_done"] = {"what": res["message"].removeprefix("Not evaluable: ")}
        return _con_aviso(aplican, aviso), False
    sin_mirar = _sin_mirar(res)
    t = res.get("skins") or {}
    macizas = (t.get("no_solid_layers") or []) if t.get("checked") else []
    sin_mirar += [f"covers of the sloped or curved faces ({_sin_macizas(m)}, but the G-code has {m['lines']} "
                  f"{_LADO[m['side']]} surface segments: there is no way to know whether they close them)"
                  for m in macizas if m["lines"]]
    sin_resolver = (estado.get("print_settings") or {}).get("unresolved") or {}
    if sin_resolver:              # no se sabe qué ajuste se aplicó a la pieza: nunca «pasa»
        sin_mirar.append("settings of the part left unresolved: " + "; ".join(
            f"{estado['print_settings']['keys'][c]} ({m})" for c, m in sin_resolver.items()))
    # con `capas` el recibo es parcial siempre, aunque el rango cubra todo el G-code (lo promete la declaración)
    pidio_capas = estado["pet"].capas is not None
    parcial = pidio_capas or isinstance(res["layers"]["inspected"], list) or bool(res.get("parts_not_inspected"))
    completo = bool(res.get("complete")) and not sin_mirar and not pidio_capas and not aviso
    fallas = P["fails_not_accepted"]["groups"] > 0
    if fallas:
        aplican["failures_in_gcode" if completo else "partial_with_failures"] = {"n_zones": P["n_failing_zones"],
                                                                            "worst": _peor(resumen) + _sin_gcode(res)}
    if t.get("checked") and t["n_faces_without_skin"]:          # medido: decide aunque falte mirar otra cosa
        aplican["missing_skin"] = {"n": t["n_faces_without_skin"], "worst": _cara(t["faces_without_skin"][0])}
    for m in macizas:
        if m["lines"] == 0:          # medido: 0 capas macizas y ninguna línea de superficie donde la malla la pide
            aplican.setdefault("missing_skin", {"n": 1, "worst": _sin_macizas(m)})
    if completo and t.get("checked") and t["n_empty_layers"]:
        aplican["empty_infill"] = {"n": t["n_empty_layers"], "total": t["layers_with_interior"]}
    aire = res.get("parts_in_the_air") or []
    if aire:
        aplican["body_only_on_support"] = {"parts": ", ".join(
            f"the piece “{a['component_part']}” (from z {_num(a['z_min'])} mm)" for a in aire)}
    if P["relaxed_not_accepted"]:
        aplican["relaxed_rule_not_accepted"] = {"rules": ", ".join(P["relaxed_not_accepted"])}
    if sin_mirar:
        aplican["check_not_done"] = {"what": "; ".join(sin_mirar)}
    _con_aviso(aplican, aviso)
    if parcial and not fallas:
        aplican["partial_without_failures"] = {}
    if completo and not fallas:
        n_mirar = sum(f["counting"] for f in P["table"] if f["level"] == "to_review")
        if n_mirar:
            aplican["ready_with_items_to_review"] = {"n": n_mirar}
        else:
            aplican["ready"] = {"layers": lam.get("layers"), "grams": _num(lam.get("total_g")),
                                "time": _tiempo(lam.get("time_s"))}
    return aplican, completo


# ------------------------------------------------------------------------------------------------------------------
# El recibo
# ------------------------------------------------------------------------------------------------------------------
def _alcance(estado: dict, codigo: str) -> dict:
    pet, lam, res = estado["pet"], estado["lam"], estado["res"]
    if lam is None:
        if codigo == "no_layers":
            return {"measured_on": "what the slicer says when slicing the parts with the project: it produced no "
                                    "layers" + _de_step(estado, "was sliced"),
                    "does_not_cover": ["the G-code: the slicer produced no layers",
                                 "why: the slicer does not tell a part thinner than one layer from a broken mesh"]}
        if codigo == "part_not_on_bed":
            return {"measured_on": "the lowest point of the parts against the project's print bed (z = 0), with "
                                    "the parts where its object is; nothing was sliced"
                                    + _de_step(estado, "was checked"),
                    "does_not_cover": ["the G-code: with a part that does not rest on the bed, nothing is sliced"]}
        if codigo == "part_larger_than_bed":
            return {"measured_on": "the bounding box of the parts against the project's print bed, with the parts "
                                    "where its object is; nothing was sliced" + _de_step(estado, "was checked"),
                    "does_not_cover": ["the G-code: with a part outside the bed, nothing is sliced"]}
        return {"measured_on": "nothing: the request was stopped before there was any G-code",
                "does_not_cover": ["the slicing and the G-code: it never got to slicing"]}
    sobre = (f"BambuStudio {lam.get('slicer_version') or '(version not read)'} G-code sliced with the project "
             f"{pet.proyecto.ruta}, against the mesh of {len(pet.piezas)} {'part(s)' if estado['meshes'] else 'STL'} "
             f"({', '.join(p.ruta for p in pet.piezas)})")
    sobre += _de_step(estado)
    if "layers" not in res:
        return {"measured_on": sobre + ": it could not be checked",
                "does_not_cover": ["the six G-code checks: they could not be run", *recibo.NO_CUBRE,
                             *_no_cubre_step(estado)]}
    no_cubre = list(recibo.NO_CUBRE) + _no_cubre_step(estado)
    c = res["layers"]
    fuera_de_capas = c.get("without_gcode_outside_layers", [])

    def sin_gcode(s):
        return f"layers {s['layers'][0]}–{s['layers'][1]} with no G-code (the CAD goes on {donde_sin_gcode(s['side'])})"
    if isinstance(c["inspected"], list):
        m = c["inspected"]
        del_gcode = " of the G-code" if c.get("without_gcode") or fuera_de_capas else ""
        no_cubre.append(f"the layers{del_gcode} outside {m[0]}–{m[-1]} (out of {c['total']}): they were not checked")
    elif pet.capas is not None:
        no_cubre.append(f"the whole part: with `layers` the receipt is partial even if {pet.capas[0]}–{pet.capas[1]} "
                        f"covers the {c['total']} layers of the G-code")
    if pet.capas is not None:
        no_cubre += [f"{sin_gcode(s)}: they were checked, as layers with no beads" for s in c.get("without_gcode", [])]
    if (res.get("skins") or {}).get("partial"):
        no_cubre.append("covers and infill: not checked with `layers`")
    no_cubre += [f"{sin_gcode(s)}: they were not checked (outside `layers`)" for s in fuera_de_capas]
    if res.get("parts_not_inspected"):
        no_cubre.append("pieces not checked: " + ", ".join(map(str, res["parts_not_inspected"])))
    no_cubre += [f"not checked: {s}" for s in _sin_mirar(res)]
    aviso = _aviso_del_laminador(lam.get("warnings"))
    if aviso:
        no_cubre.append(f"what the slicer warns about, {aviso}: this command does not check overhangs or regions in "
                        "mid-air")
    no_cubre += [f"what the CAD extends {'above the last' if f['side'] == 'above' else 'below the first'} layer of "
                 f"the G-code ({_num(f['mm'])} mm, less than half a layer): below the resolution in z, it is not "
                 "checked"
                 for f in res["layers"].get("outside_below_resolution", [])]
    return {"measured_on": sobre, "does_not_cover": no_cubre}


def _de_step(estado: dict, que: str = "was sliced and checked") -> str:
    """Lo que dice `measured_on` de las piezas que llegaron en STEP (o "")."""
    if not estado["meshes"]:
        return ""
    return (f"; for {', '.join(m['part'] for m in estado['meshes'])}, the mesh made from the STEP with OCCT {que} "
            f"(tolerance {_num(MR.TOLERANCIA_MALLA)} mm, angle {_num(MR.ANGULAR_MALLA)} rad), not the solid")


def _no_cubre_step(estado: dict) -> list:
    return (["the part between the mesh and the STEP: what is sliced is the mesh, which is off the solid by up to "
             "the mesh tolerance"] if estado["meshes"] else [])


def _sin_rutas(texto: str, raices: list) -> str:
    """El texto de un error con las carpetas base y de salida quitadas (D-020): un OSError lleva la ruta entera."""
    for r in raices:
        texto = texto.replace(r + "/", "").replace(r, ".")
    return texto


def _recibo(trabajo: dict, aplican: dict, completo: bool, estado: dict) -> dict:
    codigo = ganador(aplican)
    veredicto, _, que = CODIGOS[codigo]
    lam, res = estado["lam"], estado["res"]
    limpia = {k: (_sin_rutas(v, estado["roots"]) if isinstance(v, str) else v) for k, v in aplican[codigo].items()}
    if estado["slicing"] and "error" in estado["slicing"]:
        estado["slicing"]["reason"] = _sin_rutas(estado["slicing"]["reason"], estado["roots"])
    umbrales = recibo.umbrales(res or {}, estado["bed"])
    if estado["meshes"]:
        umbrales.update(MR.umbrales(None, True, None))            # los de la malla de un STEP, los de medir
    if res and (res.get("skins") or {}).get("checked"):
        umbrales.update(recibo.umbrales_tapas())
    umbrales.update(trabajo.get("thresholds") or {})                # los de la petición vuelven tal cual
    return {"format": "talos-receipt/1", "command": trabajo["command"], "command_version": trabajo["command_version"],
            "verdict": veredicto, "code": codigo, "message": mensaje(codigo, limpia),
            **({"what_would_work": que} if que else {}), "complete": completo,
            "tools": recibo.herramientas((lam or {}).get("slicer_version")),
            "thresholds": dict(sorted(umbrales.items())), "scope": _alcance(estado, codigo),
            "data": {"slicing": estado["slicing"], "gate": estado["summary"],
                      **({"meshes": estado["meshes"]} if estado["meshes"] else {}),
                      **({"print_settings": estado["print_settings"]} if estado["print_settings"] else {}),
                      **({"skins": _tapas(res)} if res and "skins" in res else {})}}


def _tapas(res: dict) -> dict:
    """datos.tapas: lo que miró gcode_fino.tapas, sin los segundos."""
    return {k: v for k, v in res["skins"].items() if k != "seconds"}


def _borrar_a_medias(salida: Path):
    """Tras una interrupción: el 3MF que Bambu Studio pudo dejar a medias, la copia de trabajo del proyecto y los
    temporales de las escrituras atómicas."""
    carpeta = salida / LAMINADO
    if not (carpeta / "result.json").exists():
        (carpeta / "sliced.3mf").unlink(missing_ok=True)
    for f in list(carpeta.glob("*__input.3mf")) + list(salida.rglob(".*.tmp")):
        f.unlink(missing_ok=True)
