"""The examples: designs that TALOS makes itself, with their mechanics. Nobody has built them."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

from ..reading import Text

ALL = {
    "foc_biped": (Text("Biped with ten FOC motors", "Bípedo de diez motores FOC"),
                  Text("Ten joints with a driver on each motor, two CAN-FD buses, a Raspberry Pi and an inertial sensor. The emergency stop does not cut "
                       "the current of the motors: it tells the power board to do it, and leaves the computer on. The small switch of that board has "
                       "to stay off, or the emergency stop does nothing. It is an example: nobody has built it. The motors are not a real model, "
                       "the limits of 40 W and 9 A in each one are ours, and its shells are a drawing: whether they hold, come apart or print has not been "
                       "looked at. The 30 A fuse does not protect the 18 AWG wires that go to the motors: with a fault that asks for 25 A it does not blow, "
                       "and they carry five times what a cautious table gives them in a cable. The ground goes by a single path, that of the supply, as the "
                       "maker of the drivers asks: the CAN cables carry none, and the USB ones do, since it is the only ground of the CAN adapters. How thick "
                       "the wires are comes from datasheets: silicone up to 20 AWG, and from 24 to 28 AWG others with a thinner insulation, since the small "
                       "connectors do not take that of silicone. "
                       "The wires go inside the shells as it is drawn, standing. With the knee and the hip moved nothing is checked: neither whether "
                       "they have enough length, nor whether they rub.",
                       "Diez articulaciones con un driver en cada motor, dos buses CAN-FD, una Raspberry Pi y un sensor inercial. La seta de emergencia no "
                       "corta la corriente de los motores: le dice a la placa de potencia que lo haga, y deja encendido el ordenador. El interruptor "
                       "pequeño de esa placa tiene que quedarse apagado, o la seta no hace nada. Es un ejemplo: nadie lo ha construido. Los motores no "
                       "son un modelo real, los límites de 40 W y 9 A en cada uno son nuestros, y sus carcasas son un dibujo: no se ha mirado si aguantan, si "
                       "se desmontan ni si se imprimen. El fusible de 30 A no protege los hilos de AWG 18 que van a los motores: con una avería que pida 25 A "
                       "no salta, y llevan cinco veces lo que les da una tabla prudente en un cable. La masa va por un solo camino, el de la alimentación, como "
                       "pide el fabricante de los drivers: los cables CAN no la llevan, y los USB sí, porque es la única masa de los adaptadores CAN. El "
                       "grueso de los hilos sale de hojas de datos: silicona hasta AWG 20, y de AWG 24 a 28 otros con la funda más fina, porque en los conectores "
                       "pequeños no cabe la de silicona. Los hilos van por dentro de las carcasas en la postura dibujada, de pie. Con la rodilla y la "
                       "cadera movidas no se comprueba nada: ni si les llega el largo, ni si rozan.")),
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
