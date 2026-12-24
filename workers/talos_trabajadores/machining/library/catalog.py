"""The parts of the library, without their shape: names, parameters with their limits, what matters in each and where its measures
come from. Within the limits every combination gives a good part (pruebas/machining/test_library.py makes the extreme ones)."""

from __future__ import annotations

from ..model import Text

SKF = "https://cdn.skfmediahub.skf.com/api/public/0901d196802809de/pdf_preview_medium/0901d196802809de_pdf_preview_medium.pdf"
ROBOTIS = "https://www.robotis.com/service/download.php?no=1986"
FEETECH = "http://cdn.sparkfun.com/datasheets/Robotics/FS5106B%20specs.pdf"
RASPBERRY = "https://datasheets.raspberrypi.com/rpi4/raspberry-pi-4-mechanical-drawing.pdf"


def _p(ident, en, es, default, low, high, step) -> dict:
    return {"id": ident, "name": Text(en, es), "unit": None if ident == "teeth" else "mm", "default": default, "min": low, "max": high,
            "step": step}


def _thickness(default, low, high) -> dict:
    return _p("thickness", "Thickness", "Grosor", default, low, high, 0.5)


def _part(ident, subsystem, name, description, params, critical, *, material="al6061", holding=None, difficulty=1,
          sources=()) -> dict:
    """`holding`: how it has to be held, if flat jaws do not do; None, as the person likes."""
    return {"id": ident, "name": Text(*name), "subsystem": subsystem, "description": Text(*description), "params": params,
            "material": material, "holding": holding, "difficulty": difficulty, "needs": "router3", "critical": [Text(*c) for c in critical],
           "sources": list(sources)}


SEAT_608 = ("Ø22 H7 seat: the 608 bearing goes in by hand, without play you can feel.",
            "Alojamiento de Ø22 H7: el rodamiento 608 entra a mano, sin juego que se note.")
SEAT_6800 = ("Ø19 H7 seat: the 6800 bearing goes in by hand, without play you can feel.",
             "Alojamiento de Ø19 H7: el rodamiento 6800 entra a mano, sin juego que se note.")

PARTS = [
    _part("hip_plate", "structure", ("Hip plate", "Placa de cadera"),
          ("Carries the hip axis on a 608 bearing, with four M3 threads around it and two windows to save weight.",
           "Lleva el eje de la cadera en un rodamiento 608, con cuatro roscas M3 alrededor y dos ventanas para quitar peso."),
          [_p("length", "Length", "Largo", 100, 80, 140, 1), _p("width", "Width", "Ancho", 70, 60, 90, 1), _thickness(10, 8, 13.5)],
          [SEAT_608, ("Thickness under the bearing: at least 1 mm is left.", "Grosor bajo el rodamiento: queda 1 mm como poco.")],
          difficulty=2, sources=[SKF]),
    _part("femur", "structure", ("Femur", "Fémur"),
          ("Link from the hip to the knee: horn of an XL330 servo at one end and a 6800 bearing at the other.",
           "Barra de la cadera a la rodilla: plato de un servo XL330 en una punta y rodamiento 6800 en la otra."),
          [_p("length", "Distance between axes", "Distancia entre ejes", 120, 80, 200, 1), _thickness(8, 7, 9)],
          [("Distance between axes: it sets the length of the step.", "Distancia entre ejes: de ella sale el largo del paso."), SEAT_6800,
           ("Four holes on a Ø12 circle: they have to match the servo's horn.",
            "Cuatro agujeros en un círculo de Ø12: tienen que casar con el plato del servo.")],
          holding="tabs", difficulty=2, sources=[ROBOTIS, SKF]),
    _part("tibia", "structure", ("Tibia", "Tibia"),
          ("Tapered link from the knee to the ankle, hollowed on one side, with a pin hole at the ankle.",
           "Barra que se estrecha de la rodilla al tobillo, vaciada por un lado, con agujero para el pasador del tobillo."),
          [_p("length", "Distance between axes", "Distancia entre ejes", 140, 90, 220, 1), _thickness(10, 8, 13.5),
           _p("ankle_pin", "Ankle pin diameter", "Diámetro del pasador del tobillo", 8, 7, 10, 1)],
          [("Ankle hole H7: with a plain drill the ankle has play.",
            "Agujero del tobillo H7: con una broca corriente, el tobillo tiene juego."),
           ("Floor of the hollow: 3 mm, it bends if you go through it with too much depth of cut.",
            "Suelo del vaciado: 3 mm, se dobla si se aprieta de más al acabarlo.")],
          holding="tabs", difficulty=2),
    _part("ankle_bracket", "structure", ("Ankle bracket", "Soporte de tobillo"),
          ("One side of the ankle: a plate with a 6800 bearing and four M3 threads, and a low foot with two screws. Two of them, face to "
           "face on the foot sole of this library, hold both ends of the shaft.",
           "Un lado del tobillo: placa con un rodamiento 6800 y cuatro roscas M3, y un pie bajo con dos tornillos. Dos de ellos, uno "
           "frente a otro sobre la planta del pie de este catálogo, sujetan las dos puntas del eje."),
          [_p("width", "Width", "Ancho", 44, 36, 60, 1), _p("axis", "Height of the axis", "Altura del eje", 30, 24, 50, 1),
           _p("foot", "How far the foot sticks out", "Lo que sale el pie", 12, 10, 14, 0.5), _thickness(8, 7, 10)],
          [SEAT_6800, ("Foot square to the plate: the ankle tilts by whatever it is off.",
                       "Pie a escuadra con la placa: lo que se desvíe, se inclina el tobillo."),
           ("Height of the axis: the two of an ankle have to be made alike.",
            "Altura del eje: los dos de un tobillo tienen que salir iguales.")],
          difficulty=2, sources=[SKF]),
    _part("foot_sole", "structure", ("Foot sole", "Planta del pie"),
          ("Sole with four M4 threads for the ankle, hollowed on top, and four seats underneath for rubber studs.",
           "Suela con cuatro roscas M4 para el tobillo, vaciada por arriba, y cuatro alojamientos debajo para tacos de goma."),
          [_p("length", "Length", "Largo", 120, 90, 160, 1), _p("width", "Width", "Ancho", 60, 45, 80, 1), _thickness(8, 6, 12)],
          [("The underside has to be flat: the robot stands on it.",
            "La cara de abajo tiene que quedar plana: el robot se apoya en ella.")]),
    _part("servo_bracket", "servo_mounts", ("Servo bracket (XL330)", "Soporte de servo (XL330)"),
          ("Angle bracket for a ROBOTIS XL330 servo: four screws on its front, clearance for the horn and a flange with two M3 threads.",
           "Escuadra para un servo ROBOTIS XL330: cuatro tornillos en su frente, paso para el plato y un ala con dos roscas M3."),
          [_p("width", "Width", "Ancho", 26, 24, 40, 1), _p("flange", "Height of the flange", "Alto del ala", 20, 16, 26, 1),
           _thickness(4, 3, 6)],
          [("Holes at 16 × 30 mm, as in the drawing of the servo: 0.2 mm off and the screws do not go in.",
            "Agujeros a 16 × 30 mm, como en el plano del servo: con 0,2 mm de error los tornillos no entran."),
           ("Ø17 clearance: the horn (Ø16) turns inside.", "Paso de Ø17: el plato (Ø16) gira dentro.")], difficulty=2, sources=[ROBOTIS]),
    _part("servo_bracket_std", "servo_mounts", ("Standard servo plate", "Placa para servo estándar"),
          ("Plate with a window for a standard size servo, held by its four ears. The measures are those of a FEETECH FS5106B: check "
           "yours.",
           "Placa con ventana para un servo de tamaño estándar, sujeto por sus cuatro orejas. Las medidas son las del FEETECH FS5106B: "
           "comprueba el tuyo."),
          [_p("body_length", "Servo body length", "Largo del cuerpo del servo", 40.8, 38, 42, 0.1),
           _p("body_width", "Servo body width", "Ancho del cuerpo del servo", 20.1, 19, 21, 0.1),
           _p("holes", "Distance between ear holes", "Distancia entre los agujeros de las orejas", 49.5, 48.5, 52, 0.1),
           _thickness(5, 4, 8)],
          [("Window 0.6 mm larger than the servo's body: measure yours.", "Ventana 0,6 mm mayor que el cuerpo del servo: mide el tuyo.")],
          sources=[FEETECH]),
    _part("motor_mount", "motor_mounts", ("Brushless motor mount", "Soporte de motor sin escobillas"),
          ("Square plate with four counterbored holes on the motor's circle and four M4 threads at the corners.",
           "Placa cuadrada con cuatro agujeros en el círculo del motor, con la cabeza del tornillo hundida, y cuatro roscas M4 en las "
           "esquinas."),
          [_p("bolt_circle", "Bolt circle of the motor", "Círculo de tornillos del motor", 25, 19, 40, 0.5),
           _p("shaft_hole", "Hole for the shaft", "Agujero para el eje", 8, 5, 10, 0.5), _thickness(6, 5, 10)],
          [("Bolt circle: the default is a round figure, not a given motor's. Take it from the drawing of yours.",
            "Círculo de tornillos: el valor de partida es redondo, no de un motor concreto. Sácalo del plano del tuyo.")]),
    _part("bearing_608", "bearing_housings", ("608 bearing housing", "Alojamiento de rodamiento 608"),
          ("Flat housing for a 608 bearing (8 × 22 × 7 mm) with four screws.",
           "Alojamiento plano para un rodamiento 608 (8 × 22 × 7 mm) con cuatro tornillos."),
          [_p("length", "Length", "Largo", 50, 42, 70, 1), _p("width", "Width", "Ancho", 36, 34, 50, 1), _thickness(10, 9, 16)],
          [SEAT_608, ("Seat 7 mm deep: the bearing is left flush.", "Alojamiento de 7 mm de hondo: el rodamiento queda enrasado.")],
          sources=[SKF]),
    _part("bearing_6800", "bearing_housings", ("6800 pillow block", "Soporte de pie para rodamiento 6800"),
          ("Standing housing for a 6800 bearing (10 × 19 × 5 mm), screwed down by its feet.",
           "Soporte de pie para un rodamiento 6800 (10 × 19 × 5 mm), que se atornilla por las patas."),
          [_p("length", "Length", "Largo", 60, 56, 80, 1), _p("centre", "Height of the axis", "Altura del eje", 20, 18, 40, 1),
           _thickness(10, 9, 14)],
          [SEAT_6800, ("Height of the axis: two of them on one shaft have to be made alike.",
                       "Altura del eje: si van dos en el mismo eje, tienen que salir iguales.")],
          difficulty=2, sources=[SKF]),
    _part("chassis_plate", "plates", ("Chassis plate", "Placa de chasis"),
          ("Body plate with M2.5 threads for a Raspberry Pi 4 board, side slots and four screws at the corners.",
           "Placa del cuerpo con roscas M2.5 para una placa Raspberry Pi 4, ranuras a los lados y cuatro tornillos en las esquinas."),
          [_p("length", "Length", "Largo", 140, 100, 200, 1), _p("width", "Width", "Ancho", 90, 70, 120, 1), _thickness(4, 3, 8)],
          [("Holes at 58 × 49 mm, as in the drawing of the board.", "Agujeros a 58 × 49 mm, como en el plano de la placa."),
           ("Thin and large: hold it down in the middle too, or it vibrates.",
            "Fina y grande: sujétala también por el centro, o vibra.")], sources=[RASPBERRY]),
    _part("spur_gear", "gears", ("Spur gear", "Engranaje recto"),
          ("Involute gear, 20° pressure angle, and an H7 bore. From about module 3, a 3 mm end mill cuts it: that is why its "
           "root radius is large.",
           "Engranaje de evolvente, ángulo de presión de 20°, y agujero H7. Desde módulo 3, más o menos, lo hace una fresa de 3 mm: "
           "por eso lleva un radio grande al pie del diente."),
          [_p("module", "Module", "Módulo", 3, 2.75, 4, 0.25), _p("teeth", "Teeth", "Dientes", 20, 18, 40, 1),
           _p("width", "Width", "Ancho", 8, 5, 8, 0.5), _p("bore", "Bore", "Agujero", 8, 5, 12, 1)],
          [("Root radius larger than usual: it leaves the working flank free, but the strength of the tooth has not been calculated.",
            "Radio de pie mayor de lo normal: deja libre el flanco que trabaja, pero la resistencia del diente no está calculada."),
           ("Bore H7: it centres the gear; whatever it is off, the teeth press and loosen on every turn.",
            "Agujero H7: centra el engranaje; lo que se desvíe, los dientes aprietan y aflojan en cada vuelta.")],
          material="pom", holding="tabs", difficulty=3),
    _part("pulley", "pulleys", ("Flat belt pulley", "Polea para correa plana"),
          ("Drum with a flange on one side and three M3 threads to screw a loose flange to the other: that way it is milled from above.",
           "Tambor con pestaña por un lado y tres roscas M3 para atornillar una pestaña suelta al otro: así se fresa desde arriba."),
          [_p("drum", "Drum diameter", "Diámetro del tambor", 36, 24, 60, 1),
           _p("belt", "Belt width", "Ancho de la correa", 10, 6, 11.5, 0.5), _p("bore", "Bore", "Agujero", 8, 7, 10, 1)],
          [("Bore H7 and drum in the same setup: if not, the belt wanders.",
            "Agujero H7 y tambor en el mismo montaje: si no, la correa se va.")],
          holding="tabs"),
    _part("cover", "covers", ("Cover", "Tapa"),
          ("Lid hollowed inside, with four countersunk M3 screws.", "Tapa vaciada por dentro, con cuatro tornillos M3 avellanados."),
          [_p("length", "Length", "Largo", 80, 50, 120, 1), _p("width", "Width", "Ancho", 60, 45, 90, 1), _thickness(5, 4, 10)],
          [("2 mm floor: hold it all over its surface (tape or vacuum), or it lifts.",
            "Suelo de 2 mm: sujétala por toda la cara (cinta o vacío), o se levanta.")],
          material="pom"),
]
