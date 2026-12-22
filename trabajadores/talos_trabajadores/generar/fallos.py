"""Lo que `generar` contesta cuando no puede: un código y una frase en llano para la ventana."""

from __future__ import annotations


class Fallo(Exception):
    """No se puede calcular: salida 1 (contrato `generar-simulacion-v1`)."""
    salida = 1

    def __init__(self, codigo: str, texto: str):
        super().__init__(texto)
        self.codigo, self.texto = codigo, texto


class PeticionMala(Fallo):
    """Lo que se pide no existe o no tiene sentido: salida 2."""
    salida = 2
