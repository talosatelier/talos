"""Análisis crudo del G-code de un 3MF laminado, capa a capa, contra el CAD (procede de gcode_fino 2.5.0).

Se miran TODAS las partes normales del 3MF: la que casa con un STL, contra él (un STL que casa con varias copias
iguales, contra todas); las demás, contra su propia malla del 3MF. Con `solo_stl`, solo las de los STL y el resultado
es PARCIAL. Casar un STL: misma caja, todos los vértices y centroides de cara a < 0,01 mm de la otra malla en los dos
sentidos (o de su superficie, si la teselación es otra) y volumen y área a < 0,1 %; misma caja y otra forma → «no es la
versión laminada».

Comprobaciones (cada una con su veredicto pasa | falla | no_evaluado; umbrales con su origen en el recibo):
1. paredes   — zonas de la sección más finas que zona_pared: perímetros completos que cruzan cada transversal.
2. huecos    — huecos del CAD más estrechos que hueco_min y cuánto de su línea media tapan los cordones.
3. detalle   — banda de contorno del CAD sin plástico de la pieza.
4. detalle_z — CAD más fino que la capa (entre dos planos medios) sin plástico.
5. sobra     — plástico de pieza fuera del CAD.
6. anchos    — tramos con `; LINE_WIDTH:` por debajo de ancho_min.
Con varios objetos en la placa, detalle, detalle_z y paredes usan solo los cordones del objeto de la pieza.

Módulos: `lectura` (3MF, cabecera, capas, tramos), `mallas` (partes del 3MF y colocación de los STL), `geometria`,
`capa` (estado de la capa y recibo de un hallazgo), una por comprobación (`paredes`, `huecos`, `detalle` con
detalle_z, `sobra`, `anchos`), `umbrales`, `proceso` (reglas con nombre), `huella`, `analisis` (`analizar`), `texto`,
`orden` (`python -m talos_trabajadores.gcode_fino`) y `mutaciones` (cambiar el G-code de un 3MF, para las pruebas).
"""

from .analisis import analizar, ruta_para_recibo
from .lectura import NoEvaluable
from .metodo import REGLAS, VERSION_ORIGEN
from .proceso import ProcesoRoto
from .texto import texto

__all__ = ["analizar", "ruta_para_recibo", "texto", "NoEvaluable", "ProcesoRoto", "REGLAS", "VERSION_ORIGEN"]
