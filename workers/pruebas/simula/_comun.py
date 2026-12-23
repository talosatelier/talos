"""Lo común de las pruebas de simula.

- La rodilla de test_parts/_rodilla.py con sus medidas de `medir` de verdad (test_parts/_simula.py): sin Bambu Studio, con
  el laminado sintético de 2,41 g (muslo) y 4,64 g (tibia); cada recibo de `medir` se valida contra su contrato antes
  de usarlo (lo hace `_simula.recibo_de_medir`).
- La petición del trabajador montada como la monta el núcleo y el recibo validado contra contracts/ (lo de
  se_imprime/_comun, con la declaración de simula), y las rutas de detalle (`modelo.xml`, `cargas.json`) con su
  huella."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from encaja import _comun as EC
from se_imprime import _comun as SC

from talos_trabajadores.simula import simula

from test_parts import _rodilla as R  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path
from test_parts import _simula as PS  # noqa: E402

RAIZ = SC.RAIZ
CONTRATOS = SC.CONTRATOS
DECLARACION = json.loads((CONTRATOS / "ordenes" / "simula.json").read_text(encoding="utf-8"))
CASOS = json.loads((CONTRATOS / "casos" / "simula.json").read_text(encoding="utf-8"))["casos"]
VERSION = DECLARACION["version"]
DECLARADOS = {c["codigo"]: c for c in DECLARACION["codigos"]}
SALIDA = {"pasa": 0, "a_mirar": 0, "falla": 1, "no_evaluable": 2, "rechazado": 2}       # docs/arquitectura.md §4
ESQUEMA_CARGAS = json.loads((CONTRATOS / "cargas.schema.json").read_text(encoding="utf-8"))
G = 9.80665


def errores_de_esquema(objeto, esquema: dict) -> list:
    return EC.errores_de_esquema(objeto, esquema)


def montar(lanzar: Path, base: Path, entradas: list, parametros: dict | None = None,
           umbrales: dict | None = None) -> dict:
    return SC.montar(lanzar, base, entradas, parametros, umbrales, orden="simula", version=VERSION)


def entradas_de(peticion: dict) -> tuple:
    """(entradas [(papel, ruta)], parámetros) de una petición con la forma de la entrada de la declaración."""
    entradas = [("conjunto", peticion["conjunto"]), *(("solido", s) for s in peticion["solidos"]),
                *(("ficha", f) for f in peticion.get("fichas", [])), *(("medida", m) for m in peticion["medidas"])]
    papeles = {"conjunto", "solidos", "fichas", "medidas"}
    return entradas, {k: v for k, v in peticion.items() if k not in papeles}


def errores_de_contrato(recibo: dict, trabajo: dict, salida: Path) -> list:
    out = SC.errores_de_contrato(recibo, trabajo, salida, DECLARACION)
    detalle = Path(salida).parent
    for clave in ("mjcf", "cargas"):
        x = (recibo.get("datos") or {}).get(clave)
        if x is None:
            continue
        f = detalle / x["ruta"]
        if not x["ruta"].startswith("salida/") or not f.is_file():
            out.append(f"datos.{clave}.ruta {x['ruta']} no lleva a un fichero desde contexto.ruta_detalle")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != x["sha256"]:
            out.append(f"datos.{clave}.sha256 no es la huella de {x['ruta']}")
    cargas = (recibo.get("datos") or {}).get("cargas")
    if cargas is not None:
        contenido = json.loads((detalle / cargas["ruta"]).read_text(encoding="utf-8"))
        out += [f"cargas.json: {e}" for e in errores_de_esquema(contenido, ESQUEMA_CARGAS)]
    return out


class ConCarpeta(SC.ConCarpeta):
    """t/lanzar (lo que da quien lanza), t/<nombre>/entradas (la carpeta base de copias) y t/<nombre>/salida."""

    def correr(self, entradas: list, parametros: dict | None = None, *, nombre: str = "trabajo",
               lanzar: Path | None = None) -> tuple:
        """(recibo, trabajo, salida) de simula sobre las entradas de `lanzar`; el recibo ya validado contra el
        contrato (también el fichero de cargas contra su esquema y las huellas de los ficheros de detalle)."""
        base, salida = self.t / nombre / "entradas", self.t / nombre / "salida"
        base.mkdir(parents=True)
        trabajo = montar(lanzar or self.lanzar, base, entradas, parametros)
        etapas = []
        rec = simula(trabajo, base, salida, progreso=lambda e, de, texto: etapas.append((e, de)))
        self.assertEqual([], errores_de_contrato(rec, trabajo, salida), json.dumps(rec, ensure_ascii=False)[:3000])
        self.assertEqual(etapas[0][0], 1)
        self.assertEqual(etapas[-1][0], etapas[-1][1])
        self.assertEqual(SALIDA[rec["veredicto"]], SALIDA[DECLARADOS[rec["codigo"]]["veredicto"]])
        return rec, trabajo, salida

    def dejar(self, ficheros: dict, carpeta: Path | None = None) -> Path:
        carpeta = carpeta or self.lanzar
        for ruta, datos in ficheros.items():
            (carpeta / ruta).parent.mkdir(parents=True, exist_ok=True)
            (carpeta / ruta).write_bytes(datos)
        return carpeta

    def rodilla(self, r=R.SERIE, c: dict | None = None, *, modo: str = "sintetico", ficha: bytes | None = None,
                parametros: dict | None = None, nombre: str = "trabajo", peticion: dict | None = None,
                medidas_de: dict | None = None) -> tuple:
        """(recibo, salida) de simula con la rodilla `r` (conjunto `c`), sus STEP, la ficha y sus medidas."""
        lanzar = self.t / f"lanzar_{nombre}"
        lanzar.mkdir()
        ficheros, no = PS.ficheros(r, c, modo=modo, ficha=ficha, medidas_de=medidas_de)
        self.assertEqual(no, {})
        self.dejar(ficheros, lanzar)
        if c is not None:
            self.assertEqual([], errores_de_esquema(c, EC.ESQUEMA_CONJUNTO))
        entradas, extra = entradas_de({**PS.PETICION, **(peticion or {})})
        rec, _, salida = self.correr(entradas, {**extra, **(parametros or {})}, nombre=nombre, lanzar=lanzar)
        return rec, salida


def cargas_de(rec: dict, salida: Path) -> dict:
    return json.loads((Path(salida).parent / rec["datos"]["cargas"]["ruta"]).read_text(encoding="utf-8"))
