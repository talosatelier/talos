"""La orden «encaja» (contracts/commands/fits.json): comprueba que un conjunto (`talos-assembly/1`) encaja con OCCT
—choques en posición montada, cada tornillo por sus agujeros, alineado con su fijación y con un largo que cabe,
holguras con nombre, cada junta barrida en su rango y la secuencia de montaje recorrida hacia atrás— y devuelve el
recibo del contrato.

Módulos: `operacion` (`encaja`, la función: petición del trabajador → recibo), `peticion` (leer y validar
`talos-job/1`), `conjunto` (leer y validar el conjunto, sin OCCT), `geometria` (los cuerpos y las medidas con
OCCT), `codigos` (la lista cerrada del contrato, su precedencia y el mensaje), `recibo` (umbrales con su origen,
herramientas, alcance) y `trabajador` (`python -m talos_trabajadores.encaja <request.json> <output/>`, el proceso que
arranca el núcleo). OCCT se importa solo al medir.
"""

from ..comun.peticion import PeticionMal
from .codigos import CODIGOS, ORDEN, PRECEDENCIA, Parada
from .operacion import SinCadquery, encaja

__all__ = ["encaja", "CODIGOS", "ORDEN", "PRECEDENCIA", "Parada", "PeticionMal", "SinCadquery"]
