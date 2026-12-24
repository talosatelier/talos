"""El proceso que arranca el núcleo (core/README.md): `python -m talos_trabajadores.<orden> <request.json>
<output/>`, igual para todas las órdenes.

Escribe en `output/` `progress.jsonl` (una línea {etapa, de, texto} por etapa) y `receipt.json` (temporal + cambio de
nombre: entero o ausente). Sale con 0 siempre que haya escrito un recibo, sea cual sea el veredicto (el código del
veredicto lo pone el núcleo). Sin recibo: 2 con una línea en stderr si la petición no vale o falta algo de la
instalación (`sin_recibo`), o con un fallo pasajero (`pasajeros`, o sin sitio en disco: el núcleo lo cierra como
«caida» y se puede reintentar); 1 con un fallo nuestro (traza en stderr); 128 + señal con SIGTERM / SIGINT (la
operación ya limpió lo suyo y no deja nada a medias)."""

from __future__ import annotations

import errno
import json
import signal
import sys
import traceback
from pathlib import Path

from .. import MODULES
from ..laminado.orden import escribir_atomico
from .peticion import PeticionMal

TOPE_RECIBO = 1 << 20          # bytes: el núcleo no lee un recibo mayor
_SENAL: dict = {}


class Progreso:
    """progreso(etapa, de, texto) → una línea JSON más en `ruta` (el núcleo la copia con su hora)."""

    def __init__(self, ruta: Path):
        self.ruta = Path(ruta)

    def __call__(self, etapa: int, de: int, texto: str):
        with open(self.ruta, "a", encoding="utf-8") as f:
            f.write(json.dumps({"stage": etapa, "total": de, "text": texto}, ensure_ascii=False) + "\n")


def _interrumpir(signum, frame):
    """SIGTERM / SIGINT → KeyboardInterrupt: la operación para lo que lanzó y borra lo que quedó a medias. Una segunda
    señal se ignora para que esa limpieza no se corte."""
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, signal.SIG_IGN)
    _SENAL["n"] = signum
    raise KeyboardInterrupt(f"signal {signal.Signals(signum).name}")


def correr(argv, orden: str, operacion, *, sin_recibo: tuple = (), pasajeros: dict | None = None,
           al_interrumpir: str = "") -> int:
    """El trabajador de `orden`: `operacion(trabajo, base_folder, salida, progreso)` → recibo. `sin_recibo`: errores
    que se dicen en una línea y salen con 2 (PeticionMal siempre); `pasajeros`: {error: texto} que salen con 2 y «se
    puede reintentar»; `al_interrumpir`: lo que ya hizo la operación al recibir la señal, para la línea de stderr."""
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 2:
        print(f"usage: python -m talos_trabajadores.{MODULES[orden]} <request.json> <output folder>", file=sys.stderr)
        return 2
    peticion, salida = Path(args[0]), Path(args[1])
    pasajeros = pasajeros or {}
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, _interrumpir)
    try:
        try:
            trabajo = json.loads(peticion.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as e:
            raise PeticionMal(f"{peticion.name} cannot be read as JSON ({type(e).__name__}: {e})") from e
        if not isinstance(trabajo, dict) or not isinstance(trabajo.get("base_folder"), str):
            raise PeticionMal("the request has no base_folder")
        salida.mkdir(parents=True, exist_ok=True)
        rec = operacion(trabajo, Path(trabajo["base_folder"]), salida, Progreso(salida / "progress.jsonl"))
        texto = json.dumps(rec, ensure_ascii=False, allow_nan=False, indent=1)
        if len(texto.encode("utf-8")) > TOPE_RECIBO:
            raise RuntimeError(f"the receipt takes {len(texto.encode('utf-8'))} bytes and the limit is {TOPE_RECIBO}")
        for s in (signal.SIGINT, signal.SIGTERM):          # que una señal tardía no corte el recibo a medias
            signal.signal(s, signal.SIG_IGN)
        escribir_atomico(salida / "receipt.json", texto)
        return 0
    except KeyboardInterrupt as e:
        print(f"{orden}: interrupted ({e}){': ' + al_interrumpir if al_interrumpir else ''}; no receipt.",
              file=sys.stderr)
        return 128 + _SENAL.get("n", signal.SIGINT)
    except (PeticionMal, *sin_recibo) as e:
        print(f"{orden}: {e}; no receipt.", file=sys.stderr)
        return 2
    except tuple(pasajeros) as e:
        texto = next(t for tipo, t in pasajeros.items() if isinstance(e, tipo))
        print(f"{orden}: {texto}: {e}; no receipt (you can try again).", file=sys.stderr)
        return 2
    except OSError as e:
        if e.errno not in (errno.ENOSPC, errno.EFBIG):
            traceback.print_exc()
            return 1
        print(f"{orden}: no room on the disk ({e.strerror}); no receipt (you can try again).", file=sys.stderr)
        return 2
    except Exception:  # noqa: BLE001 — fallo nuestro: sin recibo, con la traza para log.txt
        traceback.print_exc()
        return 1
