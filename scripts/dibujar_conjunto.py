#!/usr/bin/env python3
"""Draws an assembly (`talos-assembly/1`) as PNG for a person to look at: for each angle, one sheet with four views
(isometric from the front, isometric from the back, front view from +Z and side view from +X), each body in its own
colour, CAD edges on top, legend and measurements in mm.

Las cuatro vistas salen de `rasterizar.py`: proyección ortográfica con memoria de profundidad por píxel, así que lo
de delante tapa a lo de detrás de verdad (matplotlib 3D no lo hace: ordena por colección y engaña). Las aristas son
las del CAD (las de OCCT, sin las costuras de los cilindros) y se pintan solo donde no las tapa nada.

Reutiliza la geometría de `encaja` (`talos_trabajadores.encaja.operacion._leer`): los mismos cuerpos colocados (las
piezas desde su STEP, los componentes desde su ficha, los tornillos desde su designación) y los mismos grupos que gira
cada junta (el cuerpo de cada actuador con el lado de su junta que dice `actuator_body_on`, de serie el padre). Lo
que se ve es lo que mide `encaja`.

Uso (con el Python de .venv, que trae cadquery y matplotlib):
    .venv/bin/python scripts/dibujar_conjunto.py ASSEMBLY BASE OUTPUT [--angles 0 60 -60] [--joint ID]
                                                 [--cut z=8]

- CONJUNTO: el JSON del conjunto; BASE: la carpeta de la que cuelgan las rutas de sus sólidos y fichas; SALIDA: la
  carpeta donde deja `<nombre>_<ángulo>.png` (`<nombre>_<ángulo>_cut_z8.png` con corte).
- `--angles`: ángulos de la junta (de serie, 0); `--joint`: cuál (de serie, la primera; sin juntas, solo 0).
- `--cut axis=valor`: quita todo lo que tenga esa coordenada mayor que el valor (en las cuatro vistas), para ver
  por dentro; lo cortado del material se ve claro y rayado.
- «Arriba» en las vistas es lo contrario de la `gravity` del conjunto (de serie, +Z).
- Las `zonas` de las fichas (sitios que un componente necesita libres: conectores, cables; no son material) se
  dibujan encima de todo, translúcidas y rayadas en magenta, para que se vean aunque queden detrás o dentro de algo, y
  salen en la leyenda con su tipo y su componente. Giran con su parte.

Sale con 0 y una línea por imagen; con 2 y un mensaje si el conjunto no se puede leer (el motivo de `encaja`) o si la
opción no vale. Misma entrada, mismos bytes de PNG."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rasterizar as R  # noqa: E402

COLORES_PIEZAS = ("#4C78A8", "#E45756", "#54A24B", "#B279A2", "#9D755D", "#72B7B2")
COLORES_PARTES = {"body": "#3B3B3B", "output": "#F58518", "idler": "#EECA3B"}
NOMBRE_PARTE = {"body": "body", "output": "output plate", "idler": "idler"}
COLOR_TORNILLO = "#BAB0AC"
COLOR_ZONA = "#D6249F"      # magenta: no lo usa ninguna pieza ni parte
ALFA_ZONA = 0.45            # lo que tapa la zona del color de debajo (fuera de las rayas)
EJES = "xyz"
PX_DIAGONAL = 1000          # la diagonal de la caja del conjunto ocupa unos tantos píxeles en cada vista


class NoSePuede(Exception):
    pass


def leer(conjunto: Path, base: Path):
    """(módulos de encaja, modelo) del conjunto con sus sólidos y fichas de `base`."""
    from talos_trabajadores.comun.codigos import Parada
    from talos_trabajadores.encaja import operacion as OP

    S, G = OP._occt()
    try:
        c = json.loads(conjunto.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise NoSePuede(f"cannot read {conjunto}: {e}") from None

    def entrada(papel, ruta):
        return SimpleNamespace(papel=papel, ruta=ruta, camino=base / ruta)
    pet = SimpleNamespace(conjunto=entrada("assembly", str(conjunto)),
                          solidos=[entrada("solid", r) for r in dict.fromkeys(p["solid"] for p in c["parts"])
                                   if (base / r).is_file()],
                          fichas=[entrada("datasheet", r) for r in dict.fromkeys(x["datasheet"] for x in c.get("components", []))
                                  if (base / r).is_file()])
    pet.conjunto.camino = conjunto
    try:
        return G, OP._leer(S, G, pet)
    except Parada as p:
        from talos_trabajadores.encaja.codigos import mensaje
        raise NoSePuede(mensaje(p.codigo, p.valores)) from None


def triangulos(forma, tolerancia: float = 0.05):
    """Los triángulos de la forma de OCCT: lista de 3 × 3 (mm), orientados hacia fuera."""
    import cadquery as cq

    vertices, caras = cq.Shape.cast(forma).tessellate(tolerancia, 0.3)
    v = [(p.x, p.y, p.z) for p in vertices]
    return [(v[a], v[b], v[c]) for a, b, c in caras]


def polilineas(forma, paso_mm: float = 0.4) -> list:
    """Las aristas del CAD de la forma como polilíneas (M, 3), sin las costuras (la arista por la que OCCT cierra
    una cara de revolución, que no es un canto de la pieza)."""
    import cadquery as cq
    import numpy as np
    from OCP.BRep import BRep_Tool

    s = cq.Shape.cast(forma)
    costuras = [e for f in s.Faces() for e in f.Edges() if BRep_Tool.IsClosed_s(e.wrapped, f.wrapped)]
    out = []
    for e in s.Edges():
        if any(e.wrapped.IsSame(c.wrapped) for c in costuras):
            continue
        if e.geomType() == "LINE":
            ts = [0.0, 1.0]
        else:
            n = max(8, int(np.ceil(e.Length() / paso_mm)) + 1)
            ts = np.linspace(0.0, 1.0, n).tolist()
        out.append(np.array([(p.x, p.y, p.z) for p in e.positions(ts)]))
    return out


def cuerpos_a(G, m, junta: str | None, angulo: float) -> list:
    """[(nombre, etiqueta, color, forma)] con la junta girada `angulo` grados."""
    giro = None
    moviles = set()
    if junta is not None and angulo:
        j = next(x for x in m.c["joints"] if x["id"] == junta)
        giro = G.giro(j["axis"]["point_mm"], j["axis"]["direction"], angulo)
        moviles = m.moviles[junta]
    piezas = [p["id"] for p in m.c["parts"]]
    n_tornillos = sum(1 for c in m.cuerpos.values() if c.tipo == "screw")
    out = []
    for nombre, c in m.cuerpos.items():
        forma = G.mover(c.forma, giro) if nombre in moviles else c.forma
        if c.tipo == "part":
            etiqueta, color = nombre, COLORES_PIEZAS[piezas.index(nombre) % len(COLORES_PIEZAS)]
        elif c.tipo == "component":
            parte = nombre.split(".", 1)[1]
            etiqueta, color = f"{c.dueno} · {NOMBRE_PARTE.get(parte, parte)}", COLORES_PARTES.get(parte, "#888888")
        else:
            etiqueta, color = f"screws ({n_tornillos})", COLOR_TORNILLO
        out.append((nombre, etiqueta, color, forma))
    return out


def zonas_a(G, m, junta: str | None, angulo: float) -> list:
    """[(nombre, etiqueta, color, forma)] de las zonas de las fichas con la junta girada `angulo` grados (la zona va
    con su parte)."""
    giro = None
    if junta is not None and angulo:
        j = next(x for x in m.c["joints"] if x["id"] == junta)
        giro = G.giro(j["axis"]["point_mm"], j["axis"]["direction"], angulo)
    out = []
    for z in m.zonas:
        mueve = giro is not None and z.nodo in m.nodos_moviles[junta]
        out.append((f"{z.componente}.{z.ficha['id']}", f"free zone: {z.ficha['type']} ({z.componente})", COLOR_ZONA,
                    G.mover(z.forma, giro) if mueve else z.forma))
    return out


def con_zonas(v: SimpleNamespace, zonas: list, corte=None) -> SimpleNamespace:
    """La vista `v` con las zonas encima de todo (sin profundidad: se ven aunque las tape algo), translúcidas y con
    rayas a 45°; `v.zona` = máscara (alto, ancho) de los píxeles que ocupan."""
    import numpy as np
    from matplotlib.colors import to_rgb

    v.zona = np.zeros((v.cam.alto, v.cam.ancho), dtype=bool)
    if not zonas:
        return v
    tris = np.concatenate([np.array(triangulos(f), dtype=float).reshape(-1, 3, 3) for *_, f in zonas])
    v.zona = R.rasterizar(v.cam, tris, np.zeros(len(tris), dtype=np.int64), corte).ids >= 0
    color = np.array(to_rgb(COLOR_ZONA))
    filas, cols = np.nonzero(v.zona)
    raya = ((filas + cols) % 8) < 2
    rgb = v.rgb.copy()
    rgb[filas, cols] = rgb[filas, cols] * (1 - ALFA_ZONA) + color * ALFA_ZONA
    rgb[filas[raya], cols[raya]] = color
    v.rgb = rgb
    return v


# ------------------------------------------------------------------------------------------------------------------
# Vistas
# ------------------------------------------------------------------------------------------------------------------
def arriba_de(conjunto: dict):
    """Arriba de las vistas: lo contrario de la gravedad del conjunto (de serie [0, 0, −1])."""
    import numpy as np

    g = np.asarray(conjunto.get("gravity", [0, 0, -1]), dtype=float)
    return -g / np.linalg.norm(g)


def iso_delante(arriba):
    """Dirección de la isométrica por delante: a partes iguales arriba, delante (+Z; −Y si arriba va por Z) y +X
    (o +Y si arriba va por X). La de detrás es la contraria exacta: lo que tapa una lo enseña la otra."""
    import numpy as np

    u = np.asarray(arriba, dtype=float)
    u = u / np.linalg.norm(u)

    def fuera(v, *de):
        v = np.asarray(v, dtype=float)
        for w in de:
            v = v - (v @ w) * w
        return v

    f = fuera([0, 0, 1], u) if abs(u[2]) < 0.9 else fuera([0, -1, 0], u)
    f /= np.linalg.norm(f)
    s = fuera([1, 0, 0], u, f)
    if np.linalg.norm(s) < 0.3:
        s = fuera([0, 1, 0], u, f)
    s /= np.linalg.norm(s)
    d = f + s + u
    return d / np.linalg.norm(d)


def _desde(d) -> str:
    return " ".join(f"{'+' if v > 0 else '−'}{EJES[k]}" for k, v in enumerate(d) if abs(v) > 1e-6)


def vistas(arriba) -> list:
    """[(título, dirección)] de las cuatro vistas de la lámina."""
    import numpy as np

    d = iso_delante(arriba)
    return [(f"isometric, front (from {_desde(d)})", d),
            (f"isometric, back (from {_desde(-d)})", -d),
            ("front view (from +z)", np.array([0.0, 0.0, 1.0])),
            ("side view (from +x)", np.array([1.0, 0.0, 0.0]))]


def malla(cuerpos: list, con_aristas: bool = True) -> SimpleNamespace:
    """Triángulos (N, 3, 3) con su cuerpo (N,), colores (K, 3), aristas del CAD y leyenda de los cuerpos."""
    import numpy as np
    from matplotlib.colors import to_rgb

    tris, cuerpo, colores, pls, pl_cuerpo, leyenda, nombres = [], [], [], [], [], {}, []
    for k, (nombre, etiqueta, color, forma) in enumerate(cuerpos):
        t = np.array(triangulos(forma), dtype=float).reshape(-1, 3, 3)
        tris.append(t)
        cuerpo.append(np.full(len(t), k, dtype=np.int64))
        colores.append(to_rgb(color))
        nombres.append(nombre)
        leyenda.setdefault(etiqueta, color)
        if con_aristas:
            for pl in polilineas(forma):
                pls.append(pl)
                pl_cuerpo.append(k)
    return SimpleNamespace(tris=np.concatenate(tris), cuerpo=np.concatenate(cuerpo), colores=np.array(colores),
                           polilineas=pls, pl_cuerpo=pl_cuerpo, leyenda=leyenda, nombres=nombres)


def escala_de(limites) -> float:
    import numpy as np

    lo, hi = limites
    return PX_DIAGONAL / (float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))) + 4.0)


def vista(ma, direccion, arriba, limites, corte=None, escala: float | None = None) -> SimpleNamespace:
    """Una vista: cámara, imagen (profundidad e ids por píxel), ids de las aristas visibles y RGB."""
    lo, hi = limites
    cam = R.camara(direccion, arriba, lo, hi, escala or escala_de(limites))
    img = R.rasterizar(cam, ma.tris, ma.cuerpo, corte)
    ar = R.aristas(cam, img, ma.polilineas, ma.pl_cuerpo, corte)
    return SimpleNamespace(cam=cam, img=img, aristas=ar, rgb=R.pintar(cam, img, ma.tris, ma.colores, ar))


def _eje_mundo(v):
    """(índice, signo) si el vector va a lo largo de un eje del mundo; si no, None."""
    import numpy as np

    k = int(np.argmax(np.abs(v)))
    return (k, 1.0 if v[k] > 0 else -1.0) if abs(v[k]) > 0.999 else None


def _regla_mm(ancho_mm: float) -> float:
    for L in (50, 20, 10, 5, 2, 1):
        if L <= ancho_mm / 4:
            return float(L)
    return 1.0


def _panel(ax, titulo: str, v: SimpleNamespace):
    cam = v.cam
    izq, der, abajo, arriba = cam.extension_mm()
    eh, ev = _eje_mundo(cam.derecha), _eje_mundo(cam.arriba)
    if eh and ev:                    # de frente y de lado: ejes en coordenadas del mundo
        (kh, sh), (kv, sv) = eh, ev
        ax.imshow(v.rgb, extent=(sh * izq, sh * der, sv * abajo, sv * arriba), interpolation="antialiased")
        ax.set_xlabel(f"{EJES[kh]} (mm)")
        ax.set_ylabel(f"{EJES[kv]} (mm)")
        ax.tick_params(labelsize=8)
    else:                            # isométricas: regla en mm y triedro de los ejes
        ax.imshow(v.rgb, extent=(izq, der, abajo, arriba), interpolation="antialiased")
        ax.set_xticks([])
        ax.set_yticks([])
        L = _regla_mm(der - izq)
        x0, y0 = izq + 0.04 * (der - izq), abajo + 0.05 * (arriba - abajo)
        ax.plot([x0, x0 + L], [y0, y0], color="black", lw=3, solid_capstyle="butt")
        ax.text(x0 + L / 2, y0 + 0.015 * (arriba - abajo), f"{L:g} mm", ha="center", va="bottom", fontsize=9)
        cx, cy = der - 0.12 * (der - izq), abajo + 0.12 * (arriba - abajo)
        largo = 0.07 * min(der - izq, arriba - abajo)
        for k, color in enumerate(("#C0392B", "#27AE60", "#2471A3")):
            e = [0.0, 0.0, 0.0]
            e[k] = 1.0
            dx, dy = float(cam.derecha[k]) * largo, float(cam.arriba[k]) * largo
            ax.annotate("", xy=(cx + dx, cy + dy), xytext=(cx, cy),
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=1.5))
            ax.text(cx + 1.25 * dx, cy + 1.25 * dy, EJES[k], color=color, fontsize=9, ha="center", va="center")
    ax.set_title(titulo, fontsize=11)


def dibujar(cuerpos: list, titulo: str, destino: Path, limites, arriba, corte=None, zonas=()):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    ma = malla(cuerpos)
    manos = [Patch(color=c, label=e) for e, c in ma.leyenda.items()]
    manos += [Patch(facecolor=c, edgecolor=c, alpha=ALFA_ZONA + 0.2, hatch="///", label=e)
              for e, c in dict.fromkeys((e, c) for _, e, c, _ in zonas)]
    columnas = len(manos) if len(manos) <= 6 else -(-len(manos) // 2)       # más de 6: en dos filas
    extra = 0.35 * (-(-len(manos) // columnas) - 1)                         # pulgadas por fila de más
    escala = escala_de(limites)
    vs = [(nombre, con_zonas(vista(ma, d, arriba, limites, corte, escala), list(zonas), corte))
          for nombre, d in vistas(arriba)]
    # Rejilla de 2 × 2 con cada columna y cada fila del tamaño de sus vistas (todas a la misma escala en mm)
    anchos = [max(vs[0][1].cam.ancho, vs[2][1].cam.ancho), max(vs[1][1].cam.ancho, vs[3][1].cam.ancho)]
    altos = [max(vs[0][1].cam.alto, vs[1][1].cam.alto), max(vs[2][1].cam.alto, vs[3][1].cam.alto)]
    k = 15.0 / max(sum(anchos), sum(altos))          # pulgadas por píxel de imagen: lo más largo, 15 in
    ancho_in, alto_in = max(sum(anchos) * k + 1.6, 11.0), sum(altos) * k + 2.4 + extra
    fig = plt.figure(figsize=(ancho_in, alto_in), dpi=100)
    fig.suptitle(titulo, fontsize=13)
    rejilla = fig.add_gridspec(2, 2, width_ratios=anchos, height_ratios=altos, left=0.06, right=0.98,
                               top=1 - 0.9 / alto_in, bottom=(1.3 + extra) / alto_in, wspace=0.18, hspace=0.12)
    for i, (nombre, v) in enumerate(vs):
        _panel(fig.add_subplot(rejilla[i // 2, i % 2]), nombre, v)
    fig.legend(handles=manos, loc="lower center", ncol=columnas, fontsize=10, frameon=False)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".parcial")
    fig.savefig(parcial, format="png", metadata={"Software": None})
    plt.close(fig)
    parcial.replace(destino)


def limites_de(listas) -> tuple:
    """(lo, hi) en mm de todos los cuerpos de todas las listas, con 1 mm de margen."""
    import numpy as np

    puntos = np.concatenate([np.array(t) for cs in listas for _, _, _, f in cs for t in triangulos(f, 0.5)])
    return puntos.min(axis=0) - 1, puntos.max(axis=0) + 1


def leer_corte(texto: str | None):
    """«z=8» → (2, 8.0); None → None. ValueError si no se entiende."""
    if texto is None:
        return None
    eje, _, valor = texto.partition("=")
    eje = eje.strip().lower()
    if eje not in EJES or not valor.strip():
        raise ValueError(f"--cut has to be axis=value with axis x, y or z (e.g. z=8), not «{texto}»")
    return EJES.index(eje), float(valor)


def principal(argv=None) -> int:
    p = argparse.ArgumentParser(prog="dibujar_conjunto.py", description=__doc__.splitlines()[0])
    p.add_argument("conjunto", metavar="assembly", type=Path)
    p.add_argument("base", type=Path)
    p.add_argument("salida", metavar="output", type=Path)
    p.add_argument("--angles", dest="angulos", metavar="ANGLES", type=float, nargs="+", default=[0.0])
    p.add_argument("--joint", dest="junta", metavar="JOINT", default=None)
    p.add_argument("--cut", dest="corte", metavar="CUT", default=None, help="axis=value: removes everything above that coordinate (e.g. z=8)")
    a = p.parse_args(argv)
    try:
        corte = leer_corte(a.corte)
    except ValueError as e:
        print(f"dibujar_conjunto: {e}", file=sys.stderr)
        return 2
    try:
        G, m = leer(a.conjunto.resolve(), a.base.resolve())
    except NoSePuede as e:
        print(f"dibujar_conjunto: {e}", file=sys.stderr)
        return 2
    juntas = [j["id"] for j in m.c.get("joints", [])]
    junta = a.junta or (juntas[0] if juntas else None)
    if junta is not None and junta not in juntas:
        print(f"dibujar_conjunto: the assembly has no joint {junta}", file=sys.stderr)
        return 2
    angulos = a.angulos if junta is not None else [0.0]
    # Mismos límites en todas las imágenes: los de todos los ángulos juntos (y los mismos con corte o sin él)
    por_angulo = {ang: cuerpos_a(G, m, junta, ang) for ang in angulos}
    limites = limites_de(por_angulo.values())
    arriba = arriba_de(m.c)
    sufijo = f"_cut_{EJES[corte[0]]}{corte[1]:g}".replace("-", "minus") if corte else ""
    for ang, cs in por_angulo.items():
        txt = f"{ang:+g}".replace("+", "plus").replace("-", "minus") if ang else "0"
        destino = a.salida / f"{m.c['name']}_{txt}{sufijo}.png"
        titulo = f"{m.c['name']}" + (f" · joint {junta} at {ang:g}°" if junta else "")
        if corte:
            titulo += f" · section: removed {EJES[corte[0]]} > {corte[1]:g} mm"
        dibujar(cs, titulo, destino, limites, arriba, corte, zonas_a(G, m, junta, ang))
        print(destino)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
