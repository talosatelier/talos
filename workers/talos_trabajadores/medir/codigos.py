"""Los códigos de «medir»: la lista cerrada de contracts/ordenes/medir.json copiada aquí (el paquete no lee el repo;
una prueba comprueba que es la misma, frase a frase) y el mensaje con los valores medidos. Las comprobaciones van en
orden y la primera que para, para (operacion.py): nunca aplican dos a la vez."""

from __future__ import annotations

from ..comun.codigos import Parada, frase

ORDEN = "medir"

# código → (veredicto, frase con {valores}, qué sí funcionaría o None)
CODIGOS = {
    "medido": ("pasa", "Medido: {volumen} mm³, {masa} g del laminado, centro de masas en {centro} mm.", None),
    "medido_sin_masa": ("a_mirar", "Medido: {volumen} mm³. Sin masa: falta el laminado de la malla.", None),
    "masa_incoherente": ("no_evaluable", "El laminado da {gramos} g y la pieza maciza pesaría {macizo} g como mucho.",
                         "Repetir `se_imprime` con la malla de esta medida y el material que toca; si el laminado lleva "
                         "soportes o balsa, mirar que el recibo los separe."),
    "solido_ilegible": ("rechazado", "No se puede leer el sólido: {motivo}.",
                        "Un STEP o un STL exportado entero, con su extensión (`.step` o `.stp`, `.stl`)."),
    "formato_no_admitido": ("rechazado", "{ruta} no es un STEP ni un STL.",
                            "Exportar la pieza a STEP (`.step` o `.stp`) o a STL (`.stl`)."),
    "solido_no_cerrado": ("rechazado", "El {fichero} no trae un sólido cerrado: {motivo}.",
                          "Coser las superficies en el CAD hasta tener un sólido con volumen."),
    "varios_solidos": ("rechazado", "El {fichero} trae {n} sólidos y una pieza es uno solo.",
                       "Unirlos en el CAD si son la misma pieza, o un fichero (STEP o STL) por pieza."),
    "malla_de_otro_solido": ("rechazado", "La malla no es de este sólido: {motivo}.",
                             "La malla que sacó `medir` para este mismo STEP, o repetir sin `malla`."),
    "impresion_sin_malla": ("rechazado", "El recibo de impresión laminó una malla y no se dio `malla`.",
                            "Pasar también la malla que se laminó, o laminar este mismo STEP con `se_imprime` y dar "
                            "solo su recibo."),
    "impresion_de_otra_malla": ("rechazado", "El recibo de impresión laminó otra malla (huella {huella}).",
                                "El recibo de `se_imprime` de esta misma malla."),
    "impresion_invalida": ("rechazado", "El recibo de impresión no vale: {motivo}.",
                           "Un recibo de `se_imprime` con laminado terminado (trae los gramos)."),
}

__all__ = ["CODIGOS", "ORDEN", "Parada", "mensaje"]


def mensaje(codigo: str, valores: dict) -> str:
    """La frase del código con los valores medidos (sin el punto final repetido de un motivo que ya lo trae)."""
    return frase(CODIGOS[codigo][1], valores)
