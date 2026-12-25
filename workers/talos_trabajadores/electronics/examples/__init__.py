"""The examples: designs that TALOS makes itself, with their mechanics. Nobody has built them."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

from ..reading import Text

ALL = {
    "foc_biped": (Text("Biped with ten FOC motors", "Bípedo de diez motores FOC"),
                  Text("Ten joints with a driver on each motor, two CAN-FD buses, a Raspberry Pi, an inertial sensor and an emergency stop that cuts "
                       "the motors and leaves the computer on. It is an example: nobody has built it. The motors are not a real model, and the "
                       "limit of 50 W on each one is ours.",
                       "Diez articulaciones con un driver en cada motor, dos buses CAN-FD, una Raspberry Pi, un sensor inercial y una seta de "
                       "emergencia que corta los motores y deja encendido el ordenador. Es un ejemplo: nadie lo ha construido. Los motores no son "
                       "un modelo real, y el límite de 50 W en cada uno es nuestro.")),
}


def entries() -> list:
    return [{"id": i, "name": n, "description": d} for i, (n, d) in ALL.items()]


def design(ident: str) -> dict:
    name, description = ALL[ident]
    return {"format": "talos-electronics/1", "id": ident, "name": name, "description": description, "built": False, "assembly": None,
            **import_module(f".{ident}", __name__).design()}


def mechanics(ident: str, folder: Path) -> list:
    """Leaves its solids in the folder, one binary STL each."""
    return import_module(f".{ident}", __name__).mechanics(folder)
