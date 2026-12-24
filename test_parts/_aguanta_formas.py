"""Piezas en las que manda un agujero, un escalón o una esquina (encargo C12), en el sitio de la tibia de la rodilla
sana de `_aguanta.py`: una placa en el plato del servo, tumbada y maciza, con un peso en la punta. Cada una deja lo mismo
que las demás probetas de aguanta. Las cuentas de libro van en workers/pruebas/aguanta/test_formas.py.

- `brazos_estrechos` y `lengueta`: las dos piezas de la revisión de G1 a las que `aguanta` 0.3.0 daba más de 1.
- `placa_con_agujero`, `escalon` y `voladizo_con_agujero`: casos con solución de libro.
- `marco`: dos lados torcidos entre los que no se sabe repartir la carga.
- Las de la revisión de C12 (encargo C13), todas con un número equivocado en 0.4.0: `brazo_de_lado` (una carga fuera de la
  recta entre las dos más lejanas), `ranura_atravesada` y `agujero_al_borde`, `ranura_de_un_lado` (paredes a plomo o
  inclinadas), `ojo` (la carga en el centro de un agujero), `hombro_de_un_lado` (girada) y `barra_lisa`."""

from __future__ import annotations

import math

if __package__:
    from . import _aguanta as PA
    from . import _rodilla as R
    from . import _solido as S
else:
    import _aguanta as PA
    import _rodilla as R
    import _solido as S

Z0 = 6.5                                       # la cara del plato (z del conjunto, mm)
PLATO = ((6, 0), (0, 6), (-6, 0), (0, -6))     # sus cuatro tornillos M2
PASO_D = 2.4


def _disco(radio: float, grueso: float, x: float = 0.0, y: float = 0.0):
    cq = S._cq()
    return cq.Solid.makeCylinder(radio, grueso, cq.Vector(x, y, Z0), cq.Vector(0, 0, 1))


def _placa(ancho: float, largo: float, grueso: float, desde: float = 0.0):
    return S.caja(-ancho / 2, desde, Z0, ancho / 2, desde + largo, Z0 + grueso)


def _con_plato(forma, grueso: float):
    """La forma con el disco de Ø18 del plato y sus cuatro agujeros."""
    forma = forma.fuse(_disco(9.0, grueso))
    for x, y in PLATO:
        forma = forma.cut(_disco(PASO_D / 2, 60.0, x, y))
    return forma.clean()


def _conjunto(masa_g: float, pie: tuple, gravedad: tuple, grueso: float, *, quieta: bool = False,
              tornillo: str | None = None, mas: tuple = ()) -> dict:
    """El conjunto de la rodilla sana sin rueda loca: la pieza solo se apoya en el plato. `quieta`: la junta no gira, y la
    gravedad es la misma en todos los casos. `mas`: otras cargas, ((masa_g, posición), …)."""
    c = PA.conjunto_sano()
    c["connections"] = [u for u in c["connections"] if not u["id"].startswith("apoyo_")]
    c["assembly_steps"] = [p for p in c["assembly_steps"] if not any(x.startswith("apoyo_") for x in p["moves"])]
    c["gravity"] = list(gravedad)
    if quieta:
        c["joints"][0]["limits_deg"] = [-0.01, 0.01]
    c["payloads"] = [{"id": "pie", "mass_g": masa_g, "on": "tibia", "position_mm": list(pie)}]
    c["payloads"] += [{"id": f"lado{i}", "mass_g": m, "on": "tibia", "position_mm": list(p)} for i, (m, p) in enumerate(mas)]
    for u in c["connections"]:
        if u["id"].startswith("plato_"):
            u["position_mm"][2] = Z0 + grueso
            if tornillo:
                u["screw"]["designation"] = tornillo
    return c


def _ficheros(forma, c: dict, *, de_pie: bool = False) -> tuple:
    b = forma.BoundingBox()
    tumbada = {"position_mm": [round(b.center.x, 6), round(b.center.y, 6), round(b.zmin, 6)]}
    if de_pie:
        tumbada = {"position_mm": [0, b.ymax, 0], "rotation": {"axis": [1, 0, 0], "degrees": 90}}
    return PA.ficheros(PA.SANA, c, colocaciones={"tibia": tumbada}, tibia=forma,
                       ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}})


def brazos_estrechos(ancho: float = 10.6) -> tuple:
    """La rodilla sana con los brazos de la tibia de 10,6 mm en vez de 12."""
    r = R.replace(PA.SANA, barra_ancho=ancho)
    return PA.ficheros(r, PA.conjunto_sano(r), colocaciones={"tibia": PA.TUMBADA},
                       ajustes={R.TIBIA: {**PA.AJUSTES, **PA.MACIZA}})


def lengueta(grueso: float = 2.0, ancho: float = 18.0, hasta: float = 16.0, lado: float = 30.0,
             masa_g: float = 1000.0) -> tuple:
    """Una lengüeta de 18 × 2 mm que sale del plato, con un cubo de 30 mm y 1 kg en la punta: flexa a lo fino, entre los
    agujeros de los tornillos."""
    forma = _placa(ancho, hasta, grueso).fuse(_placa(lado, lado, lado, hasta))
    return _ficheros(_con_plato(forma, grueso),
                     _conjunto(masa_g, (0, hasta + lado / 2, Z0 + lado / 2), (0, 0, -1), grueso, tornillo="M2x5"))


def placa_con_agujero(ancho: float = 20.0, grueso: float = 3.0, d: float = 8.0, en: float = 44.0, pie: float = 76.0,
                      masa_g: float = 9000.0) -> tuple:
    """Una placa de 20 × 3 mm con un agujero de Ø8 de la que tiran 9 kg a lo largo."""
    forma = _placa(ancho, 80.0, grueso).cut(_disco(d / 2, 60.0, 0, en))
    return _ficheros(_con_plato(forma, grueso),
                     _conjunto(masa_g, (0, pie, Z0 + grueso / 2), (0, 1, 0), grueso, quieta=True))


def escalon(ancho: float = 20.0, fino: float = 12.0, radio: float = 2.0, grueso: float = 3.0, en: float = 36.0,
            pie: float = 76.0) -> tuple:
    """Una placa que pasa de 20 a 12 mm de ancho con un redondeo de 2 mm a cada lado, con el par del servo."""
    cq = S._cq()
    forma = _placa(ancho, en, grueso).fuse(_placa(fino, pie + 6 - en, grueso, en)).clean()
    rincones = [e for e in forma.Edges() if abs(e.Center().y - en) < 1e-6 and abs(abs(e.Center().x) - fino / 2) < 1e-6
                and abs(e.tangentAt(0).dot(cq.Vector(0, 0, 1))) > 0.99]
    return _ficheros(_con_plato(forma.fillet(radio, rincones), grueso),
                     _conjunto(100.0, (0, pie, Z0 + grueso / 2), (0, 1, 0), grueso, quieta=True))


def voladizo_con_agujero(ancho: float = 20.0, grueso: float = 4.0, d: float = 6.0, en: float = 15.0, pie: float = 60.0,
                         masa_g: float = 215.0) -> tuple:
    """Un brazo de 20 × 4 mm en voladizo con un agujero de Ø6 en el arranque y 215 g en la punta."""
    forma = _placa(ancho, 64.0, grueso).cut(_disco(d / 2, 60.0, 0, en))
    return _ficheros(_con_plato(forma, grueso),
                     _conjunto(masa_g, (0, pie, Z0 + grueso / 2), (0, 0, -1), grueso, quieta=True))


def marco(grueso: float = 5.0, lado: float = 4.0, abre: float = 16.0, masa_g: float = 1000.0, *, alto: float | None = None,
          de_pie: bool = False) -> tuple:
    """Un hueco de lados torcidos: dos lados de 4 mm que se abren a 45° y se vuelven a juntar. Cada uno flexa por su
    cuenta, y con secciones de viga no se sabe cuánto. Con `alto`, un losange más largo que ancho."""
    cq = S._cq()
    alto = abre if alto is None else alto
    largo = (abre ** 2 + alto ** 2) ** 0.5
    m = 12.0 + alto + lado

    def losange(a, h):
        pts = [cq.Vector(0, m - h, Z0), cq.Vector(a, m, Z0), cq.Vector(0, m + h, Z0), cq.Vector(-a, m, Z0)]
        cara = cq.Face.makeFromWires(cq.Wire.makePolygon([*pts, pts[0]]))
        return cq.Solid.extrudeLinear(cara, cq.Vector(0, 0, grueso))
    forma = losange(abre + lado * largo / alto, alto + lado * largo / abre).cut(losange(abre, alto)).fuse(
        _placa(12.0, m - alto - 0.5, grueso)).fuse(_placa(12.0, 20.0, grueso, m + alto + 0.5))
    return _ficheros(_con_plato(forma, grueso),
                     _conjunto(masa_g, (0, m + alto + 16, Z0 + grueso / 2), (0, 1, 0), grueso, quieta=True), de_pie=de_pie)


# ---------------------------------------------------------------------------------------------------------------------
# Las de la revisión de C12 (encargo C13)
# ---------------------------------------------------------------------------------------------------------------------
def brazo_de_lado(hasta: float = 24.0, alto: float = 4.0, masa_g: float = 1000.0) -> tuple:
    """Una barra de 20 × 3 mm con 10 g en la punta y, a la mitad, un brazo de 4 × 3 mm que sobresale 14 mm con 1 kg: lo que
    se rompe es el brazo, que no está en la recta entre el plato y la punta."""
    forma = S.caja(-10, -9, Z0, 10, 80, Z0 + 3).fuse(S.caja(9, 40 - alto / 2, Z0, hasta, 40 + alto / 2, Z0 + 3)).clean()
    return _ficheros(_con_plato(forma, 3.0), _conjunto(10.0, (0, 76, Z0 + 1.5), (0, 1, 0), 3.0, quieta=True,
                                                       mas=((masa_g, (hasta - 2, 40, Z0 + 1.5)),)))


def ranura_atravesada(entre: float = 8.0, d: float = 5.0, ancho: float = 26.0, masa_g: float = 8900.0) -> tuple:
    """Una placa de 26 × 3 mm de la que tiran 8,9 kg, con una ranura de ajuste atravesada: Ø5 y 8 mm entre centros."""
    hueco = S.caja(-entre / 2, 45 - d / 2, Z0 - 5, entre / 2, 45 + d / 2, Z0 + 10)
    for x in (-entre / 2, entre / 2):
        hueco = hueco.fuse(_disco(d / 2, 60.0, x, 45).translate(S._cq().Vector(0, 0, -20)))
    forma = _placa(ancho, 90.0, 3.0).cut(hueco.clean())
    return _ficheros(_con_plato(forma, 3.0), _conjunto(masa_g, (0, 86, Z0 + 1.5), (0, 1, 0), 3.0, quieta=True))


def agujero_al_borde(queda: float = 0.8, d: float = 6.0, ancho: float = 40.0, masa_g: float = 9000.0) -> tuple:
    """Una placa de 40 × 3 mm de la que tiran 9 kg, con un agujero de Ø6 a 0,8 mm del borde."""
    forma = _placa(ancho, 90.0, 3.0).cut(_disco(d / 2, 60.0, ancho / 2 - queda - d / 2, 48.0))
    return _ficheros(_con_plato(forma, 3.0), _conjunto(masa_g, (0, 86, Z0 + 1.5), (0, 1, 0), 3.0, quieta=True))


def ranura_de_un_lado(inclina: float = 0.0, queda: float = 14.0) -> tuple:
    """Una placa de 24 × 2 mm con una ranura de 6 mm de boca en un lado, que deja 14 mm; con las paredes a plomo o en cola de
    milano (grados). La esquina viva del fondo es la misma."""
    cq, w = S._cq(), 12.0
    fondo = queda - w
    e = (w - fondo) * math.tan(math.radians(inclina))
    pts = [cq.Vector(x, y, Z0) for x, y in ((w + 1, 41), (w, 41), (fondo, 41 - e), (fondo, 47 + e), (w, 47), (w + 1, 47))]
    ranura = cq.Solid.extrudeLinear(cq.Face.makeFromWires(cq.Wire.makePolygon([*pts, pts[0]])), cq.Vector(0, 0, 2))
    forma = S.caja(-w, -9, Z0, w, 84, Z0 + 2).cut(ranura).clean()
    return _ficheros(_con_plato(forma, 2.0), _conjunto(50.0, (0, 80, Z0 + 2), (0, 1, 0), 2.0, quieta=True))


def ojo(d: float = 5.0, masa_g: float = 150.0, alto: float = 3.0) -> tuple:
    """Una barra de 12 × 3 mm con un ojo de Ø5 en la punta del que cuelgan 150 g de lado: la carga, declarada en el centro
    del agujero, a `alto` mm del plato."""
    forma = S.caja(-6, -9, Z0, 6, 57, Z0 + 3)
    if d:
        forma = forma.cut(_disco(d / 2, 60.0, 0, 47.0))
    return _ficheros(_con_plato(forma, 3.0), _conjunto(masa_g, (0, 47, Z0 + alto), (1, 0, 0), 3.0, quieta=True))


def hombro_de_un_lado(vueltas: int = 0, espejo: bool = False, masa_g: float = 3700.0) -> tuple:
    """Un hombro de un solo lado con 3,7 kg a lo largo: la misma pieza y la misma carga, giradas cuartos de vuelta
    alrededor del eje del plato, o reflejadas."""
    cq = S._cq()
    forma = _con_plato(S.caja(-9, 0, Z0, 25, 24, Z0 + 3).fuse(S.caja(-7, 23, Z0, 7, 80, Z0 + 3)), 3.0)
    forma = (forma.mirror("YZ") if espejo else forma).rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 90 * vueltas)
    x, y = ((0, 1), (-1, 0), (0, -1), (1, 0))[vueltas % 4]
    return _ficheros(forma, _conjunto(masa_g, (78 * x, 78 * y, Z0 + 1.5), (x, y, 0), 3.0, quieta=True))


def barra_lisa(grueso: float = 6.0, masa_g: float = 12000.0) -> tuple:
    """Una barra de 18 × 6 mm de la que tiran 12 kg con el punto de carga a media pared: el tramo va 2,6° inclinado."""
    forma = S.caja(-9, 0, Z0, 9, 70, Z0 + grueso)
    return _ficheros(_con_plato(forma, grueso), _conjunto(masa_g, (0, 66, Z0 + grueso / 2), (0, 1, 0), grueso, quieta=True))
