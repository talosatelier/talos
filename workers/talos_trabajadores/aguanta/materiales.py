"""La tabla de materiales (`talos-materials/1`) y los admisibles que salen de ella (encargo C6, 3.2 y 3.3).

- Tabla: la que llega en `materials` o la de serie (`materials.json`, junto al código). Que no valide contra su
  esquema, que traiga dos claves iguales sin mirar mayúsculas o que no se lea → MaterialesMal (invalid_materials).
- Resistencia entre capas Z* = min(Z, 0,5·XY) (propuesta: las fichas dan Z/XY de 0,33 a 0,90; sin probeta propia, 0,5
  como mucho).
- Admisible a tracción en la dirección unitaria n (sistema del conjunto), con la normal a las capas k: Tsai-Hill con
  X = XY, Z = Z*, S = Z*/√3 y nz = n·k, × factor (C6-A 3.8).
- Acero del tornillo: Rm = 400 MPa supuesto (clase 4.8), contra el límite elástico Re = 0,8·Rm = 320 MPa: tracción
  Re·As, cizalla 0,6·Re·As (NASA RP-1228 p. 21 da 0,6 sobre la rotura), As = π/4·(d − 0,9382·p)², sin factor."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from importlib import resources

from . import esquema

FORMATO = "talos-materials/1"
ESQUEMA = "materials.schema.json"
SERIE = "materials.json"
Z_SOBRE_XY_MAX = 0.5               # Z* ≤ 0,5·XY (propuesta)
FACTOR_CARGA = {"short_term": 0.25, "sustained": 0.10}     # Ticona, tabla 7.01 (extremo bajo de «fallo no crítico»)
RM_ACERO_MPA = 400.0               # supuesto: clase 4.8 (el conjunto no declara la clase)
RE_SOBRE_RM = 0.8                  # clase 4.8: el límite elástico es 0,8 × Rm (el «8» de la designación, ISO 898-1)
RE_ACERO_MPA = RE_SOBRE_RM * RM_ACERO_MPA      # 320 MPa: el tornillo se mira contra el límite elástico (C6-A 3.8)
CIZALLA_SOBRE_RM = 0.6             # NASA RP-1228 p. 21: Fsu = 0,6·Ftu (acero al carbono); aquí sobre Re (propuesta)
PASO_METRICO = {2.0: 0.4, 2.5: 0.45, 2.6: 0.45, 3.0: 0.5, 4.0: 0.7, 5.0: 0.8}   # mm, paso normal
K_AS = 0.9382                      # As = π/4·(d − 0,9382·p)²
K_DP = 0.6495                      # Dp = d − 0,6495·p (diámetro medio de la rosca)


class MaterialesMal(ValueError):
    """La tabla de materiales no vale: el motivo, en palabras llanas."""


@dataclass(frozen=True)
class Material:
    clave: str                     # la de la tabla, tal cual
    xy: float                      # MPa
    z: float                       # MPa
    alargamiento_z: float          # %
    contrastado: bool
    fila: dict                     # la entrada de la tabla, para el recibo

    @property
    def z_estrella(self) -> float:
        return min(self.z, Z_SOBRE_XY_MAX * self.xy)

    @property
    def cortante_capas(self) -> float:
        """S = Z*/√3: la resistencia a cortante de la unión entre capas (MPa, sin factor)."""
        return self.z_estrella / math.sqrt(3)

    def traccion(self, nz: float) -> float:
        """Resistencia a tracción (MPa, sin factor de carga) con nz = coseno entre la dirección y la normal a las capas:
        Tsai-Hill con X = XY, Z = Z*, S = Z*/√3 (propuesta, C6-A 3.8): 1/adm² = c⁴/X² + s⁴/Z² + s²c²·(1/S² − 1/X²),
        s = nz, c² = 1 − nz²."""
        s2 = min(max(nz * nz, 0.0), 1.0)
        c2 = 1.0 - s2
        x, z, sc = self.xy, self.z_estrella, self.cortante_capas
        inv = c2 * c2 / (x * x) + s2 * s2 / (z * z) + s2 * c2 * (1 / (sc * sc) - 1 / (x * x))
        return 1 / math.sqrt(inv)


def leer(contenido: bytes | None) -> tuple:
    """({clave en minúsculas: Material}, la tabla tal cual) de los bytes de una tabla o, con None, de la de serie."""
    if contenido is None:
        contenido = resources.files(__package__).joinpath(SERIE).read_bytes()
    try:
        tabla = json.loads(contenido.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise MaterialesMal("it cannot be read as JSON") from None
    errs = esquema.errores(tabla, esquema.cargar(ESQUEMA))
    if errs:
        raise MaterialesMal(f"it does not follow {FORMATO}: {'; '.join(errs[:3])}")
    out = {}
    for clave, m in tabla["materials"].items():
        k = clave.strip().lower()
        if k in out:
            raise MaterialesMal(f"two materials have the same key, ignoring upper and lower case: {out[k].clave} and {clave}")
        out[k] = Material(clave, float(m["tensile_strength_xy_mpa"]["value"]), float(m["tensile_strength_z_mpa"]["value"]),
                          float(m["elongation_at_break_z_pct"]["value"]), bool(m["verified_with_test_part"]), m)
    return out, tabla


def admisible(m: Material, n, normal, factor: float) -> tuple:
    """(admisible a tracción MPa con factor, nz) en la dirección n con la normal a las capas `normal` (unitarias)."""
    nz = abs(float(sum(a * b for a, b in zip(n, normal))))
    nz = min(nz, 1.0)
    return m.traccion(nz) * factor, nz


def area_resistente(d: float) -> float | None:
    """As (mm²) de una métrica de paso normal; None si el paso no está en la tabla."""
    p = paso(d)
    return None if p is None else math.pi / 4 * (d - K_AS * p) ** 2


def paso(d: float) -> float | None:
    for k, p in PASO_METRICO.items():
        if abs(k - d) < 1e-9:
            return p
    return None
