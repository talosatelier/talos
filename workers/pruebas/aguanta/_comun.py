"""Lo común de las pruebas de aguanta.

- La rodilla de test_parts/_aguanta.py con sus recibos de se_imprime (sintéticos sin Bambu Studio), de medir, el
  fichero de cargas y el recibo de simula corrido en el proceso.
- La petición del trabajador montada como la monta el núcleo y el recibo validado contra contracts/ (lo de
  se_imprime/_comun, con la declaración de aguanta), y las rutas de detalle (`secciones.json`, `filas.json`) con su
  huella."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from encaja import _comun as EC
from se_imprime import _comun as SC

from talos_trabajadores.aguanta import aguanta

from test_parts import _aguanta as PA  # noqa: E402 — tras _comun, que pone la raíz del repo en sys.path
from test_parts import _rodilla as R  # noqa: E402

RAIZ = SC.RAIZ
CONTRATOS = SC.CONTRATOS
DECLARACION = json.loads((CONTRATOS / "ordenes" / "aguanta.json").read_text(encoding="utf-8"))
CASOS = json.loads((CONTRATOS / "casos" / "aguanta.json").read_text(encoding="utf-8"))["casos"]
VERSION = DECLARACION["version"]
DECLARADOS = {c["codigo"]: c for c in DECLARACION["codigos"]}
SALIDA = {"pasa": 0, "a_mirar": 0, "falla": 1, "no_evaluable": 2, "rechazado": 2}       # docs/arquitectura.md §4
PAPELES = {"conjunto": "conjunto", "solidos": "solido", "fichas": "ficha", "medidas": "medida",
           "impresiones": "impresion", "cargas": "cargas", "simulacion": "simulacion",
           "materiales": "materiales"}
SANA = dict(c=None, colocaciones={"tibia": PA.TUMBADA}, ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}})


def errores_de_esquema(objeto, esquema: dict) -> list:
    return EC.errores_de_esquema(objeto, esquema)


def montar(lanzar: Path, base: Path, entradas: list, parametros: dict | None = None,
           umbrales: dict | None = None) -> dict:
    return SC.montar(lanzar, base, entradas, parametros, umbrales, orden="aguanta", version=VERSION)


def entradas_de(peticion: dict) -> tuple:
    """(entradas [(papel, ruta)], parámetros) de una petición con la forma de la entrada de la declaración."""
    entradas = []
    for campo, papel in PAPELES.items():
        v = peticion.get(campo)
        if v is None:
            continue
        entradas += [(papel, x) for x in (v if isinstance(v, list) else [v])]
    return entradas, {k: v for k, v in peticion.items() if k not in PAPELES}


def errores_de_contrato(recibo: dict, trabajo: dict, salida: Path) -> list:
    out = SC.errores_de_contrato(recibo, trabajo, salida, DECLARACION)
    for campo in ("estaciones", "todas_las_filas"):
        x = (recibo.get("datos") or {}).get(campo)
        if x is None:
            continue
        f = Path(salida).parent / x["ruta"]
        if not x["ruta"].startswith("salida/") or not f.is_file():
            out.append(f"datos.{campo}.ruta {x['ruta']} no lleva a un fichero desde contexto.ruta_detalle")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != x["sha256"]:
            out.append(f"datos.{campo}.sha256 no es la huella de {x['ruta']}")
    return out


def sana(**cambio) -> tuple:
    """({ruta: bytes}, no_generados) de la rodilla sana sintética, con lo que cambie `cambio`."""
    kw = {"c": PA.conjunto_sano(), "colocaciones": {"tibia": PA.TUMBADA},
          "ajustes": {R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}}, **cambio}
    r = kw.pop("r", PA.SANA)
    return PA.ficheros(r, **kw)


def otras_cargas(ficheros: dict, cargas: bytes) -> dict:
    """Lo que hay que cambiar para pasar otras cargas con un recibo de simula que las nombra: así se mira qué hace
    aguanta con ellas. Que ese recibo no es el publicado lo ve el núcleo antes (D-140), no la operación."""
    r = json.loads(ficheros[PA.SIMULACION])
    r["datos"]["cargas"]["sha256"] = hashlib.sha256(cargas).hexdigest()
    return {PA.CARGAS: cargas, PA.SIMULACION: json.dumps(r).encode()}


class ConCarpeta(SC.ConCarpeta):
    """t/lanzar (lo que da quien lanza), t/<nombre>/entradas (la carpeta base de copias) y t/<nombre>/salida."""

    def correr(self, entradas: list, parametros: dict | None = None, *, nombre: str = "trabajo",
               lanzar: Path | None = None) -> tuple:
        """(recibo, trabajo, salida) de aguanta sobre las entradas de `lanzar`, ya validado contra el contrato."""
        base, salida = self.t / nombre / "entradas", self.t / nombre / "salida"
        base.mkdir(parents=True)
        trabajo = montar(lanzar or self.lanzar, base, entradas, parametros)
        etapas = []
        rec = aguanta(trabajo, base, salida, progreso=lambda e, de, texto: etapas.append((e, de)))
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

    def con(self, ficheros: dict, peticion: dict | None = None, parametros: dict | None = None,
            nombre: str = "trabajo") -> tuple:
        """(recibo, salida) de aguanta con estos ficheros y la petición base con lo que cambie `peticion`."""
        lanzar = self.t / f"lanzar_{nombre}"
        lanzar.mkdir()
        self.dejar(ficheros, lanzar)
        entradas, extra = entradas_de({**PA.PETICION, **(peticion or {})})
        rec, _, salida = self.correr(entradas, {**extra, **(parametros or {})}, nombre=nombre, lanzar=lanzar)
        return rec, salida


def estaciones(rec: dict, salida: Path) -> list:
    return json.loads((Path(salida).parent / rec["datos"]["estaciones"]["ruta"]).read_text(encoding="utf-8"))[
        "estaciones"]


def filas(rec: dict, salida: Path) -> dict:
    """Las listas del recibo enteras: `uniones` (todas sus filas), `secciones`, `casos`, `a_mirar` y `zonas_sin_calcular`."""
    return json.loads((Path(salida).parent / rec["datos"]["todas_las_filas"]["ruta"]).read_text(encoding="utf-8"))
