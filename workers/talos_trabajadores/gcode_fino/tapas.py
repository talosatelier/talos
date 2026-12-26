"""Tapas y relleno frente al CAD (C7, B13): un sólido macizo en el CAD tiene que salir del laminador con una capa
maciza en cada cara de arriba y de abajo y con algo dentro. No lee el ajuste: mira el plástico de la pieza en el
G-code, así que el modo jarrón, `top_shell_layers` 0, un 0 % de relleno u otro camino que dé lo mismo se ven igual.

Cara expuesta de la capa i: lo que corta el CAD en ella y no en la capa de pieza de encima (arriba) o de debajo
(abajo); la primera capa de pieza tiene todo su corte expuesto abajo y la última, arriba. Interior de la cara: lo que
queda lejos de las paredes (a más de `ancho_paredes` + medio ancho de línea del borde del corte) y abierto con
APERTURA (fuera las tiras más estrechas que una línea). Cubierta = área del interior bajo cordones de pieza de esa capa
(cada uno con su ancho) / área del interior. Una cara expuesta con interior de al menos AREA_CARA y cubierta por
debajo de TAPA_CUBIERTA_MIN no tiene tapa.

Relleno: en cada capa, el interior del corte entero (lejos de las paredes igual que arriba); una capa con interior de
al menos AREA_RELLENO y cubierta por debajo de RELLENO_CUBIERTA_MIN va vacía por dentro, salvo que otra capa con
relleno ralo (Sparse infill) a menos de un diámetro de boquilla en z toque su interior (relleno combinado: infill_combination lo pone cada
dos capas a doble altura; medido en la revisión C7-R, 30-11-2026). Here only the beads whose axis enters the interior count: on a sloped side
the walls overlap its edge by more than that minimum, and layers of an empty sphere would seem to have infill (D-476).

Medido con Bambu Studio 02.08.02.61 y el proyecto neutro (29-11-2026), bloque 20 × 20 × 4: tapa de serie, cubierta
≈ 1; sin tapas (top_shell_layers 0), la última capa ≈ 0,03; relleno de serie (15 %) ≈ 0,15–0,2 por capa; 0 %, 0.
"""

from __future__ import annotations

import shapely
from shapely.geometry import Polygon

from .capa import _E, _capa_tramos, _seccion_z
from .geometria import _poligonos, _solo_area
from .lectura import _mm
from .metodo import NO_PIEZA

TAPA_CUBIERTA_MIN = 0.8       # fracción: por debajo, la cara no tiene tapa maciza (una tapa de verdad da ≈ 1)
RELLENO_CUBIERTA_MIN = 0.02   # fracción: por debajo, el interior de la capa va vacío (el 15 % de serie da ≈ 0,15)
AREA_CARA = 2.0               # mm²: interior de cara más pequeño que esto no se mira
AREA_RELLENO = 4.0            # mm²: interior de capa más pequeño que esto no se mira
APERTURA = 0.25               # mm: radio de apertura del interior (quita tiras más finas que un cordón)
TOPE_LISTA = 20               # caras y capas que van al recibo


def _paredes_ajuste(cab: dict) -> int | None:
    try:
        return int(float(str(cab.get("wall_loops", "")).split(",")[0]))
    except ValueError:
        return None


def ancho_paredes(cab: dict, n: int | None = None) -> float | None:
    """mm que ocupan las paredes desde el borde del corte: outer_wall_line_width + (n − 1) × inner_wall_line_width
    (un ancho a 0 es line_width), con n = wall_loops si no se da; None si la cabecera no los trae."""
    boq = _mm(cab, "nozzle_diameter", None)
    n = _paredes_ajuste(cab) if n is None else n
    if n is None:
        return None
    linea = _mm(cab, "line_width", boq)
    ext = _mm(cab, "outer_wall_line_width", boq) or linea
    inte = _mm(cab, "inner_wall_line_width", boq) or linea
    if ext is None or inte is None or n < 0:
        return None
    return 0.0 if n == 0 else ext + (n - 1) * inte


def _interior(region, corte, retiro: float):
    """La parte de `region` a más de `retiro` del borde de `corte`, abierta con APERTURA."""
    if region.is_empty or corte.is_empty:
        return Polygon()
    dentro = corte.buffer(-retiro, quad_segs=6)
    if dentro.is_empty:
        return Polygon()
    r = region.intersection(dentro)
    if r.is_empty:
        return r
    return _solo_area(r.buffer(-APERTURA, quad_segs=6).buffer(APERTURA, quad_segs=6))


def _cubierta(n: int, region, solo: set | None = None, axis_inside: bool = False) -> float:
    """Fracción del área de `region` bajo cordones de pieza de la capa n (de los tipos `solo`, si se da). With `axis_inside`, only the beads
    whose axis enters the region count, not those that run outside it and cover its edge."""
    T, tipo, lin, arbol = _capa_tramos(n)
    if arbol is None or region.is_empty:
        return 0.0
    if axis_inside:
        idx = arbol.query(region, predicate="intersects")
    else:       # as far as the widest bead of the layer reaches from its axis; what each one covers is measured below, with its own width
        idx = arbol.query(region, predicate="dwithin", distance=float(T[:, 4].max()) / 2)
    idx = idx[~shapely.is_empty(lin[idx])] if len(idx) else idx
    idx = [j for j in idx if tipo[j] not in NO_PIEZA and (solo is None or tipo[j] in solo)]
    if not idx:
        return 0.0
    plastico = shapely.union_all(shapely.buffer(lin[idx], T[idx, 4] / 2, quad_segs=4))
    return float(region.intersection(plastico).area / region.area)


PAREDES = {"Outer wall", "Inner wall"}
RALO = {"Sparse infill"}      # el que se combina entre capas (una capa maciza no rellena la de al lado)
CAPAS_PAREDES = 7             # capas (del medio de la pieza) en las que se cuentan las paredes
SEPARA_PARED = 0.2            # mm: dos cruces de pared más cerca que esto en el rayo son el mismo cordón


def _paredes_en(n: int, corte) -> int | None:
    """Paredes (Outer wall, Inner wall) que cruza un rayo hacia dentro desde el punto medio del lado más largo del
    contorno exterior del trozo más grande del corte, hasta la mitad de lo que mide el trozo en esa dirección (así no
    cuenta las del otro lado). None si no hay corte o el rayo no cabe."""
    from shapely.geometry import LineString, Point

    pols = _poligonos(corte)
    if not pols:
        return None
    pol = max(pols, key=lambda q: q.area)
    xy = list(pol.exterior.coords)
    (x0, y0), (x1, y1) = max(zip(xy[:-1], xy[1:]), key=lambda ab: (ab[1][0] - ab[0][0]) ** 2 + (ab[1][1] - ab[0][1]) ** 2)
    largo = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if largo < 1e-6:
        return None
    mx, my, nx, ny = (x0 + x1) / 2, (y0 + y1) / 2, -(y1 - y0) / largo, (x1 - x0) / largo
    if not pol.contains(Point(mx + nx * 0.01, my + ny * 0.01)):
        nx, ny = -nx, -ny
    lejos = LineString([(mx, my), (mx + nx * 1000, my + ny * 1000)]).intersection(pol)
    tramos_rayo = [g for g in getattr(lejos, "geoms", [lejos]) if not g.is_empty and g.length > 0]
    if not tramos_rayo:
        return None
    hasta = min(g.length for g in tramos_rayo if g.distance(Point(mx, my)) < 1e-3) / 2 if any(
        g.distance(Point(mx, my)) < 1e-3 for g in tramos_rayo) else None
    if not hasta:
        return None
    rayo = LineString([(mx - nx * 0.05, my - ny * 0.05), (mx + nx * hasta, my + ny * hasta)])
    T, tipo, lin, arbol = _capa_tramos(n)
    if arbol is None:
        return 0
    idx = [j for j in arbol.query(rayo, predicate="intersects") if tipo[j] in PAREDES]
    d = sorted(Point(mx, my).distance(p) for j in idx
               for p in getattr(lin[j].intersection(rayo), "geoms", [lin[j].intersection(rayo)])
               if not p.is_empty and p.geom_type == "Point")
    cruces = [x for i, x in enumerate(d) if i == 0 or x - d[i - 1] > SEPARA_PARED]
    return len(cruces)


CARA_HACIA = 0.1             # |normal z| por encima de esto: la cara mira hacia arriba o hacia abajo (no es vertical)
SUPERFICIE = {"top": ("top_shell_layers", {"Top surface"}), "bottom": ("bottom_shell_layers", {"Bottom surface"})}


def sin_capas_macizas(cab: dict, piezas: list, capas: list) -> list:
    """Lados en los que el ajuste aplicado a la pieza deja 0 capas macizas (top_shell_layers o bottom_shell_layers 0;
    con 0 capas Bambu Studio 02.08.02.61 no pone ninguna aunque top_shell_thickness sea 1 o 2, medido el 30-11-2026)
    y la malla tiene caras hacia ese lado (abajo: fuera de las que apoyan en la cama) de al menos AREA_CARA. Así se
    ven las caras inclinadas o curvas, cuyas tiras en cada capa son más estrechas que las paredes y no se miran capa
    a capa (C7-R hallazgo 6). → [{"side", "setting", "mesh_area_mm2", "lines"}] con `lineas` = tramos de superficie
    (Top surface o Bottom surface) de la pieza en el G-code."""
    out = []
    zcama = min((float(p["mesh"].bounds[0][2]) for p in piezas), default=0.0)
    for lado, (clave, tipos) in SUPERFICIE.items():
        try:
            n = int(float(str(cab.get(clave, "")).split(",")[0]))
        except ValueError:
            continue
        if n != 0:
            continue
        area = 0.0
        for p in piezas:
            m = p["mesh"]
            nz = m.face_normals[:, 2]
            sel = nz > CARA_HACIA if lado == "top" else nz < -CARA_HACIA
            if lado == "bottom":
                sel &= m.triangles_center[:, 2] > zcama + 0.01
            area += float(m.area_faces[sel].sum())
        if area < AREA_CARA:
            continue
        lineas = 0
        for c in capas:
            _T, tipo, _lin, _arbol = _capa_tramos(c["n"])
            lineas += int(sum(1 for t in tipo if t in tipos))
        out.append({"side": lado, "setting": f"{clave} 0", "mesh_area_mm2": round(area, 2), "lines": lineas})
    return out


def mirar(capas: list, cab: dict) -> dict:
    """Tapas y relleno de las piezas de `_E` (las del análisis y las otras partes) en las `capas` de pieza (en orden,
    con sus cordones en `_E["tramos"]`). → {"checked", "walls_width_mm", "faces_without_skin", "n_faces_without_skin",
    "faces_checked", "empty_layers", "n_empty_layers", "layers_with_interior", "thresholds"} o {"checked": False,
    "reason"}."""
    piezas = list(_E["parts"]) + list(_E.get("others") or [])

    def corte(c):
        if c is None:
            return Polygon()
        cs = [_seccion_z(p, c["zmid"]) for p in piezas if p["zmin"] < c["zmid"] < p["zmax"]]
        cs = [s for s in cs if not s.is_empty]
        return _solo_area(shapely.union_all(cs)) if cs else Polygon()

    # paredes contadas en el G-code (C7-R: el ajuste puede no ser el que se aplicó): mandan sobre wall_loops
    medio = capas[len(capas) // 4: max(len(capas) // 4 + 1, 3 * len(capas) // 4)]
    paso = max(1, len(medio) // CAPAS_PAREDES)
    cuentas = [k for k in (_paredes_en(c["n"], corte(c)) for c in medio[::paso][:CAPAS_PAREDES]) if k is not None]
    en_gcode = sorted(cuentas)[len(cuentas) // 2] if cuentas else None
    perimetros = {"setting": _paredes_ajuste(cab), "in_gcode": en_gcode, "layers_counted": len(cuentas)}
    w = ancho_paredes(cab, en_gcode) if perimetros["setting"] is not None else None
    if w is None:
        return {"checked": False, "reason": "the header does not have wall_loops and the line widths of the walls",
                "perimeters": perimetros}
    boq = _mm(cab, "nozzle_diameter", None) or 0.4
    retiro = w + boq / 2

    sin_tapa, miradas, vacias, con_interior, interiores = [], 0, [], 0, []
    previo, actual = Polygon(), corte(capas[0]) if capas else Polygon()
    for i, c in enumerate(capas):
        siguiente = corte(capas[i + 1]) if i + 1 < len(capas) else Polygon()
        if not actual.is_empty:
            for lado, otra in (("bottom", previo), ("top", siguiente)):
                cara = actual.difference(otra) if not otra.is_empty else actual
                for trozo in _poligonos(_interior(cara, actual, retiro)):
                    if trozo.area < AREA_CARA:
                        continue
                    miradas += 1
                    cub = _cubierta(c["n"], trozo)
                    if cub < TAPA_CUBIERTA_MIN:
                        rp = trozo.representative_point()
                        sin_tapa.append({"side": lado, "layer": c["n"], "z": round(c["z"], 4),
                                         "area_mm2": round(trozo.area, 2), "covered": round(cub, 3),
                                         "bed_xy_point": [round(rp.x, 2), round(rp.y, 2)]})
            dentro = _interior(actual, actual, retiro)
            if dentro.area >= AREA_RELLENO:
                con_interior += 1
                cub = _cubierta(c["n"], dentro, axis_inside=True)
                interiores.append((c, dentro, cub))
        previo, actual = actual, siguiente
    # relleno por ventana de capas (C7-R: con infill_combination el relleno va cada dos capas a doble altura): una
    # capa sin relleno con otra con relleno a menos de la boquilla en z no va vacía
    llenas = [(c["z"], d) for c, d, cub in interiores
              if cub >= RELLENO_CUBIERTA_MIN and _cubierta(c["n"], d, RALO, axis_inside=True) >= RELLENO_CUBIERTA_MIN]
    for c, dentro, cub in interiores:
        if cub < RELLENO_CUBIERTA_MIN and not any(abs(z - c["z"]) < boq - 1e-6 and d.intersects(dentro)
                                                  for z, d in llenas):
            vacias.append({"layer": c["n"], "z": round(c["z"], 4), "area_mm2": round(dentro.area, 2),
                           "covered": round(cub, 3)})
    sin_tapa.sort(key=lambda x: (x["covered"], -x["area_mm2"]))
    return {"checked": True, "walls_width_mm": round(w, 4), "perimeters": perimetros,
            "no_solid_layers": sin_capas_macizas(cab, piezas, capas), "faces_checked": miradas,
            "n_faces_without_skin": len(sin_tapa), "faces_without_skin": sin_tapa[:TOPE_LISTA],
            "layers_with_interior": con_interior, "n_empty_layers": len(vacias), "empty_layers": vacias[:TOPE_LISTA],
            "thresholds": {"min_skin_coverage": TAPA_CUBIERTA_MIN, "min_infill_coverage": RELLENO_CUBIERTA_MIN,
                         "face_area_mm2": AREA_CARA, "infill_area_mm2": AREA_RELLENO, "opening_mm": APERTURA}}
