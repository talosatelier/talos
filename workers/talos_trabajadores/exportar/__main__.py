"""Exporta un conjunto con sus formas, sin IA.

    python -m talos_trabajadores.exportar options
    python -m talos_trabajadores.exportar make --project CARPETA --assembly ID [--format mjcf|usd] [--without-payloads]
                                                  [--free-base | --trainable FICHERO]

`options` contesta una línea JSON con cada formato y, si no se puede, por qué. `make` contesta como el de `generar`:
una línea por fase (`{"phase", "done", "total"}`) y al final `{"done": {"id"}}` o
`{"failure": {"code", "text"}}`. Sale con 0 hecho, 1 no se ha podido, 2 petición mala, y 128 + señal si lo paran.

Deja `<project>/exported/<assembly>_mjcf/` de golpe (comun/demostracion.py): `robot.xml` (MJCF; m, kg, rad), `meshes/`
con un STL por pieza y `export.json`. Con `--without-payloads`, sin las cargas del conjunto (lo que levanta), ni su peso ni su
bolita. Si había una de ese conjunto y sigue como se dejó, la sustituye entera. Si alguien ha cambiado, añadido o quitado
algo, no se pierde: pasa a `<conjunto>_mjcf_1` (o `_2`…) y se contesta también `"set_aside"`, con ese nombre. Una carpeta con
su nombre que no sea de aquí no se toca.

Con `--format usd`, lo mismo en `<assembly>_usd/`: `robot.usdc` (USD con física, con las mallas dentro) y `export.json`.
Pide usd-core en el Python de TALOS, que no viene con él; sin ella, `no_usd`.

Solo en USD: con `--free-base`, en `<assembly>_usd_free/`, el robot sin sujetar, para simular uno que anda o se cae (libre.py). Con
`--trainable FICHERO`, en `<assembly>_trainable/`, ese mismo colgado del cuerpo que diga FICHERO (del proyecto, con lo que TALOS no
sabe: hacia dónde mira, cuáles son los pies, la postura de pie; entrenable.py) y con `trainable.json`, lo que lee quien lo entrena."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
import tempfile
import traceback
from importlib import metadata
from importlib.util import find_spec
from pathlib import Path

from ..comun import demostracion as D
from ..comun.demostracion import Fallo, decir
from ..generar.proyecto import Carpeta, leer_conjunto

EXPORTADO = "exported"
MARCA = "talos-exportar"
TURNO_S = 20
FASES = ("reading", "meshing", "writing", "checking", "saving")
FORMATOS = ("mjcf", "usd")
USD_CORE = "usd-core==26.8"        # el extra `usd` de pyproject.toml


def _fase(nombre: str):
    decir({"phase": nombre, "done": FASES.index(nombre), "total": len(FASES)})


def _libre(sitio: Path, conjunto: str):
    """Para si en `sitio` hay algo que no dejó esta orden para este conjunto: se borraría."""
    from .exportado import FORMATO
    if not os.path.lexists(sitio):
        return
    try:
        x = json.loads((sitio / "export.json").read_bytes().decode("utf-8"))
        suyo = (x["format"], x["assembly"]["id"]) == (FORMATO, conjunto)
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        suyo = False
    if not suyo:
        raise Fallo("no_free_name", f"“{EXPORTADO}/{sitio.name}” already exists and is "
                                  "not from this assembly: remove it or rename it.")


def que_se_puede() -> list:
    """Sin cargar usd-core, que tarda: solo si está."""
    usd = {"possible": True} if _esta() else {"possible": False, "reason": _sin_usd()}
    return [{"format": "mjcf", "possible": True}, {"format": "usd", **usd}]


def _esta() -> bool:
    """Si hay una usd-core, cargue o no. Una carpeta `pxr` a secas, la que deja una desinstalación a medias o una cualquiera donde
    se lanza la orden, Python la da por un paquete, pero sin fichero suyo (`origin`)."""
    x = find_spec("pxr")
    return x is not None and x.origin is not None


def _apuntada() -> bool:
    """Si pip y uv la dan por puesta: pedirles que la pongan no haría nada."""
    try:
        return metadata.distribution("usd-core") is not None
    except metadata.PackageNotFoundError:
        return False


def _sin_usd() -> str:
    pip, py = find_spec("pip"), shlex.quote(sys.executable)
    orden = f"{py} -m pip install" if pip else f"uv pip install --python {py}"
    if _esta() or _apuntada():
        return ("usd-core, which is needed to export to USD, is in TALOS's Python but does not load. Install it again "
                f"with “{orden} {'--force-reinstall' if pip else '--reinstall'} {USD_CORE}”. The MJCF comes out without it.")
    return ("Exporting to USD needs usd-core (218 MB), which does not come with TALOS. Install "
            f"it in its Python with “{orden} {USD_CORE}”. The MJCF comes out without it.")


def _con_usd():
    """Carga usd-core entera, y para si falta o está rota."""
    try:
        import pxr.UsdPhysics
        pxr.Usd.Stage.CreateInMemory()                              # hasta la primera escena no lee sus plugInfo.json
    except Exception:  # noqa: BLE001 — rota, falla de cualquier manera
        traceback.print_exc()                                       # al registro: por qué no carga
        raise Fallo("no_usd", _sin_usd()) from None


def _bibliotecas(formato: str, suelto: bool = False):
    """Carga de una vez todo lo que hace falta, sin que una parada lo corte a medias. Las funciones que lo piden después ya lo
    encuentran cargado."""
    with D.sin_parar():
        from .proyecto import dependencias
        dependencias()
        from . import exportado, judge_exported, juez, mallas, mjcf, paso  # noqa: F401
        if formato == "usd":
            _con_usd()
            from . import juez_usd, usd  # noqa: F401
        if suelto:
            from . import entrenable, juez_entrenable, libre  # noqa: F401


def hacer(proyecto: str, conjunto: str, sin_cargas: bool = False, formato: str = "mjcf", base_libre: bool = False,
          entrenable: str | None = None) -> dict:
    """Exporta el conjunto. → {"id": el de lo que ha dejado} y, si la de antes no estaba como se dejó, su nombre de ahora en
    "set_aside"."""
    suelto = base_libre or entrenable is not None
    if suelto and formato != "usd":
        raise D.PeticionMala("bad_request", f"--{'free-base' if entrenable is None else 'trainable'} only works with --format usd.")
    carpeta = Carpeta(Path(proyecto))
    leer_conjunto(carpeta, conjunto)
    raiz, ident = carpeta.raiz.resolve(), f"{conjunto}_{formato}" if not suelto else \
        f"{conjunto}_{formato}_free" if entrenable is None else f"{conjunto}_trainable"
    with D.nueva(raiz, EXPORTADO, MARCA) as (todas, nueva), \
            tempfile.TemporaryDirectory(prefix=f"{MARCA}-{os.getpid()}-") as aparte:
        D.restos(Path(tempfile.gettempdir()), MARCA)
        _fase("reading")
        _bibliotecas(formato, suelto)
        _libre(todas / ident, conjunto)
        from . import proyecto as P
        from .exportado import como_se_dejo
        copia = P.copiar(carpeta, conjunto, Path(aparte) / "project")
        dicho = None
        if entrenable is not None:
            from .entrenable import leer
            dicho = leer(carpeta, entrenable, copia)
        _escribir(copia, conjunto, sin_cargas, nueva, formato, suelto, dicho)
        _fase("saving")
        with D.turno(todas, TURNO_S, "Another export of this project is being saved and does not finish: try again."):
            P.sin_cambios(carpeta, copia, None if dicho is None else dicho.ruta)
            _libre(todas / ident, conjunto)
            tocada = os.path.lexists(todas / ident) and not como_se_dejo(todas / ident)
            D.ya_no_se_para()                                       # desde aquí ya no se para: un cambio de nombre
            if tocada:
                return {"id": ident, "set_aside": D.apartar(nueva, todas / ident)}
            D.poner(nueva, todas / ident)
    return {"id": ident}


def _bring(made: Path, place: Path):
    """What was written and judged in `made`, to `place`, in the project; and there, byte by byte, it is still what was judged. It is not
    written in the project because the libraries do not take every path: OCCT does not write in one with ^ or |, MuJoCo does not open one
    with a backslash, and neither takes bytes that are not UTF-8."""
    from .exportado import como_se_dejo
    for f in sorted(made.rglob("*")):
        to = place / f.relative_to(made)
        if f.is_dir():
            to.mkdir()
        else:
            shutil.copyfile(f, to)
    if not como_se_dejo(place):
        raise OSError(f"what reached {place.name} is not what was judged")


def _escribir(carpeta: Carpeta, conjunto: str, sin_cargas: bool, place: Path, formato: str, suelto: bool = False, dicho=None):
    """Todo lo exportado, comprobado, en la carpeta `nueva`. `carpeta`: la copia de proyecto.copiar. El USD sale del mismo robot
    que el MJCF, que se escribe igual, aparte y para tirarlo: con él se mira en MuJoCo qué se toca, el paso de tiempo y que el
    robot sea el de `simula`. `suelto`: sin sujetar la base; `dicho`: lo de entrenable.leer."""
    from ..encaja.conjunto import normal
    from ..encaja.operacion import _leer_step
    from . import choques, exportado, judge_exported, juez, mallas, mjcf, paso, proyecto, robot
    nueva = carpeta.raiz.with_name("made")                              # outside the project; at the end, _bring copies it to `place`
    nueva.mkdir()
    o = proyecto.reunir(carpeta, conjunto)
    L = o.L
    if dicho is not None:
        dicho.cuadra(L)
    gravedad = L.c.get("gravity", [0, 0, -1])
    giro = robot.hacia_abajo(gravedad) if dicho is None else robot.mirando(gravedad, dicho.delante)
    _fase("meshing")
    sitio = nueva if formato == "mjcf" else nueva / "mjcf"
    (sitio / mjcf.MALLAS).mkdir(parents=True)
    hechas = {}
    for p in L.c["parts"]:
        solido = _leer_step(o.S, o.solidos[normal(p["solid"])], p["solid"])
        hechas[p["id"]] = mallas.hacer(o.S, p["id"], solido, p["placement"], giro, sitio / mjcf.MALLAS)
    _fase("writing")
    masas = [m for m in o.masas if not (sin_cargas and m.tipo == "payload")]
    r = robot.describir(L, masas, hechas, giro)
    xml = sitio / "robot.xml"
    with choques.avisos() as avisos:
        xml.write_text(mjcf.escribir(r), encoding="utf-8")
        modelo = choques.cargar(xml)
        excluidos = _excluir(r, choques.montado(modelo, con_padres=True))
        r.excluidos, r.paso_s = [tuple(x["bodies"]) for x in excluidos], paso.paso_s(modelo)
        xml.write_text(mjcf.escribir(r), encoding="utf-8")
        escrito = r
        if suelto:
            from . import libre
            escrito = libre.suelta(r, None if dicho is None else dicho.base)
            libre.aligerar(escrito, sitio / mjcf.MALLAS)
            r.paso_s = min(r.paso_s, paso.paso_s(libre.modelo(xml)))
            xml.write_text(mjcf.escribir(r), encoding="utf-8")
        if formato == "usd":
            from . import juez_usd, usd
            rutas = usd.escribir(escrito, sitio / mjcf.MALLAS, nueva / "robot.usdc")
        _fase("checking")
        modelo, cortas = juez.juzgar(xml, o, hechas, giro, sin_cargas, [x["bodies"] for x in excluidos]), None
        if suelto:
            juez.ritmo_suelto(xml, r.paso_s)
            base = next(n for n, cu in escrito.cuerpos.items() if cu.padre is None)
            cortas = juez_usd.juzgar(nueva / "robot.usdc", r, o, hechas, base)
        elif formato == "usd":
            juez_usd.juzgar(nueva / "robot.usdc", r, o, hechas)
        al_girar = choques.al_girar(modelo, {j["id"]: j["limits_deg"] for j in L.c["joints"]})
    medidas = {p: (o.G.volumen(m.solido), choques.envolvente_mm3(mallas.leer(sitio / mjcf.MALLAS / f"{p}.stl")["vertices"]))
               for p, m in hechas.items()}
    x = exportado.componer(o, conjunto, sin_cargas, r, hechas, medidas, excluidos, al_girar, list(dict.fromkeys(avisos)))
    if formato == "usd":
        x = exportado.en_usd(x, rutas, usd.version())
    x = exportado.con_motores(x, o, r, formato)                        # before the base: it replaces what is said about the step
    if formato == "usd":
        if suelto:
            prims = usd.prims(nueva / "robot.usdc")
            x = exportado.sin_sujetar(x, base, prims["bodies"][base], escrito, cortas)
        if dicho is not None:
            from . import entrenable, juez_entrenable
            entrenable.guardar(nueva, entrenable.componer(o, escrito, dicho, prims, modelo, x["payloads"]["text"]))
            juez_entrenable.juzgar(nueva, o, dicho, giro)
            x = exportado.para_entrenar(x, dicho)
        shutil.rmtree(sitio)
    exportado.guardar(nueva, exportado.read_back(x))
    judge_exported.judge(nueva, o, modelo, cortas, dicho, carpeta)
    _bring(nueva, place)


def _excluir(r, tocan: dict) -> list:
    """Los pares que no se empujan, con su porqué: primero los que une cada junta, se toquen o no; después, los demás que
    MuJoCo da en contacto montado (`tocan`, choques.montado)."""
    out = []
    juntas = {(cu.padre, cu.nombre): cu.junta.nombre for cu in r.cuerpos.values() if cu.junta is not None}
    pares = [(par, f"joint {j} connects them") for par, j in juntas.items()]
    unidos = {frozenset(par) for par in juntas}
    pares += [(par, "they touch when assembled: their collision shapes (the convex hull "
                    "of each part, the boxes and cylinders of each datasheet) overlap") for par in sorted(tocan) if frozenset(par) not in unidos]
    for par, motivo in pares:
        mete, *formas = tocan.get(tuple(sorted(par)), (None,))
        out.append({"bodies": list(par), "reason": motivo, "penetration_mm": None if mete is None else round(mete, 3),
                    "shapes": formas})
    return out


def main(argv=None) -> int:
    def atender():
        a = D.Argumentos(prog="python -m talos_trabajadores.exportar", description="Exports an assembly with its shapes.")
        ordenes = a.add_subparsers(dest="command", required=True, parser_class=D.Argumentos)
        ordenes.add_parser("options", help="which formats can be exported here")
        h = ordenes.add_parser("make", help="exports one and leaves it in the project")
        h.add_argument("--project", dest="proyecto", metavar="PROJECT", required=True)
        h.add_argument("--assembly", dest="conjunto", metavar="ASSEMBLY", required=True)
        h.add_argument("--format", dest="formato", choices=FORMATOS, default="mjcf")
        h.add_argument("--without-payloads", dest="sin_cargas", action="store_true")
        suelto = h.add_mutually_exclusive_group()
        suelto.add_argument("--free-base", dest="base_libre", action="store_true")
        suelto.add_argument("--trainable", dest="entrenable", metavar="FILE")
        x = a.parse_args(argv)
        if x.command == "options":
            decir({"formats": que_se_puede()})
            return
        try:
            hecho = hacer(x.proyecto, x.conjunto, x.sin_cargas, x.formato, x.base_libre, x.entrenable)
        except (Fallo, OSError):
            raise
        except Exception:  # noqa: BLE001 — fallo nuestro: la traza al registro, y a quien llama su línea
            traceback.print_exc()
            raise Fallo("internal", "TALOS failed while exporting. The details are in the log.") from None
        decir({"done": hecho})
    return D.correr("export", atender)


if __name__ == "__main__":
    # Las bibliotecas de CAD escriben en la salida 1: las líneas JSON van por una copia suya y lo demás, a la de errores
    sys.stdout = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.exit(main())
