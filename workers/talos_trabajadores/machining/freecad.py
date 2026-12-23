"""Whether FreeCAD is on this computer. Nothing here asks it for toolpaths: ours are the ones that are simulated and checked, and the CAM
of FreeCAD has no stable interface to be driven from outside. It is said so that the person knows they can open the STEP there."""

from __future__ import annotations

import os
import re
import shutil
import subprocess

from .model import Text

VARIABLE, NAMES = "TALOS_FREECADCMD", ("freecadcmd", "FreeCADCmd")
WHERE = "https://www.freecad.org"


def find() -> str | None:
    given = os.environ.get(VARIABLE)
    return shutil.which(given) if given else next((x for x in map(shutil.which, NAMES) if x), None)


def available() -> dict:
    """As `programs.freecad` of `que-se-puede`."""
    exe = find()
    if exe is None:
        return {"available": False, "version": None, "why": Text(
            f"FreeCAD is not on this computer. It is optional: install it from {WHERE}, or say where its command is in {VARIABLE}.",
            f"FreeCAD no está en este equipo. Es opcional: instálalo desde {WHERE} o di dónde está su orden en {VARIABLE}.")}
    try:
        said = subprocess.run([exe, "--version"], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=5)
        version = re.search(r"FreeCAD\s+(\d+(?:\.\d+)+)", said.stdout) if said.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        version = None
    if version is None:
        return {"available": False, "version": None, "why": Text("FreeCAD is on this computer but it does not start.",
                                                                 "FreeCAD está en este equipo, pero no arranca.")}
    return {"available": True, "version": version[1], "why": None}
