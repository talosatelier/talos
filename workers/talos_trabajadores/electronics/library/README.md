# The parts

One JSON each, as `contracts/electronics/part.schema.json` says; `models/`, the solids that may be handed out. What each figure is worth is in
its `origin`, and where it comes from, in `sources`, with the day it was read.

## What comes from others

| Part | What comes from it | Licence |
|---|---|---|
| `moteus-c1` | where each part goes, its value and the lines, from the KiCad files of [mjbots/moteus](https://github.com/mjbots/moteus/tree/5d9c6693123a68a71894b2b1acdaa12868313307/hw/c1/r1.2), r1.2; what each pin of the chip is for, from its firmware | [Apache-2.0](licences/Apache-2.0.txt) |
| `mjcanfd-usb-1x` | the same, from [mjbots/fdcanusb](https://github.com/mjbots/fdcanusb/tree/eb2c3697f1ebfebf2bb77201de753830bfd7f941/hw) | [Apache-2.0](licences/Apache-2.0.txt) |
| `mjpower-ss` | the same, from [mjbots/power_dist](https://github.com/mjbots/power_dist/tree/5936cba4d5ece42328b94f7169f05d28672f154c/hw/mjpower-ss/r2), r2 | [Apache-2.0](licences/Apache-2.0.txt) |
| the chips of those with an STM32G474 | what else each pin can be, from [STM32_open_pin_data](https://github.com/STMicroelectronics/STM32_open_pin_data) of ST | [BSD-3-Clause](licences/STM32_open_pin_data.txt) |
| `adafruit-4754-bno085` | its solid, from [Adafruit_CAD_Parts](https://github.com/adafruit/Adafruit_CAD_Parts/tree/0be074c1c4855bdb660f1d18809d5897756d6f3c/4754%20BNO085%20STEMMA%20QT), turned into a mesh | [MIT](licences/Adafruit_CAD_Parts.txt) |

The notice that the files of mjbots carry: «Copyright 2023 mjbots Robotic Systems, LLC. info@mjbots.com» (`moteus/fw/moteus_hw.cc`).

Changed: `build_board.py` turns the files of a board into a JSON, and `build_models.py` a STEP into a `.glb`. Neither the KiCad files nor the STEP are here.

The others are drawn by TALOS from the measures their maker publishes, or by eye where `drawn.note` says so. No file of theirs is here, nor any of the
KiCad libraries. The names belong to their owners, who have nothing to do with TALOS.

## To add one

1. An open board: its entry in `boards.py` (what the files do not say, each figure with its source) and `python build_board.py ID FOLDER`.
2. Anything else: its JSON by hand. A figure that has not been read is `not_read`; one that seems reasonable, `assumed`, and why.
   A published one has the document of its maker (`kind`), its revision, and where in it (`at`): without the three, the tests do not let it in. What
   only holds under a condition says it in `condition`, or in the `conditions` of the part, and it is shown beside it.
3. A solid of somebody else: only with its licence read, in this table, and its text in `licences/`.
4. `python -m unittest discover -s workers/pruebas/electronics -t workers/pruebas`.
