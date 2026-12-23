"""La parada con un código del contrato y la frase del código con los valores medidos."""

from __future__ import annotations


class Parada(Exception):
    """La operación se para aquí: el recibo sale con este código y estos valores."""

    def __init__(self, codigo: str, **valores):
        super().__init__(codigo)
        self.codigo = codigo
        self.valores = valores


def frase(plantilla: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    limpios = {k: (v.rstrip(" .") if isinstance(v, str) else v) for k, v in valores.items()}
    return plantilla.format(**limpios)
