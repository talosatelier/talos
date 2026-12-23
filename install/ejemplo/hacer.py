#!/usr/bin/env python3
"""El proyecto de ejemplo de `talos ejemplo <carpeta>`: una rodilla de robot (muslo, tibia y un servo comprado) que
recorre las cinco pruebas. Las piezas se dibujan aquí mismo y el 3MF sale de los perfiles de serie del Bambu Studio de la
persona: en el repo no se guarda ni un STEP ni un 3MF (D-003).

    python hacer.py --salida CARPETA [--bambu RUTA]

La carpeta no existe o está vacía. Es la rodilla «sana» de las pruebas de `aguanta` (test_parts/_aguanta.py). Sin Bambu
Studio deja todo menos `proyecto.3mf`, y lo dice. Escribe en llano lo que ha dejado; sale con 2 si no puede."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path[:0] = [str(RAIZ), str(RAIZ / "workers")]

from test_parts import _aguanta as PA  # noqa: E402
from test_parts import _rodilla as R  # noqa: E402
from test_parts import proyecto_neutro  # noqa: E402

PROYECTO = "proyecto.3mf"
PIEZAS = {"muslo": R.MUSLO, "tibia": R.TIBIA}


def argumentos() -> dict:
    """{ruta: argumentos} de cada llamada, en el orden en que se corren."""
    comunes = {"conjunto": R.CONJUNTO, "solidos": list(PIEZAS.values()), "fichas": [R.FICHA]}
    medidas = [f"recibos/{p}.medir.json" for p in PIEZAS]
    impresiones = [PA.IMPRESIONES[s] for s in PIEZAS.values()]
    imprimir = {p: {"piezas": [s], "proyecto": PROYECTO} for p, s in PIEZAS.items()}
    # La tibia va maciza (con el relleno de serie no aguanta) y con soportes: tumbada, un brazo queda en el aire.
    imprimir["tibia"]["cambios"] = {**PA.CAMBIOS_MACIZA, "enable_support": "1"}
    return {**{f"args/{p}.se_imprime.json": a for p, a in imprimir.items()},
            **{f"args/{p}.medir.json": {"solido": s, "impresion": PA.IMPRESIONES[s]} for p, s in PIEZAS.items()},
            "args/conjunto.encaja.json": comunes,
            "args/conjunto.simula.json": {**comunes, "medidas": medidas},
            "args/conjunto.aguanta.json": {**comunes, "medidas": medidas, "impresiones": impresiones,
                                           "cargas": PA.CARGAS,
                                           "simulacion": "recibos/conjunto.simula.json"}}


def hacer(salida: Path, bambu: str | None) -> list[str]:
    """Llena `salida` (vacía) → lo que falta, en llano."""
    ficheros = PA.base(PA.SANA, PA.conjunto_sano(), colocaciones={"tibia": PA.TUMBADA})
    ficheros.update({r: R.texto_json(a) for r, a in argumentos().items()})
    for ruta, datos in ficheros.items():
        (salida / ruta).parent.mkdir(parents=True, exist_ok=True)
        (salida / ruta).write_bytes(datos)
    (salida / "recibos").mkdir()
    for nombre in ("README.md", "probar.sh"):
        shutil.copy(AQUI / nombre, salida / nombre)
    (salida / "probar.sh").chmod(0o755)
    if not bambu:
        return [f"{PROYECTO} is missing: it comes from Bambu Studio, and TALOS has not been told where that is. "
                "«talos revisar» says how to set it up; then make the example again in a new folder."]
    # La carpeta de trabajo, en la temporal del sistema: Bambu Studio no arranca con espacios ni eñes en la suya.
    with tempfile.TemporaryDirectory(prefix="talos_ejemplo_") as t:
        proyecto_neutro.generar(Path(bambu), Path(t) / PROYECTO, trabajo=str(Path(t) / "trabajo"))
        shutil.copyfile(Path(t) / PROYECTO, salida / PROYECTO)
    return []


def main() -> int:
    p = argparse.ArgumentParser(description="Puts the TALOS example project in a new folder.")
    p.add_argument("--salida", type=Path, required=True)
    p.add_argument("--bambu", default=os.environ.get("BAMBU_APPIMAGE") or None)
    a = p.parse_args()
    salida = a.salida.absolute()
    if salida.exists() and (not salida.is_dir() or any(salida.iterdir())):
        print(f"{salida} already exists and is not empty: choose a new folder.", file=sys.stderr)
        return 2
    # Se llena al lado y se le da su nombre al final: un fallo no deja un ejemplo a medias.
    parcial = salida.with_name(f".{salida.name}.parcial-{os.getpid()}")
    try:
        parcial.mkdir(parents=True)
        falta = hacer(parcial, a.bambu)
        os.replace(parcial, salida)
    except (OSError, proyecto_neutro.ErrorNeutro) as e:
        print(e, file=sys.stderr)
        return 2
    finally:
        shutil.rmtree(parcial, ignore_errors=True)
    print(f"Example in {salida}: a robot knee with two printed parts and a servo.")
    print("\n".join(falta) if falta else
          f"Run it with: '{salida / 'probar.sh'}'  (a few minutes; README.md says what comes out)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
