"""Writes computed.json again: the thumbnail of each part and the minutes it takes with the reference machine and tools.

    python -m talos_trabajadores.machining.library.build [--minutes FILE]

FILE: JSON {part id: minutes}. Without it, the minutes that were there are kept; a part without them says null."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..drawing import thumb
from . import COMPUTED, VERSION, _computed, make
from .catalog import PARTS


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--minutes", type=Path)
    args = a.parse_args()
    given = json.loads(args.minutes.read_text(encoding="utf-8")) if args.minutes else {}
    parts = {p["id"]: {"minutes": given.get(p["id"], _computed().get(p["id"], {}).get("minutes")), "thumb": thumb(make(p["id"], {})[0])}
             for p in PARTS}
    rows = ",\n".join(f" {json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in parts.items())
    COMPUTED.write_text(f'{{"version": {VERSION}, "parts": {{\n{rows}\n}}}}\n', encoding="utf-8")


if __name__ == "__main__":
    main()
