"""Exporta un conjunto con sus formas, sin IA.

    python -m talos_trabajadores.exportar hacer --proyecto CARPETA --conjunto ID [--sin-cargas]

Contesta como `generar`: una línea JSON por fase (`{"fase", "hecho", "total"}`) y al final `{"hecho": {"id"}}` o
`{"fallo": {"codigo", "texto"}}`. Sale con 0 hecho, 1 no se ha podido, 2 petición mala, y 128 + señal si lo paran.

Deja `<proyecto>/exportado/<conjunto>_mjcf/` de golpe (comun/demostracion.py): `robot.xml` (MJCF; m, kg, rad), `mallas/`
con un STL por pieza y `exportado.json`. Con `--sin-cargas`, sin las cargas del conjunto (lo que levanta), ni su peso ni su
bolita. Si había una de ese conjunto, la sustituye entera; una carpeta con ese nombre que no sea de aquí no se toca."""

from __future__ import annotations

import json
import os
import sys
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


def hacer(proyecto: str, conjunto: str, sin_cargas: bool = False) -> str:
    """Exporta el conjunto y contesta el id de lo que ha dejado."""
    carpeta = Carpeta(Path(proyecto))
    leer_conjunto(carpeta, conjunto)
    raiz, ident = carpeta.raiz.resolve(), f"{conjunto}_mjcf"
    with D.nueva(raiz, EXPORTADO, MARCA) as (todas, nueva):
        _libre(todas / ident, conjunto)
        _escribir(carpeta, conjunto, sin_cargas, nueva)
        _fase("guardando")
        with D.turno(todas, TURNO_S, "Otra exportación de este proyecto se está guardando y no acaba: prueba otra vez."):
            D.ya_no_se_para()                                       # desde aquí ya no se para: un cambio de nombre
            _libre(todas / ident, conjunto)
            D.poner(nueva, todas / ident)
    return ident


def _escribir(carpeta: Carpeta, conjunto: str, sin_cargas: bool, nueva: Path):
    """Todo lo exportado, comprobado, en la carpeta `nueva`."""
    _fase("leyendo")
    from ..encaja.conjunto import normal
    from ..encaja.operacion import _leer_step
    from ..simula.modelo import cargar as compilar
    from . import choques, exportado, juez, mallas, mjcf, proyecto, robot
    o = proyecto.reunir(carpeta, conjunto)
    L = o.L
    _fase("mallando")
    (nueva / mjcf.MALLAS).mkdir()
    hechas = {}
    for p in L.c["piezas"]:
        solido = _leer_step(o.S, o.solidos[normal(p["solido"])], p["solido"])
        hechas[p["id"]] = mallas.hacer(o.S, p["id"], solido, p["colocacion"], nueva / mjcf.MALLAS)
    _fase("escribiendo")
    masas = [m for m in o.masas if not (sin_cargas and m.tipo == "carga")]
    cargas = [(m.cuerpo, m.masa_g / 1000, m.centro_mm / 1000) for m in o.masas if m.tipo == "carga"]
    r = robot.describir(L, masas, hechas)
    xml = nueva / "robot.xml"

    def cargar():
        xml.write_text(mjcf.escribir(r), encoding="utf-8")
        try:
            return choques.cargar(xml)
        except ValueError as e:
            motivo = " ".join(str(e).replace(f"{nueva}{os.sep}", "").split())
            raise Fallo("modelo_no_carga", f"MuJoCo no carga lo exportado: {motivo[:300]}.") from None
    with choques.avisos() as avisos:
        juntas = {(cu.padre, cu.nombre): cu.junta.nombre for cu in r.cuerpos.values() if cu.junta is not None}
        tocan = choques.montado(cargar(), con_padres=True)
        excluidos = _excluir(juntas, tocan)
        r.excluidos = [tuple(x["cuerpos"]) for x in excluidos]
        modelo = cargar()
        _fase("comprobando")
        juez.como_simula(modelo, compilar(o.xml), cargas if sin_cargas else [])
        se_ven = {m.id: (m.cuerpo, m.centro_mm / 1000) for m in masas if m.tipo == "carga"}
        juez.en_su_sitio(o.S, modelo, juez.solidos(o.G, L, hechas), se_ven,
                         {f.nombre for cu in r.cuerpos.values() for f in cu.formas if f.de in ("pieza", "componente")})
        juez.sin_empujones(modelo)
        al_girar = choques.al_girar(modelo, {j["id"]: j["limites_grados"] for j in L.c["juntas"]})
    medidas = {p: (o.G.volumen(m.solido), choques.envolvente_mm3(mallas.leer(nueva / mjcf.MALLAS / f"{p}.stl")["vertices"]))
               for p, m in hechas.items()}
    x = exportado.componer(o, conjunto, sin_cargas, r, hechas, medidas, excluidos, al_girar, list(dict.fromkeys(avisos)))
    (nueva / "exportado.json").write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, indent=1) + "\n",
                                          encoding="utf-8")


def _excluir(juntas: dict, tocan: dict) -> list:
    """Los pares que no se empujan, con su porqué: primero los que une cada junta, se toquen o no; después, los demás que MuJoCo
    da en contacto montado."""
    out = []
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
            ident = hacer(x.proyecto, x.conjunto, x.sin_cargas)
        except (Fallo, OSError):
            raise
        except Exception:  # noqa: BLE001 — fallo nuestro: la traza al registro, y a quien llama su línea
            traceback.print_exc()
            raise Fallo("interno", "TALOS ha fallado al exportar. El detalle está en el registro.") from None
        decir({"hecho": {"id": ident}})
    return D.correr("exportar", atender)


if __name__ == "__main__":
    # Las bibliotecas de CAD escriben en la salida 1: las líneas JSON van por una copia suya y lo demás, a la de errores
    sys.stdout = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.exit(main())
