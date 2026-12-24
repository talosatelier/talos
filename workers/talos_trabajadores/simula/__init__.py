"""La orden «simula» (contracts/commands/simulate.json): del conjunto (`talos-assembly/1`) al MJCF de MuJoCo con las
masas de los recibos de `medir`, las fichas y los tornillos; el par que pide cada junta para sostener cada postura
quieta (`mj_inverse`) frente al par de bloqueo de su actuador; y el fichero de cargas (`talos-loads/1`) con lo que
pasa por cada corte entre cuerpos, para `aguanta`.

Módulos: `operacion` (`simula`: petición del trabajador → recibo), `peticion`, `masas` (cada masa con su centro, su
inercia y de dónde sale), `modelo` (el MJCF, MuJoCo y el barrido), `cortes` (la estática de cada corte y el fichero de
cargas), `codigos` y `recibo`. Lee el conjunto, las fichas y los grupos rígidos por el mismo camino que `encaja`."""

from ..comun.peticion import PeticionMal
from .codigos import CODIGOS, ORDEN, PRECEDENCIA, Parada
from .operacion import SinDependencia, simula

__all__ = ["simula", "CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "PeticionMal", "SinDependencia"]
