"""Orden de terminal de la puerta: python -m talos_trabajadores.puerta {mirar,resumen,consultar,aceptar,aceptados,explicar}.

Código de salida de mirar y resumen: 0 = se miró todo, no queda ningún «falla» sin aceptar ni ninguna regla relajada
sin aceptar; 1 = queda alguno; 2 = no se pudo evaluar. Mirado solo en parte (--solo-stl o --capas): 1 si en lo mirado
ya hay alguna falla, 2 si no hay ninguna; nunca 0. Las demás órdenes: 0 hecho, 2 error (una línea con el motivo).
Rutas del recibo, del resumen y de los aceptados: relativas a --base (por defecto, la carpeta actual) si caen dentro;
si no, solo el nombre del fichero. Las rutas guardadas en un recibo se leen relativas a --base."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .aceptados import leer_aceptados
from .comun import CADUCA_SI, NO_EVALUABLE_PARCIAL, ORDEN, REGLAS, TOPE, VERSION, Error, mostrar
from .consulta import QUE, consultar, salida_consulta
from .evaluacion import aceptar, evaluar, mirar
from .explicar import TEMAS, explicar
from .recibo import guardar, leer_recibo
from .resumen import _recorta, resumen_json, resumen_texto

AYUDA_RC = ("Códigos de salida: rc 0 = se miró todo y no queda ningún «falla» ni regla relajada sin aceptar; con "
            "hallazgos a_mirar la 1.ª línea dice «PASA CON n A MIRAR»: a_mirar no bloquea, pero «listo para imprimir» "
            "exige además que alguien los haya leído. rc 1 = queda alguno (ver «Peores» y aceptar con motivo o "
            "arreglar). rc 2 = no se pudo evaluar (análisis no evaluable, capa o comprobación sin mirar, proceso.json "
            "o aceptados rotos, error de disco); mirado solo en parte (--solo-stl o --capas): rc 1 si en lo mirado ya "
            "hay alguna falla (la 1.ª línea dice PARCIAL), rc 2 si no hay ninguna; nunca rc 0 (y las aceptaciones no "
            f"se evalúan). Más: {ORDEN} explicar codigos.")
AYUDA_RC_ORDEN = "Códigos de salida: rc 0 = hecho; rc 2 = error (una línea con el motivo)."
AYUDA_BASE = ("carpeta a la que van relativas las rutas del recibo, del resumen y de los aceptados, y desde la que se "
              "leen las guardadas en un recibo (por defecto, la carpeta actual)")


def _sub(sp, nombre: str, texto: str, rc: str, ejemplo: str):
    return sp.add_parser(nombre, help=texto.split(".")[0], description=texto,
                         epilog=f"{rc}\n\nEjemplo:\n  {ORDEN} {ejemplo}",
                         formatter_class=argparse.RawDescriptionHelpFormatter)


def _rango(t: str) -> tuple:
    a, _, b = t.partition("-")
    a, b = int(a), int(b or a)
    if b < a:
        raise argparse.ArgumentTypeError(f"«{t}»: rango vacío")
    return a, b


def _entero(minimo: int):
    def t(s: str) -> int:
        try:
            v = int(s)
        except ValueError:
            raise argparse.ArgumentTypeError(f"«{s}»: se espera un entero") from None
        if v < minimo:
            raise argparse.ArgumentTypeError(f"«{s}»: tiene que ser ≥ {minimo}")
        return v
    return t


def argumentos(argv=None):
    p = argparse.ArgumentParser(
        prog=ORDEN, formatter_class=argparse.RawDescriptionHelpFormatter,
        description="gcode_fino como puerta de «listo para imprimir»: mira el G-code de un 3MF laminado contra el CAD, "
                    "pone niveles (falla | a_mirar), agrupa, deja el recibo completo a fichero y por pantalla un "
                    "resumen de menos de 8000 caracteres. Un id es G-xx-… (grupo: un rasgo en su sitio y sus capas), "
                    "F-xx-… (familia de grupos iguales) o regla:NOMBRE (regla relajada). Se acepta con «aceptar ID "
                    "--recibo R --motivo …»; la aceptación caduca si cambia la huella (geometría, proceso o ajustes).",
        epilog=f"{AYUDA_RC}\nPor defecto mirar escribe en <carpeta del 3MF>/gcode_fino_<nombre>/ y lee los aceptados "
               f"de <carpeta del 3MF>/<nombre>.aceptados.json. Rutas del recibo y del resumen relativas a --base (por "
               f"defecto, la carpeta actual).\n\nEjemplo:\n  {ORDEN} mirar --3mf "
               f"pieza__laminado.3mf --stl pieza.stl --salida trabajo/pieza\n  {ORDEN} ORDEN --help para cada orden"
               f"\n  {ORDEN} explicar [comprobaciones|reglas|codigos|campos]: qué mira cada comprobación, las reglas "
               "con su valor, por defecto, origen y exigencia, los códigos de salida y qué es cada campo")
    sp = p.add_subparsers(dest="orden", required=True)
    m = _sub(sp, "mirar", "Analiza el 3MF laminado, aplica los aceptados, guarda el recibo y enseña el resumen. "
             "Por defecto escribe en <carpeta del 3MF>/gcode_fino_<nombre del 3MF>/ (gcode_fino.json y proceso.json) "
             "y lee los aceptados de <carpeta del 3MF>/<nombre del 3MF>.aceptados.json.", AYUDA_RC,
             "mirar --3mf pieza__laminado.3mf --stl pieza.stl --salida trabajo/pieza --json")
    m.add_argument("--3mf", dest="tmf", required=True, type=Path, help="3MF laminado (con Metadata/plate_1.gcode)")
    m.add_argument("--stl", action="append", type=Path, default=[], help="CAD de una parte (repetible)")
    m.add_argument("--solo-stl", action="store_true", help="mira solo las partes de los --stl: resultado PARCIAL (rc 1 si en lo mirado ya hay fallas, rc 2 si no; "
                   "nunca rc 0)")
    m.add_argument("--proceso", type=Path, help="proceso.json con las reglas; si una queda menos exigente que la del "
                   "3MF, la puerta da rc 1 hasta «aceptar regla:NOMBRE»")
    m.add_argument("--aceptados", type=Path, help="fichero de aceptados (por defecto <nombre del 3MF>.aceptados.json)")
    m.add_argument("--salida", type=Path, help="carpeta del recibo (por defecto <carpeta del 3MF>/gcode_fino_<nombre>/)")
    m.add_argument("--base", type=Path, help=AYUDA_BASE)
    m.add_argument("--json", action="store_true", help="resumen en JSON (siempre JSON válido, < 8000 caracteres)")
    m.add_argument("--peores", type=_entero(0), default=10, help="familias que enseña el resumen")
    m.add_argument("--capas", type=_rango, help="solo estas capas A-B: resultado PARCIAL (rc 1 si en lo mirado ya hay fallas, rc 2 si no; nunca rc 0)")
    m.add_argument("--procesos", type=_entero(1), default=1, help="procesos en paralelo")
    for o, t, n in (("--umbral-lineas", int, "pared_min_lineas"), ("--hueco-min", float, "hueco_min"),
                    ("--ancho-min", float, "ancho_linea_min"), ("--tolerancia-detalle", float, "tolerancia_detalle"),
                    ("--detalle-min", float, "detalle_min"), ("--largo-pared-min", float, "largo_pared_min"),
                    ("--zona-pared", float, "zona_pared")):
        m.add_argument(o, type=t, help=f"cambia la regla {n}; si la relaja, rc 1 hasta «aceptar regla:{n}»")
    m.add_argument("--relleno-cuenta", action="store_true",
                   help="el relleno de hueco cuenta como cordón: relaja pared_min_lineas (rc 1 hasta aceptarlo)")
    r = _sub(sp, "resumen", "Vuelve a enseñar el resumen de un recibo guardado, con los aceptados de ahora, sin "
             "recalcular.", AYUDA_RC, "resumen trabajo/pieza/gcode_fino.json")
    r.add_argument("recibo", type=Path)
    r.add_argument("--aceptados", type=Path, help="por defecto, el que usó mirar")
    r.add_argument("--base", type=Path, help=AYUDA_BASE)
    r.add_argument("--json", action="store_true")
    r.add_argument("--peores", type=_entero(0), default=10)
    c = _sub(sp, "consultar", "Filtra y pagina un recibo guardado (hallazgos, grupos, familias o zonas), < 8000 caracteres "
             "por página. Un --grupo o --familia que no existe es error.", AYUDA_RC_ORDEN,
             "consultar trabajo/pieza/gcode_fino.json --nivel falla --que familias")
    c.add_argument("recibo", type=Path)
    c.add_argument("--que", choices=QUE, default="hallazgos")
    c.add_argument("--tipo", choices=REGLAS)
    c.add_argument("--capa", type=int)
    c.add_argument("--capas", type=_rango)
    c.add_argument("--nivel", choices=("falla", "a_mirar"))
    c.add_argument("--grupo")
    c.add_argument("--familia")
    c.add_argument("--zona", help="solo lo de esta zona (Z-…); con --que zonas, la zona con sus grupos y familias")
    c.add_argument("--limite", type=_entero(1), default=20, help="filas por página (≥ 1)")
    c.add_argument("--desde", type=_entero(0), default=0, help="primera fila (≥ 0)")
    c.add_argument("--completo", action="store_true", help="hallazgos con todo su detalle (caben menos por página)")
    c.add_argument("--base", type=Path, help=AYUDA_BASE)
    c.add_argument("--json", action="store_true")
    a = _sub(sp, "aceptar", "Acepta con motivo un grupo (G-…), una familia (F-…: solo sus grupos de ahora; uno nuevo "
             "con la misma firma no queda aceptado) o una regla relajada (regla:NOMBRE). Guarda la huella y la peor "
             "medida: caduca si cambia la geometría, el proceso o los ajustes de laminado, y no cubre un grupo que "
             "empeore. Escribe en --aceptados (por defecto, el que usó mirar).", AYUDA_RC_ORDEN,
             "aceptar G-hu-0123456789 --recibo trabajo/pieza/gcode_fino.json --motivo \"ranura decorativa\"")
    a.add_argument("id", help="G-xx-…, F-xx-… o regla:NOMBRE")
    a.add_argument("--recibo", type=Path, required=True)
    a.add_argument("--motivo", required=True, help="obligatorio, no vacío")
    a.add_argument("--aceptados", type=Path)
    a.add_argument("--base", type=Path, help=AYUDA_BASE)
    la = _sub(sp, "aceptados", "Lista los aceptados y, con --recibo, si siguen vigentes.", AYUDA_RC_ORDEN,
              "aceptados --recibo trabajo/pieza/gcode_fino.json")
    la.add_argument("--aceptados", type=Path)
    la.add_argument("--recibo", type=Path)
    la.add_argument("--base", type=Path, help=AYUDA_BASE)
    ex = _sub(sp, "explicar", "Explica la puerta sin mirar nada: comprobaciones (qué mira cada una y con qué método), "
              "reglas (generadas de gcode_fino.proceso: nombre, valor, unidad, por defecto, origen y hacia dónde es más "
              "exigente; con --recibo, el valor de ese recibo), codigos (rc) o campos (qué es cada campo de las "
              "vistas). Cada tema, < 8000 caracteres.", AYUDA_RC_ORDEN, "explicar reglas")
    ex.add_argument("tema", nargs="?", choices=TEMAS)
    ex.add_argument("--recibo", type=Path, help="enseña el valor de cada regla en este recibo")
    ex.add_argument("--base", type=Path, help=AYUDA_BASE)
    return p.parse_args(argv)


def _no_evaluable(texto: str, como_json: bool) -> str:
    linea = f"PUERTA gcode_fino {VERSION}: NO EVALUABLE [rc 2] — {_recorta(texto, 3000)}"
    return json.dumps({"veredicto": linea, "codigo": 2}, ensure_ascii=False) if como_json else linea + "\n"


def _disco(e: OSError, base: Path | None) -> str:
    """Error de disco en una línea llana (sin traza ni rutas del equipo)."""
    que = {13: "sin permiso", 28: "disco lleno", 2: "no existe", 30: "sistema de ficheros de solo lectura",
           122: "cuota de disco llena", 27: "fichero demasiado grande"}.get(e.errno, e.strerror or type(e).__name__)
    return f"no se puede escribir o leer {mostrar(e.filename, base) or ''} ({que})".replace("  ", " ")


def _probar_escritura(d: Path):
    """Antes del análisis (puede tardar minutos): ¿se puede crear la carpeta de salida y escribir en ella?"""
    d.mkdir(parents=True, exist_ok=True)
    t = d / f".prueba_escritura.{os.getpid()}.tmp"
    with open(t, "w") as f:
        f.write("x")
        f.flush()
        os.fsync(f.fileno())
    t.unlink()


def _mirar(a, base: Path) -> int:
    tmf = Path(a.tmf)
    salida = Path(a.salida or tmf.resolve().parent / f"gcode_fino_{tmf.stem}")
    ruta_acept = Path(a.aceptados or tmf.resolve().parent / f"{tmf.stem}.aceptados.json").resolve()
    try:
        _probar_escritura(salida)
    except OSError as e:
        print(_no_evaluable(f"no se puede escribir en la carpeta de salida {mostrar(salida, base)}: {_disco(e, base)}; "
                            "no se ha analizado nada", a.json))
        return 2
    op = {"umbral_lineas": a.umbral_lineas, "hueco_min": a.hueco_min, "ancho_min": a.ancho_min,
          "tolerancia_detalle": a.tolerancia_detalle, "detalle_min": a.detalle_min,
          "largo_pared_min": a.largo_pared_min, "zona_pared": a.zona_pared}
    try:
        res = mirar(tmf, a.stl, aceptados=ruta_acept, base=base, proceso=a.proceso, umbrales_op=op, capas=a.capas,
                    procesos=a.procesos, solo_stl=a.solo_stl, relleno_cuenta=a.relleno_cuenta)
    except Error as e:
        print(_no_evaluable(str(e), a.json))
        return 2
    try:
        guardar(res, salida, base=base)
    except OSError as e:
        print(_no_evaluable(f"el análisis acabó pero no se pudo guardar el recibo en {mostrar(salida, base)}: "
                            f"{_disco(e, base)}", a.json))
        return 2
    print(resumen_json(res, a.peores) if a.json else resumen_texto(res, a.peores))
    return res["puerta"]["codigo"]


def _guardada(res: dict | None, base: Path) -> Path | None:
    """El fichero de aceptados que usó mirar, leído relativo a la base."""
    g = ((res or {}).get("puerta") or {}).get("aceptados_fichero")
    return base / g if g else None


def main(argv=None) -> int:
    try:
        a = argumentos(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    base = a.base or Path.cwd()
    try:
        if a.orden == "mirar":
            return _mirar(a, base)
        if a.orden == "resumen":
            res = leer_recibo(a.recibo, base)
            ruta = a.aceptados or _guardada(res, base)
            try:
                acept = leer_aceptados(ruta, mostrar(ruta, base)) if res.get("huella") else []
            except Error as e:
                print(_no_evaluable(str(e), a.json))
                return 2
            evaluar(res, acept, ruta, base=base)
            print(resumen_json(res, a.peores) if a.json else resumen_texto(res, a.peores))
            return res["puerta"]["codigo"]
        if a.orden == "consultar":
            res = leer_recibo(a.recibo, base)
            q = consultar(res, a.que, tipo=a.tipo, capa=a.capa, capas=a.capas, nivel=a.nivel, grupo=a.grupo,
                          familia=a.familia, zona=a.zona, limite=a.limite, desde=a.desde)
            print(salida_consulta(q, a.que, completo=a.completo, como_json=a.json))
            return 0
        if a.orden == "aceptar":
            print(aceptar(a.recibo, a.id, a.motivo, a.aceptados, base=base))
            return 0
        if a.orden == "explicar":
            print(explicar(a.tema, leer_recibo(a.recibo, base) if a.recibo else None))
            return 0
        if a.orden == "aceptados":
            res = leer_recibo(a.recibo, base) if a.recibo else None
            ruta = a.aceptados or _guardada(res, base)
            if not ruta:
                raise Error("pasa --aceptados FICHERO o --recibo RECIBO")
            nombre = mostrar(ruta, base)
            lst = leer_aceptados(ruta, nombre)
            estado = {}
            if res is not None:
                evaluar(res, lst, ruta, base=base)
                P = res["puerta"]
                estado.update({x["id"]: "vigente" for x in P["aceptados"]})
                estado.update({x["id"]: "caducado por cambio de " + " y ".join(x["por"]) + " — " +
                               "; ".join(x.get("detalle") or []) for x in P["caducados"]})
                estado.update({x["id"]: NO_EVALUABLE_PARCIAL + ": no cuenta" for x in P.get("no_evaluados") or []})
                estado.update({i: "sin hallazgo en el recibo" for i in P["aceptados_sin_hallazgo"]})
            L = [f"{len(lst)} aceptados en {nombre}; cada uno {CADUCA_SI} (huella guardada: geometría / proceso / "
                 "ajustes)"]
            for e in lst:
                h = e.get("huella") or {}
                L.append(f"  {e['id']} ({e.get('tipo')}, {e.get('regla')}, {e.get('hallazgos')} hall.) "
                         f"{estado.get(e['id'], '')} — «{e['motivo'][:150]}» ({e['fecha']}) — huella "
                         + " / ".join((h.get(k) or "—")[:12] for k in ("geometria", "proceso", "ajustes")))
            s = "\n".join(L)
            if len(s) >= TOPE:
                s = s[:TOPE - 120] + f"\n… recortado a 8000 caracteres; el fichero entero: {nombre}"
            print(s)
            return 0
    except Error as e:
        print(f"error: {e}")
        return 2
    except OSError as e:
        print(f"error: {_disco(e, base)}")
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
