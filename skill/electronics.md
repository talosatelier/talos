# Electronics: boards, cables and power

You write one JSON file, and the «Electronics» page of the app draws it in 3D and as a schematic. No stage, no
receipt, no `talos explain`.

**TALOS only draws the design. It does not check whether it is right or dangerous.** Tell the person so every time you hand one
over, and that before connecting a battery they should measure the wiring with a multimeter and have someone who knows
electronics look at the design. Say which figures come from a datasheet and which are assumed: the design has no field for that,
so it goes in its `description` and in what you say. Never say that it works, that it is safe or that TALOS has checked it.

## The file

- `electronics/<id>.json` in the project folder. `<id>`: small letters without accents, digits, `-` and `_`, 64 at most, and the
  first one a letter or a digit. The `id` inside is the same.
- **Every field below is required**, also when it is null, `[]` or `{}`. No other field is allowed, and JSON has no comments.
- Texts for people (`name`, `description`, `label`) go in both `en` and `es`, each of 1 to 2000 characters and **with no line break**.
  The `name` of a line is one text. Millimetres. The frame is that of the assembly, Z up; without one, choose it and say it in `description`.

This one is whole and valid: a computer and a motion sensor joined by I2C.
```json
{"format": "talos-electronics/1", "id": "imu-bench",
 "name": {"en": "Motion sensor on a Pi", "es": "Sensor de movimiento en una Pi"},
 "description": {"en": "Pins and voltages: from the datasheets. Assumed: where each board is, the gauge, the thickness of the wires and their path. What feeds the Pi is not drawn.",
                 "es": "Patillas y voltajes: de las hojas de datos. Supuesto: dónde está cada placa, la sección, el grosor de los hilos y su recorrido. Lo que alimenta la Pi no está dibujado."},
 "built": false, "assembly": null, "components": [
  {"id": "pi", "part": "raspberry-pi-zero-2-w", "label": {"en": "Computer", "es": "Ordenador"}, "position_mm": [0, 0, 0], "rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "body": null, "settings": {}},
  {"id": "imu", "part": "adafruit-4754-bno085", "label": {"en": "Motion sensor", "es": "Sensor de movimiento"}, "position_mm": [-20, 50, 0], "rotation": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "body": null, "settings": {"i2c_address": 74}}],
 "nets": [
  {"id": "v3", "name": "3V3", "function": "power", "voltage_v": 3.3, "pins": ["pi:J8.1", "imu:JP1.1"]},
  {"id": "gnd", "name": "GND", "function": "ground", "voltage_v": 0, "pins": ["pi:J8.6", "imu:JP1.3"]},
  {"id": "sda", "name": "SDA", "function": "i2c", "voltage_v": 3.3, "pins": ["pi:J8.3", "imu:JP1.5"]},
  {"id": "scl", "name": "SCL", "function": "i2c", "voltage_v": 3.3, "pins": ["pi:J8.5", "imu:JP1.4"]}],
 "cables": [{"id": "c1", "name": {"en": "Sensor cable", "es": "Cable del sensor"}, "function": "i2c", "twisted": false}],
 "wires": [
  {"id": "w-v3", "net": "v3", "from": "pi:J8.1", "to": "imu:JP1.1", "cable": "c1", "awg": 26, "colour": "#e5383b", "d_mm": 1, "path_mm": [[-24.13, 10.23, 0], [-24.3, 13.2, 9.4], [-24.9, 20.9, 15.2], [-25.6, 30.4, 15.2], [-26.1, 38.2, 9.4], [-26.35, 41.11, 0]]},
  {"id": "w-gnd", "net": "gnd", "from": "pi:J8.6", "to": "imu:JP1.3", "cable": "c1", "awg": 26, "colour": "#24272c", "d_mm": 1, "path_mm": [[-19.05, 12.77, 0], [-19.3, 15.5, 10.6], [-19.8, 22.6, 17.1], [-20.5, 31.3, 17.1], [-21.1, 38.4, 10.6], [-21.27, 41.11, 0]]},
  {"id": "w-sda", "net": "sda", "from": "pi:J8.3", "to": "imu:JP1.5", "cable": "c1", "awg": 26, "colour": null, "d_mm": 1, "path_mm": [[-21.59, 10.23, 0], [-21.1, 13.2, 8.2], [-19.7, 20.9, 13.3], [-18.1, 30.4, 13.3], [-16.7, 38.2, 8.2], [-16.19, 41.11, 0]]},
  {"id": "w-scl", "net": "scl", "from": "pi:J8.5", "to": "imu:JP1.4", "cable": "c1", "awg": 26, "colour": null, "d_mm": 1, "path_mm": [[-19.05, 10.23, 0], [-19, 13.2, 7.1], [-18.9, 20.9, 11.4], [-18.8, 30.4, 11.4], [-18.8, 38.2, 7.1], [-18.73, 41.11, 0]]}]}
```
- `built`: true only if the person says that somebody has built it. `assembly`: the name of the assembly file without `.json`, whose
  parts are then seen through, or null. `body`: the part of that assembly a component moves with, or null.
- `rotation`: the three rows of a rotation matrix, no angles. A place of a part is at `rotation · place + position_mm`.
- `settings`: what is known of `can_id`, `servo_id` (0 to 253), `i2c_address` (decimal), `can_termination` (true or false), `baud`,
  `max_power_w`, `max_a` and `max_phase_a`; any other name takes a number, a text, true or false.
- `nets`, the lines: each pin is on one line only. `voltage_v`: over ground, or null if it is not known.
- `function`, of lines and cables: power, ground, gpio, analog, pwm, i2c, spi, uart, usb, can, rs485, servo, phase or control.
- `wires`: each joins two pins **of its own line**. A line of three pins takes two wires. `awg`: a whole number, or null. `colour`:
  `#rrggbb`, or null for that of its function. `cable`: the `id` of one of `cables`, or null. `d_mm`: the outside, insulation included.
- `path_mm`: from the contact of one pin to that of the other, both included. It is drawn smooth through its points: give it some to
  go round the parts, in wide curves. `"wires": []` is valid too: no wire is seen in 3D.

## The parts there are, and their pins

A pin is `component:connector.way`: `imu:JP1.5`, never `imu:SDA`. With nothing after the `-`, this gives the list of parts; with the
ids of some, their figures and their pins, each with its place in the frame of the part. Never write an id or a pin from memory.
```sh
( T=$(dirname "$(realpath "$(command -v talos)")"); until [ -d "$T/workers" ] || [ ${#T} -le 1 ]; do T=$(dirname "$T"); done
P=python3 W=$T/workers E=${TALOS_DATA:-${XDG_DATA_HOME:-$HOME/.local/share}/talos}/executors.json
runs() { PYTHONPATH=$W "$P" -c "import numpy, talos_trabajadores.electronics" 2>/dev/null; }
runs || { P=$(grep -os '/[^"]*/python3[^"/]*' "$E" | head -1); W=$(grep -os '/[^"]*/correr.py' "$E" | head -1); W=${W%/*}; }
runs || { echo "The programs of TALOS are not set up here, or are old: the person has to run «talos setup» in a terminal: with the .deb, «/usr/bin/talos setup»; with the AppImage, its path and «setup»."; exit 1; }
PYTHONPATH=$W "$P" - raspberry-pi-zero-2-w adafruit-4754-bno085 <<'PY'
import json, sys
from pathlib import Path
from talos_trabajadores.electronics import library
home = Path(library.__file__).parent
print(f"Each part, whole: {home}/<id>.json. The schemas: {home.parents[3]}/contracts/electronics/")
if not sys.argv[1:]: print(*(f'{p["id"]} | {p["kind"]} | {p["name"]}' for p in library.parts().values()), sep="\n")
for p in (library.parts()[i] for i in sys.argv[1:]):
    print("\n" + p["id"], p["summary"]["en"], *(c["text"]["en"] for c in p.get("conditions", [])), json.dumps(p["electrical"]), sep="\n- ")
    print(*(f'{c["id"]}: {c["family"]}, faces {c["out"]}, its ways go along {c["along"]}' for c in p["connectors"]), sep="\n")
    at = {f'{c["id"]}.{n}': library.way_at(c, n) for c in p["connectors"] for n in range(1, c["ways"] + 1)}
    for q in p["pins"]:
        other = [f'{k}: {v["origin"]}. {v.get("condition", {}).get("en", "")}' for k, v in q.get("figures_from", {}).items()]
        print(q["id"], q["name"], q["function"], q["type"], f'level {q["level_v"]} V, max {q["max_v"]} V, max {q["max_a"]} A', q["origin"],
              *other, [round(v, 2) for v in at[q["id"]]], q.get("condition", {}).get("en", ""), sep=" | ")
PY
)
```

Its first line says where each part is whole, and the schemas. If it says that TALOS is not set up, stop and tell the person.

## A part that is not there

Write it in `electronics/parts/<id>.json` (`talos-electronic-part/1`), with an `id` that the library does not have. Its schema is
`part.schema.json`; that of the design, `design.schema.json`. Take the form from a part of the library of the same `kind`, and **none
of its figures**.

- Each figure says its `origin`: `source`, with the `source` it comes from and `at`, the page or table; `measured`, by the person;
  `assumed`, with a `note` that says why. What you do not know is null, with `not_published` or `not_read` and a `note`.
  **Never invent a figure or a source**: in `sources` goes only what you have read, with `kind`: `maker` for a document of its
  maker, `other` for anything else, such as a shop. Without the datasheet, ask the person for it.
- `model` is null. What is drawn is `board` (its outline, or null) and `shapes` (boxes and cylinders). Of its connectors, only the body
  of these, on a board: `JST-GH`, `-PH`, `-EH`, `-SH`, `-ZH`, `XT30`, `XT60`, `XT90`, `header-2.54`, `usb-c` and `screw`.
  Loose wires are a connector of the family `leads`. Each way of each connector is one pin (`J1.1`, `J1.2`…), and each pin is in one
  of `banks`, once. `verified`: only if the order of the pins has been seen in the datasheet or on the part. `out` and `along` have
  length 1 and are square to each other. `kind` has no word for everything: take the nearest.

## Before you hand it over

From the project folder, with the `id` of the design after the `-`. It reads the file as the app does and says where it is wrong:
```sh
( T=$(dirname "$(realpath "$(command -v talos)")"); until [ -d "$T/workers" ] || [ ${#T} -le 1 ]; do T=$(dirname "$T"); done
P=python3 W=$T/workers E=${TALOS_DATA:-${XDG_DATA_HOME:-$HOME/.local/share}/talos}/executors.json
runs() { PYTHONPATH=$W "$P" -c "import numpy, talos_trabajadores.electronics" 2>/dev/null; }
runs || { P=$(grep -os '/[^"]*/python3[^"/]*' "$E" | head -1); W=$(grep -os '/[^"]*/correr.py' "$E" | head -1); W=${W%/*}; }
runs || { echo "The programs of TALOS are not set up here, or are old: the person has to run «talos setup» in a terminal: with the .deb, «/usr/bin/talos setup»; with the AppImage, its path and «setup»."; exit 1; }
PYTHONPATH=$W "$P" - imu-bench <<'PY'
import math, sys
from pathlib import Path
from talos_trabajadores.electronics import harness, library, reading
name, used = sys.argv[1], {}
def find(i):
    own = Path("electronics/parts", f"{i}.json")
    if own.exists() and i in library.parts(): sys.exit(f"{own}: the library has that id already.")
    used[i] = reading.part(reading.parsed(own.read_bytes(), i), i) if own.exists() else library.parts().get(i)
    return used[i]
try:
    d = reading.design(reading.parsed(Path("electronics", f"{name}.json").read_bytes()), find, name)
    at = {f'{c["id"]}:{p["id"]}': harness.contact(c, used[c["part"]], p["id"]) for c in d["components"] for p in used[c["part"]]["pins"]}
    bare = {p for n in d["nets"] for p in n["pins"]} - {w[k] for w in d["wires"] for k in ("from", "to")}
    for w in d["wires"]:
        pins = w["from"], w["to"]
        for pin, end in zip(pins, harness.ends_at(w["path_mm"], *(at[p] for p in pins))):
            if math.dist(at[pin], end) > 0.5: print(f'{w["id"]}: {pin} is at {[round(v, 2) for v in at[pin]]}, and the path ends at {end}')
    if bare: print("On a line, and with no wire:", *sorted(bare))
    reading.agrees(d, used)
    print("The file can be opened. Nobody has checked the design.")
except reading.D.Fallo as e: sys.exit(f"It cannot be opened. {e}")
PY
)
```

What keeps a file from opening: a field that is missing or not in the schema; a text in one language; an `id` that is not that of its
file, or is there twice; a pin by its name, or one of a chip (`U1.…`); a pin on two lines; a wire whose two pins are not on its line, or
that is drawn up to the contact of another one; `rotation` in degrees; a colour by its name.
