"""The examples: designs that TALOS makes itself, with their mechanics. Nobody has built them."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

from ..reading import Text

ALL = {
    "foc_biped": (Text("Biped with ten FOC motors", "Bípedo de diez motores FOC"),
                  Text("It is an example: nobody has built it. The emergency stop does not cut the current of the motors: it tells the power board to do it. The fuse of the "
                       "motors, of 15 A, cuts a short circuit, but not a fault of 14 A that goes on, and a cautious table gives its 18 AWG wires 5 A. "
                       "The emergency stop leaves the computer on, and the small switch of that board has to stay off, or it does nothing. "
                       "Ten joints with a driver on each motor, two CAN-FD buses, a Raspberry Pi and an inertial sensor. Those 5 A are of a "
                       "wire in a cable with others; alone and in the open, another table gives it 16. At 16.5 A that fuse holds 100 hours, and at 20 it may take ten minutes, says its "
                       "sheet. For it to be so small, each driver has a limit of 20 W, and each of those wires carries 2.2 A, or 1.1. That limit and that of 9 A are ours. To give those 9 A by a phase the drivers need "
                       "cooling, and nobody has looked at it here: their maker gives 5 A without it and 14 A with it. The motors are not a real model, and its shells are a drawing: whether they hold, come apart or print has "
                       "not been looked at. The ground goes by a single path, that of the supply, as the "
                       "maker of the drivers asks: the CAN cables carry none, and the USB ones do, since it is the only ground of the CAN adapters. How thick "
                       "the wires are comes from datasheets: silicone up to 20 AWG, and from 24 to 28 AWG others with a thinner insulation, since the small "
                       "connectors do not take that of silicone. "
                       "It is only drawn standing, with the wires inside the shells. With the knee and the hip moved they may be too short, or rub.",
                       "Es un ejemplo: nadie lo ha construido. La seta de emergencia no corta la corriente de los motores: le dice a la placa de potencia que lo haga. El fusible de "
                       "los motores, de 15 A, corta un cortocircuito, pero no una avería de 14 A que dure, y a sus hilos de AWG 18 una tabla prudente les da 5 A. "
                       "La seta deja encendido el ordenador, y el interruptor pequeño de esa placa tiene que quedarse apagado, o la seta no hace nada. "
                       "Diez articulaciones con un driver en cada motor, dos buses CAN-FD, una Raspberry Pi y un sensor inercial. Esos 5 A son de un "
                       "hilo en un cable con otros; solo y al aire, otra tabla le da 16. Con 16,5 A ese fusible aguanta 100 horas, y con 20 puede tardar diez minutos, dice su "
                       "hoja. Para que sea tan pequeño, cada driver tiene un límite de 20 W, y por cada uno de esos hilos van 2,2 A, o 1,1. Ese límite y el de 9 A son nuestros. Para dar esos 9 A por fase, los drivers "
                       "necesitan refrigeración, y aquí nadie la ha mirado: su fabricante da 5 A sin ella y 14 A con ella. Los motores no son un modelo real, y sus carcasas son un dibujo: no se ha mirado si aguantan, si "
                       "se desmontan ni si se imprimen. La masa va por un solo camino, el de la alimentación, como "
                       "pide el fabricante de los drivers: los cables CAN no la llevan, y los USB sí, porque es la única masa de los adaptadores CAN. El "
                       "grueso de los hilos sale de hojas de datos: silicona hasta AWG 20, y de AWG 24 a 28 otros con la funda más fina, porque en los conectores "
                       "pequeños no cabe la de silicona. Solo está dibujado de pie, con los hilos por dentro de las carcasas. Con la rodilla y la "
                       "cadera movidas, puede que no les llegue el largo, o que rocen.")),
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
