"""La orden «¿se imprime?» (contracts/ordenes/se_imprime.json): lamina la pieza con el proyecto que se le da y mira el
G-code con la puerta; devuelve el recibo del contrato.

Módulos: `operacion` (`se_imprime`, la función: petición del trabajador → recibo), `peticion` (leer y validar
`talos-trabajo/1`), `codigos` (la lista cerrada del contrato, su precedencia y el mensaje), `recibo` (umbrales con su
origen, herramientas, alcance, datos del laminado) y `trabajador` (`python -m talos_trabajadores.se_imprime
<peticion.json> <salida/>`, el proceso que arranca el núcleo).
"""

from .codigos import CODIGOS, ORDEN, PRECEDENCIA, Parada
from .operacion import ErrorInterno, LaminadoPasajero, SinLaminador, se_imprime
from .peticion import PeticionMal

__all__ = ["se_imprime", "CODIGOS", "PRECEDENCIA", "ORDEN", "Parada", "PeticionMal", "SinLaminador", "LaminadoPasajero",
           "ErrorInterno"]
