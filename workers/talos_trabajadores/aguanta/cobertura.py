"""El único sitio que decide si todo lo que puede mandar en una pieza está mirado (D-173, encargo C13, D-183). Lo que no lo
está es una zona sin calcular, y con una zona no hay coeficiente.

Se mira:
1. Por dónde va cada carga. Cada punto de carga tiene su camino por el material hasta la sujeción (camino.py), y cada
   milímetro de ese camino tiene que estar dentro de una sección calculada que lo corte de través.
2. Cada cambio de forma que estrecha lo que lleva la carga (concentracion.Aristas) tiene que tener al lado una sección
   donde mirarlo, y su K, dentro del intervalo de su fórmula.
3. Lo que solo se sabe acotar tiene que llegar al mínimo también con la cota.

Quien calcula (ramales.py, junto.py, marco.py, detras.py) no avisa: deja hecho lo que sabe hacer, y aquí se ve lo que falta."""

from __future__ import annotations

from . import camino as CM
from . import ramales as RA
from . import secciones as SE


def de_los_caminos(ctx, t, arb, cortes: list):
    """1: lo que ningún corte mira del camino de cada carga."""
    if arb is None:
        ctx.sin_calcular(t.pieza, None, None, "it is so thin that it cannot be seen which way the load goes inside it")
        return
    for i in arb.sueltas:
        ctx.sin_calcular(t.pieza, None, None, f"it cannot be seen which way what enters through {arb.nombres[i]} goes inside the material")
    malla = arb.red.malla
    secciones = RA.Secciones([(c.punto, c.n, c.e1, c.e2, c.rama.maciza, c.fiable) for c in cortes])
    for c in arb.caminos:
        cada = max(1, int(round(RA.CADA_MM / CM.PASO_CAMINO_MM)))
        idx = sorted({*range(0, len(c.puntos), cada), len(c.puntos) - 1})
        mal = [k for k in idx if not secciones.mira(malla, arb, c.puntos[k], c.tangentes[k], c.puntos[0])]
        for grupo in _seguidos(mal, cada):
            q = c.puntos[grupo]
            s = (q - t.origen) @ t.u
            p = q[len(q) // 2]
            ctx.sin_calcular(t.pieza, float(s.min()), float(s.max()),
                             f"what enters through {c.nombre} goes that way to where the part is held (next to "
                             f"{', '.join(str(round(float(x), 1)) for x in p)} mm) and it could not be cut "
                             "straight across")


def _seguidos(indices: list, cada: int) -> list:
    out: list = []
    for k in indices:
        if out and k - out[-1][-1] <= cada:
            out[-1].append(k)
        else:
            out.append([k])
    return out


# ------------------------------------------------------------------------------------------------------------------
# 2 y 3: los cambios de forma y lo que solo se sabe acotar
# ------------------------------------------------------------------------------------------------------------------
DUDAS = {
    "upper_bound": "the material goes sideways and through several branches, and all that is known is that the stress is not above what each "
            "one would have with the whole load",
    "locks": "if what jams is not the farthest thing, the stall torque leaves through there and it does not reach the minimum; the "
             "assembly does not say what jams",
    "idler": "it is not known how hard the shaft of the idler pushes there when something jams",
    "fork": "between the arms, how the load is shared depends on how much each one gives and on what joins them",
    "frame": "the two sides of the opening bend each on its own, and all that is known is that the stress is not above what "
             "calculating them as a frame gives",
    "behind": "it has an opening right behind where it joins the rest of the part, and all that is known is that the stress at its "
              "edge is not above that of the worst place"}


def dudosas(filas: list, minimo: float) -> list:
    """[(s, por qué, coeficiente)] de las secciones donde solo se sabe que la tensión no pasa de una cota, y con la cota no
    llegan al mínimo (D-173)."""
    out = []
    for f in filas:
        if f["factor"] is None or f["sigma_mpa"] is None:
            continue
        if f["upper_bound"] or f["si"]:
            que, c = "upper_bound" if f["upper_bound"] else f["si"], f["factor"]
        elif f.get("doubt_about") and f["stress_concentration"] is None and f["factor"] >= minimo:
            que, c = f["doubt_about"], SE.coeficiente(f["sigma_mpa"] + f.get("doubt_mpa", 0.0),
                                                  f["tau_mpa"] + f.get("tau_doubt_mpa", 0.0), f["allowable"], f["allowable_tau"])
        else:
            continue
        if c < minimo:
            out.append((f["s_mm"], que, c))
    return out


def de_las_dudas(ctx, pid: str, caso, filas: list):
    """3: lo que con su cota no llega al mínimo."""
    _por_motivo(ctx, pid, caso, [(s, DUDAS[que], c) for s, que, c in dudosas(filas, ctx.coef_min)])


def de_los_cambios_de_forma(ctx, pid: str, caso, zonas: list):
    """2: [(s, motivo, coeficiente o None)] de los que no se pueden medir o se salen de lo que vale su fórmula."""
    _por_motivo(ctx, pid, caso, zonas)


def _por_motivo(ctx, pid: str, caso, zonas: list):
    for motivo in dict.fromkeys(m for _, m, _ in zonas):
        suyas = [(s, c) for s, m, c in zonas if m == motivo]
        cota = min((c for _, c in suyas if c is not None), default=None)
        ctx.sin_calcular(pid, min(s for s, _ in suyas), max(s for s, _ in suyas), motivo, case=caso.id,
                         upper_bound=None if cota is None else round(float(cota), 6) + 0.0)
