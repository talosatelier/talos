"""La simulación que lee la ventana (`talos-simulacion/1`, contracts/ventana/README.md §9): `simulacion.json` y sus datos, con
los supuestos, lo que no cubre y la comprobación de ESTE cálculo. Es una demostración (D-083): ni recibo, ni veredicto."""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np

from ..puerta.comun import _num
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
        raise Fallo("material_sin_rigidez", f"TALOS no sabe cómo de rígido es el {material}: solo tiene "
                                            f"{' y '.join(tabla)}.")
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
        texto = f"atornillada a la rueda loca de {nombre}: gira libre" if gira else f"atornillada a {nombre}"
        apoyos.append({"tipo": "gira" if gira else "empotrado", "vertices": fichero, "texto": _corto(texto)})
    modulo = np.linalg.norm(u.astype(float), axis=1)
    lado = float(np.ptp(x, axis=0).max())
    tension = {"id": "von_mises", "nombre": "Tensión de von Mises", "unidad": "MPa", "componentes": 1,
               "fichero": "von_mises.f32", "min": float(vm.min()), "max": float(vm.max())}
    aviso = lo_apartado(r)         # con él, la escala de color llega hasta lo más alto: el máximo del resto no manda
    if aviso is None and float(vm.min()) < r.maximo < float(vm.max()):
        tension["tope_escala"] = _v(r.maximo)
    if len(p.flechas) > CARGAS_MAX:
        raise Fallo("demasiadas_cargas", f"A {p.pieza} le llegan más de {CARGAS_MAX} fuerzas: no se pueden enseñar.")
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
        "campos": [tension, {"id": "desplazamiento", "nombre": "Desplazamiento", "unidad": "mm", "componentes": 3,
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
        return f"Tensiones en {p.pieza}"
    return f"Tensiones en {p.pieza} · OJO: {_n(aviso[0])} MPa {aviso[1]}, {_veces(aviso[2])} el máximo del resto"


def _veces(x: float) -> str:
    return f"×{_n(x, 2)}" if math.isfinite(x) else "muy por encima de"


def _supuestos(p: Planteo, material: dict, poisson: float) -> list:
    impresa = "La impresa no lo es"
    if p.plastico is not None:
        impresa = f"La impresa lleva el {round(100 * p.plastico)} % de ese plástico"
    if p.seccion is not None and p.seccion["sigma_maciza_mpa"] > 0:
        veces = p.seccion["sigma_mpa"] / p.seccion["sigma_maciza_mpa"]
        impresa += f": en su sección peor la tensión sube ×{_n(veces)} (cuenta de «Aguanta»)"
    else:
        impresa += ": la tensión sube, sin calcular cuánto"
    return [f"Maciza e igual en todas direcciones, de {p.material} con E {_num(material['young_xy_mpa'])} MPa "
            f"({material['fuente'].split(':')[0]}) y ν {_num(poisson)}. {impresa}.",
            f"Pesa {_n(float(np.linalg.norm(p.peso)))} N, repartidos en todo su volumen; deformaciones pequeñas y lineales."]


def _no_cubre(p: Planteo, material: dict) -> list:
    return ["No dice si aguanta: eso lo contesta «Aguanta», que mira también los tornillos y el aplastamiento.",
            f"Las capas: entre ellas el {p.material} cede antes (E {_num(material['young_z_mpa'])} MPa y no "
            f"{_num(material['young_xy_mpa'])}) y se rompe con menos.",
            "Golpes, vibración, cansancio y calor.",
            "Los demás casos de «Aguanta»: aquí solo está el peor." if not p.sin_mirar else
            "Los demás casos. Este es el peor de los que «Aguanta» ha calculado, pero ha dejado cosas de esta pieza sin "
            "calcular: puede haber uno peor."]


def _comprobacion(p: Planteo, f: Final) -> dict:
    def miles(n: int) -> str:
        return f"{n:,}".replace(",", " ")
    a, b = len(f.gruesa.modelo.volumenes), len(f.fina.modelo.volumenes)
    texto = (f"Dos mallas, de {miles(a)} y {miles(b)} tetraedros: la tensión máxima cambia un {_n(f.cambio_pct, 2)} % y lo "
             f"que se mueve, un {_n(f.cambio_movimiento_pct, 2)} %")
    texto += "." if f.converge else f". Más del {_num(CONVERGE_PCT)} %: NO converge, los números no son de fiar."
    texto += (f" Los apoyos hacen {_n(np.linalg.norm(f.fina.fuerza))} N y {_n(np.linalg.norm(f.fina.momento) / 1000)} N·m, "
              "iguales y contrarios a las cargas.")
    return {"texto": texto, "error_pct": _v(f.cambio_pct, 2)}


def _numeros(p: Planteo, f: Final) -> list:
    r, (menor, mayor) = f.fina, margenes(p)
    aparte = "tornillos y cargas" if r.esquina is None else "tornillos, cargas y esquinas vivas"
    donde = f"a más de {_n(menor, 2)} mm de {aparte}"
    if _n(menor, 2) != _n(mayor, 2):
        donde += f" (hasta {_n(mayor, 2)} mm, según el sitio)"
    aviso, out = lo_apartado(r), []
    if aviso is not None:
        out.append({"nombre": f"OJO: lo más cargado está {aviso[1]}", "valor": _v(aviso[0]), "unidad": "MPa",
                    "nota": f"{_veces(aviso[2])} la tensión máxima del resto. Ese número cambia con la malla, pero la pieza trabaja "
                            "ahí: no te quedes con el de abajo"})
    out += [{"nombre": "Tensión máxima" if aviso is None else "Tensión máxima del resto", "valor": _v(r.maximo),
             "unidad": "MPa", "nota": donde + ("" if f.converge else "; NO converge")},
            {"nombre": "Pico junto a tornillos y cargas", "valor": _v(r.pico), "unidad": "MPa",
             "nota": "no es de fiar: se toman rígidos y ahí la tensión sube con cada malla"}]
    if r.esquina is not None:
        cambia = f" (aquí, un {_n(f.cambio_esquina_pct, 2)} %)" if f.cambio_esquina_pct is not None else ""
        out.append({"nombre": "Pico en esquinas vivas", "valor": _v(r.esquina), "unidad": "MPa",
                    "nota": f"sin redondeo no hay un número fijo: cambia con la malla{cambia}"})
    out.append({"nombre": "Se mueve como mucho", "valor": _v(r.movimiento), "unidad": "mm",
                "nota": "maciza; la impresa, más" + ("" if f.converge else "; NO converge")})
    out += _de_aguanta(p, f.seccion)
    # La ventana solo dibuja fuerzas, y aparta entera la simulación que traiga otra cosa en `cargas` (§9.9).
    out += [{"nombre": "Par aplicado (sin flecha)", "valor": _v(float(np.linalg.norm(c.vector))), "unidad": c.unidad,
             "nota": c.texto.split(": ", 1)[1]} for c in p.flechas if c.tipo == "par"]
    return out


def _de_aguanta(p: Planteo, aqui: dict | None) -> list:
    """Los dos números de la sección peor de `aguanta`. El suyo cuenta lo que sube la tensión junto a un cambio de forma
    (D-170); el de `aqui`, la misma fórmula de viga con las fuerzas del corte de la malla, no: se dice cuánto y por qué."""
    s = p.seccion
    if s is None:
        return []
    nota = f"por su fórmula{s['sube']}; aquí no se compara: es justo donde entra la carga"
    if aqui is not None:
        rama = aqui["ramas"][0]
        nota = (f"por su fórmula{s['sube']}; aquí, la viga con las fuerzas de ese corte, {_n(rama['sigma_formula_mpa'])}, y en "
                f"su punto peor, de von Mises, {_n(rama['von_mises_max_mpa'])}")
    de_quien = "; no es el de la pieza: queda algo sin calcular" if p.sin_mirar else ""
    return [{"nombre": "Sección peor de «Aguanta», maciza", "valor": _v(s["sigma_maciza_mpa"]), "unidad": "MPa",
             "nota": nota},
            {"nombre": "Esa sección, impresa", "valor": _v(s["sigma_mpa"]), "unidad": "MPa",
             "nota": f"la que usa «Aguanta», coeficiente {_n(s['coeficiente'])}{de_quien}"}]
