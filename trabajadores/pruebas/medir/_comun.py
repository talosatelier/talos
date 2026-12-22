"""Lo común de las pruebas de medir.

- Sólidos hechos en la prueba con CadQuery (`caja`, `cubo`, `ele`: los de las probetas de la tabla,
  probetas/_solido.py) y escritos a STEP o STL (ninguno entra en el repo).
- La petición del trabajador montada como la monta el núcleo y el recibo validado contra contratos/ (lo de
  se_imprime/_comun, con la declaración de medir).
- El recibo de `se_imprime` que llega como `impresion`: el de la operación de verdad con un laminador falso (o, con
  Bambu Studio, el de verdad), completado como lo publica el núcleo (`id_trabajo`, `entradas`, `contexto`). Así tiene
  la forma real y la sigue si cambia.

Sin cadquery estas pruebas no se saltan, fallan: está en trabajadores/pyproject.toml."""

from __future__ import annotations

import json
import math
import shutil
import time
from pathlib import Path

import cadquery as cq

from laminado import _comun as LC
from puerta import _comun as PC
from se_imprime import _comun as SC

from probetas._solido import CAJAS_ELE, caja, cubo, ele  # noqa: F401 — los sólidos de las probetas de la tabla
from talos_trabajadores.medir import medir
from talos_trabajadores.se_imprime import se_imprime

DECLARACION = json.loads((SC.CONTRATOS / "ordenes" / "medir.json").read_text(encoding="utf-8"))
CASOS = json.loads((SC.CONTRATOS / "casos" / "medir.json").read_text(encoding="utf-8"))["casos"]
VERSION = DECLARACION["version"]
DECLARADOS = {c["codigo"]: c for c in DECLARACION["codigos"]}
SALIDA = {"pasa": 0, "a_mirar": 0, "falla": 1, "no_evaluable": 2, "rechazado": 2}       # docs/arquitectura.md §4


# ------------------------------------------------------------------------------------------------------------------
# Sólidos
# ------------------------------------------------------------------------------------------------------------------
def step(forma: cq.Shape, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(forma, str(destino), exportType="STEP")
    return destino


def stl(forma: cq.Shape, destino: Path, tolerancia: float = 0.01, angular: float = 0.1) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    forma.exportStl(str(destino), tolerance=tolerancia, angularTolerance=angular, relative=False, parallel=False)
    return destino


# ------------------------------------------------------------------------------------------------------------------
# La operación sobre una carpeta, con el recibo validado
# ------------------------------------------------------------------------------------------------------------------
def montar(lanzar: Path, base: Path, entradas: list, parametros: dict | None = None,
           umbrales: dict | None = None) -> dict:
    return SC.montar(lanzar, base, entradas, parametros, umbrales, orden="medir", version=VERSION)


def errores_de_contrato(recibo: dict, trabajo: dict, salida: Path) -> list:
    return SC.errores_de_contrato(recibo, trabajo, salida, DECLARACION)


class ConCarpeta(SC.ConCarpeta):
    """t/lanzar (lo que da quien lanza), t/<nombre>/entradas (la carpeta base de copias) y t/<nombre>/salida."""

    def correr(self, entradas: list, parametros: dict | None = None, umbrales: dict | None = None, *,
               nombre: str = "trabajo", lanzar: Path | None = None) -> tuple:
        """(recibo, trabajo, salida) de medir sobre las entradas de `lanzar` (por defecto t/lanzar); el recibo ya
        validado contra el contrato, con las etapas de la primera a la última."""
        base, salida = self.t / nombre / "entradas", self.t / nombre / "salida"
        base.mkdir(parents=True)
        trabajo = montar(lanzar or self.lanzar, base, entradas, parametros, umbrales)
        etapas = []
        rec = medir(trabajo, base, salida, progreso=lambda e, de, texto: etapas.append((e, de)))
        self.assertEqual([], errores_de_contrato(rec, trabajo, salida), json.dumps(rec, ensure_ascii=False)[:3000])
        self.assertEqual(etapas[0], (1, 4))
        self.assertEqual(etapas[-1], (4, 4))
        self.assertEqual(SALIDA[rec["veredicto"]], SALIDA[DECLARADOS[rec["codigo"]]["veredicto"]])
        return rec, trabajo, salida

    def solido(self, forma: cq.Shape, nombre: str = "pieza.step") -> str:
        step(forma, self.lanzar / nombre)
        return nombre

    def malla(self, forma: cq.Shape, nombre: str = "mallas/pieza.stl", tolerancia: float = 0.01,
              angular: float = 0.1) -> str:
        stl(forma, self.lanzar / nombre, tolerancia, angular)
        return nombre

    def impresion(self, pieza: str, nombre: str = "recibos/pieza.se_imprime.json", gramos: float = 9.5,
                  cambiar=None) -> str:
        """El recibo de se_imprime que laminó `pieza` (de t/lanzar: una malla STL o el STEP), escrito en
        t/lanzar/`nombre`; `cambiar(recibo)` lo retoca antes de escribirlo."""
        rec = recibo_de_se_imprime(self.t / f"imp_{len(list(self.t.glob('imp_*')))}", self.lanzar / pieza, gramos)
        if cambiar is not None:
            cambiar(rec)
        destino = self.lanzar / nombre
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        return nombre


# ------------------------------------------------------------------------------------------------------------------
# El recibo de se_imprime
# ------------------------------------------------------------------------------------------------------------------
G_MM = 1.26 / 1000 * math.pi * 1.75 ** 2 / 4      # g/mm del PLA de 1,75 mm del perfil de serie (1,26 g/cm³)
# La purga de arranque como la escribe Bambu Studio 02.08.02.61 (X1C): bajo «; FEATURE: Custom», con G0 y sangrada;
# lo que va al canal (sin XY) no cuenta. Con XY: 28,84726 mm.
PURGA = ("; FEATURE: Custom", "G1 E50 F200", "G0 X240 E15 F6033.27", "G0 Y11 E0.700 F1508.32",
         "    G0 X48.0 E11.9 F6033.27", "    G1 X65.000 E1.24726 F1508.32")
PURGA_MM = 28.84726


def recibo_de_se_imprime(d: Path, pieza: Path, gramos: float) -> dict:
    """El recibo de la operación se_imprime de verdad sobre `pieza` (un STL o un STEP, copiada como pieza.stl o
    pieza.step: de un STEP, se_imprime lamina la malla que saca de él) con un proyecto mínimo y
    un laminador falso que deja un G-code sintético cuya pieza pesa `gramos` (su perímetro extruye gramos / G_MM mm),
    con la purga de arranque de Bambu Studio y las líneas de totales de su cabecera (02.08.02.61: longitud, volumen,
    peso, densidad y diámetro del filamento y tiempos), completado como lo publica el núcleo y validado contra el
    contrato de se_imprime. test_bambu_real comprueba que `datos.laminado` trae las mismas claves que el de verdad."""
    lanzar = d / "lanzar"
    lanzar.mkdir(parents=True)
    copia = "pieza" + Path(pieza).suffix.lower()
    shutil.copyfile(pieza, lanzar / copia)
    LC.proyecto(lanzar / "proyecto.3mf")
    capa = PC.GC.loop(100, 100, 110, 110)
    tramos = PC.CAPAS * sum(" E0.05 " in ln for ln in capa)
    e = f" E{gramos / G_MM / tramos:.5f} "
    largo = PURGA_MM + gramos / G_MM
    totales = ("; model printing time: 8m 40s; total estimated time: 15m 56s",
               f"; total filament length [mm] : {largo:.2f}",
               f"; total filament volume [cm^3] : {largo * G_MM / 1.26 * 1000:.2f}",
               f"; total filament weight [g] : {largo * G_MM:.2f}",
               "; filament_density: 1.26", "; filament_diameter: 1.75")
    hecho, _ = PC.cubo_3mf(d, lineas_capa=lambda n: [ln.replace(" E0.05 ", e) for ln in capa],
                           antes=("M83", *totales, *PURGA))
    base, salida = d / "entradas", d / "salida"
    base.mkdir()
    trabajo = SC.montar(lanzar, base, [("pieza", copia), ("proyecto", "proyecto.3mf")])
    rec = se_imprime(trabajo, base, salida, appimage=SC.falso_que_deja(d, hecho), reloj=SC.reloj)
    errores = SC.errores_de_contrato(rec, trabajo, salida)
    if errores:
        raise AssertionError(f"el recibo de se_imprime no cumple su contrato: {errores}")
    return SC.completar(rec, trabajo, salida)


def probeta(guion: str, carpeta: Path) -> dict:
    """El JSON de `<python> <guion> --salida <carpeta>` (la probeta de un caso, por su orden, como el corredor de
    casos del núcleo)."""
    return SC._orden(SC.RAIZ / guion, carpeta)


def se_imprime_de_verdad(d: Path, lanzar: Path, pieza: str, cambios: dict, appimage) -> dict:
    """se_imprime de verdad (Bambu Studio en `appimage`) con `pieza` y el proyecto `proyecto.3mf` de `lanzar`, con
    `cambios`; base y salida en d/entradas y d/salida. → {rec: el recibo completado como lo publica el núcleo, trabajo,
    salida, segundos}."""
    base, salida = d / "entradas", d / "salida"
    base.mkdir(parents=True)
    trabajo = SC.montar(lanzar, base, [("pieza", pieza), ("proyecto", "proyecto.3mf")],
                        {"cambios": cambios} if cambios else {})
    t0 = time.monotonic()
    rec = se_imprime(trabajo, base, salida, appimage=appimage, reloj=SC.reloj)
    segundos = time.monotonic() - t0
    return {"rec": SC.completar(rec, trabajo, salida), "trabajo": trabajo, "salida": salida, "segundos": segundos}
