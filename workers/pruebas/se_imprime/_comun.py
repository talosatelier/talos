"""Lo común de las pruebas de se_imprime.

- La petición del trabajador montada como la monta el núcleo (`talos-trabajo/1`): las entradas copiadas a una carpeta
  base, de solo lectura, con su sha256 y sus bytes.
- El recibo completado como lo completa el núcleo (`id_trabajo`, `contexto`, `entradas`) y validado contra contracts/:
  sobre (recibo.schema.json), `datos` (el de la declaración), código y veredicto de la lista, umbrales de la petición
  devueltos igual, ≤ 1 MiB y sin rutas del equipo.
- Un laminador falso que deja un 3MF laminado sintético (G-code escrito a mano que casa con su STL, como en las
  pruebas de la puerta) con la cabecera hecha de los ajustes del proyecto que le llega, más los de `fijos`.
- Los casos de contracts/casos/se_imprime.json y cómo se monta la base de cada uno: con las órdenes del corredor de
  casos (la probeta y test_parts/ficheros_de_casos.py).

jsonschema hace falta (workers/requirements-pruebas.lock): sin ella estas pruebas no se saltan, fallan."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gcode_fino import _comun as GC
from laminado import _comun as LC
from puerta import _comun as PC

try:
    from jsonschema import Draft202012Validator
except ImportError as error:                    # pragma: no cover — se dice y se para, no se salta
    raise ImportError("Falta jsonschema: instálala con workers/probar.sh (requirements-pruebas.lock)") from error

from talos_trabajadores.se_imprime import se_imprime

RAIZ = GC.RAIZ
CONTRATOS = RAIZ / "contracts"
DECLARACION = json.loads((CONTRATOS / "ordenes" / "se_imprime.json").read_text(encoding="utf-8"))
CASOS = json.loads((CONTRATOS / "casos" / "se_imprime.json").read_text(encoding="utf-8"))["casos"]
ESQUEMA_RECIBO = json.loads((CONTRATOS / "recibo.schema.json").read_text(encoding="utf-8"))
VERSION = DECLARACION["version"]
DECLARADOS = {c["codigo"]: c for c in DECLARACION["codigos"]}
GENERADO = "2026-11-28T12:00:00.000+01:00"
reloj = PC.reloj
requiere_bambu = GC.requiere_bambu
appimage = GC.appimage


# ------------------------------------------------------------------------------------------------------------------
# La petición como la monta el núcleo
# ------------------------------------------------------------------------------------------------------------------
def huella(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def montar(lanzar: Path, base: Path, entradas: list, parametros: dict | None = None,
           umbrales: dict | None = None, *, orden: str = "se_imprime", version: str = VERSION) -> dict:
    """`talos-trabajo/1` de `orden` con las entradas [(papel, ruta relativa)] de `lanzar` copiadas a `base` (0o444).
    Una ruta que no existe en `lanzar` va sin copia, con la huella de cero bytes (lo que la operación ve si falta la
    copia)."""
    filas = []
    for papel, ruta in entradas:
        origen, copia = Path(lanzar) / ruta, Path(base) / ruta
        datos = origen.read_bytes() if origen.is_file() else b""
        if origen.is_file() and not copia.exists():
            copia.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origen, copia)
            copia.chmod(0o444)
        filas.append({"papel": papel, "ruta": ruta, "sha256": huella(datos), "bytes": len(datos)})
    umbrales, parametros = umbrales or {}, parametros or {}
    ident = huella(json.dumps({"orden": orden, "version": version,
                               "entradas": [(e["papel"], e["sha256"]) for e in filas], "umbrales": umbrales,
                               "parametros": parametros}, sort_keys=True, separators=(",", ":")).encode())
    return {"formato": "talos-trabajo/1", "id_trabajo": ident, "carpeta_base": str(base), "orden": orden,
            "version_orden": version, "entradas": filas, "umbrales": umbrales, "parametros": parametros}


def entradas_de(peticion: dict) -> tuple:
    """(entradas, parámetros) de una petición con la forma de la entrada de la declaración (piezas, proyecto, reglas,
    aceptados, cambios, capas)."""
    entradas = [("pieza", r) for r in peticion["piezas"]] + [("proyecto", peticion["proyecto"])]
    entradas += [(papel, peticion[papel]) for papel in ("reglas", "aceptados") if papel in peticion]
    return entradas, {k: peticion[k] for k in ("cambios", "capas") if k in peticion}


# ------------------------------------------------------------------------------------------------------------------
# El recibo como lo completa el núcleo, contra contracts/
# ------------------------------------------------------------------------------------------------------------------
def completar(recibo: dict, trabajo: dict, salida: Path) -> dict:
    return {**recibo, "id_trabajo": trabajo["id_trabajo"], "entradas": trabajo["entradas"],
            "contexto": {"generado": GENERADO, "segundos": 1.0, "carpeta_base": trabajo["carpeta_base"],
                         "ruta_detalle": str(Path(salida).parent)}}


def errores_de_contrato(recibo: dict, trabajo: dict, salida: Path, declaracion: dict = DECLARACION) -> list:
    """Lo que el núcleo y contracts/ rechazarían de este recibo de la orden de `declaracion` (vacía = vale)."""
    declarados = {c["codigo"]: c for c in declaracion["codigos"]}
    out = [f"the worker wrote `{k}`" for k in ("id_trabajo", "contexto", "entradas") if k in recibo]
    entero = completar(recibo, trabajo, salida)
    out += [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
            for e in Draft202012Validator(ESQUEMA_RECIBO).iter_errors(entero)]
    out += [f"datos/{'/'.join(map(str, e.absolute_path))}: {e.message}"
            for e in Draft202012Validator(declaracion["datos"]).iter_errors(recibo.get("datos"))]
    c = declarados.get(recibo.get("codigo"))
    if c is None:
        out.append(f"code not declared: {recibo.get('codigo')}")
    elif c["veredicto"] != recibo.get("veredicto"):
        out.append(f"{recibo['codigo']} is {c['veredicto']} in the declaration and the receipt says "
                   f"{recibo.get('veredicto')}")
    elif c.get("que_si_funcionaria") and recibo.get("que_si_funcionaria") != c["que_si_funcionaria"]:
        out.append("que_si_funcionaria differs from the declared one")
    if (recibo.get("orden"), recibo.get("version_orden")) != (trabajo["orden"], trabajo["version_orden"]):
        out.append("orden or version_orden differ from the ones in the request")
    for k, u in trabajo["umbrales"].items():
        if (recibo.get("umbrales") or {}).get(k) != u:
            out.append(f"the requested threshold {k} does not come back the same")
    detalle = Path(salida).parent                 # contexto.ruta_detalle: la carpeta del trabajo, encima de salida/
    for ruta in rutas_de_detalle(recibo):
        if not ruta.startswith("salida/") or not (detalle / ruta).is_file():
            out.append(f"the detail path {ruta} does not lead to a file from contexto.ruta_detalle")
    entradas = {e["ruta"] for e in trabajo.get("entradas", [])}
    # un nombre suelto (sin «/») de una entrada o de un fichero de salida/ es el nombre de la pieza o del proyecto
    nombres = {Path(e).name for e in entradas} | {f.name for f in Path(salida).rglob("*") if f.is_file()}
    for donde, ruta in (rutas_en_cadenas(recibo) if recibo.get("orden") == "se_imprime" else []):
        if ruta in entradas or ("/" not in ruta and ruta in nombres) or donde.startswith("/datos/laminado/avisos/"):
            continue                              # una entrada, un nombre, o lo que el laminador dijo tal cual
        if not ruta.startswith("salida/") or not (detalle / ruta).is_file():
            out.append(f"{donde}: “{ruta}” looks like a file path and is neither an input nor leads to a file from "
                       "contexto.ruta_detalle (salida/…)")
    texto = json.dumps(recibo, ensure_ascii=False)
    if len(texto.encode()) > 1 << 20:
        out.append(f"the receipt is {len(texto.encode())} bytes (> 1 MiB)")
    for ruta in {trabajo["carpeta_base"], str(salida), str(Path.home()), str(RAIZ), tempfile.gettempdir() + os.sep}:
        if ruta and ruta in texto:
            out.append(f"the receipt carries the path of this computer {ruta}")
    return out


RUTA = re.compile(r"(?<![\w./-])((?:[\w.-]+/)*[\w.-]+\.(?:3mf|json|log|stl|step|stp|obj|gcode|txt|png))(?![\w/])"
                  r"(?! \(deleted\))")


def rutas_en_cadenas(recibo, donde: str = "") -> list:
    """[(dónde, ruta)]: TODAS las cadenas del recibo que nombran un fichero (algo con extensión de fichero: 3mf, json,
    log, stl, step, obj, gcode, txt, png), también dentro de frases y de órdenes (`seguir`). Lo que dice «(deleted)»
    detrás no cuenta (el fichero ya no está, y se dice)."""
    out = []
    if isinstance(recibo, dict):
        for k, v in recibo.items():
            out += rutas_en_cadenas(v, f"{donde}/{k}")
    elif isinstance(recibo, list):
        for i, v in enumerate(recibo):
            out += rutas_en_cadenas(v, f"{donde}/{i}")
    elif isinstance(recibo, str):
        out += [(donde, m.group(1)) for m in RUTA.finditer(recibo)]
    return out


def rutas_de_detalle(recibo: dict) -> list:
    """Las rutas de ficheros de detalle que nombra el recibo (relativas a contexto.ruta_detalle): las de
    datos.laminado (3mf, log, resultado; `entrada` solo si no dice «(deleted)»), las de datos.puerta (recibo, proceso)
    y las de datos.mallas."""
    datos = recibo.get("datos") or {}
    lam, pu = datos.get("laminado") or {}, datos.get("puerta") or {}
    out = [lam[k] for k in ("3mf", "log", "resultado") if isinstance(lam.get(k), str)]
    if isinstance(lam.get("entrada"), str) and not lam["entrada"].endswith(" (deleted)"):
        out.append(lam["entrada"])
    out += [pu[k] for k in ("recibo", "proceso") if isinstance(pu.get(k), str)]
    out += [m["ruta"] for m in datos.get("mallas") or []]
    return out


# ------------------------------------------------------------------------------------------------------------------
# Laminador falso que deja un 3MF laminado sintético
# ------------------------------------------------------------------------------------------------------------------
SLICE_INFO = ('<?xml version="1.0" encoding="UTF-8"?>\n<config>\n  <plate>\n'
              '    <metadata key="prediction" value="600"/>\n    <metadata key="weight" value="1.50"/>\n'
              '    <metadata key="support_used" value="false"/>\n  </plate>\n</config>\n')
LAMINA_HECHO = r'''
import hashlib, json, sys, zipfile
ent, sal, hecho, extra = sys.argv[1], sys.argv[2], sys.argv[3], json.load(open(sys.argv[4]))
cfg = json.loads(zipfile.ZipFile(ent).read("Metadata/project_settings.config"))
cab = {k: (",".join(v) if isinstance(v, list) else v.replace("\n", "\\n")) for k, v in cfg.items()}
cab.update(extra["fijos"])
for k, v in extra["cabecera"].items():
    if v is None:
        cab.pop(k, None)
    else:
        cab[k] = v
with zipfile.ZipFile(hecho) as z:
    datos = {n: z.read(n) for n in z.namelist()}
g = datos["Metadata/plate_1.gcode"].decode()
i0, i1 = g.index("; CONFIG_BLOCK_START"), g.index("; CONFIG_BLOCK_END")
g = g[:i0] + "; CONFIG_BLOCK_START\n" + "".join(f"; {k} = {v}\n" for k, v in sorted(cab.items())) + g[i1:]
datos["Metadata/plate_1.gcode"] = g.encode()
datos["Metadata/plate_1.gcode.md5"] = hashlib.md5(g.encode()).hexdigest().upper().encode()
datos["Metadata/slice_info.config"] = extra["slice_info"].encode()
with zipfile.ZipFile(sal, "w", zipfile.ZIP_DEFLATED) as z:
    for n, d in datos.items():
        z.writestr(n, d)
'''


def falso_que_deja(t: Path, hecho: Path, cabecera: dict | None = None, antes: str = "") -> Path:
    """Laminador falso: deja en --export-3mf el 3MF laminado sintético `hecho` con la cabecera = ajustes del proyecto
    que le llega (con los cambios ya puestos) + GC.CABECERA (lo que el análisis lee) + `cabecera` (None quita).
    `antes`: bash que corre antes (p. ej. un `echo` con un aviso de Bambu Studio)."""
    (t / "lamina_hecho.py").write_text(LAMINA_HECHO)
    (t / "extra.json").write_text(json.dumps({"fijos": GC.CABECERA, "cabecera": cabecera or {},
                                              "slice_info": SLICE_INFO}))
    return LC.falso(t, antes + f'exec "{sys.executable}" -I "{t}/lamina_hecho.py" "$ent" "$sal" "{hecho}" '
                              f'"{t}/extra.json"')


def falso_que_rechaza_un_valor(t: Path, clave: str, valor: str) -> Path:
    """Como Bambu Studio 02.08.02.61 con un valor fuera de rango (medido con filament_prime_volume = 0): rc 238."""
    return LC.falso(t, 'echo "Param values in 3mf/config error: "; '
                       f'echo "{clave}: {valor} not in range [1.000000,9.000000]"; '
                       'echo "run found error, return -18, exit..."; exit 238')


class ConCarpeta(unittest.TestCase):
    """t/lanzar (lo que da quien lanza), t/trabajo/entradas (la carpeta base de copias) y t/trabajo/salida."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="se_imprime_")
        self.t = Path(self._tmp.name)
        self.lanzar = self.t / "lanzar"
        self.lanzar.mkdir()

    def tearDown(self):
        for raiz, dirs, ficheros in os.walk(self.t):
            for n in dirs + ficheros:
                p = os.path.join(raiz, n)
                if not os.path.islink(p):
                    os.chmod(p, 0o700)
        self._tmp.cleanup()

    def correr(self, entradas: list, parametros: dict | None = None, umbrales: dict | None = None, *,
               appimage=None, nombre: str = "trabajo", lanzar: Path | None = None) -> tuple:
        """(recibo, trabajo, salida) de la operación sobre las entradas de `lanzar` (por defecto t/lanzar); el recibo
        ya validado contra el contrato."""
        base, salida = self.t / nombre / "entradas", self.t / nombre / "salida"
        base.mkdir(parents=True)
        trabajo = montar(lanzar or self.lanzar, base, entradas, parametros, umbrales)
        etapas = []
        rec = se_imprime(trabajo, base, salida, appimage=appimage, reloj=reloj,
                         progreso=lambda e, de, texto: etapas.append((e, de)))
        self.assertEqual([], errores_de_contrato(rec, trabajo, salida), json.dumps(rec, ensure_ascii=False)[:3000])
        self.assertEqual(etapas[0], (1, 4))
        self.assertEqual(etapas[-1], (4, 4))
        return rec, trabajo, salida

    def proyecto(self, nombre: str = "proyecto.3mf", **kw) -> str:
        LC.proyecto(self.lanzar / nombre, **kw)
        return nombre


# ------------------------------------------------------------------------------------------------------------------
# Casos de contracts/casos/se_imprime.json
# ------------------------------------------------------------------------------------------------------------------
# La base de un caso se monta como la monta el corredor de casos del núcleo, con las mismas órdenes y nada más:
# `<python> test_parts/<nombre>.py --salida <base>` (la probeta del caso) y `<python> test_parts/ficheros_de_casos.py
# --salida <base>` (auxiliares y, con Bambu Studio, el proyecto neutro en proyecto.3mf). Así no hay otra vía que
# pueda divergir de la suya sin que estas pruebas lo noten.
def _orden(guion: Path, base: Path, env: dict | None = None) -> dict:
    r = subprocess.run([sys.executable, str(guion), "--salida", str(base)], cwd=RAIZ, env=env, capture_output=True,
                       text=True, timeout=900)
    if r.returncode != 0:
        raise AssertionError(f"{guion.relative_to(RAIZ)} --salida {base} salió con {r.returncode}: {r.stderr[-2000:]}")
    return json.loads(r.stdout)


def probeta(nombre_guion: str | None, carpeta: Path) -> list:
    """Nombres de los STL de la probeta del caso escritos en `carpeta` por su orden (o [] si el caso no tiene)."""
    if not nombre_guion:
        return []
    return [Path(f).name for f in _orden(RAIZ / nombre_guion, carpeta)["ficheros"]]


def ficheros_de_casos(base: Path, appimage: str | None) -> dict:
    """`test_parts/ficheros_de_casos.py --salida <base>` con BAMBU_APPIMAGE = `appimage` (sin la variable si es None) →
    su JSON."""
    env = {k: v for k, v in os.environ.items() if k != "BAMBU_APPIMAGE"}
    if appimage:
        env["BAMBU_APPIMAGE"] = str(appimage)
    return _orden(RAIZ / "test_parts" / "ficheros_de_casos.py", base, env)
