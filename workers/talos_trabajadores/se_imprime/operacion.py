"""La operación «se_imprime»: lo que recibe el trabajador (`talos-trabajo/1`) → su recibo (`talos-recibo/1` sin
`id_trabajo`, `contexto` ni `entradas`, que pone el núcleo). No sabe quién la llamó y no escribe fuera de `salida`:
deja en salida/malla/ la malla de cada pieza que llegó en STEP, en salida/laminado/ el 3MF laminado, su registro y
resultado.json, y en salida/puerta/ el recibo completo de la puerta (gcode_fino.json) y proceso.json. Ninguna ruta del
equipo en el recibo.

Orden de las comprobaciones (la primera que para, para; los rechazos no concurren):
1. Forma de la petición (peticion.leer): PeticionMal, sin recibo; también una entrada cuya copia falta en la carpeta
   de entradas (fallo interno: por el núcleo no pasa, lo corta antes con `entrada_ilegible`).
2. Pieza que no es .stl, .step ni .stp: formato_no_admitido. `capas` con desde > hasta: capas_invalidas. Umbrales en
   la petición: reglas_invalidas. Cambio de un tipo que no vale: cambio_invalido.
3. Fichero de reglas (también hueco_min_imprimible > hueco_min): reglas_invalidas. Fichero de aceptados:
   aceptados_invalido.
3b. Cada pieza en STEP se lee y se pasa a malla en salida/malla/<su ruta>.stl con el código y las constantes de medir
   (comun.solido; cadquery se importa solo aquí): sin la cabecera ISO-10303-21, ilegible, sin un sólido cerrado o con
   varios, solido_no_valido. Sin cadquery: SinCadquery, sin recibo. Desde aquí, esa malla hace de la pieza: todo lo
   que sigue la mira a ella.
4. Laminado (laminado.laminar_proyecto), todo antes de lanzar Bambu Studio: proyecto_invalido · proyecto_no_admitido ·
   ajuste_desconocido · cambio_invalido · formato_no_admitido (STL ilegible) · pieza_no_cabe (falla) · pieza_no_apoya
   (falla: el punto más bajo de las piezas no está en z = 0, PiezaNoApoya). Sin laminador, o uno que no arranca
   (código 126 o 127, carpeta de trabajo que su AppImage no aguanta): SinLaminador, sin recibo (es la instalación, no
   la petición: el núcleo lo cierra como «caida» y se puede reintentar). Bambu Studio muerto por una señal o sin sitio
   en disco: LaminadoPasajero, sin recibo (lo mismo). Bambu Studio que no termina: cambio_invalido si dice que un
   valor pedido en `cambios` está fuera de su rango, sin_capas (falla) si dice que no sacó ninguna capa, y si no
   laminado_fallido.
5. La puerta sobre el G-code (puerta.mirar). Después, todos los códigos que aplican (los del laminado y los de la
   puerta) se juntan y gana uno: codigos.PRECEDENCIA. Un aviso de laminado de Bambu Studio (voladizos o partes en el
   aire sin soporte, o uno que esta orden no conoce) aplica aviso_del_laminador: nunca pasa ni a_mirar. La balsa y las
   capas de solo soporte no se comparan con el CAD (gcode_fino.lectura.capas_de_pieza). Tapas y relleno se miran en
   el G-code (gcode_fino.tapas, sin `capas`): una cara sin capa maciza aplica falta_tapa (también con el recibo
   incompleto: es un «no se imprime» medido); una pieza entera vacía por dentro, relleno_vacio.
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
LAMINADO = "laminado"                  # subcarpetas de `salida`
PUERTA = "puerta"
MALLA = "malla"
_LADO = {"arriba": "top", "abajo": "bottom"}      # the `lado` of a cover, in words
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
    «caida», que se puede reintentar; `laminado_fallido` queda para lo que Bambu Studio rechaza con su código)."""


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
    estado = {"pet": None, "laminado": None, "lam": None, "res": None, "resumen": None, "cama": None, "stl": None,
              "mallas": None, "impresion": None,
              "raices": sorted({str(r) for c in (Path(carpeta_base), salida) for r in (c, c.resolve())}, key=len,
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
            raise Parada("reglas_invalidas", motivo=str(e)) from e
    if pet.aceptados is not None:
        try:
            PU.leer_aceptados(pet.aceptados.camino, pet.aceptados.ruta)
        except PU.Error as e:
            raise Parada("aceptados_invalido", motivo=str(e)) from e


def _mallas_de_step(pet, salida: Path, estado: dict):
    """estado["stl"]: la malla de cada pieza, en su orden (la del STL tal cual; la de un STEP, sacada aquí con el código
    y las constantes de medir en salida/malla/<su ruta con .stl>, o <su ruta>.stl si dos dan el mismo nombre) y
    estado["mallas"]: lo que va a datos.mallas por cada STEP. Un STEP que no es un sólido cerrado: solido_no_valido."""
    estado["stl"] = [p.camino for p in pet.piezas]
    pasos = [(i, p) for i, p in enumerate(pet.piezas) if Path(p.ruta).suffix.lower() in peticion.EXTENSIONES_STEP]
    if not pasos:
        return
    S = _solido()
    estado["mallas"], usadas = [], set()
    for i, p in pasos:
        rel = Path(p.ruta).with_suffix(".stl")
        if rel in usadas:
            rel = Path(p.ruta + ".stl")
        usadas.add(rel)
        destino = salida / MALLA / rel
        S.exportar_stl(_solido_de(S, p), destino, MR.TOLERANCIA_MALLA, MR.ANGULAR_MALLA)
        estado["stl"][i] = destino
        estado["mallas"].append({"pieza": p.ruta, "ruta": f"{SALIDA}/{MALLA}/{rel.as_posix()}",
                                 "sha256": sha256(destino)[0],
                                 "triangulos": S.resumen_malla(S.leer_stl(destino, destino.name))["triangulos"],
                                 "tolerancia_mm": MR.TOLERANCIA_MALLA})


def _solido_de(S, p):
    """El único sólido cerrado del STEP de la pieza `p`, o Parada("solido_no_valido") con lo que le pasa (los paros
    de medir: solido_ilegible, varios_solidos y solido_no_cerrado, con su motivo)."""
    with open(p.camino, "rb") as f:
        cabeza = f.read(64).lstrip(b"\xef\xbb\xbf \t\r\n")
    try:
        if not cabeza.startswith(CABECERA_STEP):
            raise Parada("solido_ilegible", motivo="it does not start with the “ISO-10303-21” header of a STEP file")
        return S.un_solido(S.leer_step(p.camino))
    except Parada as e:
        motivo = f"it has {e.valores['n']} solids" if e.codigo == "varios_solidos" else e.valores["motivo"]
        raise Parada("solido_no_valido", ruta=p.ruta, motivo=motivo) from e


# ------------------------------------------------------------------------------------------------------------------
# Laminar
# ------------------------------------------------------------------------------------------------------------------
def _rel(ruta, salida: Path) -> str:
    """La ruta de un fichero de detalle como va en el recibo: relativa a contexto.ruta_detalle (la carpeta del
    trabajo, encima de `salida`), con el prefijo salida/."""
    return f"{SALIDA}/{PU.comun.mostrar(ruta, salida)}"


def _cama(pet) -> dict | None:
    """Cama del proyecto con los cambios (volumen_util), o None si no se lee."""
    try:
        return volumen_util(aplicar_cambios(ajustes_proyecto(pet.proyecto.camino), pet.cambios)[0])
    except (ErrorLaminado, KeyError, ValueError, TypeError, IndexError):
        return None


def _laminar(pet, salida: Path, appimage, tiempo_max: float, estado: dict):
    carpeta = salida / LAMINADO
    destino = carpeta / "laminado.3mf"
    limpiar_restos(carpeta)          # lo que dejó un trabajador anterior muerto con SIGKILL en esta misma salida
    try:
        d = laminar_proyecto(pet.proyecto.camino, destino, carpeta, pet.cambios, estado["stl"],
                             appimage=appimage, tiempo_max=tiempo_max, fijas=CLAVES_DE_MAQUINA)
    except LaminadorNoDisponible as e:
        for f in carpeta.glob("*__entrada.3mf"):
            f.unlink()
        raise SinLaminador(str(e)) from e
    except LE.LaminadorCaido as e:
        for f in carpeta.glob("*__entrada.3mf"):
            f.unlink()
        raise LaminadoPasajero(_sin_rutas(str(e), estado["raices"])) from e
    except ErrorLaminado as e:
        for f in carpeta.glob("*__entrada.3mf"):
            f.unlink()
        log = getattr(e, "log", None)
        estado["laminado"] = {"error": type(e).__name__, "motivo": str(e),
                              **({"log": _rel(log, salida)} if log else {})}
        raise _parada_del_laminado(e, pet, log, estado) from e
    if d["entrada"] != d["proyecto"]:
        (carpeta / d["entrada"]).unlink(missing_ok=True)          # copia de trabajo del proyecto: voluminosa
        d["entrada"] += " (deleted)"
    d.update({k: f"{SALIDA}/{LAMINADO}/{d[k]}" for k in ("3mf", "log", "entrada")})
    d.update(proyecto=pet.proyecto.ruta, piezas=[p.ruta for p in pet.piezas],
             resultado=f"{SALIDA}/{LAMINADO}/resultado.json")
    escribir_atomico(carpeta / "resultado.json", json.dumps(d, indent=1, ensure_ascii=False, default=str))
    estado["lam"], estado["laminado"], estado["cama"] = d, recibo.laminado_para_datos(d), _cama(pet)
    estado["lam3mf"] = destino
    estado["impresion"] = _impresion(*_ajustes_de(destino))


def _ajustes_de(lam3mf: Path) -> tuple:
    """(ajustes que se aplicaron a la pieza, {"fuentes", "dudosas"}): la cabecera del G-code del 3MF laminado con lo que
    su objeto y su placa ponen por encima (gcode_fino.lectura.ajustes_de_la_pieza). ({}, None) si no se lee:
    datos.impresion sale con todo a null y lo dice en `faltan`."""
    try:
        lam = leer_laminado(lam3mf)
        return ajustes_de_la_pieza(cabecera(lam["gcode"]), lam["ajustes_modelo"])
    except (NoEvaluable, OSError, KeyError, ValueError):
        return {}, None


def _parada_del_laminado(e: ErrorLaminado, pet, log, estado: dict) -> Parada:
    if isinstance(e, LE.PiezaNoCabe):
        estado["cama"] = _cama(pet)
        return Parada("pieza_no_cabe")
    if isinstance(e, LE.PiezaNoApoya):
        estado["cama"] = _cama(pet)
        return Parada("pieza_no_apoya", motivo=str(e).partition("(it is not moved): ")[2] or str(e))
    if isinstance(e, LE.PiezaNoExiste):          # peticion.leer ya miró que estén: la copia desapareció después
        raise ErrorInterno(f"a part disappeared from the input folder halfway through the job: {e}") from e
    if isinstance(e, LE.FormatoNoAdmitido):
        return Parada("formato_no_admitido", ruta=_pieza_ilegible(pet, estado["stl"]) or str(e))
    if isinstance(e, LE.ProyectoNoAdmitido):
        return Parada("proyecto_no_admitido", motivo=str(e))
    if isinstance(e, LE.ProyectoInvalido):
        return Parada("proyecto_invalido", motivo=str(e))
    if isinstance(e, LE.AjusteDesconocido):
        cfg = ajustes_proyecto(pet.proyecto.camino)
        return Parada("ajuste_desconocido", clave=", ".join(k for k in pet.cambios if k not in cfg))
    if isinstance(e, LE.CambioInvalido):
        clave = next((k for k in pet.cambios if str(e).startswith((f"{k}:", f"{k} "))), "")
        return Parada("cambio_invalido", clave=clave, valor=_texto(pet.cambios.get(clave)))
    texto = Path(log).read_text(encoding="utf-8", errors="replace") if log and Path(log).is_file() else ""
    m = FUERA_DE_RANGO.search(texto)
    if m and m.group(1) in pet.cambios:
        return Parada("cambio_invalido", clave=m.group(1), valor=_texto(pet.cambios[m.group(1)]))
    capas = SIN_CAPAS.search(texto)
    if capas:
        return Parada("sin_capas", motivo=f"Bambu Studio says “{capas.group(0).strip()}” (it does the same with a "
                                          "part thinner than one layer and with a broken mesh)")
    return Parada("laminado_fallido", motivo=str(e) + (f" (“{m.group(1)}: {m.group(2) or m.group(3)} out of range” "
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
        raise Parada("aceptados_invalido", motivo=str(e)) from e
    if res.get("traza"):
        raise ErrorInterno(f"the G-code analysis ended with an unexpected error: {res['mensaje']}\n{res['traza']}")
    PU.guardar(res, salida / PUERTA, base=salida, reloj=reloj)
    estado["res"], estado["resumen"] = res, json.loads(PU.resumen_json(res))
    _rutas_con_salida(estado["resumen"], salida)


def _rutas_con_salida(r: dict, salida: Path):
    """Todas las rutas de fichero del resumen de la puerta, relativas a contexto.ruta_detalle (salida/…), como las del
    laminado: `recibo`, `proceso`, `entrada.3mf`, las órdenes de `seguir` y el fichero de reglas de
    `reglas_cambiadas` (C7-R hallazgo 9: algunas quedaban relativas a salida/)."""
    viejas = {}
    for k in ("recibo", "proceso"):
        if isinstance(r.get(k), str):
            # proceso.json solo se escribe si el análisis llegó a las reglas: sin él, la ruta no se nombra
            existe = (salida / r[k]).is_file()
            viejas[r[k]] = f"{SALIDA}/{r[k]}" if existe else None
            r[k] = viejas[r[k]]
    e = r.get("entrada") or {}
    if isinstance(e.get("3mf"), str) and (salida / e["3mf"]).is_file():
        e["3mf"] = f"{SALIDA}/{e['3mf']}"
    cambio = {v: n for v, n in viejas.items() if n}
    if cambio:
        patron = re.compile(r"(?<![\w./-])(" + "|".join(re.escape(v) for v in cambio) + r")(?![\w/])")
        r["seguir"] = [patron.sub(lambda m: cambio[m.group(1)], c) for c in r.get("seguir") or []]
    if isinstance(r.get("reglas_cambiadas"), str) and r.get("proceso"):
        r["reglas_cambiadas"] = re.sub(r"\((" + re.escape(Path(r["proceso"]).name) + r");",
                                       lambda m: f"({r['proceso']};", r["reglas_cambiadas"])


# ------------------------------------------------------------------------------------------------------------------
# Códigos que aplican
# ------------------------------------------------------------------------------------------------------------------
def _sin_mirar(res: dict) -> list:
    """Comprobaciones que no se miraron enteras, con su motivo (como evaluar() de la puerta)."""
    out = []
    for r in REGLAS:
        c = res["comprobaciones"][r]
        if c.get("veredicto") == "no_evaluado":
            out.append(f"{r} ({c.get('motivo') or 'no reason given'})")
        elif c.get("capas_con_error"):
            out.append(f"{r} ({len(c['capas_con_error'])} layers with an error)")
    sin_min = sum(1 for h in res["comprobaciones"]["huecos"].get("hallazgos", [])
                  if (h.get("detalle") or {}).get("estado") == "abierto"
                  and "ancho_hueco_min_mm" not in (h.get("detalle") or {}))
    if sin_min:
        out.append(f"huecos ({sin_min} open gaps with no minimum width)")
    t = res.get("tapas")
    if t is not None and not t.get("mirado") and not t.get("parcial"):
        out.append(f"covers and infill ({t.get('motivo') or 'no reason given'})")
    return out


def _aviso_del_laminador(avisos: list) -> str:
    """«avisos» de los avisos de laminado de Bambu Studio (bambu.AVISO_DE_LAMINADO), o "" si no hay: cada uno con su
    texto entre comillas y qué es, voladizo o parte en el aire (bambu.AVISOS_VOLADIZO) o uno que esta orden no conoce
    (uno nuevo, de otra versión de Bambu Studio, no pasa en silencio). Esta orden no mira voladizos: con uno de ellos
    el recibo no es pasa ni a_mirar."""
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
    """`aplican` con el aviso del laminador en su código, aviso_del_laminador."""
    if aviso:
        aplican["aviso_del_laminador"] = {"avisos": aviso}
    return aplican


def _peor(resumen: dict) -> str:
    p = next((x for x in resumen.get("peores") or [] if x.get("nivel") == "falla"), None)
    if p is not None:
        return f"{p['comprobacion']} in layers {p['capas']}: {p['medida']}"
    z = (resumen.get("zonas") or [None])[0]
    return f"zone {z['id']} in layers {z['capas']}" if z else "see datos.puerta"


def _sin_gcode(res: dict) -> str:
    """Lo que el CAD pasa de la primera o la última capa del G-code, mirado como capas sin plástico (o "")."""
    c = res["capas"]
    return "".join(f"; the CAD goes on {donde_sin_gcode(s['lado'])} (out of {c['total']}): layers "
                   f"{s['capas'][0]}–{s['capas'][1]} (z {_num(s['z'][0])}–{_num(s['z'][1])} mm) are not in the G-code"
                   for s in c.get("sin_gcode", []))


def _sin_macizas(m: dict) -> str:
    lado = _LADO[m["lado"]]
    return (f"the mesh faces that point {'up' if lado == 'top' else 'down'} ({_num(m['area_malla_mm2'])} mm²): with "
            f"{m['ajuste']} it gets no solid layers at the {lado}"
            + ("" if m["lineas"] else f" and the G-code has no {lado} surface lines"))


def _cara(c: dict) -> str:
    """La cara sin tapa como va en el mensaje."""
    return (f"the {_LADO[c['lado']]} one in layer {c['capa']}, {_num(c['area_mm2'])} mm² with "
            f"{_num(round(c['cubierta'] * 100))}% plastic")


def _tiempo(s) -> str:
    if s is None:
        return "time —"
    s = int(round(s))
    return f"{s // 3600} h {s % 3600 // 60:02d} min" if s >= 3600 else f"{s // 60} min {s % 60:02d} s"


def _codigos(estado: dict) -> tuple:
    """({código: valores} de todo lo que aplica, completo)."""
    lam, res, resumen = estado["lam"], estado["res"], estado["resumen"]
    P = res["puerta"]
    aplican: dict = {}
    if lam["ajustes"]["diferencias"]:
        aplican["ajuste_no_llego"] = {"n": len(lam["ajustes"]["diferencias"])}
    if lam["ajustes"]["sin_causa"]:
        aplican["ajustes_sin_causa"] = {"n": len(lam["ajustes"]["sin_causa"])}
    aviso = _aviso_del_laminador(lam.get("avisos"))
    if "capas" not in res:                     # el análisis paró antes de mirar ninguna capa
        m = TIPOS_DESCONOCIDOS.search(res["mensaje"])
        if m:
            aplican["tipo_de_linea_desconocido"] = {"tipo": m.group(1)}
        else:
            aplican["comprobacion_sin_mirar"] = {"que": res["mensaje"].removeprefix("Not evaluable: ")}
        return _con_aviso(aplican, aviso), False
    sin_mirar = _sin_mirar(res)
    t = res.get("tapas") or {}
    macizas = (t.get("sin_capas_macizas") or []) if t.get("mirado") else []
    sin_mirar += [f"covers of the sloped or curved faces ({_sin_macizas(m)}, but the G-code has {m['lineas']} "
                  f"{_LADO[m['lado']]} surface segments: there is no way to know whether they close them)"
                  for m in macizas if m["lineas"]]
    sin_resolver = (estado.get("impresion") or {}).get("sin_resolver") or {}
    if sin_resolver:              # no se sabe qué ajuste se aplicó a la pieza: nunca «pasa»
        sin_mirar.append("settings of the part left unresolved: " + "; ".join(
            f"{estado['impresion']['claves'][c]} ({m})" for c, m in sin_resolver.items()))
    # con `capas` el recibo es parcial siempre, aunque el rango cubra todo el G-code (lo promete la declaración)
    pidio_capas = estado["pet"].capas is not None
    parcial = pidio_capas or isinstance(res["capas"]["miradas"], list) or bool(res.get("partes_sin_mirar"))
    completo = bool(res.get("completo")) and not sin_mirar and not pidio_capas and not aviso
    fallas = P["falla_sin_aceptar"]["grupos"] > 0
    if fallas:
        aplican["fallas_en_gcode" if completo else "parcial_con_fallas"] = {"n_zonas": P["n_zonas_falla"],
                                                                            "peor": _peor(resumen) + _sin_gcode(res)}
    if t.get("mirado") and t["n_caras_sin_tapa"]:          # medido: decide aunque falte mirar otra cosa
        aplican["falta_tapa"] = {"n": t["n_caras_sin_tapa"], "peor": _cara(t["caras_sin_tapa"][0])}
    for m in macizas:
        if m["lineas"] == 0:          # medido: 0 capas macizas y ninguna línea de superficie donde la malla la pide
            aplican.setdefault("falta_tapa", {"n": 1, "peor": _sin_macizas(m)})
    if completo and t.get("mirado") and t["n_capas_vacias"]:
        aplican["relleno_vacio"] = {"n": t["n_capas_vacias"], "de": t["capas_con_interior"]}
    aire = res.get("partes_en_el_aire") or []
    if aire:
        aplican["parte_sobre_soporte"] = {"partes": ", ".join(
            f"the piece “{a['parte']}” (from z {_num(a['z_min'])} mm)" for a in aire)}
    if P["relajadas_sin_aceptar"]:
        aplican["regla_relajada_sin_aceptar"] = {"reglas": ", ".join(P["relajadas_sin_aceptar"])}
    if sin_mirar:
        aplican["comprobacion_sin_mirar"] = {"que": "; ".join(sin_mirar)}
    _con_aviso(aplican, aviso)
    if parcial and not fallas:
        aplican["parcial_sin_fallas"] = {}
    if completo and not fallas:
        n_mirar = sum(f["cuentan"] for f in P["tabla"] if f["nivel"] == "a_mirar")
        if n_mirar:
            aplican["listo_con_a_mirar"] = {"n": n_mirar}
        else:
            aplican["listo"] = {"capas": lam.get("capas"), "gramos": _num(lam.get("gramos_total")),
                                "tiempo": _tiempo(lam.get("tiempo_s"))}
    return aplican, completo


# ------------------------------------------------------------------------------------------------------------------
# El recibo
# ------------------------------------------------------------------------------------------------------------------
def _alcance(estado: dict, codigo: str) -> dict:
    pet, lam, res = estado["pet"], estado["lam"], estado["res"]
    if lam is None:
        if codigo == "sin_capas":
            return {"medido_sobre": "what the slicer says when slicing the parts with the project: it produced no "
                                    "layers" + _de_step(estado, "was sliced"),
                    "no_cubre": ["the G-code: the slicer produced no layers",
                                 "why: the slicer does not tell a part thinner than one layer from a broken mesh"]}
        if codigo == "pieza_no_apoya":
            return {"medido_sobre": "the lowest point of the parts against the project's print bed (z = 0), with "
                                    "the parts where its object is; nothing was sliced"
                                    + _de_step(estado, "was checked"),
                    "no_cubre": ["the G-code: with a part that does not rest on the bed, nothing is sliced"]}
        if codigo == "pieza_no_cabe":
            return {"medido_sobre": "the bounding box of the parts against the project's print bed, with the parts "
                                    "where its object is; nothing was sliced" + _de_step(estado, "was checked"),
                    "no_cubre": ["the G-code: with a part outside the bed, nothing is sliced"]}
        return {"medido_sobre": "nothing: the request was stopped before there was any G-code",
                "no_cubre": ["the slicing and the G-code: it never got to slicing"]}
    sobre = (f"BambuStudio {lam.get('version_laminador') or '(version not read)'} G-code sliced with the project "
             f"{pet.proyecto.ruta}, against the mesh of {len(pet.piezas)} {'part(s)' if estado['mallas'] else 'STL'} "
             f"({', '.join(p.ruta for p in pet.piezas)})")
    sobre += _de_step(estado)
    if "capas" not in res:
        return {"medido_sobre": sobre + ": it could not be checked",
                "no_cubre": ["the six G-code checks: they could not be run", *recibo.NO_CUBRE,
                             *_no_cubre_step(estado)]}
    no_cubre = list(recibo.NO_CUBRE) + _no_cubre_step(estado)
    c = res["capas"]
    fuera_de_capas = c.get("sin_gcode_fuera_de_capas", [])

    def sin_gcode(s):
        return f"layers {s['capas'][0]}–{s['capas'][1]} with no G-code (the CAD goes on {donde_sin_gcode(s['lado'])})"
    if isinstance(c["miradas"], list):
        m = c["miradas"]
        del_gcode = " of the G-code" if c.get("sin_gcode") or fuera_de_capas else ""
        no_cubre.append(f"the layers{del_gcode} outside {m[0]}–{m[-1]} (out of {c['total']}): they were not checked")
    elif pet.capas is not None:
        no_cubre.append(f"the whole part: with `capas` the receipt is partial even if {pet.capas[0]}–{pet.capas[1]} "
                        f"covers the {c['total']} layers of the G-code")
    if pet.capas is not None:
        no_cubre += [f"{sin_gcode(s)}: they were checked, as layers with no beads" for s in c.get("sin_gcode", [])]
    if (res.get("tapas") or {}).get("parcial"):
        no_cubre.append("covers and infill: not checked with `capas`")
    no_cubre += [f"{sin_gcode(s)}: they were not checked (outside `capas`)" for s in fuera_de_capas]
    if res.get("partes_sin_mirar"):
        no_cubre.append("pieces not checked: " + ", ".join(map(str, res["partes_sin_mirar"])))
    no_cubre += [f"not checked: {s}" for s in _sin_mirar(res)]
    aviso = _aviso_del_laminador(lam.get("avisos"))
    if aviso:
        no_cubre.append(f"what the slicer warns about, {aviso}: this command does not check overhangs or regions in "
                        "mid-air")
    no_cubre += [f"what the CAD extends {'above the last' if f['lado'] == 'encima' else 'below the first'} layer of "
                 f"the G-code ({_num(f['mm'])} mm, less than half a layer): below the resolution in z, it is not "
                 "checked"
                 for f in res["capas"].get("fuera_bajo_resolucion", [])]
    return {"medido_sobre": sobre, "no_cubre": no_cubre}


def _de_step(estado: dict, que: str = "was sliced and checked") -> str:
    """Lo que dice `medido_sobre` de las piezas que llegaron en STEP (o "")."""
    if not estado["mallas"]:
        return ""
    return (f"; for {', '.join(m['pieza'] for m in estado['mallas'])}, the mesh made from the STEP with OCCT {que} "
            f"(tolerance {_num(MR.TOLERANCIA_MALLA)} mm, angle {_num(MR.ANGULAR_MALLA)} rad), not the solid")


def _no_cubre_step(estado: dict) -> list:
    return (["the part between the mesh and the STEP: what is sliced is the mesh, which is off the solid by up to "
             "the mesh tolerance"] if estado["mallas"] else [])


def _sin_rutas(texto: str, raices: list) -> str:
    """El texto de un error con las carpetas base y de salida quitadas (D-020): un OSError lleva la ruta entera."""
    for r in raices:
        texto = texto.replace(r + "/", "").replace(r, ".")
    return texto


def _recibo(trabajo: dict, aplican: dict, completo: bool, estado: dict) -> dict:
    codigo = ganador(aplican)
    veredicto, _, que = CODIGOS[codigo]
    lam, res = estado["lam"], estado["res"]
    limpia = {k: (_sin_rutas(v, estado["raices"]) if isinstance(v, str) else v) for k, v in aplican[codigo].items()}
    if estado["laminado"] and "error" in estado["laminado"]:
        estado["laminado"]["motivo"] = _sin_rutas(estado["laminado"]["motivo"], estado["raices"])
    umbrales = recibo.umbrales(res or {}, estado["cama"])
    if estado["mallas"]:
        umbrales.update(MR.umbrales(None, True, None))            # los de la malla de un STEP, los de medir
    if res and (res.get("tapas") or {}).get("mirado"):
        umbrales.update(recibo.umbrales_tapas())
    umbrales.update(trabajo.get("umbrales") or {})                # los de la petición vuelven tal cual
    return {"formato": "talos-recibo/1", "orden": trabajo["orden"], "version_orden": trabajo["version_orden"],
            "veredicto": veredicto, "codigo": codigo, "mensaje": mensaje(codigo, limpia),
            **({"que_si_funcionaria": que} if que else {}), "completo": completo,
            "herramientas": recibo.herramientas((lam or {}).get("version_laminador")),
            "umbrales": dict(sorted(umbrales.items())), "alcance": _alcance(estado, codigo),
            "datos": {"laminado": estado["laminado"], "puerta": estado["resumen"],
                      **({"mallas": estado["mallas"]} if estado["mallas"] else {}),
                      **({"impresion": estado["impresion"]} if estado["impresion"] else {}),
                      **({"tapas": _tapas(res)} if res and "tapas" in res else {})}}


def _tapas(res: dict) -> dict:
    """datos.tapas: lo que miró gcode_fino.tapas, sin los segundos."""
    return {k: v for k, v in res["tapas"].items() if k != "segundos"}


def _borrar_a_medias(salida: Path):
    """Tras una interrupción: el 3MF que Bambu Studio pudo dejar a medias, la copia de trabajo del proyecto y los
    temporales de las escrituras atómicas."""
    carpeta = salida / LAMINADO
    if not (carpeta / "resultado.json").exists():
        (carpeta / "laminado.3mf").unlink(missing_ok=True)
    for f in list(carpeta.glob("*__entrada.3mf")) + list(salida.rglob(".*.tmp")):
        f.unlink(missing_ok=True)
