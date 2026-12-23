"""La orden «aguanta» (contracts/ordenes/aguanta.json): con el fichero de cargas de `simula` (`talos-cargas/1`), el
conjunto, las medidas y los recibos de impresión, comprueba cada unión por fórmula (reparto entre tornillos, cizalla y
tracción del tornillo, aplastamiento, distancia al borde, arrancamiento) y las secciones de cada pieza impresa como
viga, con el material rebajado por el factor de carga y la orientación de las capas.

Módulos: `operacion` (`aguanta`: petición del trabajador → recibo), `peticion`, `cinematica` (la postura sin MuJoCo),
`uniones`, `secciones`, `geometria` (malla y cortes planos), `materiales` (la tabla y los admisibles), `esquema` (validar
sin jsonschema), `codigos` y `recibo`. Lee el conjunto, las fichas, los sólidos y las medidas por el camino de
`simula`."""

from ..comun.peticion import PeticionMal
from .codigos import CODIGOS, ORDEN, PRECEDENCIA, Parada
from .operacion import SinDependencia, aguanta

__all__ = ["aguanta", "CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "PeticionMal", "SinDependencia"]
