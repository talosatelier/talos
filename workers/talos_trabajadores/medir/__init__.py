"""La orden «medir» (contracts/ordenes/medir.json): mide el sólido de una pieza (STEP) con OCCT, saca o comprueba su
malla y, con el recibo del laminado de esa malla, da la masa de la pieza impresa; devuelve el recibo del contrato.

Módulos: `operacion` (`medir`, la función: petición del trabajador → recibo), `peticion` (leer y validar
`talos-trabajo/1`), `codigos` (la lista cerrada del contrato y el mensaje), `recibo` (herramientas, umbrales con su
origen, alcance) y `trabajador`
(`python -m talos_trabajadores.medir <peticion.json> <salida/>`, el proceso que arranca el núcleo). El sólido con
CadQuery / OCCT (leer, medir, malla) está en `comun.solido`, que solo se importa al medir.
"""

from ..comun.peticion import PeticionMal
from .codigos import CODIGOS, ORDEN, Parada
from .operacion import SinCadquery, medir

__all__ = ["medir", "CODIGOS", "ORDEN", "Parada", "PeticionMal", "SinCadquery"]
