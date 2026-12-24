"""Mallas del 3MF en la cama y colocación de los STL sobre ellas."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from .lectura import NoEvaluable
from .metodo import TOL_MALLA, TOL_VOLUMEN, TROZO_CERCANO


def _matriz(t: str | None) -> np.ndarray:
    A = np.eye(4)
    if not t:
        return A
    v = [float(x) for x in t.split()]
    if len(v) != 12:
        raise NoEvaluable(f"3MF transform with {len(v)} numbers")
    A[:3, :3] = np.array(v[:9]).reshape(3, 3).T
    A[:3, 3] = v[9:12]
    return A


def _objetos(texto: str) -> dict:
    return {m.group(1): m.group(2) for m in re.finditer(r'<object id="(\d+)"[^>]*>(.*?)</object>', texto, re.S)}


def mallas_3mf(lam: dict) -> list:
    """Partes del 3MF en la cama: [{objeto, parte, nombre, subtipo, A (4×4 a la cama), V_loc, F}]."""
    principal = lam["modelos"]["3D/3dmodel.model"]
    objs = {("3D/3dmodel.model", k): v for k, v in _objetos(principal).items()}
    for n, t in lam["modelos"].items():
        if n != "3D/3dmodel.model":
            objs.update({(n, k): v for k, v in _objetos(t).items()})
    nombres, subtipos = {}, {}
    for mo in re.finditer(r'<object id="(\d+)">(.*?)</object>', lam["model_settings"], re.S):
        for mp in re.finditer(r'<part id="(\d+)" subtype="([^"]+)"[^>]*>(.*?)</part>', mo.group(2), re.S):
            mn = re.search(r'<metadata key="name" value="([^"]*)"', mp.group(3))
            nombres[(mo.group(1), mp.group(1))] = mn.group(1) if mn else None
            subtipos[(mo.group(1), mp.group(1))] = mp.group(2)
    out = []

    def bajar(fichero, oid, A, item_oid):
        cuerpo = objs.get((fichero, oid))
        if cuerpo is None:
            raise NoEvaluable(f"the 3MF points to object {oid} of {fichero}, which does not exist")
        if "<mesh>" in cuerpo:
            vs = np.array(re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', cuerpo), float)
            fs = np.array(re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', cuerpo), np.int64)
            out.append({"object": item_oid, "component_part": oid, "name": nombres.get((item_oid, oid)),
                        "subtype": subtipos.get((item_oid, oid), "normal_part"), "A": A, "V_loc": vs, "F": fs})
        for mc in re.finditer(r"<component\b([^>]*)/>", cuerpo):
            at = mc.group(1)
            ruta = re.search(r'p:path="([^"]+)"', at)
            sub = re.search(r'objectid="(\d+)"', at).group(1)
            tr = re.search(r'transform="([^"]+)"', at)
            bajar(ruta.group(1).lstrip("/") if ruta else fichero, sub, A @ _matriz(tr.group(1) if tr else None),
                  item_oid)

    for mi in re.finditer(r"<item\b([^>]*)/>", principal):
        at = mi.group(1)
        if re.search(r'printable="0"', at):
            continue
        oid = re.search(r'objectid="(\d+)"', at).group(1)
        tr = re.search(r'transform="([^"]+)"', at)
        bajar("3D/3dmodel.model", oid, _matriz(tr.group(1) if tr else None), oid)
    for mk in out:
        mk["V_cama"] = mk["V_loc"] @ mk["A"][:3, :3].T + mk["A"][:3, 3]
    return out


def _casa(m_stl, V: np.ndarray, F: np.ndarray, d: np.ndarray, arboles: dict, clave) -> tuple:
    """(como, info): como = «vertices» si TODOS los vértices y centroides de cara coinciden en los dos sentidos
    (malla sacada del propio 3MF), «superficie» si todos caen sobre la otra superficie (otra teselación del mismo CAD:
    Bambu Studio tesela el STEP él mismo), None si no casa. Además el volumen, a < TOL_VOLUMEN. info: distancia
    máxima, dónde (marco del STL) y volúmenes."""
    import trimesh
    from scipy.spatial import cKDTree
    P = np.asarray(m_stl.vertices, float) + d
    FP = np.asarray(m_stl.faces)
    if clave not in arboles:
        arboles[clave] = (cKDTree(V), cKDTree(V[F].mean(1)) if len(F) else None)
    aV, aCV = arboles[clave]
    CP, CV = P[FP].mean(1), (V[F].mean(1) if len(F) else np.empty((0, 3)))
    d_pv = aV.query(P)[0]
    d_vp = cKDTree(P).query(V)[0]
    d_cp = aCV.query(CP)[0] if aCV is not None else np.full(len(CP), np.inf)
    d_cv = cKDTree(CP).query(CV)[0] if len(CV) else np.empty(0)
    m3 = trimesh.Trimesh(V, F, process=False) if len(F) else None
    vol_s, vol_3 = abs(float(m_stl.volume)), (abs(float(m3.volume)) if m3 is not None else 0.0)
    ar_s, ar_3 = float(m_stl.area), (float(m3.area) if m3 is not None else 0.0)
    info = {"volume_stl_mm3": round(vol_s, 4), "volume_3mf_mm3": round(vol_3, 4), "area_stl_mm2": round(ar_s, 4),
            "area_3mf_mm2": round(ar_3, 4)}
    distinto = (abs(vol_s - vol_3) > TOL_VOLUMEN * max(vol_s, vol_3) or
                abs(ar_s - ar_3) > TOL_VOLUMEN * max(ar_s, ar_3))
    iv = int(np.argmax(d_pv))
    if max(d_pv.max(), d_vp.max(), d_cp.max(initial=0), d_cv.max(initial=0)) < TOL_MALLA and not distinto:
        como, peor, donde = "vertices", 0.0, None
    elif not len(F) or distinto:
        # volumen o área distintos: no es la misma pieza (antes de mirar superficies, que es lo caro)
        como, peor, donde = None, float(max(d_pv.max(), d_vp.max())), P[iv] - d
        info["different_volume"] = distinto
    else:
        # otra teselación: cada punto que no tiene un vértice/centroide igual enfrente, contra la otra superficie;
        # primero los vértices (si alguno se separa, no hace falta mirar los centroides)
        t3, ts = m3, trimesh.Trimesh(P, FP, process=False)
        peor, donde = 0.0, None
        for q1, q2 in ((P[d_pv >= TOL_MALLA], V[d_vp >= TOL_MALLA]), (CP[d_cp >= TOL_MALLA], CV[d_cv >= TOL_MALLA])):
            for q, t in ((q1, t3), (q2, ts)):
                if not len(q):
                    continue
                s = np.concatenate([trimesh.proximity.closest_point(t, q[k:k + TROZO_CERCANO])[1]
                                    for k in range(0, len(q), TROZO_CERCANO)])
                i = int(np.argmax(s))
                if s[i] > peor:
                    peor, donde = float(s[i]), q[i] - d
            if peor >= TOL_MALLA:
                break
        como = "surface" if peor < TOL_MALLA else None
    info["max_distance_mm"] = round(peor, 4)
    info["where_stl"] = None if donde is None else [round(float(x), 3) for x in donde]
    return como, info


def colocar(stl: Path, mallas: list, arboles: dict, mostrar: str | None = None) -> list:
    """Casa un STL con TODAS las partes normales del 3MF iguales a él: misma caja (± TOL_MALLA) y, tras trasladar
    (en el marco de la cama, o en el de la malla y luego su transformación), todos los vértices y centroides a
    < TOL_MALLA de la otra malla en los dos sentidos y el mismo volumen (_casa). Devuelve [{k, malla en la cama, T,
    …}] (varias si hay copias iguales). Misma caja y otra forma → «no es la versión laminada». `mostrar`: cómo se
    nombra el STL en el recibo y en los mensajes (sin rutas del equipo); si falta, la ruta tal cual."""
    import trimesh
    stl = Path(stl)
    mostrar = str(stl) if mostrar is None else mostrar
    if not stl.is_file():
        raise NoEvaluable(f"the STL {mostrar} does not exist")
    try:
        m = trimesh.load_mesh(str(stl), process=True)
    except Exception as e:  # noqa: BLE001 — cualquier fallo de lectura es «no evaluable»
        raise NoEvaluable(f"the STL {stl.name} cannot be read ({type(e).__name__}: {e})") from e
    if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
        raise NoEvaluable(f"the STL {stl.name} is not a mesh with faces")
    P = np.asarray(m.vertices, float)
    lo, hi = P.min(0), P.max(0)
    cands, casi = [], []
    for k, mk in enumerate(mallas):
        if mk["subtype"] != "normal_part" or not len(mk["V_loc"]):
            continue
        for marco in ("bed", "local"):
            V = mk["V_cama"] if marco == "bed" else mk["V_loc"]
            if np.abs((V.max(0) - V.min(0)) - (hi - lo)).max() > TOL_MALLA:
                continue
            d = V.min(0) - lo
            como, info = _casa(m, V, mk["F"], d, arboles, (k, marco))
            if como:
                T = np.eye(4)
                T[:3, 3] = d
                if marco == "local":
                    T = mk["A"] @ T
                cands.append((k, marco, T, como, info))
                break
            casi.append((k, info))
    if not cands and casi:
        k, info = min(casi, key=lambda c: c[1]["max_distance_mm"])
        dv = (f"; volume {info['volume_stl_mm3']} against {info['volume_3mf_mm3']} mm³, area "
              f"{info['area_stl_mm2']} against {info['area_3mf_mm2']} mm² (tolerance {TOL_VOLUMEN:.1%})"
              if info.get("different_volume") or info["max_distance_mm"] < TOL_MALLA else "")
        que = "the furthest vertices are off by" if info.get("different_volume") else "the surfaces are apart by up to"
        raise NoEvaluable(f"the STL {stl.name} is not the sliced version: it has the bounding box of the piece "
                          f"“{mallas[k]['name']}” of the 3MF, but {que} {info['max_distance_mm']} mm (tolerance "
                          f"{TOL_MALLA}) at {info['where_stl']} of the STL{dv}")
    if not cands:
        raise NoEvaluable(f"the part {stl.name} (bounding box {np.round(hi - lo, 3).tolist()} mm) does not match any "
                          "mesh of the sliced 3MF: is it the STL of another part or of another version? (if the "
                          "object was rotated in Bambu Studio, get the meshes with --extract-stl)")
    out = []
    for k, marco, T, como, info in cands:
        mc = m.copy()
        mc.apply_transform(T)
        giro = not np.allclose(T[:3, :3], np.eye(3), atol=1e-9)
        out.append({"k": k, "path": mostrar, "name": stl.stem, "mesh": mc, "T": T, "rotation": giro,
                    "offset_to_bed": [round(float(x), 4) for x in T[:3, 3]] if not giro else None,
                    "mesh_3mf": {"object": mallas[k]["object"], "component_part": mallas[k]["component_part"],
                                  "name": mallas[k]["name"], "frame": marco, "matched_by": como, **info},
                    "watertight": bool(m.is_watertight), "stl_size": [float(x) for x in hi - lo],
                    "bed_box": [np.round(mc.bounds[0], 4).tolist(), np.round(mc.bounds[1], 4).tolist()]})
    return out


def pieza_de_malla(mk: dict, k: int) -> dict:
    """Parte del 3MF sin STL: se compara con su propia malla (la que laminó Bambu Studio), ya en la cama."""
    import trimesh
    m = trimesh.Trimesh(mk["V_cama"], mk["F"], process=True)
    return {"k": k, "path": None, "name": mk["name"] or f"object{mk['object']}_part{mk['component_part']}", "mesh": m,
            "T": np.eye(4), "rotation": False, "offset_to_bed": [0.0, 0.0, 0.0],
            "mesh_3mf": {"object": mk["object"], "component_part": mk["component_part"], "name": mk["name"], "frame": "bed",
                          "matched_by": "it is the mesh of the 3MF"},
            "watertight": bool(m.is_watertight),
            "bed_box": [np.round(m.bounds[0], 4).tolist(), np.round(m.bounds[1], 4).tolist()]}


def extraer_stl(lam: dict, destino: Path) -> list:
    import trimesh
    destino.mkdir(parents=True, exist_ok=True)
    out = []
    for mk in mallas_3mf(lam):
        if mk["subtype"] != "normal_part" or not len(mk["F"]):
            continue
        n = re.sub(r"[^\w.\-]+", "_", mk["name"] or f"object{mk['object']}_part{mk['component_part']}")
        f = destino / f"{n}.stl"
        trimesh.Trimesh(mk["V_cama"], mk["F"], process=False).export(f)
        out.append(str(f))
    return out


def partes_en_el_aire(piezas: list, tol: float = 0.02, muestras: int = 400) -> list:
    """Cuerpos (trozos conexos de la malla de cada parte) que no apoyan en la cama (su punto más bajo está a más de
    `tol` por encima del más bajo de todos) ni tocan otro cuerpo: se imprimen enteros sobre soporte (C7-R hallazgo 10:
    con soporte, Bambu Studio no avisa). Dos cuerpos se tocan si un vértice o un punto de la superficie de uno (muestra
    fija de `muestras`) está a menos de `tol` de la superficie del otro o dentro de él (mirado en los dos sentidos: una
    mesa cuya columna toca el tablero en medio de su cara de abajo, o un pasador metido en un bloque).
    → [{"component_part", "z_min"}], uno por parte (el cuerpo más bajo de los que flotan)."""
    import trimesh

    cuerpos = []
    for p in piezas:
        m = p["mesh"]
        trozos = m.split(only_watertight=False) if len(m.faces) else []
        cuerpos += [(p["name"], c) for c in trozos if len(c.faces)]
    if len(cuerpos) < 2:
        return []
    zcama = min(float(c.bounds[0][2]) for _, c in cuerpos)
    puntos = {}

    def de(i):
        if i not in puntos:
            c = cuerpos[i][1]
            mu = trimesh.sample.sample_surface_even(c, muestras, seed=0)[0] if c.area > 0 else np.empty((0, 3))
            puntos[i] = np.vstack([c.vertices, mu])
        return puntos[i]

    def tocan(i, j):
        a, b = cuerpos[i][1], cuerpos[j][1]
        if np.any(a.bounds[0] > b.bounds[1] + tol) or np.any(b.bounds[0] > a.bounds[1] + tol):
            return False
        for x, otro in ((de(i), b), (de(j), a)):
            x = x[np.all((x >= otro.bounds[0] - tol) & (x <= otro.bounds[1] + tol), axis=1)]
            if not len(x):
                continue
            _cp, d, _t = trimesh.proximity.closest_point(otro, x)
            if float(np.min(d)) <= tol or (otro.is_watertight and bool(otro.contains(x).any())):
                return True
        return False

    # cuerpos unidos a la cama por una cadena de contactos
    apoyados = {i for i, (_n, c) in enumerate(cuerpos) if float(c.bounds[0][2]) <= zcama + tol}
    pendientes = [i for i in range(len(cuerpos)) if i not in apoyados]
    cambio = True
    while cambio and pendientes:
        cambio = False
        for i in list(pendientes):
            if any(tocan(i, j) for j in apoyados):
                apoyados.add(i)
                pendientes.remove(i)
                cambio = True
    out = {}
    for i in pendientes:
        nombre, c = cuerpos[i]
        z0 = float(c.bounds[0][2])
        if nombre not in out or z0 < out[nombre]:
            out[nombre] = z0
    return [{"component_part": n, "z_min": round(z, 4)} for n, z in out.items()]
