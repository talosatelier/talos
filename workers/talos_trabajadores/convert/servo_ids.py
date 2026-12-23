"""The names inside the servo's datasheet: its fixings and one of its sources (`servo_ids`, in data.json).

They are not names TALOS reads, but it wrote them: in the datasheet that comes with it, and from there in the assemblies, which say into which
fixing each screw goes. The two change together, or neither does. A datasheet of any other component is the person's, and so are its names."""

from __future__ import annotations

import json
from pathlib import Path


def renames(sheet, names, table: dict) -> dict:
    """{name in this datasheet: its new one}, of its fixings and its sources; empty if it is not the one of the servo, or if a new
    name is already in it."""
    of = names.of
    if not isinstance(sheet, dict) or sheet.get(of("nombre", "name")) != table["datasheet"]:
        return {}
    out = {}
    for field, words in ((of("fijaciones", "mounting_holes"), table["mounting_hole"]), (of("fuentes", "sources"), table["source"])):
        there = {x.get("id") for x in sheet.get(field) or [] if isinstance(x, dict)}
        new = {old: to for old, to in names.way(words).items() if old in there}
        if there & set(new.values()):
            return {}
        out[field] = new
    return out


def in_datasheet(sheet: dict, names, table: dict):
    """Changes them in the datasheet itself, before it is converted."""
    new = renames(sheet, names, table)
    for field, words in new.items():
        for x in sheet[field]:
            if isinstance(x, dict):
                x["id"] = words.get(x.get("id"), x.get("id"))
    sources = new.get(names.of("fuentes", "sources"), {})
    key = names.of("fuente", "source")

    def cited(v):
        if isinstance(v, dict):
            if isinstance(v.get(key), str):
                v[key] = sources.get(v[key], v[key])
            for w in v.values():
                cited(w)
        elif isinstance(v, list):
            for w in v:
                cited(w)
    if sources:
        cited(sheet)


def in_assembly(x: dict, project: Path, names, table: dict):
    """Changes them in the screws of the assembly that go into a component with that datasheet, as it is in the project."""
    of, sheets = names.of, {}
    for c in x.get(of("componentes", "components")) or []:
        if isinstance(c, dict) and isinstance(c.get(of("ficha", "datasheet")), str):
            try:
                sheet = json.loads((project / c[of("ficha", "datasheet")]).read_bytes())
            except (OSError, ValueError, RecursionError):
                continue                                            # if it has to be read and cannot be, it is said when its turn comes
            sheets[c.get("id")] = renames(sheet, names, table).get(of("fijaciones", "mounting_holes"), {})
    hole = of("fijacion", "mounting_hole")
    for u in x.get(of("uniones", "connections")) or []:
        joins = u.get(of("une", "joins")) if isinstance(u, dict) else None
        if isinstance(joins, list) and joins and isinstance(joins[-1], str) and isinstance(u.get(hole), str):
            u[hole] = sheets.get(joins[-1], {}).get(u[hole], u[hole])
