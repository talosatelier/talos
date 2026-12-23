"""Lo común de las probetas en STEP (`SOLIDOS` y `MEDIR` en probetas/__init__.py): los sólidos con CadQuery (el de
`talos_trabajadores.comun.solido`), el STEP con la cabecera fijada, la malla que saca `medir` y los recibos que nombran
los casos de contratos/casos/medir.json.

- STEP: OCCT pone la hora de exportarlo y un contador por proceso; se fijan los dos y salen los mismos bytes en cada
  pasada (en un proceso nuevo o en el mismo).
- Malla: la de `medir` (el STEP leído con su mismo código y exportado con su tolerancia y su ángulo de serie), los
  mismos bytes que deja `medir` en salida/malla/.
- Recibo de `se_imprime` con Bambu Studio: el de la operación de verdad con el proyecto neutro, completado como lo
  publica el núcleo (`medir/_comun.se_imprime_de_verdad`). No sale igual en cada pasada (el laminado no es
  determinista).
- Recibo sintético de `se_imprime`: el de las pruebas de medir (`medir/_comun.recibo_de_se_imprime`: la operación de
  verdad con un laminador falso; test_bambu_real de medir compara sus claves con las del de verdad), con las carpetas de
  `contexto` fijadas para que salga igual en cada pasada.
- Recibo de `medir`: el de la operación de verdad, completado igual.

Los recibos salen de trabajadores/pruebas/medir/_comun.py, que se importa poniendo trabajadores/pruebas en sys.path:
así no hay otro laminador falso ni otra forma de completar un recibo que pueda divergir de la de las pruebas.

Las probetas de MEDIR dejan cada fichero en la ruta que usa la petición de su caso (`pieza.step`, `mallas/pieza.stl`,
`recibos/pieza.se_imprime.json`): `generar` lo calcula todo antes y escribe al final con `_auxiliares.escribir`, sin
nada a medias."""

from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import _auxiliares, _malla, ficheros_de_casos, proyecto_neutro
else:
    import _auxiliares
    import _malla
    import ficheros_de_casos
    import proyecto_neutro

PRUEBAS = Path(__file__).resolve().parents[1] / "trabajadores" / "pruebas"
SOLIDO = "pieza.step"
MALLA = "mallas/pieza.stl"
IMPRESION = "recibos/pieza.se_imprime.json"
HORA = "2026-11-29T00:00:00"
HORA_OCCT = re.compile(r"'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d'")
CONTADOR_OCCT = re.compile(r"(Open CASCADE STEP translator [\d.]+) \d+")
# Las carpetas de `contexto` de un recibo hecho aquí (el núcleo pone las suyas; medir no las lee)
CONTEXTO = {"carpeta_base": "/probetas/recibo/entradas", "ruta_detalle": "/probetas/recibo"}
# La L: A = [0, 30] × [0, 10] × [0, 10] y B = [0, 10] × [10, 30] × [0, 10]
CAJAS_ELE = ((0, 0, 0, 30, 10, 10), (0, 10, 0, 10, 30, 10))
# El argumento de las probetas que laminan (las de `generar(carpeta, appimage=None)`)
APPIMAGE = ("--appimage", Path, None, "Bambu Studio (if not given, the BAMBU_APPIMAGE variable)")
SIN_BAMBU = ficheros_de_casos.SIN_BAMBU
# Los identificadores de NEXT_ASSEMBLY_USAGE_OCCURRENCE (un STEP de varios sólidos): OCCT los cuenta por proceso
NAUO_OCCT = re.compile(r"(NEXT_ASSEMBLY_USAGE_OCCURRENCE\(')\d+(')")


def bambu(appimage=None) -> Path | None:
    """`ficheros_de_casos.bambu` con su error como `_malla.ErrorProbeta` de esta probeta (corrida como guion,
    ficheros_de_casos carga otra copia de `_malla`)."""
    try:
        return ficheros_de_casos.bambu(appimage)
    except ficheros_de_casos._malla.ErrorProbeta as e:
        raise _malla.ErrorProbeta(str(e)) from e


def _cq():
    from talos_trabajadores.comun.solido import cq          # con la caché de ezdxf fuera del HOME

    return cq


# ------------------------------------------------------------------------------------------------------------------
# Sólidos
# ------------------------------------------------------------------------------------------------------------------
def caja(x0, y0, z0, x1, y1, z1):
    cq = _cq()
    return cq.Solid.makeBox(x1 - x0, y1 - y0, z1 - z0, cq.Vector(x0, y0, z0))


def cubo(lado: float = 20.0):
    """Cubo de `lado` centrado en x, y y apoyado en z = 0."""
    return caja(-lado / 2, -lado / 2, 0, lado / 2, lado / 2, lado)


def ele():
    a, b = (caja(*c) for c in CAJAS_ELE)
    return a.fuse(b).clean()


# ------------------------------------------------------------------------------------------------------------------
# La pieza en STL (casos malla-stl-* de medir): sin CadQuery, con numpy y shapely
# ------------------------------------------------------------------------------------------------------------------
PIEZA_STL = "pieza.stl"
CAJA_AGUJERO = (30.0, 20.0, 10.0, 6.0)          # largo, ancho y alto de la caja (centrada en x, y; z = 0 a 10), Ø


def planta_caja_agujero():
    """La planta de la caja de 30 × 20 con un agujero de Ø6 en el centro (un polígono de 64 lados con los vértices en
    la circunferencia, como lo deja shapely)."""
    from shapely.geometry import Point, box

    a, b, _, d = CAJA_AGUJERO
    return box(-a / 2, -b / 2, a / 2, b / 2).difference(Point(0, 0).buffer(d / 2, quad_segs=16))


def malla_caja_agujero():
    """(vértices, caras) de la caja con agujero, estanca y con las caras hacia fuera (_malla.extruir)."""
    return _malla.extruir(planta_caja_agujero(), CAJA_AGUJERO[2])


def stl_caja_agujero() -> bytes:
    return _malla.stl_binario(malla_caja_agujero())


def volumen_caja_agujero() -> float:
    return planta_caja_agujero().area * CAJA_AGUJERO[2]


# ------------------------------------------------------------------------------------------------------------------
# Ficheros
# ------------------------------------------------------------------------------------------------------------------
def texto_step(forma) -> bytes:
    """El STEP de `forma` (CadQuery) con la hora y los contadores de OCCT fijados (los de NEXT_ASSEMBLY_USAGE_OCCURRENCE,
    1, 2… en el orden del fichero)."""
    cq = _cq()
    with tempfile.TemporaryDirectory(prefix="probeta_step_") as t:
        crudo = Path(t) / "forma.step"
        cq.exporters.export(forma, str(crudo), exportType="STEP")
        texto = crudo.read_text(encoding="ascii")
    texto = CONTADOR_OCCT.sub(r"\1 1", HORA_OCCT.sub(f"'{HORA}'", texto, count=1))
    n = iter(range(1, 1 << 30))
    return NAUO_OCCT.sub(lambda m: f"{m.group(1)}{next(n)}{m.group(2)}", texto).encode("ascii")


def malla_de_medir(step: bytes) -> bytes:
    """La malla que saca `medir` de este STEP (un solo sólido cerrado) sin `malla` ni `tolerancia_malla_mm`."""
    from talos_trabajadores.comun import solido as S
    from talos_trabajadores.medir import recibo as R

    with tempfile.TemporaryDirectory(prefix="probeta_malla_") as t:
        (Path(t) / SOLIDO).write_bytes(step)
        solido = S.un_solido(S.leer_step(Path(t) / SOLIDO))
        S.exportar_stl(solido, Path(t) / "pieza.stl", R.TOLERANCIA_MALLA, R.ANGULAR_MALLA)
        return (Path(t) / "pieza.stl").read_bytes()


def _json(recibo: dict) -> bytes:
    return (json.dumps(recibo, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def _pruebas_de_medir():
    """trabajadores/pruebas/medir/_comun.py (con trabajadores/pruebas en sys.path)."""
    if str(PRUEBAS) not in sys.path:
        sys.path.insert(0, str(PRUEBAS))
    from medir import _comun

    return _comun


def _sin_tiempos(x):
    """`x` con los tiempos medidos (claves `segundos` y `segundos_*`) a 0: lo único que cambia de una pasada a otra."""
    if isinstance(x, dict):
        return {k: (0.0 if (k == "segundos" or k.startswith("segundos_")) and isinstance(v, (int, float))
                    else _sin_tiempos(v)) for k, v in x.items()}
    if isinstance(x, list):
        return [_sin_tiempos(v) for v in x]
    return x


def recibo_sintetico(ruta_pieza: str, pieza: bytes, gramos: float) -> bytes:
    """El recibo sintético de `se_imprime` (laminador falso) que laminó `pieza` (un STL o un STEP, según la extensión
    de `ruta_pieza`) y cuya pieza pesa `gramos`; mismos bytes con las mismas entradas (las carpetas de `contexto`
    fijadas y los tiempos medidos de `datos` a 0)."""
    MC = _pruebas_de_medir()
    with tempfile.TemporaryDirectory(prefix="probeta_recibo_") as t:
        f = Path(t) / Path(ruta_pieza).name
        f.write_bytes(pieza)
        rec = MC.recibo_de_se_imprime(Path(t) / "d", f, gramos)
    rec["datos"] = _sin_tiempos(rec["datos"])
    rec["contexto"].update(CONTEXTO)
    return _json(rec)


def recibo_real(ruta_pieza: str, pieza: bytes, appimage: Path, cambios: dict | None = None) -> bytes:
    """El recibo de `se_imprime` de verdad con Bambu Studio (`appimage`) y el proyecto neutro, de `pieza` en
    `ruta_pieza` y con `cambios`, completado como lo publica el núcleo."""
    MC = _pruebas_de_medir()
    with tempfile.TemporaryDirectory(prefix="probeta_laminado_") as t:
        lanzar = Path(t) / "lanzar"
        (lanzar / ruta_pieza).parent.mkdir(parents=True, exist_ok=True)
        (lanzar / ruta_pieza).write_bytes(pieza)
        try:
            proyecto_neutro.generar(appimage, lanzar / "proyecto.3mf", trabajo=str(Path(t) / "neutro"))
        except (proyecto_neutro.ErrorNeutro, OSError) as e:
            raise _malla.ErrorProbeta(f"the neutral project was not generated: {e}") from e
        x = MC.se_imprime_de_verdad(Path(t) / "imp", lanzar, ruta_pieza, cambios or {}, appimage)
    lam = (x["rec"].get("datos") or {}).get("laminado")
    if not isinstance(lam, dict) or "error" in lam:
        raise _malla.ErrorProbeta(f"se_imprime did not slice {ruta_pieza}: {x['rec']['mensaje']}")
    return _json(x["rec"])


def recibo_de_medir(step: bytes) -> bytes:
    """El recibo de `medir` de verdad de este STEP, completado como lo publica el núcleo."""
    MC = _pruebas_de_medir()
    with tempfile.TemporaryDirectory(prefix="probeta_medir_") as t:
        lanzar, base, salida = Path(t) / "lanzar", Path(t) / "entradas", Path(t) / "salida"
        lanzar.mkdir()
        base.mkdir()
        (lanzar / SOLIDO).write_bytes(step)
        trabajo = MC.montar(lanzar, base, [("solido", SOLIDO)])
        rec = MC.SC.completar(MC.medir(trabajo, base, salida), trabajo, salida)
    rec["contexto"].update(CONTEXTO)
    return _json(rec)


def dejar(carpeta: Path, ficheros: dict) -> list[Path]:
    """{ruta relativa: bytes} → las rutas escritas en `carpeta` (que ya tiene que existir), en ese orden, cada una sin
    dejarla a medias."""
    carpeta = _malla.carpeta_de_salida(carpeta)
    rutas = []
    for ruta, datos in ficheros.items():
        sub = (carpeta / ruta).parent
        try:
            sub.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise _malla.ErrorProbeta(f"cannot write {ruta} in {carpeta}: {e.strerror or e}") from e
        rutas.append(_auxiliares.escribir(sub, Path(ruta).name, datos))
    return rutas


def sin_bambu(rutas: tuple, appimage=None) -> dict:
    """{ruta: motivo} de las `rutas` que no se generan sin Bambu Studio, o {} si lo hay (`ficheros_de_casos.bambu`)."""
    return {} if bambu(appimage) else {r: SIN_BAMBU for r in rutas}
