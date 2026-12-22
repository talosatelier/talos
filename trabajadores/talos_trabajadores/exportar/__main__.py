"""Exporta un conjunto con sus formas, sin IA.

    python -m talos_trabajadores.exportar hacer --proyecto CARPETA --conjunto ID [--sin-cargas]

Contesta como `generar`: una línea JSON por fase (`{"fase", "hecho", "total"}`) y al final `{"hecho": {"id"}}` o
`{"fallo": {"codigo", "texto"}}`. Sale con 0 hecho, 1 no se ha podido, 2 petición mala, y 128 + señal si lo paran.

Deja `<proyecto>/exportado/<conjunto>_mjcf/` de golpe (comun/demostracion.py): `robot.xml` (MJCF; m, kg, rad), `mallas/`
con un STL por pieza y `exportado.json`. Con `--sin-cargas`, sin las cargas del conjunto (lo que levanta), ni su peso ni su
bolita. Si había una de ese conjunto y sigue como se dejó, la sustituye entera. Si alguien ha cambiado, añadido o quitado
algo, no se pierde: pasa a `<conjunto>_mjcf_1` (o `_2`…) y se contesta también `"apartada"`, con ese nombre. Una carpeta con
su nombre que no sea de aquí no se toca."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

from ..comun import demostracion as D
from ..comun.demostracion import Fallo, decir
from ..generar.proyecto import Carpeta, leer_conjunto

EXPORTADO = "exportado"
MARCA = "talos-exportar"
TURNO_S = 20
FASES = ("leyendo", "mallando", "escribiendo", "comprobando", "guardando")


def _fase(nombre: str):
    decir({"fase": nombre, "hecho": FASES.index(nombre), "total": len(FASES)})


def _libre(sitio: Path, conjunto: str):
    """Para si en `sitio` hay algo que no dejó esta orden para este conjunto: se borraría."""
    from .exportado import FORMATO
    if not os.path.lexists(sitio):
        return
    try:
        x = json.loads((sitio / "exportado.json").read_bytes().decode("utf-8"))
        suyo = (x["formato"], x["conjunto"]["id"]) == (FORMATO, conjunto)
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        suyo = False
    if not suyo:
        raise Fallo("sin_nombre", f"«{EXPORTADO}/{sitio.name}» ya existe y no es de este conjunto: quítala o cámbiale el "
                                  "nombre.")


def _bibliotecas():
    """Carga de una vez todo lo que hace falta, sin que una parada lo corte a medias. Las funciones que lo piden después ya lo
    encuentran cargado."""
    with D.sin_parar():
        from .proyecto import dependencias
        dependencias()
        import scipy.spatial  # noqa: F401 — lo pide choques.envolvente_mm3

        from . import exportado, juez, mallas, mjcf, paso  # noqa: F401


def hacer(proyecto: str, conjunto: str, sin_cargas: bool = False) -> dict:
    """Exporta el conjunto. → {"id": el de lo que ha dejado} y, si la de antes no estaba como se dejó, su nombre de ahora en
    "apartada"."""
    carpeta = Carpeta(Path(proyecto))
    leer_conjunto(carpeta, conjunto)
    raiz, ident = carpeta.raiz.resolve(), f"{conjunto}_mjcf"
    with D.nueva(raiz, EXPORTADO, MARCA) as (todas, nueva), \
            tempfile.TemporaryDirectory(prefix=f"{MARCA}-{os.getpid()}-") as aparte:
        D.restos(Path(tempfile.gettempdir()), MARCA)
        _fase("leyendo")
        _bibliotecas()
        _libre(todas / ident, conjunto)
        from . import proyecto as P
        from .exportado import como_se_dejo
        copia = P.copiar(carpeta, conjunto, Path(aparte))
        _escribir(copia, conjunto, sin_cargas, nueva)
        _fase("guardando")
        with D.turno(todas, TURNO_S, "Otra exportación de este proyecto se está guardando y no acaba: prueba otra vez."):
            P.sin_cambios(carpeta, copia)
            _libre(todas / ident, conjunto)
            tocada = os.path.lexists(todas / ident) and not como_se_dejo(todas / ident)
            D.ya_no_se_para()                                       # desde aquí ya no se para: un cambio de nombre
            if tocada:
                return {"id": ident, "apartada": D.apartar(nueva, todas / ident)}
            D.poner(nueva, todas / ident)
    return {"id": ident}


def _escribir(carpeta: Carpeta, conjunto: str, sin_cargas: bool, nueva: Path):
    """Todo lo exportado, comprobado, en la carpeta `nueva`. `carpeta`: la copia de proyecto.copiar."""
    from ..encaja.conjunto import normal
    from ..encaja.operacion import _leer_step
    from . import choques, exportado, juez, mallas, mjcf, paso, proyecto, robot
    o = proyecto.reunir(carpeta, conjunto)
    L = o.L
    giro = robot.hacia_abajo(L.c.get("gravedad", [0, 0, -1]))
    _fase("mallando")
    (nueva / mjcf.MALLAS).mkdir()
    hechas = {}
    for p in L.c["piezas"]:
        solido = _leer_step(o.S, o.solidos[normal(p["solido"])], p["solido"])
        hechas[p["id"]] = mallas.hacer(o.S, p["id"], solido, p["colocacion"], giro, nueva / mjcf.MALLAS)
    _fase("escribiendo")
    masas = [m for m in o.masas if not (sin_cargas and m.tipo == "carga")]
    r = robot.describir(L, masas, hechas, giro)
    xml = nueva / "robot.xml"
    with choques.avisos() as avisos:
        xml.write_text(mjcf.escribir(r), encoding="utf-8")
        modelo = choques.cargar(xml)
        excluidos = _excluir(r, choques.montado(modelo, con_padres=True))
        r.excluidos, r.paso_s = [tuple(x["cuerpos"]) for x in excluidos], paso.paso_s(modelo)
        xml.write_text(mjcf.escribir(r), encoding="utf-8")
        _fase("comprobando")
        modelo = juez.juzgar(xml, o, hechas, giro, sin_cargas, [x["cuerpos"] for x in excluidos])
        al_girar = choques.al_girar(modelo, {j["id"]: j["limites_grados"] for j in L.c["juntas"]})
    medidas = {p: (o.G.volumen(m.solido), choques.envolvente_mm3(mallas.leer(nueva / mjcf.MALLAS / f"{p}.stl")["vertices"]))
               for p, m in hechas.items()}
    x = exportado.componer(o, conjunto, sin_cargas, r, hechas, medidas, excluidos, al_girar, list(dict.fromkeys(avisos)))
    exportado.guardar(nueva, x)


def _excluir(r, tocan: dict) -> list:
    """Los pares que no se empujan, con su porqué: primero los que une cada junta, se toquen o no; después, los demás que
    MuJoCo da en contacto montado (`tocan`, choques.montado)."""
    out = []
    juntas = {(cu.padre, cu.nombre): cu.junta.nombre for cu in r.cuerpos.values() if cu.junta is not None}
    pares = [(par, f"los une la junta {j}") for par, j in juntas.items()]
    unidos = {frozenset(par) for par in juntas}
    pares += [(par, "se tocan montados: sus formas de choque (la envolvente de cada pieza, las cajas y los cilindros de cada "
                    "ficha) se meten una en otra") for par in sorted(tocan) if frozenset(par) not in unidos]
    for par, motivo in pares:
        mete, *formas = tocan.get(tuple(sorted(par)), (None,))
        out.append({"cuerpos": list(par), "motivo": motivo, "penetracion_mm": None if mete is None else round(mete, 3),
                    "formas": formas})
    return out


def main(argv=None) -> int:
    def atender():
        a = D.Argumentos(prog="python -m talos_trabajadores.exportar", description="Exporta un conjunto con sus formas.")
        ordenes = a.add_subparsers(dest="orden", required=True, parser_class=D.Argumentos)
        h = ordenes.add_parser("hacer", help="exporta uno y lo deja en el proyecto")
        h.add_argument("--proyecto", required=True)
        h.add_argument("--conjunto", required=True)
        h.add_argument("--sin-cargas", action="store_true")
        x = a.parse_args(argv)
        try:
            hecho = hacer(x.proyecto, x.conjunto, x.sin_cargas)
        except (Fallo, OSError):
            raise
        except Exception:  # noqa: BLE001 — fallo nuestro: la traza al registro, y a quien llama su línea
            traceback.print_exc()
            raise Fallo("interno", "TALOS ha fallado al exportar. El detalle está en el registro.") from None
        decir({"hecho": hecho})
    return D.correr("exportar", atender)


if __name__ == "__main__":
    # Las bibliotecas de CAD escriben en la salida 1: las líneas JSON van por una copia suya y lo demás, a la de errores
    sys.stdout = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.exit(main())
