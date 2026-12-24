"""La operación «medir»: lo que recibe el trabajador (`talos-trabajo/1`) → su recibo (`talos-recibo/1` sin
`id_trabajo`, `contexto` ni `entradas`, que pone el núcleo). No escribe fuera de `salida`: la malla que saca va a
salida/malla/ (en el recibo, `salida/malla/…`: relativa a contexto.ruta_detalle). Ninguna ruta del equipo en el
recibo.

Orden de las comprobaciones (la primera que para, para; los rechazos no concurren):
1. Forma de la petición (peticion.leer): PeticionMal, sin recibo (también `tolerancia_malla_mm` con una pieza en STL:
   su malla es ella misma). Sin cadquery instalado: SinCadquery, sin recibo (solo con un STEP).
2. `solido` que no es un STEP (extensión .step o .stp, sin distinguir mayúsculas, y cabecera ISO-10303-21) ni un STL
   (extensión .stl): formato_no_admitido. Un STL que se lee como tal con extensión de STEP: solido_ilegible, diciéndolo
   (revisión F2b-R, M4; como un STEP con extensión de STL).
3. STEP que OCCT no lee o cortado, o STL que no se lee (comun/malla.leer_stl): solido_ilegible.
4. Más de un sólido: varios_solidos. Ninguno (solo caras o cáscaras), uno con bordes libres, no válido o sin volumen:
   solido_no_cerrado. En un STL (comun/malla.poliedro): abierto, con aristas en más de dos triángulos, orientación
   cruzada, triángulos degenerados o normales hacia dentro → solido_no_cerrado; dos cuerpos → varios_solidos.
5. Con `malla`: un STL de este sólido (caja, volumen y vértices dentro de la tolerancia, solido.comparar_malla); si no,
   malla_de_otro_solido. Sin ella, se saca una (binaria, mismos bytes en cada pasada) en salida/malla/. Con una pieza en
   STL la malla es la propia pieza (no se saca otra) y una `malla` que no es el mismo fichero (su huella) →
   malla_de_otro_solido.
6. Con `impresion`: un recibo `talos-recibo/1` de se_imprime, tal como lo publica el núcleo (con `entradas`), con el
   laminado terminado, los gramos de la pieza que cuadran con el total (`gramos_cuadran` no falso) y la densidad de un
   solo filamento (desde se_imprime 0.4.1); si no, impresion_invalida (también si laminó varias piezas).
7. La pieza del recibo: sin `malla`, tiene que ser este mismo STEP (su huella, la de `solido`: lo laminó se_imprime
   desde él); si es otro fichero, impresion_sin_malla. Con `malla`, tiene que tener la huella de la malla; si no,
   impresion_de_otra_malla. Con una pieza en STL, la huella de ese STL; si no, impresion_de_otra_malla.
8. Gramos de la pieza > volumen × densidad × (1 + recibo.TOLERANCIA_MACIZO): masa_incoherente, sin masa.
9. Masa = gramos de la pieza del laminado (sin soporte ni borde): medido. Sin `impresion`: medido_sin_masa."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from ..comun.peticion import SALIDA, sha256
from ..puerta.comun import _fmt as _num
from . import peticion, recibo
from .codigos import CODIGOS, Parada, mensaje

ETAPAS = 4
MALLA = "malla"                    # subcarpeta de `salida`
CABECERA_STEP = b"ISO-10303-21"
EXTENSIONES_STEP = (".step", ".stp")
EXTENSION_STL = ".stl"
HUELLA = re.compile(r"^[0-9a-f]{64}$")
SIN_LAMINAR = {"valor_g": None, "origen": "sin_laminar", "gramos_soporte": None, "gramos_borde": None,
               "impresion_sha256": None}


class SinCadquery(RuntimeError):
    """cadquery (o OCP) no está instalado: fallo de instalación, sin recibo."""


def _solido():
    try:
        from ..comun import solido
    except ImportError as e:
        raise SinCadquery(f"cadquery is missing ({e.name or e}): it is in workers/pyproject.toml and "
                          "workers/probar.sh sets up the environment") from e
    return solido


def medir(trabajo: dict, carpeta_base: Path, salida: Path, *, progreso=None) -> dict:
    """Valida la petición, lee y mide el sólido, compara o saca la malla, toma la masa del recibo de impresión y
    devuelve el recibo. `progreso(etapa, de, texto)`: una llamada por etapa (validar, leer y medir el sólido, la malla,
    el recibo). PeticionMal, SinCadquery y KeyboardInterrupt salen sin recibo (con KeyboardInterrupt, sin nada a medias
    en `salida`)."""
    avisa = progreso or (lambda etapa, de, texto: None)
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    avisa(1, ETAPAS, "checking the request")
    pet = peticion.leer(trabajo, Path(carpeta_base))
    es_stl = es_malla(pet.solido.ruta)
    S = None if es_stl else _solido()
    estado = {"contar": None, "med": None, "malla": None, "masa": None, "stl": es_stl,
              "raices": sorted({str(r) for c in (Path(carpeta_base), salida) for r in (c, c.resolve())}, key=len,
                               reverse=True)}
    try:
        try:
            if es_stl:
                avisa(2, ETAPAS, "reading and measuring the solid")
                _medir_malla(pet, estado)
                avisa(3, ETAPAS, "the mesh")
            else:
                _formato(pet.solido)
                avisa(2, ETAPAS, "reading and measuring the solid")
                forma = S.leer_step(pet.solido.camino)
                estado["contar"] = S.contar(forma)
                solido = S.un_solido(forma)
                estado["med"] = S.medidas(solido)
                avisa(3, ETAPAS, "the mesh")
                _malla(S, solido, pet, salida, estado)
            masa, densidad = _masa(pet, estado["malla"], es_stl)
            if densidad is not None:
                macizo = estado["med"]["volumen_mm3"] / 1000 * densidad
                if masa["valor_g"] > macizo * (1 + recibo.TOLERANCIA_MACIZO):
                    raise Parada("masa_incoherente", gramos=_num(masa["valor_g"]), macizo=_num(macizo))
            estado["masa"] = masa
        except Parada as p:
            avisa(4, ETAPAS, "writing the receipt")
            return _recibo(trabajo, pet, p.codigo, {"fichero": "STL" if es_stl else "STEP", **p.valores}, estado)
        avisa(4, ETAPAS, "writing the receipt")
        med, masa = estado["med"], estado["masa"]
        if masa["valor_g"] is None:
            return _recibo(trabajo, pet, "medido_sin_masa", {"volumen": _num(med["volumen_mm3"])}, estado)
        return _recibo(trabajo, pet, "medido", {"volumen": _num(med["volumen_mm3"]), "masa": _num(masa["valor_g"]),
                                                "centro": "(" + "; ".join(_num(x) for x in med["centro_mm"]) + ")"},
                       estado)
    except KeyboardInterrupt:
        for f in (salida / MALLA).glob(".*.tmp"):
            f.unlink(missing_ok=True)
        raise


def es_malla(ruta: str) -> bool:
    """¿La pieza llega como malla? Por la extensión (.stl, sin distinguir mayúsculas)."""
    return Path(ruta).suffix.lower() == EXTENSION_STL


def _medir_malla(pet, estado: dict):
    """La pieza en STL: leerla, comprobar que es un sólido y medir el poliedro (comun/malla, sin OCCT). La malla con
    huella es el propio fichero; una `malla` dada tiene que ser ese mismo fichero."""
    from ..comun import malla as M

    P = M.leer(pet.solido.camino)
    estado["contar"] = {"solidos": 1, "caras": P.triangulos, "cerrado": True, "geometria": "malla",
                        "triangulos": P.triangulos, "formato": P.formato, "cascaras": P.cascaras}
    estado["med"] = M.medidas(P)
    if pet.malla is not None and pet.malla.sha256 != pet.solido.sha256:
        raise Parada("malla_de_otro_solido", motivo="with a part given as an STL, the mesh is the part "
                                                    f"({pet.solido.ruta}) and {pet.malla.ruta} is another file "
                                                    "(another fingerprint)")
    estado["malla"] = {"ruta": pet.solido.ruta, "sha256": pet.solido.sha256, "triangulos": P.triangulos,
                       "tolerancia_mm": None, "generada": False, "cerrada": True, "comprobacion": None,
                       "es_la_pieza": True}


def _formato(e):
    with open(e.camino, "rb") as f:
        cabeza = f.read(64).lstrip(b"\xef\xbb\xbf \t\r\n")
    if Path(e.ruta).suffix.lower() not in EXTENSIONES_STEP:
        raise Parada("formato_no_admitido", ruta=e.ruta)
    if not cabeza.startswith(CABECERA_STEP):
        from ..comun import malla as M

        try:
            M.leer_stl(e.camino)
        except Parada:
            raise Parada("formato_no_admitido", ruta=e.ruta) from None
        raise Parada("solido_ilegible", motivo="it is an STL with a STEP extension")


def _malla(S, solido, pet, salida: Path, estado: dict):
    """La malla dada, comparada con el sólido, o la que se saca en salida/malla/; en estado["malla"]."""
    tol = recibo.TOLERANCIA_MALLA if pet.tolerancia is None else pet.tolerancia
    if pet.malla is not None:
        estado["malla"] = m = {"ruta": pet.malla.ruta, "sha256": pet.malla.sha256, "triangulos": None,
                               "tolerancia_mm": tol, "generada": False, "cerrada": None, "comprobacion": None}
        malla = S.leer_stl(pet.malla.camino, pet.malla.ruta)
        m.update(S.resumen_malla(malla))
        m["comprobacion"] = S.comparar_malla(solido, estado["med"], malla, tol, recibo.MUESTRA_VERTICES)
        return
    destino = salida / MALLA / f"{Path(pet.solido.ruta).stem}.stl"
    S.exportar_stl(solido, destino, tol, recibo.ANGULAR_MALLA)
    estado["malla"] = {"ruta": f"{SALIDA}/{MALLA}/{destino.name}", "sha256": sha256(destino)[0], "tolerancia_mm": tol,
                       "generada": True, **S.resumen_malla(S.leer_stl(destino, destino.name))}


def _numero(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) <= sys.float_info.max   # math.isfinite fails with a huge int


def _masa(pet, malla: dict, es_stl: bool = False) -> tuple:
    """(la masa del recibo de impresión, la densidad de su filamento en g/cm³), o (la de sin laminar, None) si no
    hay. La pieza del recibo: sin `malla`, este mismo STEP; con ella, esa malla; con una pieza en STL, ese STL."""
    if pet.impresion is None:
        return dict(SIN_LAMINAR), None

    def invalida(motivo):
        return Parada("impresion_invalida", motivo=motivo)
    try:
        r = json.loads(pet.impresion.camino.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise invalida(f"{pet.impresion.ruta} cannot be read as JSON ({type(e).__name__})") from e
    if not isinstance(r, dict):
        raise invalida(f"{pet.impresion.ruta} is not a JSON object")
    if r.get("formato") != "talos-recibo/1":
        raise invalida(f"it is not a talos-recibo/1 receipt (formato “{r.get('formato')!s:.40}”)")
    if r.get("orden") != "se_imprime":
        raise invalida(f"it is a receipt of the command “{r.get('orden')!s:.40}”, not of se_imprime")
    lam = r["datos"].get("laminado") if isinstance(r.get("datos"), dict) else None
    if not isinstance(lam, dict) or "error" in lam:
        por_que = f" ({lam.get('error')}: {str(lam.get('motivo'))[:200]})" if isinstance(lam, dict) else ""
        raise invalida(f"its slicing did not finish{por_que}")
    gramos = lam.get("gramos_pieza")
    if not _numero(gramos) or gramos <= 0:
        raise invalida("its slicing result does not have the grams of the part (gramos_pieza)")
    otros = {k: lam.get(k) for k in ("gramos_soporte", "gramos_borde")}
    if any(v is not None and (not _numero(v) or v < 0) for v in otros.values()):
        raise invalida("the support or brim grams in its slicing result are not numbers ≥ 0")
    if lam.get("gramos_cuadran") is False:
        raise invalida("the grams of its pieces (part, support, brim, purge…) do not add up to the total weight the "
                       "slicer gives (gramos_cuadran is false), so there is no way to know how many belong to the "
                       "part: run se_imprime again on this part and, if it happens again, look at the G-code of "
                       "that slicing")
    densidad = lam.get("filamento_densidad_g_cm3")
    if densidad is None:
        raise invalida("its slicing result does not have the filament density (filamento_densidad_g_cm3), which is "
                       "needed to check whether the grams fit in the fully solid part: run se_imprime again on this "
                       "part with a project whose G-code gives filament_density (se_imprime receipts older than "
                       "0.4.1 do not have it)")
    if isinstance(densidad, list):
        valores = [_num(x) for x in densidad[:10]]
        raise invalida(f"it was sliced with a project of {len(densidad)} filaments (densities "
                       f"{', '.join(valores[:-1])} and {valores[-1]} g/cm³) and there is no way to know which one "
                       "made the part: slice with a project of a single filament")
    if not _numero(densidad) or densidad <= 0:
        raise invalida("the filament density in its slicing result is not a number > 0")
    entradas = r.get("entradas")
    if not isinstance(entradas, list):
        raise invalida("it has no entradas: it is not the receipt that the core publishes")
    piezas = [e for e in entradas if isinstance(e, dict) and e.get("papel") == "pieza"]
    if not piezas:
        raise invalida("it sliced no part (no input with papel pieza)")
    if len(piezas) > 1:
        raise invalida(f"it sliced {len(piezas)} parts ({', '.join(str(e.get('ruta'))[:80] for e in piezas)}) and "
                       "the grams of just one cannot be told apart in the slicing result")
    huella = piezas[0].get("sha256")
    if not isinstance(huella, str) or not HUELLA.match(huella):
        raise invalida("its part has no sha256 fingerprint")
    if es_stl:
        if huella != pet.solido.sha256:
            raise Parada("impresion_de_otra_malla", huella=huella)
    elif pet.malla is None and huella != pet.solido.sha256:
        raise Parada("impresion_sin_malla")
    elif pet.malla is not None and huella != malla["sha256"]:
        raise Parada("impresion_de_otra_malla", huella=huella)
    return {"valor_g": gramos, "origen": "laminado", **otros, "impresion_sha256": pet.impresion.sha256}, densidad


def _sin_rutas(texto: str, raices: list) -> str:
    """El texto con las carpetas base y de salida quitadas (D-020)."""
    for r in raices:
        texto = texto.replace(r + "/", "").replace(r, ".")
    return texto


def _recibo(trabajo: dict, pet, codigo: str, valores: dict, estado: dict) -> dict:
    veredicto, _, que = CODIGOS[codigo]
    med, malla = estado["med"] or {}, estado["malla"]
    con_masa = pet.impresion is not None and codigo in ("medido", "masa_incoherente")
    limpios = {k: (_sin_rutas(v, estado["raices"]) if isinstance(v, str) else v) for k, v in valores.items()}
    datos = {"solido": estado["contar"], "volumen_mm3": med.get("volumen_mm3"), "caja_mm": med.get("caja_mm"),
             "centro_mm": med.get("centro_mm"), "giro2_mm2": med.get("giro2_mm2"), "masa": estado["masa"],
             "malla": malla}
    return {"formato": "talos-recibo/1", "orden": trabajo["orden"], "version_orden": trabajo["version_orden"],
            "veredicto": veredicto, "codigo": codigo, "mensaje": mensaje(codigo, limpios),
            **({"que_si_funcionaria": que} if que else {}), "completo": veredicto in ("pasa", "a_mirar"),
            "herramientas": recibo.herramientas(recibo.BIBLIOTECAS_MALLA if estado["stl"] else None),
            "umbrales": (recibo.umbrales_malla(con_masa) if estado["stl"] else
                         recibo.umbrales(pet.tolerancia, None if malla is None else malla["generada"],
                                         med.get("area_mm2"), con_masa)),
            "alcance": recibo.alcance(pet.solido.ruta, malla, pet.impresion and pet.impresion.ruta, codigo,
                                      estado["contar"] is not None, estado["stl"]),
            "datos": datos}
