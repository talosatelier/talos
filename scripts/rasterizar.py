"""Rasterizador con memoria de profundidad por píxel, solo numpy: proyección ortográfica, triángulos con su z por
píxel (lo de delante tapa a lo de detrás), sombreado plano con una luz fija a la cámara, aristas con prueba de
profundidad y corte por un plano. Lo usa `dibujar_conjunto.py`; no sabe nada de CAD ni de conjuntos.

Convenios: `direccion` va de la escena hacia el que mira (vista «desde +Z» = (0, 0, 1)); la profundidad de un punto
es p·direccion, así que más grande = más cerca. Un píxel (fila, col) cubre [col, col+1) × [fila, fila+1) en la
pantalla y se muestrea en su centro. Mismas entradas, mismos píxeles: nada de azar ni de orden de hilos."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

PARES_POR_TANDA = 2_000_000          # (triángulo, píxel) que se evalúan de una vez: acota la memoria
# El centro del píxel se corre una nada fija: así ningún centro cae justo en la arista que comparten dos triángulos
# (contaría dos veces al mirar si un punto del corte queda dentro de un sólido). Fijo, no al azar.
DESVIO = (1.37e-6, 0.73e-6)


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


def base_de_vista(direccion, arriba) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(d, derecha, arriba en pantalla), ortonormales y a derechas. Si `arriba` va a lo largo de `direccion`, la
    pantalla lleva arriba +Y (o +Z si la vista va a lo largo de Y)."""
    d = _unit(direccion)
    up = np.asarray(arriba, dtype=float)
    up = up - (up @ d) * d
    if np.linalg.norm(up) < 1e-6:
        alt = np.array([0.0, 1.0, 0.0]) if abs(d[1]) < 0.9 else np.array([0.0, 0.0, 1.0])
        up = alt - (alt @ d) * d
    up = _unit(up)
    derecha = np.cross(-d, up)            # mirando hacia −d con `up` arriba
    return d, _unit(derecha), up


@dataclass
class Camara:
    d: np.ndarray
    derecha: np.ndarray
    arriba: np.ndarray
    escala: float                     # px por mm
    h0: float                         # coordenada de pantalla (mm, a lo largo de `derecha`) del borde izquierdo
    v1: float                         # coordenada de pantalla (mm, a lo largo de `arriba`) del borde de arriba
    ancho: int
    alto: int

    def proyectar(self, p):
        """(col, fila, prof) continuos de los puntos p (..., 3)."""
        p = np.asarray(p, dtype=float)
        return ((p @ self.derecha - self.h0) * self.escala, (self.v1 - p @ self.arriba) * self.escala, p @ self.d)

    def pixel(self, p) -> tuple[int, int]:
        """(fila, col) del píxel donde cae el punto p."""
        c, f, _ = self.proyectar(p)
        return int(np.floor(f)), int(np.floor(c))

    def extension_mm(self) -> tuple[float, float, float, float]:
        """(izquierda, derecha, abajo, arriba) de la imagen en mm de pantalla."""
        return (self.h0, self.h0 + self.ancho / self.escala, self.v1 - self.alto / self.escala, self.v1)


def camara(direccion, arriba, lo, hi, escala: float, margen_mm: float = 2.0) -> Camara:
    """Cámara que encuadra la caja [lo, hi] (mm) vista desde `direccion`, a `escala` px/mm."""
    d, der, up = base_de_vista(direccion, arriba)
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    esquinas = np.array([[(lo, hi)[i][0], (lo, hi)[j][1], (lo, hi)[k][2]]
                         for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    h, v = esquinas @ der, esquinas @ up
    h0, v1 = h.min() - margen_mm, v.max() + margen_mm
    ancho = int(np.ceil((h.max() + margen_mm - h0) * escala))
    alto = int(np.ceil((v1 - (v.min() - margen_mm)) * escala))
    return Camara(d, der, up, float(escala), float(h0), float(v1), ancho, alto)


@dataclass
class Imagen:
    prof: np.ndarray                  # (alto, ancho) profundidad del más cercano; −inf = fondo
    ids: np.ndarray                   # (alto, ancho) cuerpo del más cercano; −1 = fondo
    tri: np.ndarray                   # (alto, ancho) triángulo del más cercano; −1 = fondo
    trasera: np.ndarray               # (alto, ancho) se ve material cortado (solo con corte): ahí la profundidad
                                      # es la del plano del corte, `ids` el cuerpo cortado y `tri` −1


def _corte_ok(corte):
    if corte is None:
        return None
    eje, valor = corte
    return int(eje), float(valor)


def rasterizar(cam: Camara, tris, cuerpo, corte=None) -> Imagen:
    """Z por píxel de los triángulos `tris` (N, 3, 3), orientados hacia fuera, de los cuerpos `cuerpo` (N,).

    `corte` = (eje 0/1/2, valor): se quita todo lo que tenga esa coordenada > valor (por fragmento, así que el corte
    es exacto) y donde el plano del corte pasa por dentro de un cuerpo se ve su material cortado (`trasera`). Dentro
    o fuera se sabe por paridad: el rayo de ese píxel cruza la superficie del cuerpo un número impar de veces detrás
    del plano. Si el punto queda dentro de dos cuerpos (se solapan, p. ej. un tornillo en un plato macizo), se ve el
    de menos volumen. Sin corte, `trasera` marca dónde se ve una cara por dentro (no pasa con sólidos cerrados)."""
    tris = np.asarray(tris, dtype=float).reshape(-1, 3, 3)
    cuerpo = np.asarray(cuerpo, dtype=np.int64)
    corte = _corte_ok(corte)
    W, H = cam.ancho, cam.alto
    prof = np.full(H * W, -np.inf)
    tri_px = np.full(H * W, -1, dtype=np.int64)
    K = int(cuerpo.max()) + 1 if len(cuerpo) else 0
    tapa = corte is not None and cam.d[corte[0]] > 1e-9 and K > 0     # el que mira está del lado quitado
    paridad = np.zeros(H * W * K, dtype=bool) if tapa else None
    if len(tris):
        c, f, z = cam.proyectar(tris)                         # (N, 3) cada uno
        area = (c[:, 1] - c[:, 0]) * (f[:, 2] - f[:, 0]) - (c[:, 2] - c[:, 0]) * (f[:, 1] - f[:, 0])
        x0 = np.clip(np.ceil(c.min(axis=1) - 0.5), 0, W).astype(np.int64)
        x1 = np.clip(np.floor(c.max(axis=1) - 0.5) + 1, 0, W).astype(np.int64)
        y0 = np.clip(np.ceil(f.min(axis=1) - 0.5), 0, H).astype(np.int64)
        y1 = np.clip(np.floor(f.max(axis=1) - 0.5) + 1, 0, H).astype(np.int64)
        bw, bh = np.maximum(x1 - x0, 0), np.maximum(y1 - y0, 0)
        n = bw * bh
        vivos = np.flatnonzero((n > 0) & (np.abs(area) > 1e-12))
        # tandas de triángulos con como mucho PARES_POR_TANDA píxeles candidatos (uno grande va solo)
        inicio = 0
        acum = np.cumsum(n[vivos])
        while inicio < len(vivos):
            base = acum[inicio - 1] if inicio else 0
            fin = int(np.searchsorted(acum, base + PARES_POR_TANDA, side="right"))
            fin = max(fin, inicio + 1)
            _tanda(vivos[inicio:fin], c, f, z, area, x0, y0, bw, n, tris, corte, W, prof, tri_px, cuerpo, K, paridad)
            inicio = fin
    tri_px = tri_px.reshape(H, W)
    prof = prof.reshape(H, W)
    ids = np.where(tri_px >= 0, cuerpo[np.maximum(tri_px, 0)] if len(cuerpo) else -1, -1)
    trasera = np.zeros((H, W), dtype=bool)
    if len(tris):
        normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        hacia_atras = normal @ cam.d < 0
        trasera = (tri_px >= 0) & hacia_atras[np.maximum(tri_px, 0)]
        if tapa:
            _tapas(cam, corte, tris, cuerpo, K, paridad.reshape(H * W, K), prof, tri_px, ids, trasera)
    return Imagen(prof, ids, tri_px, trasera)


def _tapas(cam: Camara, corte, tris, cuerpo, K, paridad, prof, tri_px, ids, trasera):
    """Pinta el material cortado: en cada píxel cuyo punto del plano queda dentro de algún cuerpo y por delante de
    lo que ya se veía, ese cuerpo (el de menos volumen si son varios), a la profundidad del plano."""
    dentro = paridad.any(axis=1)
    if not dentro.any():
        return
    vol = np.zeros(K)
    np.add.at(vol, cuerpo, np.einsum("ij,ij->i", tris[:, 0], np.cross(tris[:, 1], tris[:, 2])) / 6.0)
    rango = np.empty(K, dtype=np.int64)
    rango[np.lexsort((np.arange(K), vol))] = np.arange(K)        # de menos a más volumen; empate: el índice
    pix = np.flatnonzero(dentro)
    cand = np.where(paridad[pix], rango[None, :], K)
    cu = np.argmin(cand, axis=1)
    H, W = ids.shape
    filas, cols = pix // W, pix % W
    eje, valor = corte
    h = cam.h0 + (cols + 0.5) / cam.escala
    v = cam.v1 - (filas + 0.5) / cam.escala
    t = (valor - h * cam.derecha[eje] - v * cam.arriba[eje]) / cam.d[eje]
    delante = t >= prof[filas, cols] - 1e-9
    filas, cols, cu, t = filas[delante], cols[delante], cu[delante], t[delante]
    prof[filas, cols] = t
    ids[filas, cols] = cu
    tri_px[filas, cols] = -1
    trasera[filas, cols] = True


def _tanda(sel, c, f, z, area, x0, y0, bw, n, tris, corte, W, prof, tri_px, cuerpo, K, paridad):
    cuenta = n[sel]
    t = np.repeat(sel, cuenta)
    desde = np.repeat(np.cumsum(cuenta) - cuenta, cuenta)
    local = np.arange(len(t), dtype=np.int64) - desde
    col = x0[t] + local % bw[t]
    fila = y0[t] + local // bw[t]
    px, py = col + (0.5 + DESVIO[0]), fila + (0.5 + DESVIO[1])
    cx, fy = c[t], f[t]
    # coordenadas baricéntricas (con signo del área): dentro si las tres tienen el signo del área
    w0 = (cx[:, 2] - cx[:, 1]) * (py - fy[:, 1]) - (fy[:, 2] - fy[:, 1]) * (px - cx[:, 1])
    w1 = (cx[:, 0] - cx[:, 2]) * (py - fy[:, 2]) - (fy[:, 0] - fy[:, 2]) * (px - cx[:, 2])
    w2 = (cx[:, 1] - cx[:, 0]) * (py - fy[:, 0]) - (fy[:, 1] - fy[:, 0]) * (px - cx[:, 0])
    a = area[t]
    s = np.sign(a)
    dentro = (w0 * s >= 0) & (w1 * s >= 0) & (w2 * s >= 0)
    t, col, fila, w0, w1, w2, a = t[dentro], col[dentro], fila[dentro], w0[dentro], w1[dentro], w2[dentro], a[dentro]
    zt = z[t]
    prof_f = (w0 * zt[:, 0] + w1 * zt[:, 1] + w2 * zt[:, 2]) / a
    if corte is not None:
        eje, valor = corte
        q = tris[t][:, :, eje]
        coord = (w0 * q[:, 0] + w1 * q[:, 1] + w2 * q[:, 2]) / a
        quedan = coord <= valor
        t, col, fila, prof_f = t[quedan], col[quedan], fila[quedan], prof_f[quedan]
    if not len(t):
        return
    pix = fila * W + col
    if paridad is not None:            # cuántas veces cruza el rayo cada cuerpo detrás del plano: impar = dentro
        clave, veces = np.unique(pix * K + cuerpo[t], return_counts=True)
        paridad[clave] ^= (veces % 2).astype(bool)
    orden = np.lexsort((-prof_f, pix))                 # por píxel, el más cercano primero (estable: desempata el índice)
    pix, prof_f, t = pix[orden], prof_f[orden], t[orden]
    primero = np.ones(len(pix), dtype=bool)
    primero[1:] = pix[1:] != pix[:-1]
    pix, prof_f, t = pix[primero], prof_f[primero], t[primero]
    gana = prof_f > prof[pix]                          # estricto: en un empate se queda la tanda anterior
    prof[pix[gana]] = prof_f[gana]
    tri_px[pix[gana]] = t[gana]


def _min_vecinos(a: np.ndarray) -> np.ndarray:
    """Mínimo de cada píxel y sus 8 vecinos (el borde cuenta como fondo, −inf)."""
    p = np.pad(a, 1, constant_values=-np.inf)
    H, W = a.shape
    out = p[1:H + 1, 1:W + 1].copy()
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            np.minimum(out, p[dy:dy + H, dx:dx + W], out=out)
    return out


def aristas(cam: Camara, img: Imagen, polilineas, cuerpo_de, corte=None, holgura_mm: float = 0.15,
            grosor: int = 2) -> np.ndarray:
    """(alto, ancho) con el cuerpo de la arista visible en cada píxel (−1 = ninguna). Cada polilínea (M, 3) se muestrea
    a medio píxel; una muestra se ve si no todo su entorno de 3×3 píxeles tiene algo más cerca que ella en más de
    `holgura_mm` (así se ven las siluetas y las aristas de una cara vista de canto). `grosor` 2 pinta también el
    píxel de la derecha y el de abajo."""
    H, W = cam.alto, cam.ancho
    out = np.full(H * W, -1, dtype=np.int64)
    if not len(polilineas):
        return out.reshape(H, W)
    corte = _corte_ok(corte)
    a_list, b_list, cu_list = [], [], []
    for pl, cu in zip(polilineas, cuerpo_de):
        pl = np.asarray(pl, dtype=float).reshape(-1, 3)
        if len(pl) < 2:
            continue
        a_list.append(pl[:-1])
        b_list.append(pl[1:])
        cu_list.append(np.full(len(pl) - 1, cu, dtype=np.int64))
    A, B, CU = np.concatenate(a_list), np.concatenate(b_list), np.concatenate(cu_list)
    ca, fa, _ = cam.proyectar(A)
    cb, fb, _ = cam.proyectar(B)
    largo = np.hypot(cb - ca, fb - fa)
    m = np.ceil(largo * 2).astype(np.int64) + 1
    seg = np.repeat(np.arange(len(A)), m)
    desde = np.repeat(np.cumsum(m) - m, m)
    u = (np.arange(len(seg)) - desde) / np.maximum(m[seg] - 1, 1)
    P = A[seg] + (B[seg] - A[seg]) * u[:, None]
    if corte is not None:
        eje, valor = corte
        quedan = P[:, eje] <= valor
        P, seg = P[quedan], seg[quedan]
    c, f, z = cam.proyectar(P)
    col, fila = np.floor(c).astype(np.int64), np.floor(f).astype(np.int64)
    entorno = _min_vecinos(img.prof)
    cols, filas, zs, cus = [], [], [], []
    desplazamientos = [(0, 0)] + ([(0, 1), (1, 0)] if grosor >= 2 else [])
    for dy, dx in desplazamientos:
        cc, ff = col + dx, fila + dy
        ok = (cc >= 0) & (cc < W) & (ff >= 0) & (ff < H)
        cc, ff, zz, ss = cc[ok], ff[ok], z[ok], seg[ok]
        tapada = entorno[ff, cc] > zz + holgura_mm
        cols.append(cc[~tapada]); filas.append(ff[~tapada]); zs.append(zz[~tapada]); cus.append(CU[ss[~tapada]])
    cc, ff, zz, cus = np.concatenate(cols), np.concatenate(filas), np.concatenate(zs), np.concatenate(cus)
    if not len(cc):
        return out.reshape(H, W)
    pix = ff * W + cc
    orden = np.lexsort((-zz, pix))
    pix, cus = pix[orden], cus[orden]
    primero = np.ones(len(pix), dtype=bool)
    primero[1:] = pix[1:] != pix[:-1]
    out[pix[primero]] = cus[primero]
    return out.reshape(H, W)


def pintar(cam: Camara, img: Imagen, tris, colores, ids_aristas=None, fondo=(1.0, 1.0, 1.0)) -> np.ndarray:
    """RGB (alto, ancho, 3) en [0, 1]: cada cara con el color de su cuerpo (`colores` (K, 3)) sombreado plano con una
    luz fija a la cámara (arriba, por delante); lo que se ve por dentro tras un corte, claro y
    rayado; las aristas, el color de su cuerpo oscurecido."""
    tris = np.asarray(tris, dtype=float).reshape(-1, 3, 3)
    colores = np.asarray(colores, dtype=float).reshape(-1, 3)
    H, W = cam.alto, cam.ancho
    rgb = np.empty((H, W, 3))
    rgb[:] = fondo
    hay = img.tri >= 0
    if len(tris) and (hay.any() or img.trasera.any()):
        n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        luz = _unit(0.15 * cam.derecha + 0.6 * cam.arriba + 0.75 * cam.d)
        k = 0.42 + 0.58 * np.clip(n @ luz, 0, 1)
        t = img.tri[hay]
        base = colores[img.ids[hay]]
        rgb[hay] = np.clip(base * k[t][:, None], 0, 1)
        if img.trasera.any():
            filas, cols = np.nonzero(img.trasera)
            claro = colores[img.ids[filas, cols]] * 0.55 + 0.45
            raya = ((filas + cols) % 7) < 2
            claro[raya] = colores[img.ids[filas, cols]][raya] * 0.6
            rgb[filas, cols] = claro
    if ids_aristas is not None:
        hay_a = ids_aristas >= 0
        rgb[hay_a] = colores[ids_aristas[hay_a]] * 0.3
    return rgb
