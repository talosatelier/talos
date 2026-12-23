"""Una pieza que llega como malla STL: leerla sin fiarse de ella, comprobar que es un sólido y medirla.

Solo numpy y scipy: ni OCCT ni trimesh. Lo usan `medir` (una pieza en STL) y `encaja` (sus piezas en STL).

- Leer (`leer_stl`): binario si el tamaño es justo 84 + 50 · n (n, el contador de la cabecera); si no, ASCII si empieza
  por «solid» y trae «endsolid»; si no, ilegible. Ilegible también: sin triángulos, cortado, coordenadas que no son
  números finitos, ASCII que no cuadra (facetas, lazos y vértices). La cabecera de 80 bytes, la normal guardada de cada
  triángulo y sus 2 bytes de atributo no dicen nada del sólido y no se miran.
- Sólido (`poliedro`): los vértices iguales se unen (igual = mismas coordenadas en float32; −0 es 0) y la malla tiene
  que ser cerrada (cada arista en dos triángulos), con la orientación coherente (cada arista recorrida una vez en cada
  sentido), sin triángulos con dos vértices en el mismo punto, con volumen positivo y un solo cuerpo: una cáscara de
  volumen positivo y, si acaso, huecos enteros dentro de ella (cáscaras de volumen negativo), sin tocarla, sin
  pisarse ni ir uno dentro de otro, y sin cruces entre triángulos (una curva de cruce de más de CRUCE_TOLERADO: la
  malla se corta a sí misma). Si no, Parada con el código de `medir` (`solido_no_cerrado`, `varios_solidos`) y un
  motivo que dice qué y dónde. No se repara nada. Los cruces se buscan por todos los pares de triángulos cuyas cajas
  se tocan, con una rejilla por niveles (revisión F2b-R, H1 y H2; coste medido en D-074): los que no tienen vértices
  en común y los que tienen uno solo cuya estrella no se ve llana (revisión F2b-R2, R1; ver _sin_cruces).
- Medir (`medidas`): volumen, caja, centro de masas y giro² (tensor de inercia respecto al centro de masas / volumen,
  con los productos con su signo, −∫(x − cx)(y − cy) dV / V, como OCCT) y área, exactos del poliedro: por tetraedros
  desde un punto de referencia, sin muestrear."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .codigos import Parada

DECIMALES = 6
CABECERA = 80
REGISTRO = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])      # 50 bytes por triángulo
BOM = b"\xef\xbb\xbf"          # la marca de UTF-8 que algún editor pone al principio de un texto
VOLUMEN_NULO = 1e-12           # mm³: por debajo, una cáscara no tiene volumen (relativo a la caja, ver poliedro)
# mm: un cruce de la malla consigo misma cuya curva (lo que se cortan los triángulos, con los cruces a menos de esto
# unidos en uno) cabe en esta medida se tolera: dos superficies que se rozan a la precisión del float32 del STL.
# pie_planta.stl de F1b (704 628 triángulos, de Blender) tiene uno de 6,9e-5 mm de hondo con una curva de ~1e-4 mm (y
# además otros de hasta 0,5 mm en x = 66,8, comprobados en aritmética exacta, que sí la rechazan). Lo que cambia el
# volumen es lo que encierra esa curva: para que pase de 0,01 mm³ (TOLERANCIA_CHOQUE de encaja) haría falta un cuello
# de menos de una micra con un bulbo detrás de ~0,1 mm, que no se mira (revisión F2b-R, H2).
CRUCE_TOLERADO = 1e-3
PARES_POR_TANDA = 2_000_000    # pares de triángulos que se miran a la vez al buscar cruces (memoria acotada)


@dataclass
class Poliedro:
    """Una malla cerrada y orientada hacia fuera: vértices (n × 3, float64, los del STL sin tocar) y triángulos
    (m × 3, índices). `cascaras`: cuántas superficies cerradas (1 más los huecos)."""
    vertices: np.ndarray
    caras: np.ndarray
    cascaras: int = 1
    formato: str = "binario"

    @property
    def triangulos(self) -> int:
        return int(len(self.caras))


def _ilegible(motivo: str) -> Parada:
    return Parada("solido_ilegible", motivo=motivo)


def _num(x: float) -> str:
    return f"{float(x):.6g}"


def _punto(p) -> str:
    return "(" + "; ".join(_num(x) for x in p) + ")"


# ------------------------------------------------------------------------------------------------------------------
# Leer
# ------------------------------------------------------------------------------------------------------------------
def leer_stl(camino: Path) -> tuple:
    """(triángulos m × 3 × 3 en float32, «binario» o «ascii») del STL, o Parada("solido_ilegible")."""
    try:
        datos = Path(camino).read_bytes()
    except OSError as e:
        raise _ilegible(f"the file cannot be read ({type(e).__name__})") from None
    if len(datos) >= CABECERA + 4:
        n = int.from_bytes(datos[CABECERA:CABECERA + 4], "little")
        if len(datos) == CABECERA + 4 + REGISTRO.itemsize * n:
            if n == 0:
                raise _ilegible("it has no triangles (empty STL)")
            tri = np.frombuffer(datos, dtype=REGISTRO, count=n, offset=CABECERA + 4)["v"].copy()
            return _finitos(tri), "binario"
    else:
        n = None
    if datos.startswith(BOM):           # el que pone algún editor delante de «solid» (revisión F2b-R2, R5)
        datos = datos[len(BOM):]
    texto = datos.lstrip()[:5].lower() == b"solid"
    if texto and b"endsolid" in datos.rstrip()[-4096:].lower():
        return _finitos(_ascii(datos)), "ascii"
    if datos.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"ISO-10303-21"):
        raise _ilegible("it is a STEP (it starts with ISO-10303-21) with an STL extension")
    if texto:
        raise _ilegible("it starts like a text STL (“solid”) and does not end in “endsolid” (cut short, or with "
                        "more than 4 KB after it), nor does it have the size of a binary one")
    if n is None:
        raise _ilegible(f"it has {len(datos)} bytes and a binary STL has at least {CABECERA + 4} (header and number "
                        "of triangles)")
    raise _ilegible(f"the header says {n} triangles, which in binary are {CABECERA + 4 + REGISTRO.itemsize * n} "
                    f"bytes, and the file has {len(datos)} (cut short, or not an STL)")


_VERTICE = re.compile(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", re.IGNORECASE)


def _ascii(datos: bytes) -> np.ndarray:
    try:
        texto = datos.decode("ascii")
    except UnicodeDecodeError:
        raise _ilegible("it starts like a text STL (“solid”) and has bytes that are not ASCII") from None
    del texto
    # sin las líneas de «solid <nombre>» y «endsolid <nombre>»: el nombre puede llevar «facet» o «vertex» (revisión
    # F2b-R, M1)
    bajo = re.sub(rb"^[ \t]*(?:end)?solid\b[^\r\n]*", b"", datos.lower(), flags=re.MULTILINE)
    cuentas = {k: len(re.findall(rb"(?<![a-z])" + k.encode() + rb"(?![a-z])", bajo))
               for k in ("facet", "endfacet", "loop", "endloop")}
    vertices = _VERTICE.findall(bajo)
    n = cuentas["facet"]
    if n == 0:
        raise _ilegible("it is a text STL with no facets (empty STL)")
    if not (cuentas["endfacet"] == n and cuentas["loop"] == n and cuentas["endloop"] == n
            and len(vertices) == 3 * n and len(re.findall(rb"\bvertex\b", bajo)) == 3 * n):
        raise _ilegible(f"the text STL does not add up: {n} “facet”, {cuentas['endfacet']} “endfacet”, "
                        f"{cuentas['loop']} “outer loop”, {cuentas['endloop']} “endloop” and {len(vertices)} "
                        "vertices (three per facet)")
    try:
        v = np.array(vertices, dtype=bytes).astype(np.float64)
    except ValueError:
        raise _ilegible("the text STL has a vertex with coordinates that are not numbers") from None
    with np.errstate(over="ignore"):
        return v.astype(np.float32).reshape(n, 3, 3)


def _finitos(tri: np.ndarray) -> np.ndarray:
    malos = ~np.isfinite(tri).all(axis=(1, 2))
    if malos.any():
        i = int(np.argmax(malos))
        raise _ilegible(f"{int(malos.sum())} triangles with coordinates that are not finite numbers (NaN or "
                        f"infinity); the first one, no. {i + 1}")
    return tri


# ------------------------------------------------------------------------------------------------------------------
# Sólido
# ------------------------------------------------------------------------------------------------------------------
def unir_vertices(tri: np.ndarray) -> tuple:
    """(vértices únicos float64, caras m × 3) uniendo los vértices de coordenadas iguales en float32 (−0 = 0)."""
    v = np.ascontiguousarray(tri.reshape(-1, 3).astype(np.float32) + np.float32(0.0))
    k = v.view(np.int32)
    orden = np.lexsort((k[:, 2], k[:, 1], k[:, 0]))
    s = k[orden]
    nuevo = np.ones(len(s), dtype=bool)
    nuevo[1:] = np.any(s[1:] != s[:-1], axis=1)
    grupo = np.cumsum(nuevo) - 1
    inversa = np.empty(len(s), dtype=np.int64)
    inversa[orden] = grupo
    return v[orden][nuevo].astype(np.float64), inversa.reshape(-1, 3)


def poliedro(tri: np.ndarray, formato: str = "binario") -> Poliedro:
    """El sólido de los triángulos leídos, o Parada (solido_no_cerrado, varios_solidos) con el motivo."""
    vertices, caras = unir_vertices(tri)
    return validar(vertices, caras, formato)


def leer(camino: Path) -> Poliedro:
    tri, formato = leer_stl(camino)
    return poliedro(tri, formato)


def _aristas(caras: np.ndarray, nv: int) -> tuple:
    """(clave de cada media arista sin sentido, ¿va del vértice menor al mayor?) en el orden de las caras."""
    a = caras[:, [0, 1, 2]].reshape(-1)
    b = caras[:, [1, 2, 0]].reshape(-1)
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    return lo.astype(np.int64) * nv + hi, a < b


def validar(vertices: np.ndarray, caras: np.ndarray, formato: str = "binario") -> Poliedro:
    nv, m = len(vertices), len(caras)
    if m == 0:
        raise Parada("solido_ilegible", motivo="it has no triangles (empty STL)")
    degenerado = (caras[:, 0] == caras[:, 1]) | (caras[:, 1] == caras[:, 2]) | (caras[:, 0] == caras[:, 2])
    if degenerado.any():
        i = int(np.argmax(degenerado))
        raise Parada("solido_no_cerrado", motivo=f"{int(degenerado.sum())} degenerate triangles (two of their "
                                                 f"vertices at the same point); the first one, no. {i + 1}, at "
                                                 f"{_punto(vertices[caras[i, 0]])}")
    clave, avanza = _aristas(caras, nv)
    orden = np.argsort(clave, kind="stable")
    ks = clave[orden]
    inicio = np.flatnonzero(np.r_[True, ks[1:] != ks[:-1]])
    cuantas = np.diff(np.r_[inicio, len(ks)])
    adelante = np.add.reduceat(avanza[orden].astype(np.int64), inicio)
    fallos = []

    def donde(sel: np.ndarray) -> str:
        k = int(ks[inicio[np.argmax(sel)]])
        return f"the first one between {_punto(vertices[k // nv])} and {_punto(vertices[k % nv])}"
    borde = cuantas == 1
    if borde.any():
        fallos.append(f"{int(borde.sum())} edges with only one triangle (the mesh is open), {donde(borde)}")
    muchas = cuantas > 2
    if muchas.any():
        fallos.append(f"{int(muchas.sum())} edges in more than two triangles, {donde(muchas)}")
    cruzada = (cuantas == 2) & (adelante != 1)
    if cruzada.any():
        fallos.append(f"{int(cruzada.sum())} edges between two triangles with opposite orientation (normals flipped in "
                      f"part of the mesh), {donde(cruzada)}")
    if fallos:
        raise Parada("solido_no_cerrado", motivo="; ".join(fallos))
    # cáscaras: triángulos unidos por sus aristas (cada una en dos triángulos)
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    t = orden // 3
    pares = t.reshape(-1, 2)
    g = coo_matrix((np.ones(len(pares)), (pares[:, 0], pares[:, 1])), shape=(m, m))
    n_cascaras, etiqueta = connected_components(g, directed=False)
    ref = (vertices.min(axis=0) + vertices.max(axis=0)) / 2
    p = vertices[caras] - ref
    vol = np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])) / 6
    por_cascara = np.bincount(etiqueta, weights=vol, minlength=n_cascaras)
    escala = max(float(np.abs(vertices - ref).max()), 1e-9) ** 3
    nulo = VOLUMEN_NULO * max(escala, 1.0)
    positivas = np.flatnonzero(por_cascara > nulo)
    negativas = np.flatnonzero(por_cascara < -nulo)
    planas = np.flatnonzero(np.abs(por_cascara) <= nulo)
    if len(planas):
        c = int(planas[0])
        raise Parada("solido_no_cerrado", motivo=f"{len(planas)} shells with no volume (flat closed surfaces); the "
                                                 f"first one, at {_punto(vertices[caras[etiqueta == c][0, 0]])}")
    if len(positivas) == 0:
        raise Parada("solido_no_cerrado", motivo="the normals point inwards: the volume comes out as "
                                                 f"{_num(por_cascara.sum())} mm³")
    if len(positivas) > 1:
        raise Parada("varios_solidos", n=int(len(positivas)))
    total = float(por_cascara.sum())
    if total <= nulo:
        raise Parada("solido_no_cerrado", motivo=f"the total volume comes out as {_num(total)} mm³: the cavities "
                                                 "take up more than the outer shell")
    del p, vol, g, pares, t, orden, ks, clave, avanza, inicio, cuantas, adelante      # memoria para los cruces
    _sin_cruces(vertices, caras, etiqueta, int(positivas[0]))
    # sin cruces ni contactos entre cáscaras, cada una queda entera a un lado de cada otra: basta un vértice
    fuera = caras[etiqueta == positivas[0]]
    cajas = {int(c): (vertices[np.unique(caras[etiqueta == c])].min(axis=0),
                      vertices[np.unique(caras[etiqueta == c])].max(axis=0)) for c in negativas}
    for c in negativas:
        punto = vertices[caras[etiqueta == c][0, 0]]
        if abs(numero_de_vueltas(vertices, fuera, punto) - 1.0) > 0.5:
            raise Parada("solido_no_cerrado", motivo="a body with its normals pointing inwards "
                                                     f"({_num(por_cascara[c])} mm³) that is not a cavity of the "
                                                     f"other one, at {_punto(punto)}")
        for otro, (lo, hi) in cajas.items():
            if otro != c and (lo <= punto).all() and (punto <= hi).all() \
                    and abs(numero_de_vueltas(vertices, caras[etiqueta == otro], punto)) > 0.5:
                raise Parada("solido_no_cerrado", motivo=f"a cavity ({_num(por_cascara[c])} mm³) is inside another "
                                                         f"cavity, at {_punto(punto)}")
    return Poliedro(vertices, caras, int(n_cascaras), formato)


def _sin_cruces(vertices: np.ndarray, caras: np.ndarray, etiqueta: np.ndarray, de_fuera: int):
    """Parada si dos cáscaras se tocan o se cruzan (un hueco con la de fuera o dos huecos), o si la malla se corta a sí
    misma con una curva de cruce de más de CRUCE_TOLERADO. Mira los pares de triángulos cuyas cajas se tocan
    (`_pares`): todos los que no tienen vértices en común, y los que tienen uno solo, salvo si la estrella de ese
    vértice se ve llana (`_estrellas_llanas`: entonces solo comparten el vértice); de estos, lo que comparten más allá
    del vértice (revisión F2b-R2, R1: la bipirámide sobre un pentagrama se corta a sí misma solo entre triángulos con
    una cúspide en común). Los que tienen una arista en común no se miran: solo se tocan más allá de ella plegados uno
    sobre otro en el mismo plano, con las normales opuestas, y quien cruza por ahí cruza los dos, así que el número de
    vueltas, el volumen y el centro no cambian; la caja sí podría, con una aleta sin grueso, cuyo pie necesita una
    arista en más de dos triángulos (rechazo) o un vértice que pisa a otro triángulo, y eso lo ven los pares con un
    vértice o ninguno en común."""
    def donde(c1: int, c2: int, punto) -> Parada:
        quien =("a cavity touches or crosses the outer shell" if de_fuera in (c1, c2)
                 else "two cavities touch or cross each other")
        return Parada("solido_no_cerrado", motivo=f"{quien} near {_punto(punto)}: a cavity has to be entirely "
                                                  "inside, without touching the wall or another cavity")
    k = int(etiqueta.max()) + 1
    if k > 1:                                              # un vértice de dos cáscaras: se tocan ahí
        vc = np.unique(caras.reshape(-1).astype(np.int64) * k + np.repeat(etiqueta, 3))
        doble = np.flatnonzero(vc[1:] // k == vc[:-1] // k)
        if len(doble):
            i = int(doble[0])
            raise donde(int(vc[i] % k), int(vc[i + 1] % k), vertices[int(vc[i] // k)])
    llana = _estrellas_llanas(vertices, caras)
    lo, hi = _cajas(vertices, caras)
    caras = caras.astype(np.int32)
    col = [np.ascontiguousarray(caras[:, e]) for e in range(3)]          # por columnas: menos memoria movida
    lo_e, hi_e = [np.ascontiguousarray(lo[:, e]) for e in range(3)], [np.ascontiguousarray(hi[:, e]) for e in range(3)]
    cruces = []
    for a, b in _pares(lo, hi):
        a0, a1, a2 = col[0][a], col[1][a], col[2][a]
        en_b = [np.zeros(len(a), dtype=bool) for _ in range(3)]      # ¿cada vértice de a es también de b?
        for x in (col[0][b], col[1][b], col[2][b]):
            for k, y in enumerate((a0, a1, a2)):
                en_b[k] |= y == x
        comunes = en_b[0].astype(np.int8) + en_b[1] + en_b[2]
        uno = comunes == 1
        uno[uno] = ~llana[np.where(en_b[0], a0, np.where(en_b[1], a1, a2))[uno]]
        mira = (comunes == 0) | uno
        a, b, uno = a[mira], b[mira], uno[mira]
        cerca = np.ones(len(a), dtype=bool)
        for e in range(3):
            cerca &= np.maximum(lo_e[e][a], lo_e[e][b]) <= np.minimum(hi_e[e][a], hi_e[e][b])
        a, b, uno = a[cerca], b[cerca], uno[cerca]
        for s in range(0, len(a), PARES_POR_TANDA // 8):  # coordenadas de 250 000 pares a la vez como mucho
            ta, tb = a[s:s + PARES_POR_TANDA // 8], b[s:s + PARES_POR_TANDA // 8]
            otra = etiqueta[ta] != etiqueta[tb]
            i, p1, p2 = _cortes(vertices, caras, ta, tb, ~otra, uno[s:s + PARES_POR_TANDA // 8])
            if not len(i):
                continue
            otra = otra[i]
            if otra.any():
                j = int(np.argmax(otra))
                raise donde(int(etiqueta[ta[i[j]]]), int(etiqueta[tb[i[j]]]), (p1[j] + p2[j]) / 2)
            largo = np.linalg.norm(p2 - p1, axis=1)
            if (largo > CRUCE_TOLERADO).any():
                j = int(np.argmax(largo))
                raise _se_corta((p1[j] + p2[j]) / 2, float(largo[j]))
            cruces.append((p1, p2))
    if cruces:
        p1, p2 = (np.vstack(x) for x in zip(*cruces))
        centro, medida = _curvas(p1, p2)
        j = int(np.argmax(medida))
        if medida[j] > CRUCE_TOLERADO:
            raise _se_corta(centro[j], float(medida[j]))


def _se_corta(punto, medida: float) -> Parada:
    return Parada("solido_no_cerrado", motivo=f"the mesh cuts through itself near {_punto(punto)} (the crossing "
                                              f"spans up to {_num(medida)} mm; {_num(CRUCE_TOLERADO)} is tolerated): "
                                              "the volume, the bounding box and the center would not be those of "
                                              "the part")


def _cajas(vertices: np.ndarray, caras: np.ndarray) -> tuple:
    """(mínimo, máximo) de cada triángulo en float32, un paso hacia fuera: redondear no quita un contacto."""
    lo, hi = np.empty((len(caras), 3), dtype=np.float32), np.empty((len(caras), 3), dtype=np.float32)
    for e in range(3):
        x = vertices[:, e].astype(np.float32)
        p, q, r = x[caras[:, 0]], x[caras[:, 1]], x[caras[:, 2]]
        lo[:, e] = np.minimum(np.minimum(p, q), r)
        hi[:, e] = np.maximum(np.maximum(p, q), r)
    return np.nextafter(lo, np.float32(-np.inf)), np.nextafter(hi, np.float32(np.inf))


def _celdas(lo, hi, tris: np.ndarray, h: float, o: np.ndarray, n: np.ndarray) -> tuple:
    """Las celdas de lado h que toca la caja de cada triángulo de `tris`, por clave: (clave, triángulo, marca). La
    marca dice en qué ejes la celda es la primera del triángulo (bit 0, x; 1, y; 2, z): un par se mira solo en la
    celda de la esquina menor de lo que comparten sus cajas, que en cada eje es la primera de uno de los dos."""
    tipo = np.int32 if int(n.prod()) < 2 ** 31 else np.int64           # ordenar int32 va más deprisa
    c0 = np.floor((lo[tris] - o) / h).astype(tipo)
    d = (np.floor((hi[tris] - o) / h).astype(tipo) - c0 + 1).astype(np.int32)
    k = d.prod(axis=1)
    r = np.repeat(np.arange(len(tris), dtype=np.int32), k)
    j = np.arange(len(r), dtype=np.int32) - np.repeat((np.cumsum(k) - k).astype(np.int32), k)
    dx, dy = d[r, 0], d[r, 1]
    marca = np.zeros(len(r), dtype=np.uint8)
    clave = c0[r, 0]
    for eje, paso in enumerate((dx, dy, None)):          # j = jx + dx · (jy + dy · jz)
        je = j % paso if paso is not None else j
        if paso is not None:
            j //= paso
        if eje:
            clave *= int(n[eje])
            clave += c0[r, eje]
        clave += je
        marca |= (je == 0).astype(np.uint8) << eje
        del je
    del j, dx, dy
    orden = np.argsort(clave)
    return clave[orden], tris[r[orden]], marca[orden]


def _pares(lo, hi):
    """Los pares de triángulos cuyas cajas comparten celda, cada uno una vez, en tandas de PARES_POR_TANDA: (a, b).
    Rejilla por niveles: la celda del nivel 0 mide lo que la caja del 90 % de los triángulos y cada nivel el doble; un
    triángulo va al primero cuya celda mide al menos la mitad de su caja (toca tres celdas por eje como mucho) y se
    mira con los de su nivel y con los de debajo en la rejilla del suyo. Así un triángulo grande entre muchos pequeños
    no llena la memoria."""
    ext = (hi - lo).max(axis=1).astype(np.float64)
    o = lo.min(axis=0).astype(np.float64)
    arriba = hi.max(axis=0).astype(np.float64)
    h0 = max(float(np.percentile(ext, 90)), float((arriba - o).max()) / 2 ** 20, 1e-9)
    nivel = np.maximum(0, np.ceil(np.log2(np.maximum(ext, 1e-300) / (2 * h0)))).astype(np.int64)
    for L in np.unique(nivel):
        h = h0 * 2.0 ** int(L)
        n = np.floor((arriba - o) / h).astype(np.int64) + 1
        kd, td, md = _celdas(lo, hi, np.flatnonzero(nivel == L).astype(np.int32), h, o, n)
        corte = np.flatnonzero(np.r_[kd[1:] != kd[:-1], True]).astype(np.int32)
        fin = np.repeat(corte + 1, np.diff(np.r_[0, corte + 1]))  # dónde acaba la celda de cada entrada
        del corte
        pos = np.arange(len(kd) - 1, dtype=np.int32)
        dd = 1
        while len(pos):                                    # los de este nivel entre sí: el k-ésimo de cada celda
            pos = pos[pos + dd < fin[pos]]
            i = pos[(md[pos] | md[pos + dd]) == 7]
            for s in range(0, len(i), PARES_POR_TANDA):
                yield td[i[s:s + PARES_POR_TANDA]], td[i[s:s + PARES_POR_TANDA] + dd]
            dd += 1
        debajo = np.flatnonzero(nivel < L).astype(np.int32)
        if not len(debajo):
            continue
        ks, ts, ms = _celdas(lo, hi, debajo, h, o, n)     # los de este nivel con los de debajo, en la misma celda
        desde, hasta = np.searchsorted(ks, kd, "left"), np.searchsorted(ks, kd, "right")
        acum = np.cumsum(hasta - desde)
        e0 = 0
        while e0 < len(kd):
            e1 = max(int(np.searchsorted(acum, (acum[e0 - 1] if e0 else 0) + PARES_POR_TANDA, "right")), e0 + 1)
            c = (hasta - desde)[e0:e1]
            fila = np.repeat(np.arange(e0, e1), c)
            col = np.repeat(desde[e0:e1], c) + np.arange(int(c.sum())) - np.repeat(np.cumsum(c) - c, c)
            ok = (md[fila] | ms[col]) == 7
            yield td[fila[ok]], ts[col[ok]]
            e0 = e1


def _cortes(vertices: np.ndarray, caras: np.ndarray, a: np.ndarray, b: np.ndarray, misma: np.ndarray,
            uno: np.ndarray | None = None) -> tuple:
    """De los pares de triángulos (a, b), los que se tocan o se cortan: (índices, p1, p2), con p1 y p2 los extremos
    de lo que comparten (dos puntos de la curva del cruce). Lados del plano del otro y, si cada uno corta el plano del
    otro, el tramo de cada uno sobre la recta de los dos planos; casi en el mismo plano (menos de 1e-9 rad), en el
    plano, y entonces p1 y p2 son las esquinas de la caja de los dos. Dos de la misma cáscara (`misma`) en el mismo
    plano y mirando al mismo lado no se miran: son vecinos en una cara plana o, si se pisan, una lámina doble sin
    grueso, que no cambia ni el volumen ni la caja ni el centro. Los pares de `uno` tienen un solo vértice en común y
    cuentan solo si comparten algo más que él: se giran para que ese vértice sea el primero de los dos (su lado del
    plano del otro sale 0 exacto y su punto en la recta, el mismo en los dos tramos), y el tramo común tiene que
    medir más que 0; en el mismo plano, una cuña del uno en el vértice tiene que pisar la del otro (`_cunas`)."""
    fa, fb = caras[a], caras[b]
    if uno is None:
        uno = np.zeros(len(a), dtype=bool)
    elif uno.any():
        u = np.flatnonzero(uno)
        igual = (fa[u][:, :, None] == fb[u][:, None, :]).reshape(len(u), 9).argmax(axis=1)
        gira = np.arange(3)
        fa, fb = fa.copy(), fb.copy()
        fa[u] = np.take_along_axis(fa[u], (igual[:, None] // 3 + gira) % 3, axis=1)
        fb[u] = np.take_along_axis(fb[u], (igual[:, None] % 3 + gira) % 3, axis=1)
    A, B = vertices[fa], vertices[fb]
    nA = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    dB = np.einsum("ij,ikj->ik", nA, B - A[:, :1])        # B respecto al plano de A (con el largo de nA)
    i = np.flatnonzero(~_a_un_lado(dB))
    A, B, nA, dB = A[i], B[i], nA[i], dB[i]
    nB = np.cross(B[:, 1] - B[:, 0], B[:, 2] - B[:, 0])
    dA = np.einsum("ij,ikj->ik", nB, A - B[:, :1])
    j = np.flatnonzero(~_a_un_lado(dA))
    i, A, B, nA, nB, dA, dB = i[j], A[j], B[j], nA[j], nB[j], dA[j], dB[j]
    D = np.cross(nA, nB)
    plano = np.linalg.norm(D, axis=1) <= 1e-9 * np.linalg.norm(nA, axis=1) * np.linalg.norm(nB, axis=1)
    p1, p2 = np.empty((len(i), 3)), np.empty((len(i), 3))
    toca = np.zeros(len(i), dtype=bool)
    q = np.flatnonzero(~plano)
    if len(q):
        tramos = [_tramo(X[q], d[q], D[q]) for X, d in ((A, dA), (B, dB))]
        (ta0, ta1, pa0, pa1), (tb0, tb1, pb0, pb1) = tramos
        desde, hasta = np.maximum(ta0, tb0), np.minimum(ta1, tb1)
        toca[q] = np.where(uno[i[q]], desde < hasta, desde <= hasta)
        p1[q] = np.where((ta0 >= tb0)[:, None], pa0, pb0)
        p2[q] = np.where((ta1 <= tb1)[:, None], pa1, pb1)
    q = np.flatnonzero(plano & ~(misma[i] & (np.einsum("ij,ij->i", nA, nB) > 0)))
    if len(q):
        toca[q] = np.where(uno[i[q]], _cunas(A[q], B[q], nA[q]), _en_el_plano(A[q], B[q], nA[q]))
        p1[q] = np.minimum(A[q].min(axis=1), B[q].min(axis=1))
        p2[q] = np.maximum(A[q].max(axis=1), B[q].max(axis=1))
    return i[toca], p1[toca], p2[toca]


def _a_un_lado(d: np.ndarray) -> np.ndarray:
    """¿Los tres vértices, estrictamente al mismo lado del plano?"""
    return ((d[:, 0] > 0) & (d[:, 1] > 0) & (d[:, 2] > 0)) | ((d[:, 0] < 0) & (d[:, 1] < 0) & (d[:, 2] < 0))


def _tramo(X: np.ndarray, d: np.ndarray, D: np.ndarray) -> tuple:
    """Lo que el triángulo X (con d, sus vértices respecto al plano del otro) deja sobre la recta de dirección D: (t0,
    t1, punto en t0, punto en t1). Candidatos: los vértices en el plano y donde cada arista lo cruza."""
    puntos, validos = [X], [d == 0]
    for i, j in ((0, 1), (1, 2), (2, 0)):
        di, dj = d[:, i], d[:, j]
        cruza = di * dj < 0
        t = np.divide(di, di - dj, out=np.zeros_like(di), where=cruza)
        puntos.append((X[:, i] + (X[:, j] - X[:, i]) * t[:, None])[:, None])
        validos.append(cruza[:, None])
    P = np.concatenate(puntos, axis=1)
    v = np.concatenate(validos, axis=1)
    t = np.einsum("ikj,ij->ik", P, D)
    k0 = np.argmin(np.where(v, t, np.inf), axis=1)
    k1 = np.argmax(np.where(v, t, -np.inf), axis=1)
    fila = np.arange(len(X))
    return t[fila, k0], t[fila, k1], P[fila, k0], P[fila, k1]


def _en_el_plano(A: np.ndarray, B: np.ndarray, n: np.ndarray) -> np.ndarray:
    """¿Se tocan los triángulos A y B, en el mismo plano (de normal n)? Proyectados quitando el eje de n más largo: un
    lado de uno cruza uno del otro, o un vértice de uno cae dentro del otro."""
    quita = np.abs(n).argmax(axis=1)
    quedan = np.array([[1, 2], [0, 2], [0, 1]])[quita]
    a = np.take_along_axis(A, quedan[:, None, :], axis=2)
    b = np.take_along_axis(B, quedan[:, None, :], axis=2)

    def giro(p, q, r):
        return (q[:, 0] - p[:, 0]) * (r[:, 1] - p[:, 1]) - (q[:, 1] - p[:, 1]) * (r[:, 0] - p[:, 0])

    def dentro(p, t):
        s = [giro(t[:, i], t[:, (i + 1) % 3], p) for i in range(3)]
        return ((s[0] >= 0) & (s[1] >= 0) & (s[2] >= 0)) | ((s[0] <= 0) & (s[1] <= 0) & (s[2] <= 0))
    out = dentro(a[:, 0], b) | dentro(b[:, 0], a)
    for i in range(3):
        p, q = a[:, i], a[:, (i + 1) % 3]
        for j in range(3):
            r, s = b[:, j], b[:, (j + 1) % 3]
            o1, o2, o3, o4 = giro(p, q, r), giro(p, q, s), giro(r, s, p), giro(r, s, q)
            cruzan = (o1 * o2 <= 0) & (o3 * o4 <= 0)
            cajas = ((np.minimum(p, q) <= np.maximum(r, s)).all(axis=1)
                     & (np.minimum(r, s) <= np.maximum(p, q)).all(axis=1))
            out |= cruzan & cajas
    return out


def _cunas(A: np.ndarray, B: np.ndarray, n: np.ndarray) -> np.ndarray:
    """¿Se pisan más allá de su primer vértice, el que comparten, los triángulos A y B, en el mismo plano (de normal
    n)? Proyectados como en _en_el_plano: un lado de uno que sale del vértice cae en la cuña del otro (cerrada: un
    lado sobre otro también es pisarse)."""
    quita = np.abs(n).argmax(axis=1)
    quedan = np.array([[1, 2], [0, 2], [0, 1]])[quita]
    a = np.take_along_axis(A, quedan[:, None, :], axis=2)
    b = np.take_along_axis(B, quedan[:, None, :], axis=2)
    u1, u2, w1, w2 = a[:, 1] - a[:, 0], a[:, 2] - a[:, 0], b[:, 1] - b[:, 0], b[:, 2] - b[:, 0]

    def giro(p, q):
        return p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]

    def en_cuna(r, p, q):
        s = np.sign(giro(p, q))
        return (s * giro(p, r) >= 0) & (s * giro(r, q) >= 0)
    return en_cuna(w1, u1, u2) | en_cuna(w2, u1, u2) | en_cuna(u1, w1, w2) | en_cuna(u2, w1, w2)


def _estrellas_llanas(vertices: np.ndarray, caras: np.ndarray) -> np.ndarray:
    """Por vértice, si su estrella (los triángulos que lo tienen) se ve llana a lo largo de su normal (la suma de las
    normales de sus triángulos por el ángulo de cada uno en él): el ángulo de cada triángulo en el vértice, proyectado
    en el plano normal a ella, positivo, y la suma de todos, una vuelta (2π; dos vueltas, como en la cúspide de la
    bipirámide sobre un pentagrama, no; ni dos abanicos que solo se tocan en el vértice). Entonces dos triángulos de la
    estrella sin arista en común no comparten más que el vértice: proyectados, caen en cuñas que solo se tocan en él,
    y la proyección no junta dos puntos de un mismo triángulo. Un ángulo que no se puede calcular (0/0) cuenta como no
    llana. Por esquinas (un tercio de la memoria a la vez)."""
    nv = len(vertices)

    def esquina(c: int) -> tuple:
        o = vertices[caras[:, c]]
        return vertices[caras[:, (c + 1) % 3]] - o, vertices[caras[:, (c + 2) % 3]] - o
    normal = np.zeros((nv, 3))
    for c in range(3):
        u1, u2 = esquina(c)
        n = np.cross(u1, u2)
        largo = np.linalg.norm(n, axis=1)
        angulo = np.arctan2(largo, np.einsum("ij,ij->i", u1, u2))
        peso = np.divide(angulo, largo, out=np.zeros_like(largo), where=largo > 0)
        for e in range(3):
            normal[:, e] += np.bincount(caras[:, c], weights=n[:, e] * peso, minlength=nv)
        del u1, u2, n
    with np.errstate(invalid="ignore", divide="ignore"):
        normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    suma, torcida = np.zeros(nv), np.zeros(nv, dtype=bool)
    for c in range(3):
        u1, u2 = esquina(c)
        m = normal[caras[:, c]]
        alto1, alto2 = np.einsum("ij,ij->i", u1, m), np.einsum("ij,ij->i", u2, m)
        theta = np.arctan2(np.einsum("ij,ij->i", np.cross(u1, u2), m),
                           np.einsum("ij,ij->i", u1, u2) - alto1 * alto2)
        suma += np.bincount(caras[:, c], weights=np.nan_to_num(theta), minlength=nv)
        torcida[caras[:, c][~(theta > 0)]] = True
        del u1, u2, m
    return ~torcida & (np.abs(suma - 2 * np.pi) < np.pi)


def _curvas(p1: np.ndarray, p2: np.ndarray) -> tuple:
    """Los tramos de cruce (p1, p2) en curvas: unidos si se tocan a menos de CRUCE_TOLERADO. (centro de cada curva,
    lo que mide: la diagonal de su caja)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    n = len(p1)
    P = np.vstack([p1, p2])
    juntos = cKDTree(P).query_pairs(CRUCE_TOLERADO, output_type="ndarray")
    filas = np.r_[juntos[:, 0], np.arange(n)]
    cols = np.r_[juntos[:, 1], np.arange(n) + n]
    k, et = connected_components(coo_matrix((np.ones(len(filas)), (filas, cols)), shape=(2 * n, 2 * n)), directed=False)
    lo, hi = np.full((k, 3), np.inf), np.full((k, 3), -np.inf)
    np.minimum.at(lo, et, P)
    np.maximum.at(hi, et, P)
    return (lo + hi) / 2, np.linalg.norm(hi - lo, axis=1)


def numero_de_vueltas(vertices: np.ndarray, caras: np.ndarray, punto) -> float:
    """El número de vueltas (winding number) de la superficie cerrada alrededor del punto: 1 dentro, 0 fuera
    (Van Oosterom y Strackee, ángulo sólido de cada triángulo / 4π)."""
    a, b, c = (vertices[caras[:, i]] - np.asarray(punto, dtype=float) for i in range(3))
    la, lb, lc = (np.linalg.norm(x, axis=1) for x in (a, b, c))
    num = np.einsum("ij,ij->i", a, np.cross(b, c))
    den = la * lb * lc + np.einsum("ij,ij->i", a, b) * lc + np.einsum("ij,ij->i", b, c) * la \
        + np.einsum("ij,ij->i", c, a) * lb
    return float(np.arctan2(num, den).sum() * 2 / (4 * np.pi))


# ------------------------------------------------------------------------------------------------------------------
# Medir
# ------------------------------------------------------------------------------------------------------------------
def _r(x: float) -> float:
    return round(float(x), DECIMALES) + 0.0


def propiedades(vertices: np.ndarray, caras: np.ndarray) -> dict:
    """Sin redondear: volumen, centro (3), segundo momento respecto al centro C = ∫(x − c)(x − c)ᵀ dV (3 × 3), caja y
    área. Por tetraedros desde la mitad de la caja: ∫ x xᵀ dV de (0, a, b, c) = V/20 (a aᵀ + b bᵀ + c cᵀ + s sᵀ),
    s = a + b + c."""
    ref = (vertices.min(axis=0) + vertices.max(axis=0)) / 2
    p = vertices[caras] - ref
    a, b, c = p[:, 0], p[:, 1], p[:, 2]
    vol = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6
    V = float(vol.sum())
    s = a + b + c
    centro_rel = (vol[:, None] * s).sum(axis=0) / 4 / V
    seg = np.einsum("i,ij,ik->jk", vol, a, a) + np.einsum("i,ij,ik->jk", vol, b, b) \
        + np.einsum("i,ij,ik->jk", vol, c, c) + np.einsum("i,ij,ik->jk", vol, s, s)
    seg /= 20
    C = seg - V * np.outer(centro_rel, centro_rel)
    area = float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2)
    return {"volumen": V, "centro": centro_rel + ref, "C": C, "min": vertices.min(axis=0),
            "max": vertices.max(axis=0), "area": area}


def medidas(P: Poliedro) -> dict:
    """Las de `comun.solido.medidas`, del poliedro: volumen (mm³), caja exacta (mm), centro de masas (mm), giro² (mm²,
    tensor de inercia respecto al centro / volumen, con los productos con su signo) y área (mm²)."""
    x = propiedades(P.vertices, P.caras)
    V, C = x["volumen"], x["C"]
    inercia = np.trace(C) * np.eye(3) - C
    return {"volumen_mm3": _r(V), "caja_mm": {"min": [_r(v) for v in x["min"]], "max": [_r(v) for v in x["max"]]},
            "centro_mm": [_r(v) for v in x["centro"]],
            "giro2_mm2": [[_r(inercia[i, j] / V) for j in range(3)] for i in range(3)], "area_mm2": _r(x["area"])}
