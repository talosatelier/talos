"""Lo común de las pruebas de una pieza en malla (comun/malla.py, `medir` y `encaja` con STL).

Las mallas se hacen en la prueba (numpy y trimesh) y se escriben a STL aquí mismo, con los bytes a la vista: ninguna
entra en el repo (D-003, D-004). Las de trimesh (`box`, `icosphere`, `cylinder`) salen cerradas y con las normales
hacia fuera."""

from __future__ import annotations

import math

import numpy as np
import trimesh

REGISTRO = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])


def caja(x0, y0, z0, x1, y1, z1) -> tuple:
    """(vértices, caras) de la caja, 12 triángulos hacia fuera."""
    m = trimesh.creation.box(extents=(x1 - x0, y1 - y0, z1 - z0))
    m.apply_translation(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
    return np.asarray(m.vertices, dtype=float), np.asarray(m.faces)


def esfera(centro, radio: float, subdivisiones: int = 4) -> tuple:
    m = trimesh.creation.icosphere(subdivisions=subdivisiones, radius=radio)
    m.apply_translation(centro)
    return np.asarray(m.vertices, dtype=float), np.asarray(m.faces)


def cilindro_z(x, y, z0, z1, radio: float, lados: int = 128) -> tuple:
    m = trimesh.creation.cylinder(radius=radio, height=z1 - z0, sections=lados)
    m.apply_translation((x, y, (z0 + z1) / 2))
    return np.asarray(m.vertices, dtype=float), np.asarray(m.faces)


def juntar(*mallas) -> tuple:
    """Varias mallas en una sola lista de triángulos (sin unirlas: cada una sigue siendo una cáscara)."""
    vs, fs, n = [], [], 0
    for v, f in mallas:
        vs.append(v)
        fs.append(f + n)
        n += len(v)
    return np.vstack(vs), np.vstack(fs)


def al_reves(v, f) -> tuple:
    return v, f[:, ::-1].copy()


def mover(v, f, desplazamiento=(0, 0, 0), eje=None, grados: float = 0.0) -> tuple:
    """La malla girada `grados` alrededor de `eje` (por el origen) y después trasladada."""
    v = np.asarray(v, dtype=float)
    if eje is not None and grados:
        r = trimesh.transformations.rotation_matrix(math.radians(grados), eje)[:3, :3]
        v = v @ r.T
    return v + np.asarray(desplazamiento, dtype=float), f


def stl_binario(v, f, cabecera: bytes = b"malla de prueba de TALOS") -> bytes:
    tri = np.asarray(v, dtype=np.float32)[np.asarray(f)]
    reg = np.zeros(len(tri), dtype=REGISTRO)
    reg["v"] = tri
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    largo = np.linalg.norm(n, axis=1, keepdims=True)
    reg["n"] = np.divide(n, largo, out=np.zeros_like(n), where=largo > 0)
    return cabecera.ljust(80, b" ")[:80] + len(tri).to_bytes(4, "little") + reg.tobytes()


def stl_ascii(v, f, nombre: str = "prueba") -> bytes:
    tri = np.asarray(v, dtype=np.float32)[np.asarray(f)]
    filas = [f"solid {nombre}"]
    for t in tri:
        vertices = [f"      vertex {float(p[0])!r} {float(p[1])!r} {float(p[2])!r}" for p in t]
        filas += ["  facet normal 0 0 0", "    outer loop", *vertices, "    endloop", "  endfacet"]
    filas.append(f"endsolid {nombre}")
    return ("\n".join(filas) + "\n").encode("ascii")


def prisma_estrella(radio: float = 10.0, alto: float = 5.0) -> tuple:
    """El prisma de la estrella de cinco puntas {5/2} de la revisión F2b-R: una sola cáscara cerrada y orientada que se
    corta a sí misma (cada lado cruza a dos y la tapa, en abanico desde el centro, cubre dos veces el pentágono de
    dentro). La suma con signo da 734,73 mm³; la estrella mide 561,29."""
    ang = [math.pi / 2 + 2 * math.pi * k * 2 / 5 for k in range(5)]
    pol = [(radio * math.cos(a), radio * math.sin(a)) for a in ang]
    v = [(x, y, 0.0) for x, y in pol] + [(x, y, alto) for x, y in pol] + [(0, 0, 0.0), (0, 0, alto)]
    f = []
    for i in range(5):
        j = (i + 1) % 5
        f += [(i, j, 5 + j), (i, 5 + j, 5 + i), (10, j, i), (11, 5 + i, 5 + j)]
    return np.array(v, dtype=float), np.array(f)


def con_hueco(fuera: tuple, hueco: tuple, esquina) -> tuple:
    """`fuera` con `hueco` del revés, con el primer triángulo del hueco empezando en `esquina`: hasta F2b-A, validar
    miraba solo ese vértice para decidir que un hueco estaba dentro."""
    hv, hf = al_reves(*hueco)
    i = int(np.flatnonzero(np.all(np.isclose(hv, esquina), axis=1))[0])
    k = int(np.flatnonzero((hf == i).any(axis=1))[0])
    fila = list(hf[k])
    fila = fila[fila.index(i):] + fila[:fila.index(i)]
    hf = np.vstack([[fila], np.delete(hf, k, axis=0)])
    return juntar(fuera, (hv, hf))


def pincho(pasa: float, radio: float = 5.0) -> tuple:
    """Una esfera (icosfera de 642 vértices) con un vértice hundido hasta el otro lado: un pincho hacia dentro que
    atraviesa la pared de enfrente `pasa` mm por el centro de un triángulo (negativo: se queda a esa distancia sin
    tocarla). Sus triángulos miden ~10 mm de largo y ~0,6 de ancho: la curva del cruce mide ~0,12 × `pasa`."""
    v, f = esfera((0, 0, 0), radio, 3)
    v = v.copy()
    arriba = int(np.argmax(v[:, 2]))
    enfrente = f[int(np.argmin(v[f].mean(axis=1)[:, 2]))]
    a, b, c = v[enfrente]
    n = np.cross(b - a, c - a)
    v[arriba] = (a + b + c) / 3 + pasa * n / np.linalg.norm(n)
    return v, f


def mallas_de_la_revision() -> dict:
    """Las cuatro mallas de la revisión F2b-R (H1 y H2): {nombre: (malla, lo que tiene que decir el motivo del rechazo,
    lo que `medir` daba con ella antes de F2b-A)}."""
    fuera = caja(0, 0, 0, 10, 10, 10)
    return {
        "hueco_enorme": (con_hueco(fuera, caja(9, 9, 9, 100, 100, 100), (9, 9, 9)), "the total volume comes out as -752571",
                         "to_review, «Medido: -752571 mm³»"),
        "hueco_por_la_pared": (con_hueco(fuera, caja(2, 2, 2, 12, 8, 8), (2, 2, 2)),
                               "a cavity touches or crosses the outer shell", "640 mm³ (son 712) y la caja hasta x = 12"),
        "huecos_que_se_pisan": (juntar(fuera, al_reves(*caja(2, 2, 2, 6, 6, 6)), al_reves(*caja(4, 4, 4, 8, 8, 8))),
                                "two cavities touch or cross each other", "872 mm³ (son 880)"),
        "estrella": (prisma_estrella(), "the mesh cuts through itself", "734,73 mm³ (son 561,29)"),
    }


def bipiramide(n: int = 5, paso: int = 2, radio: float = 10.0, alto: float = 5.0, ecuador=None) -> tuple:
    """La bipirámide de la revisión F2b-R2 (R1) sobre el polígono {n/paso}: n vértices en la circunferencia de `radio`
    en z = 0 (el ecuador, unidos de `paso` en `paso`) y dos cúspides en z = ±alto. Con paso > 1, una sola cáscara
    cerrada y orientada que se corta a sí misma, y todos sus cruces de más de un punto son entre triángulos con una
    cúspide en común; {5/2}: la suma con signo da 489,82 mm³ y el sólido mide 374,19. `ecuador`: lo que se sube en z
    cada vértice del ecuador (n valores, mm). {5/1} es la bipirámide pentagonal, buena: 792,547 mm³."""
    ang = [math.pi / 2 + 2 * math.pi * k * paso / n for k in range(n)]
    v = np.array([(radio * math.cos(a), radio * math.sin(a), 0.0) for a in ang] + [(0, 0, alto), (0, 0, -alto)])
    if ecuador is not None:
        v[:n, 2] += ecuador
    f = []
    for i in range(n):
        j = (i + 1) % n
        f += [(n, i, j), (n + 1, j, i)]
    return v, np.array(f)


def cubo_con_aleta() -> tuple:
    """El cubo de 0 a 10 con una aleta sin grueso encima (revisión F2b-R2, R1): un triángulo en el plano y = 5 de
    (3; 5; 10) a (7; 5; 10) con la punta en (5; 5; 14), por los dos lados; el de y < 5 entero y el de y > 5 partido en
    dos por (5; 5; 10), que también parte la tapa de ese lado. Cada arista en dos triángulos y del derecho, una
    cáscara: la aleta no encierra nada (la suma con signo da los 1000 mm³ del cubo) y lleva la caja hasta z = 14. Sus
    dos lados se pliegan uno sobre otro (comparten las aristas de la punta) y sus pies pisan la tapa más allá de los
    vértices que comparten con ella."""
    v, f = caja(0, 0, 0, 10, 10, 10)
    f = f[~np.all(np.isclose(v[f][:, :, 2], 10.0), axis=1)]                  # sin la tapa
    a, b, c, d = (0, 0, 10), (10, 0, 10), (10, 10, 10), (0, 10, 10)
    p, q, m, r = (3, 5, 10), (7, 5, 10), (5, 5, 10), (5, 5, 14)
    tapa = [(a, b, q), (a, q, p), (b, c, q), (d, a, p), (c, d, p), (c, p, m), (c, m, q)]
    aleta = [(p, q, r), (q, m, r), (m, p, r)]
    tri = np.vstack([v[f], np.array(tapa + aleta, dtype=float)])
    return tri.reshape(-1, 3), np.arange(len(tri) * 3).reshape(-1, 3)


def mallas_de_la_revision2() -> dict:
    """Las mallas de la revisión F2b-R2 (R1) cuyos cruces son todos entre triángulos con un vértice en común: {nombre:
    (malla, lo que tiene que decir el motivo del rechazo, lo que `medir` daba con ella antes de F2b-A2)}."""
    return {
        "bipiramide_5_2": (bipiramide(5, 2), "the mesh cuts through itself", "489,821 mm³ (son 374,19)"),
        "bipiramide_7_3": (bipiramide(7, 3), "the mesh cuts through itself", "506,198 mm³"),
        "cubo_con_aleta": (cubo_con_aleta(), "the mesh cuts through itself", "1000 mm³ y la caja hasta z = 14"),
    }


def lente(r1: float, r2: float, d: float) -> float:
    """Volumen común de dos esferas de radios r1 y r2 con los centros a d (la lente)."""
    if d >= r1 + r2:
        return 0.0
    if d <= abs(r1 - r2):
        return 4 / 3 * math.pi * min(r1, r2) ** 3
    return math.pi * (r1 + r2 - d) ** 2 * (d * d + 2 * d * (r1 + r2) - 3 * (r1 - r2) ** 2) / (12 * d)
