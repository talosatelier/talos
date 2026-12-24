"""El trabajador que arranca el núcleo (core/README.md): `python -m talos_trabajadores.simula <request.json>
<output/>`.

Escribe en `output/` `progress.jsonl`, `model.xml` y `loads.json` (si llega a hacerlos) y `receipt.json` (temporal +
cambio de nombre: entero o ausente). Sale con 0 siempre que haya escrito un recibo. Sin recibo: 2 con una línea en
stderr si la petición no tiene la forma de la orden o falta cadquery o mujoco; 1 con un fallo nuestro (traza en
stderr); 128 + señal con SIGTERM / SIGINT."""

from __future__ import annotations

from ..comun.trabajador import correr
from .codigos import ORDEN
from .operacion import SinDependencia, simula


def main(argv=None) -> int:
    return correr(argv, ORDEN,
                  lambda trabajo, base, salida, progreso: simula(trabajo, base, salida, progreso=progreso),
                  sin_recibo=(SinDependencia,))
