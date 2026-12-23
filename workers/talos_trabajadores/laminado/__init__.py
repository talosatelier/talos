"""Laminado con Bambu Studio por línea de órdenes (sin interfaz, sin sesión, sin red, sin la configuración del usuario).

Se lamina un proyecto 3MF con SUS ajustes, opcionalmente con cambios `clave=valor` y con piezas STL metidas en su
único objeto, y se dice si los ajustes llegaron a la cabecera del G-code. Módulos:
- `bambu`: lanzar Bambu Studio aislado (HOME, XDG_*, TMPDIR, --datadir por llamada) y pararlo con su grupo.
- `proyecto`: leer y escribir el proyecto 3MF con las piezas.
- `ajustes`: ajustes del proyecto frente a la cabecera del G-code.
- `resultado`: tiempo, gramos, capas y versión del 3MF laminado.
- `laminar`: `laminar_proyecto`, la función principal. `orden`: la orden de terminal (`python -m …laminado`).
"""

from .ajustes import cabecera_gcode, comparar_ajustes
from .bambu import limpiar_restos, ruta_programa
from .errores import AjusteDesconocido, CambioInvalido, ErrorLaminado, FormatoNoAdmitido, LaminadoFallido, \
    LaminadorCaido, LaminadorNoDisponible, PiezaNoApoya, PiezaNoCabe, PiezaNoExiste, ProyectoInvalido, \
    ProyectoNoAdmitido
from .laminar import HERRAMIENTA, laminar_proyecto
from .resultado import leer_3mf

__all__ = [
    "laminar_proyecto", "comparar_ajustes", "cabecera_gcode", "leer_3mf", "ruta_programa", "limpiar_restos",
    "HERRAMIENTA", "ErrorLaminado", "ProyectoInvalido", "ProyectoNoAdmitido", "PiezaNoExiste", "FormatoNoAdmitido",
    "CambioInvalido", "AjusteDesconocido", "PiezaNoCabe", "PiezaNoApoya", "LaminadorNoDisponible", "LaminadoFallido",
    "LaminadorCaido",
]
