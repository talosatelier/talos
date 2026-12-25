"""The parts there are: one JSON each, as `contracts/electronics/part.schema.json` says. `models/`: the solids that may be handed out."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent


@lru_cache(maxsize=1)
def parts() -> dict:
    """part id → part."""
    found = (json.loads(f.read_text(encoding="utf-8")) for f in sorted(HERE.glob("*.json")))
    return {p["id"]: p for p in found}


def way_at(connector: dict, way: int) -> list[float]:
    """Where a way of a connector is, in the frame of its part: they go along `along`, centred on `at`. With two rows (`…-2x20`), the odd
    ones are in the row of the side against `out × along`."""
    across, n, column = [0.0] * 3, connector["ways"], way - 1
    if "-2x" in connector["family"]:
        (a, b, c), (d, e, f) = connector["out"], connector["along"]
        side = connector["pitch_mm"] * (0.5 if way % 2 == 0 else -0.5)
        across, n, column = [side * v for v in (b * f - c * e, c * d - a * f, a * e - b * d)], n // 2, (way - 1) // 2
    step = (column - (n - 1) / 2) * connector["pitch_mm"]
    return [p + step * d + s for p, d, s in zip(connector["at"], connector["along"], across)]
