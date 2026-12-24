"""La puerta de «listo para imprimir» encima del análisis crudo del G-code (procede de la puerta 2.5.0).

Pone niveles (falla | to_review) a los hallazgos de gcode_fino, los agrupa en grupos (G-xx-…), familias (F-xx-…) y
zonas (Z-…) con identificador estable, da un resumen acotado (< 8000 caracteres; el recibo completo, a fichero),
consulta un recibo guardado sin recalcular y lleva los aceptados con motivo, que caducan con la huella (geometría,
proceso, ajustes de laminado). Ninguna ruta del equipo en el recibo ni en el resumen: van relativas a la carpeta base.

Módulos: `niveles` (falla | to_review, cobertura, vistas), `grupos` (grupos, familias y zonas: `enriquecer`),
`evaluacion` (`mirar`, `evaluar`, caducidad, `aceptar`), `aceptados` (el fichero en disco, con cerrojo), `recibo`
(`leer_recibo`, `guardar`), `resumen` (`resumen_json`, el recibo pequeño, y `resumen_texto`), `consulta`
(`consultar`, `salida_consulta`), `explicar` y `orden` (`python -m talos_trabajadores.puerta`).
"""

from .aceptados import FORMATO_ACEPTADOS, leer_aceptados
from .comun import VERSION, VERSION_ORIGEN, Error, hoy
from .consulta import consultar, salida_consulta
from .evaluacion import aceptar, evaluar, mirar
from .explicar import TEMAS, explicar
from .grupos import enriquecer
from .recibo import guardar, leer_recibo
from .resumen import resumen_json, resumen_texto

__all__ = ["mirar", "evaluar", "enriquecer", "aceptar", "leer_aceptados", "leer_recibo", "guardar", "resumen_json",
           "resumen_texto", "consultar", "salida_consulta", "explicar", "hoy", "Error", "TEMAS", "VERSION",
           "VERSION_ORIGEN", "FORMATO_ACEPTADOS"]
