"""El trabajador que arranca el núcleo (nucleo/README.md): `python -m talos_trabajadores.se_imprime <peticion.json>
<salida/>`.

Escribe en `salida/` `progreso.jsonl` (una línea {etapa, de, texto} por etapa) y `recibo.json` (temporal + cambio de
nombre: entero o ausente). Sale con 0 siempre que haya escrito un recibo, también con veredicto `falla` o
`rechazado` (el código del veredicto lo pone el núcleo). Sin recibo y con código ≠ 0: la petición no tiene la forma de
la orden, le falta la copia de una entrada (fallo interno: el núcleo las copia antes), no hay laminador o llega una
pieza en STEP y falta cadquery (2, una línea en stderr), Bambu Studio murió por una señal o falta sitio en disco (2, una
línea en stderr: es pasajero, el núcleo lo cierra como «caida» y se puede reintentar), un fallo nuestro (1, traza en
stderr: el núcleo lo cierra como «caida»), o SIGTERM / SIGINT (128 + señal: Bambu Studio parado, sus carpetas borradas
y nada a medias)."""

from __future__ import annotations

from ..comun.trabajador import correr
from .codigos import ORDEN
from .operacion import LaminadoPasajero, SinCadquery, SinLaminador, se_imprime
from .peticion import PeticionMal


def main(argv=None) -> int:
    return correr(argv, ORDEN, lambda trabajo, base, salida, progreso: se_imprime(trabajo, base, salida,
                                                                                    progreso=progreso),
                  sin_recibo=(PeticionMal, SinLaminador, SinCadquery),
                  pasajeros={LaminadoPasajero: "fallo pasajero del laminador"},
                  al_interrumpir="Bambu Studio parado")
