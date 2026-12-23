"""Lo común de las probetas de contracts/cases/holds.json (`AGUANTA` en test_parts/__init__.py): la rodilla de
`_rodilla.py` (o una variante suya) con los recibos de `se_imprime` y de `medir` de su muslo y su tibia y el fichero de
cargas y el recibo de `simula` corrido en el proceso sobre esos mismos ficheros.

Dos maneras de hacer las impresiones y las medidas:
- `slicing`: `se_imprime` de verdad con Bambu Studio y el proyecto neutro, y `medir(STEP, impresion)`. Sin Bambu
  Studio no se hacen (ni las cargas, que salen de las medidas): van en `not_generated` y el caso queda «NO CORRIDO».
- `sintetico`: el recibo de `se_imprime` de verdad con un laminador falso (`_solido.recibo_sintetico`, gramos =
  GRAMOS_POR_MM3 × volumen del sólido) con su bloque `print_settings` completado con los ajustes de AJUSTES (los que da
  Bambu Studio 02.08.02.61 con el proyecto neutro: copiados del recibo de verdad de la tibia del 30-11-2026), y
  `medir` de verdad con él. Es SINTÉTICO: lo dice la nota que lleva el bloque.

Las colocaciones de las piezas (su orientación de impresión) se pueden cambiar: el STEP se escribe en el sistema propio
que da la colocación y el conjunto la lleva."""

from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path

if __package__:
    from . import _malla
    from . import _rodilla as R
    from . import _simula as PS
    from . import _solido as S
else:
    import _malla
    import _rodilla as R
    import _simula as PS
    import _solido as S

RAIZ = Path(__file__).resolve().parents[1]
IMPRESIONES = PS.IMPRESIONES
CARGAS = "loads.json"
SIMULACION = "receipts/simulate.json"
# La petición base de la tabla de aguanta (casos_aguanta.rs y workers/pruebas/aguanta/test_contrato.py)
PETICION = {**PS.PETICION, "print_receipts": list(IMPRESIONES.values()), "loads": CARGAS,
            "simulate_receipt": SIMULACION}
GRAMOS_POR_MM3 = 0.6e-3            # sintético: 1,26 g/cm³ × ~0,48 de lleno (paredes y 15 % de relleno), supuesto
# Los ajustes del recibo de verdad de la tibia (Bambu Studio 02.08.02.61, proyecto neutro: X1C, 0,20 mm Standard,
# Bambu PLA Basic), leídos de /tmp/c4/cadena/base/receipts/tibia.prints.json el 30-11-2026
AJUSTES = {"material": {"type": "PLA", "profile": "Bambu PLA Basic @BBL X1C", "density_g_cm3": 1.26,
                        "diameter_mm": 1.75},
           "layer_height_mm": 0.2,
           "line_width_mm": {"general": 0.42, "outer_wall": 0.42, "inner_wall": 0.45, "first_layer": 0.5,
                              "infill": 0.45, "solid_infill": 0.42, "support": 0.42, "top_surface": 0.42},
           "perimeters": 2, "infill_pct": 15.0, "top_solid_layers": 5, "bottom_solid_layers": 3}
MODOS = ("slicing", "sintetico")
# La rodilla «sana» de aguanta (encargo C6, 3.7: la de serie no aguanta; test_parts/README.md dice por qué): sin los dos
# tornillos de arriba del muslo (frente_1 y frente_2 quedan a 2,47 mm del paso del plato y no pueden cumplir 1,5·d),
# muslo de 22 mm de ancho (frente_3 y frente_4 a 3 mm del borde), sin el rebaje bajo el brazo delantero (dejaba 1,4 mm)
# y discos de Ø18 (plato y apoyo a 3 mm del borde). La tibia se imprime tumbada (TUMBADA) y maciza (relleno 100 %).
# Desde el encargo C13, el puente que junta los dos brazos mide 12 × 6 mm: con los 4 mm de la de serie, que nadie miraba, no
# llega a 1 con el par de bloqueo (PUENTE_FINO: 0,80; por elementos finitos, 0,94).
SANA = R.replace(R.SERIE, muslo_x=(-11.0, 11.0), agujeros_muslo=((-8.0, -22.5), (8.0, -22.5)), rebaje_r=None,
                 disco_delantero_d=18.0, puente_y=(30.0, 36.0))
PUENTE_FINO = R.replace(SANA, puente_y=R.SERIE.puente_y)
TUMBADA = {"position_mm": [0, 0, -25.5]}          # la tibia con los brazos en la cama: su +Z es el +Z del conjunto
MACIZA = {"infill_pct": 100.0}
CAMBIOS_MACIZA = {"sparse_infill_density": "100%", "sparse_infill_pattern": "zig-zag"}   # «grid» no vale al 100 %


def conjunto_sano(r: R.Rodilla = SANA) -> dict:
    """El conjunto de la rodilla sin frente_1 ni frente_2 (ni en las uniones ni en el montaje)."""
    c = R.conjunto(r)
    fuera = {"frente_1", "frente_2"}
    c["connections"] = [u for u in c["connections"] if u["id"] not in fuera]
    for paso in c["assembly_steps"]:
        paso["moves"] = [x for x in paso["moves"] if x not in fuera]
    return c


def _version(orden: str) -> str:
    return json.loads((RAIZ / "contracts" / "commands" / f"{orden}.json").read_text(encoding="utf-8"))["version"]


def _hojas(d: dict, prefijo: str = "") -> list:
    out = []
    for k, v in d.items():
        if isinstance(v, dict):
            out += _hojas(v, f"{prefijo}{k}.")
        else:
            out.append(f"{prefijo}{k}")
    return out


def impresion_sintetica(ruta: str, step: bytes, ajustes: dict | None = None) -> bytes:
    """El recibo sintético de `se_imprime` del STEP con su bloque `print_settings` completado con `ajustes` (de serie,
    AJUSTES; un campo a None lo deja sin resolver)."""
    from talos_trabajadores.comun import solido as SOL
    with tempfile.TemporaryDirectory(prefix="probeta_aguanta_") as t:
        (Path(t) / "p.step").write_bytes(step)
        forma = SOL.un_solido(SOL.leer_step(Path(t) / "p.step"))
    gramos = round(GRAMOS_POR_MM3 * SOL.medidas(forma)["volume_mm3"], 2)
    rec = json.loads(S.recibo_sintetico(ruta, step, gramos))
    imp = rec["data"]["print_settings"]
    cambios = copy.deepcopy(AJUSTES if ajustes is None else ajustes)
    for clave, v in cambios.items():
        if isinstance(v, dict):
            imp.setdefault(clave, {}).update(v)
        else:
            imp[clave] = v
    puestos = set(_hojas(cambios))
    vacios = {c for c in _hojas(cambios) if _valor(cambios, c) is None}
    imp["missing"] = sorted((set(imp["missing"]) - puestos) | vacios)
    imp["origin"] = ("SYNTHETIC (test_parts/_aguanta.py): the fake slicer does not give these settings; they are filled in "
                     "with those of the real receipt from Bambu Studio 02.08.02.61 with the neutral project. " + imp["origin"])
    return S._json(rec)


def _valor(d: dict, clave: str):
    for k in clave.split("."):
        d = d[k]
    return d


def simulacion(ficheros: dict, peticion: dict | None = None) -> dict:
    """{CARGAS: el fichero de cargas, SIMULACION: el recibo} que deja `simula` de verdad (en el proceso) con estos
    ficheros y la petición de la rodilla; el recibo, completado como lo publica el núcleo."""
    from talos_trabajadores.simula import simula
    MC = S._pruebas_de_medir()
    pet = {**PS.PETICION, **(peticion or {})}
    with tempfile.TemporaryDirectory(prefix="probeta_simula_") as t:
        lanzar, base, salida = Path(t) / "lanzar", Path(t) / "inputs", Path(t) / "output"
        for ruta, datos in ficheros.items():
            (lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (lanzar / ruta).write_bytes(datos)
        base.mkdir()
        entradas = [("assembly", pet["assembly"]), *(("solid", s) for s in pet["solids"]),
                    *(("datasheet", f) for f in pet["datasheets"]), *(("measure_receipt", m) for m in pet["measure_receipts"])]
        trabajo = MC.SC.montar(lanzar, base, entradas, None, None, orden="simulate", version=_version("simulate"))
        rec = simula(trabajo, base, salida)
        if rec["data"].get("loads") is None:
            raise _malla.ErrorProbeta(f"simulate did not leave the loads file: {rec['code']}: {rec['message']}")
        rec = MC.SC.completar(rec, trabajo, salida)
        rec["context"].update(S.CONTEXTO)
        return {CARGAS: (salida / CARGAS).read_bytes(), SIMULACION: S._json(rec)}


def base(r: R.Rodilla = R.SERIE, c: dict | None = None, *, colocaciones: dict | None = None, tibia=None) -> dict:
    """{ruta: bytes} del conjunto, los STEP (en el sistema propio que da cada colocación) y la ficha. `tibia`: otro
    sólido en el sitio de la tibia, en el sistema del conjunto (_aguanta_formas.py)."""
    col = {"muslo": R.COLOCACION_MUSLO, "tibia": R.COLOCACION_TIBIA, **(colocaciones or {})}
    c = copy.deepcopy(c if c is not None else R.conjunto(r))
    for p in c["parts"]:
        p["placement"] = copy.deepcopy(col[p["id"]])
    return {R.CONJUNTO: R.texto_json(c),
            R.MUSLO: S.texto_step(R.a_su_sistema(R.muslo(r), col["muslo"])),
            R.TIBIA: S.texto_step(R.a_su_sistema(tibia or R.tibia(r), col["tibia"])),
            R.FICHA: R.texto_ficha()}


def impresiones_reales(steps: dict, appimage: Path, cambios: dict | None = None) -> dict:
    """{ruta: recibo de se_imprime de verdad} de cada STEP con un solo proyecto neutro y, por STEP, sus `cambios` del
    laminador (los de la petición de se_imprime)."""
    from test_parts import proyecto_neutro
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
            x = MC.se_imprime_de_verdad(Path(t) / f"imp{i}", lanzar, ruta, (cambios or {}).get(ruta, {}), appimage)
            lam = (x["rec"].get("data") or {}).get("slicing")
            if not isinstance(lam, dict) or "error" in lam:
                raise _malla.ErrorProbeta(f"prints did not slice {ruta}: {x['rec']['message']}")
            out[ruta] = S._json(x["rec"])
    return out


def ficheros(r: R.Rodilla = R.SERIE, c: dict | None = None, *, modo: str = "sintetico", appimage=None,
             colocaciones: dict | None = None, ajustes: dict | None = None, cambios: dict | None = None,
             cambiar: dict | None = None, tibia=None) -> tuple:
    """({ruta: bytes}, no_generados) de una rodilla de aguanta: base (con `tibia`, si se da), impresiones, medidas,
    cargas y recibo de simula. `ajustes`:
    {ruta del STEP: ajustes de su impresión sintética}; `cambios`: {ruta del STEP: cambios del laminador} de la de
    verdad; `cambiar`: {ruta: función(bytes, ficheros) → bytes} sobre el resultado (después de sacar las cargas)."""
    out = base(r, c, colocaciones=colocaciones, tibia=tibia)
    steps = {ruta: out[ruta] for ruta in IMPRESIONES}
    if modo == "slicing":
        app = S.bambu(appimage)
        if app is None:
            return out, {**{v: S.SIN_BAMBU for v in IMPRESIONES.values()},
                         **{v: S.SIN_BAMBU for v in PS.MEDIDAS.values()}, CARGAS: S.SIN_BAMBU, SIMULACION: S.SIN_BAMBU}
        imp = impresiones_reales(steps, app, cambios)
    elif modo == "sintetico":
        imp = {r_: impresion_sintetica(r_, b, (ajustes or {}).get(r_)) for r_, b in steps.items()}
    else:
        raise _malla.ErrorProbeta(f"unknown mode: {modo}")
    for r_, b in steps.items():
        out[IMPRESIONES[r_]] = imp[r_]
        out[PS.MEDIDAS[r_]] = PS.recibo_de_medir(r_, b, imp[r_])
    out.update(simulacion(out))
    for ruta, f in (cambiar or {}).items():
        out[ruta] = f(out.get(ruta), out)
    return out, {}


def generar(carpeta: Path, hacer) -> list:
    carpeta = _malla.carpeta_de_salida(carpeta)
    hechos, _ = hacer()
    return S.dejar(carpeta, hechos)


def no_generados(appimage=None) -> dict:
    """Lo que no deja una probeta que lamina sin Bambu Studio: impresiones, medidas, cargas y recibo de
    simula."""
    rutas = (*IMPRESIONES.values(), *PS.MEDIDAS.values(), CARGAS, SIMULACION)
    return S.sin_bambu(rutas, appimage)


def sin_bambu(carpeta: Path, ajustes: dict | None = None) -> list:
    """Completa una carpeta de probeta laminada sin Bambu Studio con las impresiones sintéticas (`ajustes`: {ruta del
    STEP: ajustes}), sus medidas, sus cargas y su recibo de simula (para las pruebas de workers/ en el CI) → las
    rutas escritas."""
    carpeta = Path(carpeta)
    hechos = {r: (carpeta / r).read_bytes() for r in (R.CONJUNTO, R.FICHA, *IMPRESIONES)}
    for r_ in IMPRESIONES:
        hechos[IMPRESIONES[r_]] = impresion_sintetica(r_, hechos[r_], (ajustes or {}).get(r_))
        hechos[PS.MEDIDAS[r_]] = PS.recibo_de_medir(r_, hechos[r_], hechos[IMPRESIONES[r_]])
    hechos.update(simulacion(hechos))
    nuevos = {k: v for k, v in hechos.items() if k in (*IMPRESIONES.values(), *PS.MEDIDAS.values(), CARGAS, SIMULACION)}
    return S.dejar(carpeta, nuevos)


__all__ = ["IMPRESIONES", "CARGAS", "SIMULACION", "PETICION", "AJUSTES", "impresion_sintetica", "simulacion", "base",
           "ficheros", "generar", "not_generated", "sin_bambu"]
