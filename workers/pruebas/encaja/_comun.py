"""Lo común de las pruebas de encaja.

- Sólidos hechos en la prueba con CadQuery (cajas, cajas con agujeros, discos) y escritos a STEP; ninguno entra en el
  repo. Cada pieza se dibuja en coordenadas del conjunto y se lleva a su sistema propio (el de impresión, z = 0 abajo)
  restando su `colocacion`: así las cotas de la prueba se leen en un solo sistema.
- Conjuntos y fichas sintéticos con la forma real: validados contra contracts/conjunto.schema.json y
  contracts/ficha.schema.json antes de usarlos (salvo los que una prueba rompe a propósito).
- La petición del trabajador montada como la monta el núcleo y el recibo validado contra contracts/ (lo de
  se_imprime/_comun, con la declaración de encaja).
- La rodilla mínima: el conjunto de contracts/ejemplos/conjunto_rodilla.json con la ficha del XL330 de datasheets/, y un
  muslo (placa con sus cuatro agujeros y el paso del plato) y una tibia (disco sobre el plato y brazo) hechos aquí.

Sin cadquery estas pruebas no se saltan, fallan: está en workers/pyproject.toml."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import cadquery as cq
from jsonschema import Draft202012Validator

from se_imprime import _comun as SC

from talos_trabajadores.encaja import encaja

RAIZ = SC.RAIZ
CONTRATOS = SC.CONTRATOS
DECLARACION = json.loads((CONTRATOS / "ordenes" / "encaja.json").read_text(encoding="utf-8"))
CASOS = json.loads((CONTRATOS / "casos" / "encaja.json").read_text(encoding="utf-8"))["casos"]
VERSION = DECLARACION["version"]
DECLARADOS = {c["codigo"]: c for c in DECLARACION["codigos"]}
SALIDA = {"pasa": 0, "a_mirar": 0, "falla": 1, "no_evaluable": 2, "rechazado": 2}       # docs/arquitectura.md §4
ESQUEMA_CONJUNTO = json.loads((CONTRATOS / "conjunto.schema.json").read_text(encoding="utf-8"))
ESQUEMA_FICHA = json.loads((CONTRATOS / "ficha.schema.json").read_text(encoding="utf-8"))
EJEMPLO = json.loads((CONTRATOS / "ejemplos" / "conjunto_rodilla.json").read_text(encoding="utf-8"))
FICHA_XL330_RUTA = "fichas/xl330-m288-t.json"
FICHA_XL330 = json.loads((RAIZ / "datasheets" / Path(FICHA_XL330_RUTA).name).read_text(encoding="utf-8"))


def errores_de_esquema(objeto: dict, esquema: dict) -> list:
    return [f"{'/'.join(map(str, e.absolute_path)) or '(raíz)'}: {e.message}"
            for e in Draft202012Validator(esquema).iter_errors(objeto)]


# ------------------------------------------------------------------------------------------------------------------
# Sólidos (en coordenadas del conjunto)
# ------------------------------------------------------------------------------------------------------------------
def caja(x0, y0, z0, x1, y1, z1) -> cq.Workplane:
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def cilindro(x, y, z0, z1, radio) -> cq.Workplane:
    return cq.Workplane("XY").circle(radio).extrude(z1 - z0).translate((x, y, z0))


def con_agujeros(solido: cq.Workplane, puntos, diametro: float) -> cq.Workplane:
    """El sólido con un agujero pasante vertical de `diametro` en cada (x, y)."""
    for x, y in puntos:
        solido = solido.cut(cilindro(x, y, -1000, 1000, diametro / 2))
    return solido


def a_su_sistema(solido: cq.Workplane, posicion) -> cq.Shape:
    """El sólido dibujado en el conjunto, llevado a su sistema propio: menos la posición de su `colocacion`."""
    return solido.translate(tuple(-p for p in posicion)).val()


def step(forma: cq.Shape, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(forma, str(destino), exportType="STEP")
    return destino


def stl(forma, destino: Path, tolerancia: float = 0.01, angular: float = 0.1) -> Path:
    """Una pieza en STL (encaja con mallas): `forma` son los bytes del fichero, una malla (vértices, caras) o un sólido
    de CadQuery, del que se escribe la malla de OCCT con `tolerancia` y `angular` (de serie, las de medir: la «fina»
    de F2a)."""
    from OCP.BRepTools import BRepTools

    from malla import _comun as MC

    destino.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(forma, (bytes, bytearray)):
        destino.write_bytes(bytes(forma))
    elif isinstance(forma, tuple):
        destino.write_bytes(MC.stl_binario(*forma))
    else:
        BRepTools.Clean_s(forma.wrapped)
        forma.exportStl(str(destino), tolerance=tolerancia, angularTolerance=angular, ascii=False)
    return destino


# ------------------------------------------------------------------------------------------------------------------
# Conjuntos y fichas sintéticos
# ------------------------------------------------------------------------------------------------------------------
def pieza(ident: str, posicion=(0, 0, 0), solido: str | None = None) -> dict:
    return {"id": ident, "solido": solido or f"piezas/{ident}.step", "colocacion": {"posicion_mm": list(posicion)}}


def tornillo(ident: str, une: list, designacion: str, posicion, eje=(0, 0, -1), *, fijacion: str | None = None,
             rosca_en: str = "tuerca") -> dict:
    u = {"id": ident, "tipo": "tornillo", "une": list(une),
         "tornillo": {"designacion": designacion, "cabeza": "alomada", "rosca_en": rosca_en},
         "posicion_mm": list(posicion), "eje": list(eje)}
    if fijacion:
        u["fijacion"] = fijacion
    return u


def conjunto(piezas: list, **resto) -> dict:
    return {"formato": "talos-conjunto/1", "nombre": "prueba", "piezas": piezas, **resto}


def ficha_bloque(caja_min=(-5, -5, -10), caja_max=(5, 5, 0), fijaciones=(), estado: str = "medido") -> dict:
    """Una ficha `pasivo` de un bloque, con las fijaciones dadas y todos sus datos en `estado`."""
    nota = {"nota": "medido con calibre en la prueba"} if estado in ("medido", "supuesto") else {}
    fuente = {"fuente": "hoja"} if estado == "fuente" else {}

    def dato(valor):
        return {"valor": valor, "estado": estado, **fuente, **nota}
    x, y, z = (b - a for a, b in zip(caja_min, caja_max))
    return {"formato": "talos-ficha/1", "nombre": "bloque", "fabricante": "prueba", "tipo": "pasivo",
            "fuentes": [{"id": "hoja", "titulo": "Hoja de la prueba", "url": "https://example.com/hoja",
                         "leida": "2026-11-29"}],
            "masa_g": dato(10), "caja_mm": {"x": dato(x), "y": dato(y), "z": dato(z)},
            "formas": [{"tipo": "caja", "parte": "cuerpo", "min": list(caja_min), "max": list(caja_max),
                        "estado": estado, **fuente, **nota}],
            "fijaciones": [{"id": f["id"], "en": f.get("en", "cuerpo"), "posicion_mm": dato(list(f["posicion"])),
                            "eje": list(f.get("eje", (0, 0, -1))),
                            "rosca": {"tipo": f.get("tipo", "metrica"), "designacion": dato("M2"),
                                      "profundidad_util_mm": dato(f["profundidad"]),
                                      **({"tramo_libre_mm": dato(f["tramo_libre"])} if "tramo_libre" in f else {}),
                                      **({"diametro_agujero_mm": dato(f["diametro"])} if "diametro" in f else {})},
                            "par_apriete_nm": dato(0.2)} for f in fijaciones]}


def dos_piezas(**cambios) -> tuple:
    """(conjunto, sólidos) de dos placas de 20 × 20 × 3 apiladas (abajo en z = 0 a 3, arriba de 3 a 6), con un agujero
    de Ø2,4 en el centro y un M2x8 con tuerca que las atraviesa (6 mm de placas y 1,6 de tuerca supuesta: le sobran 0,4;
    hasta C3-A era un M2x6, que no dejaba sitio a la tuerca); montaje: la de arriba baja 10 mm y el tornillo baja
    10 mm. Holgura «placas» de 0 mm entre las dos. Pasa limpio. `cambios` sustituye claves del conjunto."""
    placa = con_agujeros(caja(-10, -10, 0, 10, 10, 3), [(0, 0)], AGUJERO)
    c = conjunto([pieza("abajo"), pieza("arriba", (0, 0, 3))], base="abajo",
                 uniones=[tornillo("t1", ["arriba", "abajo"], "M2x8", (0, 0, 6))],
                 holguras=[{"nombre": "placas", "entre": ["arriba", "abajo"], "minimo_mm": 0, "origen": "propuesta"}],
                 montaje=[{"paso": "placa_de_arriba", "mueve": ["arriba"], "direccion": [0, 0, -1], "recorrido_mm": 10},
                          {"paso": "tornillo", "mueve": ["t1"], "direccion": [0, 0, -1], "recorrido_mm": 10}])
    c.update(cambios)
    return c, {"piezas/abajo.step": placa.val(), "piezas/arriba.step": placa.val()}


# ------------------------------------------------------------------------------------------------------------------
# La rodilla mínima (el ejemplo del contrato con la ficha del XL330)
# ------------------------------------------------------------------------------------------------------------------
MUSLO = (-10, -50, 3.5, 10, 10, 6.0)              # placa del muslo, en el conjunto: z = 3,5 a 6,0 (ejemplo)
AGUJEROS_MUSLO = ((8, 7.5), (-8, 7.5), (-8, -22.5), (8, -22.5))       # las fijaciones frente_1..4 de la ficha
AGUJEROS_PLATO = ((6, 0), (0, 6), (-6, 0), (0, -6))                    # plato_1..4
PASO_PLATO = 17.0                                 # Ø del paso del plato (Ø16) en el muslo: 0,5 mm de holgura radial
AGUJERO = 2.4                                     # Ø de paso de un M2
DISCO_TIBIA = 8.5                                 # radio del disco de la tibia sobre el plato, z = 6,5 a 9,5
BRAZO_TIBIA = (-4, 0, 8.0, 4, 45, 9.5)            # el brazo, por encima de las cabezas del muslo (z ≤ 7,6)


def muslo(agujeros=AGUJEROS_MUSLO, caja_muslo=MUSLO, extra=None) -> cq.Workplane:
    s = con_agujeros(caja(*caja_muslo), agujeros, AGUJERO).cut(cilindro(0, 0, -1000, 1000, PASO_PLATO / 2))
    return s.union(extra) if extra is not None else s


def tibia(extra=None, disco=(6.5, 9.5)) -> cq.Workplane:
    s = cilindro(0, 0, disco[0], disco[1], DISCO_TIBIA).union(caja(*BRAZO_TIBIA))
    if extra is not None:
        s = s.union(extra)
    return con_agujeros(s, AGUJEROS_PLATO, AGUJERO)


def rodilla(plato: str = "M2x5") -> dict:
    """El conjunto del ejemplo con los tornillos del plato en `plato` (el ejemplo lleva M2x6, que entra justo los
    3 mm de agujero que da el plano)."""
    c = copy.deepcopy(EJEMPLO)
    for u in c["uniones"]:
        if u["id"].startswith("tibia_plato"):
            u["tornillo"]["designacion"] = plato
    return c


def posicion_de(c: dict, ident: str):
    return next(p for p in c["piezas"] if p["id"] == ident)["colocacion"]["posicion_mm"]


def probeta(guion: str, carpeta: Path) -> dict:
    """El JSON de `<python> <guion> --salida <carpeta>` (la probeta de un caso, por su orden, como el corredor de
    casos del núcleo): el mismo camino que medir/_comun.probeta."""
    return SC._orden(SC.RAIZ / guion, carpeta)


# ------------------------------------------------------------------------------------------------------------------
# La operación sobre una carpeta, con el recibo validado
# ------------------------------------------------------------------------------------------------------------------
def montar(lanzar: Path, base: Path, entradas: list, parametros: dict | None = None,
           umbrales: dict | None = None) -> dict:
    return SC.montar(lanzar, base, entradas, parametros, umbrales, orden="encaja", version=VERSION)


def errores_de_contrato(recibo: dict, trabajo: dict, salida: Path) -> list:
    return SC.errores_de_contrato(recibo, trabajo, salida, DECLARACION)


class ConCarpeta(SC.ConCarpeta):
    """t/lanzar (lo que da quien lanza), t/<nombre>/entradas (la carpeta base de copias) y t/<nombre>/salida."""

    def escribir(self, c: dict, solidos: dict, fichas: dict | None = None, *, validar: bool = True,
                 nombre_conjunto: str = "conjunto.json") -> list:
        """Escribe en t/lanzar el conjunto, los STEP de `solidos` ({ruta: forma de CadQuery en su sistema}; con ruta
        `.stl`, la pieza en STL: `stl`) y las fichas ({ruta: dict}); → las entradas [(papel, ruta)]. Con `validar`, el
        conjunto y las fichas tienen que cumplir su esquema."""
        fichas = fichas or {}
        if validar:
            self.assertEqual([], errores_de_esquema(c, ESQUEMA_CONJUNTO))
            for ruta, f in fichas.items():
                self.assertEqual([], errores_de_esquema(f, ESQUEMA_FICHA), ruta)
        destino = self.lanzar / nombre_conjunto
        destino.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
        for ruta, forma in solidos.items():
            (stl if ruta.lower().endswith(".stl") else step)(forma, self.lanzar / ruta)
        for ruta, f in fichas.items():
            (self.lanzar / ruta).parent.mkdir(parents=True, exist_ok=True)
            (self.lanzar / ruta).write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
        return [("conjunto", nombre_conjunto), *(("solido", r) for r in solidos), *(("ficha", r) for r in fichas)]

    def correr(self, entradas: list, parametros: dict | None = None, umbrales: dict | None = None, *,
               nombre: str = "trabajo", lanzar: Path | None = None) -> tuple:
        """(recibo, trabajo, salida) de encaja sobre las entradas de `lanzar` (por defecto t/lanzar); el recibo ya
        validado contra el contrato, con las etapas de la primera a la última."""
        base, salida = self.t / nombre / "entradas", self.t / nombre / "salida"
        base.mkdir(parents=True)
        trabajo = montar(lanzar or self.lanzar, base, entradas, parametros, umbrales)
        etapas = []
        rec = encaja(trabajo, base, salida, progreso=lambda e, de, texto: etapas.append((e, de)))
        self.assertEqual([], errores_de_contrato(rec, trabajo, salida), json.dumps(rec, ensure_ascii=False)[:3000])
        self.assertEqual(etapas[0][0], 1)
        self.assertEqual(etapas[-1][0], etapas[-1][1])
        self.assertEqual(SALIDA[rec["veredicto"]], SALIDA[DECLARADOS[rec["codigo"]]["veredicto"]])
        return rec, trabajo, salida

    def encaja(self, c: dict, solidos: dict, fichas: dict | None = None, parametros: dict | None = None, *,
               validar: bool = True, nombre: str = "trabajo") -> dict:
        """El recibo de encaja con el conjunto `c`, sus sólidos y sus fichas escritos en t/lanzar."""
        entradas = self.escribir(c, solidos, fichas, validar=validar)
        return self.correr(entradas, parametros, nombre=nombre)[0]

    def rodilla(self, c: dict | None = None, *, muslo_=None, tibia_=None, fichas: dict | None = None,
                parametros: dict | None = None, validar: bool = True, nombre: str = "trabajo") -> dict:
        """El recibo de la rodilla mínima: el conjunto `c` (de serie, `rodilla()`), con el muslo y la tibia dados (de
        serie, los de este módulo) y la ficha del XL330."""
        c = c or rodilla()
        m = muslo_ if muslo_ is not None else muslo()
        t = tibia_ if tibia_ is not None else tibia()
        solidos = {"piezas/muslo.step": a_su_sistema(m, posicion_de(c, "muslo")),
                   "piezas/tibia.step": a_su_sistema(t, posicion_de(c, "tibia"))}
        return self.encaja(c, solidos, fichas if fichas is not None else {FICHA_XL330_RUTA: FICHA_XL330}, parametros,
                           validar=validar, nombre=nombre)
