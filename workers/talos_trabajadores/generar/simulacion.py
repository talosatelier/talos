"""La simulación que lee la ventana (`talos-simulacion/1`, contracts/ventana/README.md §9): `simulacion.json` y sus datos, con
los supuestos, lo que no cubre y la comprobación de ESTE cálculo. Es una demostración (D-083): ni recibo, ni veredicto."""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np

from ..puerta.comun import _fmt as _num
from .calculo import CONVERGE_PCT, Final, lo_apartado, margenes
from .caso import Planteo
from .fallos import Fallo
from .proyecto import Datos

RIGIDEZ = Path(__file__).with_name("rigidez.json")
TEXTO_MAX = 200                    # de una carga o un apoyo (§9.8)
MUEVE = 0.08                       # la deformada se exagera hasta un 8 % del lado mayor
CARGAS_MAX = 64


def rigidez(material: str) -> dict:
    """Los módulos del material, de la ficha de su fabricante."""
    tabla = json.loads(RIGIDEZ.read_text(encoding="utf-8"))["materiales"]
    x = next((v for k, v in tabla.items() if k.lower() == material.strip().lower()), None)
    if x is None:
        raise Fallo("material_sin_rigidez", f"TALOS does not know how stiff {material} is: it only has "
                                            f"{' and '.join(tabla)}.")
    return x


def _n(x: float, cifras: int = 3) -> str:
    """Con coma y `cifras` significativas."""
    x = float(x)
    if x == 0:
        return "0"
    return _num(round(x, max(0, cifras - 1 - math.floor(math.log10(abs(x))))))


def _v(x: float, cifras: int = 4) -> float:
    return float(f"{float(x):.{cifras}g}")


def _tres(v, referencia: float | None = None) -> list:
    """Tres números de un vector, sin los ceros sucios de girarlo."""
    v = np.asarray(v, dtype=float)
    suelo = 1e-9 * (np.abs(v).max() if referencia is None else referencia)
    return [0.0 if abs(a) <= suelo else _v(a, 7) for a in v]


def _corto(t: str) -> str:
    return t if len(t) <= TEXTO_MAX else t[:TEXTO_MAX - 1] + "…"


def superficie(m) -> tuple:
    """(vértices de la malla que se ven, triángulos con la normal hacia fuera) del contorno."""
    caras = m.m.boundary_facets()
    tri = m.m.facets[:, caras].T
    cuarto = m.m.t[:, m.m.f2t[0, caras]].T
    opuesto = cuarto[(cuarto[:, :, None] != tri[:, None, :]).all(axis=2)]
    p = m.m.p.T
    n = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
    vuelta = np.einsum("ij,ij->i", n, p[opuesto] - p[tri[:, 0]]) > 0
    tri[vuelta] = tri[vuelta][:, [0, 2, 1]]
    vertices, t = np.unique(tri, return_inverse=True)
    return vertices, t.reshape(-1, 3)


def vista(p, tri, valor) -> list:
    """De las ocho esquinas desde donde se puede mirar, la que enseña más superficie con tensión. Desde abajo, solo si
    enseña bastante más."""
    n = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]]) / 2
    v = valor[tri].mean(axis=1)
    mejor = None
    for d in [np.array([x, y, z]) for z in (0.8, -0.8) for x in (1, -1) for y in (-1, 1)]:
        suma = float((np.clip(n @ d, 0, None) * v).sum()) * (1 if d[2] > 0 else 0.7)
        if mejor is None or suma > 1.001 * mejor[0]:
            mejor = (suma, d)
    return [float(x) for x in mejor[1]]


def factor(lado: float, movimiento: float) -> float:
    """Cuántas veces se exagera la deformada: 1, 2 o 5 por una potencia de diez."""
    if movimiento <= 0:
        return 1.0
    x = min(MUEVE * lado / movimiento, 1e6)
    if x <= 1:
        return 1.0
    e = 10.0 ** math.floor(math.log10(x))
    return float(next(k * e for k in (5, 2, 1) if k * e <= x * (1 + 1e-9)))


def guardar(carpeta: Path, ident: str, datos: Datos, p: Planteo, pieza_sha256: str, f: Final, material: dict,
            poisson: float, programas: list):
    """Escribe en `carpeta` (vacía) la simulación entera."""
    r = f.fina
    vertices, tri = superficie(r.modelo)
    x = r.modelo.m.p.T[vertices].astype("<f4")
    u = r.u[r.modelo.nodo_vertice][vertices].astype("<f4")
    vm = r.von_mises[vertices].astype("<f4")
    (carpeta / "vertices.f32").write_bytes(x.tobytes())
    (carpeta / "triangulos.u32").write_bytes(tri.astype("<u4").tobytes())
    (carpeta / "von_mises.f32").write_bytes(vm.tobytes())
    (carpeta / "desplazamiento.f32").write_bytes(u.tobytes())
    apoyos = []
    for i, (nombre, gira, v) in enumerate(r.zonas):
        fichero = f"apoyo_{i}.u8"
        (carpeta / fichero).write_bytes(v[vertices].astype(np.uint8).tobytes())
        texto = f"screwed to the idler of {nombre}: it turns freely" if gira else f"screwed to {nombre}"
        apoyos.append({"tipo": "gira" if gira else "empotrado", "vertices": fichero, "texto": _corto(texto)})
    modulo = np.linalg.norm(u.astype(float), axis=1)
    lado = float(np.ptp(x, axis=0).max())
    tension = {"id": "von_mises", "nombre": "Von Mises stress", "unidad": "MPa", "componentes": 1,
               "fichero": "von_mises.f32", "min": float(vm.min()), "max": float(vm.max())}
    aviso = lo_apartado(r)         # con él, la escala de color llega hasta lo más alto: el máximo del resto no manda
    if aviso is None and float(vm.min()) < r.maximo < float(vm.max()):
        tension["tope_escala"] = _v(r.maximo)
    if len(p.flechas) > CARGAS_MAX:
        raise Fallo("demasiadas_cargas", f"More than {CARGAS_MAX} forces reach {p.pieza}: they cannot be shown.")
    sim = {
        "formato": "talos-simulacion/1", "id": ident, "tipo": "elementos_finitos", "titulo": _titulo(p, aviso),
        "conjunto": datos.conjunto_id, "pieza": p.pieza, "pieza_sha256": pieza_sha256,
        "generado": datetime.now().astimezone().isoformat(timespec="seconds"),
        "entradas": [{"ruta": e.ruta, "sha256": e.sha256} for e in datos.entradas],
        "programas": programas,
        "supuestos": p.supuestos + _supuestos(p, material, poisson),
        "no_cubre": _no_cubre(p, material),
        "comprobacion": _comprobacion(p, f),
        "numeros": _numeros(p, f),
        "malla": {"sistema": "pieza", "unidad": "mm", "n_vertices": len(x), "n_triangulos": len(tri),
                  "vertices": "vertices.f32", "triangulos": "triangulos.u32"},
        "campos": [tension, {"id": "desplazamiento", "nombre": "Displacement", "unidad": "mm", "componentes": 3,
                             "fichero": "desplazamiento.f32", "min": float(modulo.min()), "max": float(modulo.max())}],
        "presentacion": {"campo": "von_mises",
                         "deformada": {"campo": "desplazamiento", "factor": factor(lado, float(modulo.max())),
                                       "contorno_sin_deformar": True},
                         "vista": {"desde": vista(x.astype(float), tri, vm if aviso else np.minimum(vm, r.maximo)),
                                   "arriba": [0, 0, 1]},
                         "aristas": True, "luces": True},
        "cargas": [{"tipo": c.tipo, "punto": _tres(c.punto, lado), "vector": _tres(c.vector),
                    "unidad": c.unidad, "texto": _corto(c.texto)} for c in p.flechas if c.tipo == "fuerza"],
        "apoyos": apoyos,
    }
    (carpeta / "simulacion.json").write_text(json.dumps(sim, ensure_ascii=False, allow_nan=False, indent=1) + "\n",
                                             encoding="utf-8")


def _titulo(p: Planteo, aviso: tuple | None) -> str:
    """Lo que la ventana enseña siempre, encima de la pieza: si lo apartado manda, se dice aquí."""
    if aviso is None:
        return f"Stress in {p.pieza}"
    return f"Stress in {p.pieza} · WARNING: {_n(aviso[0])} MPa {aviso[1]}, {_veces(aviso[2])} the maximum elsewhere"


def _veces(x: float) -> str:
    return f"×{_n(x, 2)}" if math.isfinite(x) else "far above"


def _supuestos(p: Planteo, material: dict, poisson: float) -> list:
    impresa = "The printed part is not"
    if p.plastico is not None:
        impresa = f"The printed part has {round(100 * p.plastico)}% of that plastic"
    if p.seccion is not None and p.seccion["sigma_maciza_mpa"] > 0:
        veces = p.seccion["sigma_mpa"] / p.seccion["sigma_maciza_mpa"]
        impresa += f": in its worst section the stress goes up ×{_n(veces)} (worked out by “Holds”)"
    else:
        impresa += ": the stress goes up, by how much is not calculated"
    return [f"Solid and equal in every direction, made of {p.material} with E {_num(material['young_xy_mpa'])} MPa "
            f"({material['fuente'].split(':')[0]}) and ν {_num(poisson)}. {impresa}.",
            f"It weighs {_n(float(np.linalg.norm(p.peso)))} N, spread over its whole volume; small and linear deformations."]


def _no_cubre(p: Planteo, material: dict) -> list:
    return ["It does not say whether it holds: “Holds” answers that, and it also looks at the screws "
            "and at the plastic crushed under them.",
            f"The layers: between them {p.material} gives sooner (E {_num(material['young_z_mpa'])} MPa and not "
            f"{_num(material['young_xy_mpa'])}) and breaks with less.",
            "Impacts, vibration, fatigue and heat.",
            "The other cases of “Holds”: only the worst one is here." if not p.sin_mirar else
            "The other cases. This is the worst of those “Holds” has calculated, but it has left things of this part not "
            "calculated: there may be a worse one."]


def _comprobacion(p: Planteo, f: Final) -> dict:
    def miles(n: int) -> str:
        return f"{n:,}"
    a, b = len(f.gruesa.modelo.volumenes), len(f.fina.modelo.volumenes)
    texto = (f"Two meshes, of {miles(a)} and {miles(b)} tetrahedra: the maximum stress changes by {_n(f.cambio_pct, 2)}% and the "
             f"displacement, by {_n(f.cambio_movimiento_pct, 2)}%")
    texto += "." if f.converge else f". More than {_num(CONVERGE_PCT)}%: it does NOT converge, the numbers are not reliable."
    texto += (f" The supports make {_n(np.linalg.norm(f.fina.fuerza))} N and {_n(np.linalg.norm(f.fina.momento) / 1000)} N·m, "
              "equal and opposite to the loads.")
    return {"texto": texto, "error_pct": _v(f.cambio_pct, 2)}


def _numeros(p: Planteo, f: Final) -> list:
    r, (menor, mayor) = f.fina, margenes(p)
    aparte = "screws and loads" if r.esquina is None else "screws, loads and sharp corners"
    donde = f"more than {_n(menor, 2)} mm away from {aparte}"
    if _n(menor, 2) != _n(mayor, 2):
        donde += f" (up to {_n(mayor, 2)} mm, depending on the place)"
    aviso, out = lo_apartado(r), []
    if aviso is not None:
        out.append({"nombre": f"WARNING: the highest stress is {aviso[1]}", "valor": _v(aviso[0]), "unidad": "MPa",
                    "nota": f"{_veces(aviso[2])} the maximum stress elsewhere. That number changes with the mesh, but the part does work "
                            "there: do not settle for the one below"})
    out += [{"nombre": "Maximum stress" if aviso is None else "Maximum stress elsewhere", "valor": _v(r.maximo),
             "unidad": "MPa", "nota": donde + ("" if f.converge else "; it does NOT converge")},
            {"nombre": "Peak next to screws and loads", "valor": _v(r.pico), "unidad": "MPa",
             "nota": "not reliable: they are taken as rigid and the stress there goes up with each mesh"}]
    if r.esquina is not None:
        cambia = f" (here, by {_n(f.cambio_esquina_pct, 2)}%)" if f.cambio_esquina_pct is not None else ""
        out.append({"nombre": "Peak at sharp corners", "valor": _v(r.esquina), "unidad": "MPa",
                    "nota": f"without a rounding there is no fixed number: it changes with the mesh{cambia}"})
    out.append({"nombre": "Largest displacement", "valor": _v(r.movimiento), "unidad": "mm",
                "nota": "solid; the printed part, more" + ("" if f.converge else "; it does NOT converge")})
    out += _de_aguanta(p, f.seccion)
    # La ventana solo dibuja fuerzas, y aparta entera la simulación que traiga otra cosa en `cargas` (§9.9).
    out += [{"nombre": "Applied torque (no arrow)", "valor": _v(float(np.linalg.norm(c.vector))), "unidad": c.unidad,
             "nota": c.texto.split(": ", 1)[1]} for c in p.flechas if c.tipo == "par"]
    return out


def _de_aguanta(p: Planteo, aqui: dict | None) -> list:
    """Los dos números de la sección peor de `aguanta`. El suyo cuenta lo que sube la tensión junto a un cambio de forma
    (D-170); el de `aqui`, la misma fórmula de viga con las fuerzas del corte de la malla, no: se dice cuánto y por qué."""
    s = p.seccion
    if s is None:
        return []
    nota = f"by its formula{s['sube']}; not compared here: it is right where the load enters"
    if aqui is not None:
        rama = aqui["ramas"][0]
        nota = (f"by its formula{s['sube']}; here, the beam with the forces of that cut, {_n(rama['sigma_formula_mpa'])}, and at "
                f"its worst point, von Mises, {_n(rama['von_mises_max_mpa'])}")
    de_quien = "; not the safety factor of the part: something is left not calculated" if p.sin_mirar else ""
    return [{"nombre": "Worst section of “Holds”, solid", "valor": _v(s["sigma_maciza_mpa"]), "unidad": "MPa",
             "nota": nota},
            {"nombre": "That section, printed", "valor": _v(s["sigma_mpa"]), "unidad": "MPa",
             "nota": f"the one “Holds” uses, safety factor {_n(s['coeficiente'])}{de_quien}"}]
