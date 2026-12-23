"""Errores del laminado. Cada uno lleva un mensaje llano para quien llama; la operación saca de su clase el código del
contrato (`contracts/ordenes/se_imprime.json`)."""

from __future__ import annotations

from pathlib import Path


class ErrorLaminado(Exception):
    """Base de todos los errores del laminado: entrada mala, laminador que falta o que falla."""


class ProyectoInvalido(ErrorLaminado, ValueError):
    """El 3MF no existe, está dañado o no es un proyecto de Bambu Studio (le falta Metadata/project_settings.config)."""


class ProyectoNoAdmitido(ProyectoInvalido):
    """Proyecto que esta herramienta no sabe tratar todavía: más de un objeto o de un <item> en la placa, o su objeto
    escalado, girado o en espejo (alguna transformación que no es una traslación pura)."""


class PiezaNoExiste(ProyectoInvalido):
    """Una de las piezas STL que se piden no existe."""


class FormatoNoAdmitido(ProyectoInvalido):
    """Una de las piezas no es un STL que se pueda leer."""


class CambioInvalido(ErrorLaminado, ValueError):
    """Un cambio `clave=valor` que no se puede aplicar al proyecto."""


class AjusteDesconocido(CambioInvalido):
    """Cambio con una clave que no está en el proyecto: no se ignora (el laminado no sería el pedido)."""


class PiezaNoCabe(ErrorLaminado, ValueError):
    """Las piezas, puestas donde está el objeto del proyecto (no se recolocan: --arrange 0), se salen de la cama o pasan
    del alto de impresión del proyecto."""


class PiezaNoApoya(ErrorLaminado, ValueError):
    """El punto más bajo del conjunto de las piezas, puesto donde está el objeto del proyecto (no se recoloca), no está
    en la cama (z = 0): hundido, Bambu Studio lamina solo lo de encima; flotando, no lamina nada."""


class LaminadorNoDisponible(ErrorLaminado, RuntimeError):
    """No hay programa laminador: no se dio la ruta (argumento ni variable BAMBU_APPIMAGE), o no existe o no se puede
    ejecutar, o no arranca (sale con 126 o 127; o la carpeta de trabajo tiene lo que el AppRun del AppImage no aguanta:
    bambu.NO_AGUANTA)."""


class LaminadoFallido(ErrorLaminado, RuntimeError):
    """Bambu Studio no se pudo lanzar, salió con código ≠ 0, no dejó G-code o se pasó de tiempo. `log`: su salida
    entera."""

    def __init__(self, mensaje: str, log: Path | None = None):
        super().__init__(mensaje)
        self.log = log


class LaminadorCaido(LaminadoFallido):
    """Bambu Studio murió por una señal (código < 0: SIGSEGV, SIGXFSZ con el disco lleno…) o se quedó sin sitio en disco
    (ENOSPC, EFBIG): un fallo pasajero del equipo, no de la petición; volver a laminar puede dar otra cosa."""
