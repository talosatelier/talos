"""El trabajador que arranca el núcleo (nucleo/README.md): `python -m talos_trabajadores.medir <peticion.json>
<salida/>`.

Escribe en `salida/` `progreso.jsonl` (una línea {etapa, de, texto} por etapa), la malla que saca (`malla/`) y
`recibo.json` (temporal + cambio de nombre: entero o ausente). Sale con 0 siempre que haya escrito un recibo, también
con veredicto `rechazado`. Sin recibo: 2 con una línea en stderr si la petición no tiene la forma de la orden, le falta
la copia de una entrada o falta cadquery; 1 con un fallo nuestro (traza en stderr); 128 + señal con SIGTERM / SIGINT
(sin temporales de la malla a medias)."""

from __future__ import annotations

from ..comun.trabajador import correr
from .codigos import ORDEN
from .operacion import SinCadquery, medir


def main(argv=None) -> int:
    return correr(argv, ORDEN, lambda trabajo, base, salida, progreso: medir(trabajo, base, salida, progreso=progreso),
                  sin_recibo=(SinCadquery,))
