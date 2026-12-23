"""Lo común de las probetas de contracts/cases/simulate.json (`SIMULA` en test_parts/__init__.py): la rodilla de
`_rodilla.py` con los recibos de `medir` de su muslo y su tibia, hechos por la operación `medir` de verdad sobre los
mismos STEP y completados como los publica el núcleo.

La masa de una pieza sale del laminado (D-047). Tres maneras de hacer las medidas:
- `slicing`: `se_imprime` de verdad con Bambu Studio y el proyecto neutro (uno para las dos piezas) y después
  `medir(STEP, impresion)`. Sin Bambu Studio no se hacen: van en `not_generated` y el caso queda «NO CORRIDO».
- `sintetico`: el recibo sintético de `se_imprime` (laminador falso, `_solido.recibo_sintetico`) con los gramos de
  GRAMOS y después `medir` de verdad. Lo usan las pruebas de workers/ sin Bambu Studio (`sin_bambu`).
- `no_mass`: `medir(STEP)` sin laminado (`measured_without_mass`); vale para los casos que se rechazan antes de mirar la
  masa y para `part_without_mass`."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

if __package__:
    from . import _malla, proyecto_neutro
    from . import _rodilla as R
    from . import _solido as S
else:
    import _malla
    import _rodilla as R
    import _solido as S
    import proyecto_neutro

IMPRESIONES = {R.MUSLO: "receipts/muslo.prints.json", R.TIBIA: "receipts/tibia.prints.json"}
MEDIDAS = {R.MUSLO: "medidas/muslo.measure.json", R.TIBIA: "medidas/tibia.measure.json"}
# La petición base de la tabla de simula (casos_simula.rs y workers/pruebas/simula/test_contrato.py)
PETICION = {**R.PETICION, "measure_receipts": list(MEDIDAS.values())}
# Gramos del laminado sintético (los de las pruebas sin Bambu Studio)
GRAMOS = {R.MUSLO: 2.41, R.TIBIA: 4.64}
MODOS = ("slicing", "sintetico", "no_mass")


def recibo_de_medir(ruta: str, step: bytes, impresion: bytes | None = None) -> bytes:
    """El recibo de `medir` de verdad del STEP `step` (en `ruta`) con, si se da, el recibo de `se_imprime` que lo
    laminó, completado como lo publica el núcleo y validado contra contracts/commands/measure.json."""
    MC = S._pruebas_de_medir()
    with tempfile.TemporaryDirectory(prefix="probeta_medir_") as t:
        lanzar, base, salida = Path(t) / "lanzar", Path(t) / "inputs", Path(t) / "output"
        (lanzar / ruta).parent.mkdir(parents=True)
        base.mkdir()
        (lanzar / ruta).write_bytes(step)
        entradas = [("solid", ruta)]
        if impresion is not None:
            (lanzar / "impresion.json").write_bytes(impresion)
            entradas.append(("print_receipt", "impresion.json"))
        trabajo = MC.montar(lanzar, base, entradas)
        rec = MC.medir(trabajo, base, salida)
        errores = MC.errores_de_contrato(rec, trabajo, salida)
        if errores:
            raise _malla.ErrorProbeta(f"the measure receipt of {ruta} does not meet its contract: {errores[:3]}")
        rec = MC.SC.completar(rec, trabajo, salida)
    rec["context"].update(S.CONTEXTO)
    return S._json(rec)


def impresiones_reales(steps: dict, appimage: Path) -> dict:
    """{ruta: recibo de se_imprime de verdad} de cada STEP, con un solo proyecto neutro."""
    MC = S._pruebas_de_medir()
    out = {}
    with tempfile.TemporaryDirectory(prefix="probeta_laminado_") as t:
        lanzar = Path(t) / "lanzar"
        lanzar.mkdir()
        try:
            proyecto_neutro.generar(appimage, lanzar / "project.3mf", trabajo=str(Path(t) / "neutro"))
        except (proyecto_neutro.ErrorNeutro, OSError) as e:
            raise _malla.ErrorProbeta(f"the neutral project was not generated: {e}") from e
        for i, (ruta, step) in enumerate(steps.items()):
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(step)
            x = MC.se_imprime_de_verdad(Path(t) / f"imp{i}", lanzar, ruta, {}, appimage)
            lam = (x["rec"].get("data") or {}).get("slicing")
            if not isinstance(lam, dict) or "error" in lam:
                raise _malla.ErrorProbeta(f"prints did not slice {ruta}: {x['rec']['message']}")
            out[ruta] = S._json(x["rec"])
    return out


def medidas(steps: dict, modo: str, appimage=None) -> tuple:
    """({ruta: bytes}, no_generados) de los STEP {ruta: bytes}: cada medida (MEDIDAS) y el recibo de `se_imprime` con el
    que se hizo (IMPRESIONES), que también tiene que haber publicado el núcleo (D-143)."""
    if modo == "no_mass":
        return {MEDIDAS[r]: recibo_de_medir(r, b) for r, b in steps.items()}, {}
    if modo not in MODOS:
        raise _malla.ErrorProbeta(f"unknown measurement mode: {modo}")
    if modo == "sintetico":
        imp = {r: S.recibo_sintetico(r, b, GRAMOS[r]) for r, b in steps.items()}
    else:
        app = S.bambu(appimage)
        if app is None:
            return {}, {f[r]: S.SIN_BAMBU for f in (IMPRESIONES, MEDIDAS) for r in steps}
        imp = impresiones_reales(steps, app)
    return {**{IMPRESIONES[r]: imp[r] for r in steps},
            **{MEDIDAS[r]: recibo_de_medir(r, b, imp[r]) for r, b in steps.items()}}, {}


def ficheros(r: R.Rodilla = R.SERIE, c: dict | None = None, *, modo: str = "slicing", appimage=None,
             ficha: bytes | None = None, sin: tuple = (), medidas_de: dict | None = None) -> tuple:
    """({ruta: bytes}, no_generados) de una rodilla de simula: los de `_rodilla.ficheros` y las medidas de sus STEP.
    `medidas_de`: {ruta del STEP: bytes de otro STEP} para medir otro sólido en su lugar."""
    base = R.ficheros(r, c, ficha=ficha)
    steps = {ruta: (medidas_de or {}).get(ruta, base[ruta]) for ruta in MEDIDAS}
    extra, no = medidas(steps, modo, appimage)
    out = {**base, **extra}
    return {k: v for k, v in out.items() if k not in sin}, no


def ficha_toda_medida() -> bytes:
    """SINTÉTICA, solo para pruebas: la ficha del XL330 con cada dato y cada forma en «medido» y un centro de masas
    declarado (el centro de volumen de su cuerpo, x = 0, y = −7,5, z = −8), con la nota que lo dice. No es una medida
    de verdad: sirve para comprobar que, con todo medido, simula puede dar «pasa»."""
    f = json.loads(R.texto_ficha())
    nota = "SYNTHETIC, for testing (test_parts/_simula.py): marked «measured» to test the «passes» of simulate; it was not measured"

    def medir(x):
        if isinstance(x, dict):
            if "status" in x and ("value" in x or "type" in x):
                x["status"] = "measured"
                x["note"] = nota
                x.pop("source", None)
                if "value" in x and x["value"] is None:
                    x["value"] = 1.0
            for v in x.values():
                medir(v)
        elif isinstance(x, list):
            for v in x:
                medir(v)
    for clave in ("mass_g", "box_mm", "shapes", "actuator"):
        medir(f[clave])
    f["center_of_mass_mm"] = {"value": [0, -7.5, -8], "status": "measured", "note": nota}
    return R.texto_json(f)


def con_masa_de_tornillos(c: dict, gramos: float = 0.3) -> dict:
    """El conjunto con `screw.mass_g` declarada en cada unión."""
    for u in c["connections"]:
        u["screw"]["mass_g"] = gramos
    return c


def generar(carpeta: Path, hacer) -> list:
    """Mira la carpeta, calcula los ficheros (`hacer()` → ({ruta: bytes}, no_generados)) y los deja."""
    carpeta = _malla.carpeta_de_salida(carpeta)
    ficheros_, _ = hacer()
    return S.dejar(carpeta, ficheros_)


def sin_bambu(carpeta: Path, peticion: dict | None = None) -> list:
    """Completa una carpeta de probeta a la que le faltan las impresiones y las medidas por no haber Bambu Studio con
    las del laminado sintético de sus STEP (para las pruebas de workers/ en el CI) → las rutas escritas."""
    carpeta = Path(carpeta)
    steps = {r: (carpeta / r).read_bytes() for r in MEDIDAS if (carpeta / r).is_file()}
    hechas, _ = medidas(steps, "sintetico")
    return S.dejar(carpeta, hechas)


__all__ = ["IMPRESIONES", "MEDIDAS", "PETICION", "GRAMOS", "recibo_de_medir", "medidas", "ficheros", "ficha_toda_medida",
           "con_masa_de_tornillos", "generar", "sin_bambu"]


def no_generados(appimage=None) -> dict:
    """Lo que no deja una probeta que lamina sin Bambu Studio: sus dos impresiones y sus dos medidas."""
    return S.sin_bambu((*IMPRESIONES.values(), *MEDIDAS.values()), appimage)
