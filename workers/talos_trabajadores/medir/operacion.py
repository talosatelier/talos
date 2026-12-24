"""La operación «medir»: lo que recibe el trabajador (`talos-job/1`) → su recibo (`talos-receipt/1` sin
`job_id`, `contexto` ni `entradas`, que pone el núcleo). No escribe fuera de `salida`: la malla que saca va a
output/mesh/ (en el recibo, `output/mesh/…`: relativa a context.detail_path). Ninguna ruta del equipo en el
recibo.

Orden de las comprobaciones (la primera que para, para; los rechazos no concurren):
1. Forma de la petición (peticion.leer): PeticionMal, sin recibo (también `mesh_tolerance_mm` con una pieza en STL:
   su malla es ella misma). Sin cadquery instalado: SinCadquery, sin recibo (solo con un STEP).
2. `solido` que no es un STEP (extensión .step o .stp, sin distinguir mayúsculas, y cabecera ISO-10303-21) ni un STL
   (extensión .stl): unsupported_format. Un STL que se lee como tal con extensión de STEP: unreadable_solid, diciéndolo
   (revisión F2b-R, M4; como un STEP con extensión de STL).
3. STEP que OCCT no lee o cortado, o STL que no se lee (comun/malla.leer_stl): unreadable_solid.
4. Más de un sólido: several_solids. Ninguno (solo caras o cáscaras), uno con bordes libres, no válido o sin volumen:
   solid_not_closed. En un STL (comun/malla.poliedro): abierto, con aristas en más de dos triángulos, orientación
   cruzada, triángulos degenerados o normales hacia dentro → solid_not_closed; dos cuerpos → several_solids.
5. Con `malla`: un STL de este sólido (caja, volumen y vértices dentro de la tolerancia, solido.comparar_malla); si no,
   mesh_of_another_solid. Sin ella, se saca una (binaria, mismos bytes en cada pasada) en output/mesh/. Con una pieza en
   STL la malla es la propia pieza (no se saca otra) y una `malla` que no es el mismo fichero (su huella) →
   mesh_of_another_solid.
6. Con `impresion`: un recibo `talos-receipt/1` de se_imprime, tal como lo publica el núcleo (con `entradas`), con el
   laminado terminado, los gramos de la pieza que cuadran con el total (`grams_match` no falso) y la densidad de un
   solo filamento (desde se_imprime 0.4.1); si no, invalid_print_receipt (también si laminó varias piezas).
7. La pieza del recibo: sin `malla`, tiene que ser este mismo STEP (su huella, la de `solido`: lo laminó se_imprime
   desde él); si es otro fichero, print_receipt_without_mesh. Con `malla`, tiene que tener la huella de la malla; si no,
   print_receipt_of_another_mesh. Con una pieza en STL, la huella de ese STL; si no, print_receipt_of_another_mesh.
8. Gramos de la pieza > volumen × densidad × (1 + recibo.TOLERANCIA_MACIZO): inconsistent_mass, sin masa.
9. Masa = gramos de la pieza del laminado (sin soporte ni borde): medido. Sin `impresion`: measured_without_mass."""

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
MALLA = "mesh"                    # subcarpeta de `salida`
CABECERA_STEP = b"ISO-10303-21"
EXTENSIONES_STEP = (".step", ".stp")
EXTENSION_STL = ".stl"
HUELLA = re.compile(r"^[0-9a-f]{64}$")
SIN_LAMINAR = {"value_g": None, "origin": "not_sliced", "support_g": None, "brim_g": None,
               "print_receipt_sha256": None}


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
    estado = {"count": None, "med": None, "mesh": None, "mass": None, "stl": es_stl,
              "roots": sorted({str(r) for c in (Path(carpeta_base), salida) for r in (c, c.resolve())}, key=len,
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
                estado["count"] = S.contar(forma)
                solido = S.un_solido(forma)
                estado["med"] = S.medidas(solido)
                avisa(3, ETAPAS, "the mesh")
                _malla(S, solido, pet, salida, estado)
            masa, densidad = _masa(pet, estado["mesh"], es_stl)
            if densidad is not None:
                macizo = estado["med"]["volume_mm3"] / 1000 * densidad
                if masa["value_g"] > macizo * (1 + recibo.TOLERANCIA_MACIZO):
                    raise Parada("inconsistent_mass", grams=_num(masa["value_g"]), solid_grams=_num(macizo))
            estado["mass"] = masa
        except Parada as p:
            avisa(4, ETAPAS, "writing the receipt")
            return _recibo(trabajo, pet, p.codigo, {"file": "STL" if es_stl else "STEP", **p.valores}, estado)
        avisa(4, ETAPAS, "writing the receipt")
        med, masa = estado["med"], estado["mass"]
        if masa["value_g"] is None:
            return _recibo(trabajo, pet, "measured_without_mass", {"volume": _num(med["volume_mm3"])}, estado)
        return _recibo(trabajo, pet, "measured", {"volume": _num(med["volume_mm3"]), "mass": _num(masa["value_g"]),
                                                "center": "(" + "; ".join(_num(x) for x in med["center_mm"]) + ")"},
                       estado)
    except KeyboardInterrupt:
        for f in (salida / MALLA).glob(".*.tmp"):
            f.unlink(missing_ok=True)
        raise


def es_malla(ruta: str) -> bool:
    """¿La pieza llega como malla? Por la extensión (.stl, sin distinguir mayúsculas)."""
    return Path(ruta).suffix.lower() == EXTENSION_STL


def _medir_malla(pet, estado: dict):
    """La pieza en STL: leerla, comprobar que es un sólido y medir el poliedro (comun/mesh, sin OCCT). La malla con
    huella es el propio fichero; una `malla` dada tiene que ser ese mismo fichero."""
    from ..comun import malla as M

    P = M.leer(pet.solido.camino)
    estado["count"] = {"solids": 1, "faces": P.triangulos, "closed": True, "geometry": "mesh",
                        "triangles": P.triangulos, "format": P.formato, "shells": P.cascaras}
    estado["med"] = M.medidas(P)
    if pet.malla is not None and pet.malla.sha256 != pet.solido.sha256:
        raise Parada("mesh_of_another_solid", reason="with a part given as an STL, the mesh is the part "
                                                    f"({pet.solido.ruta}) and {pet.malla.ruta} is another file "
                                                    "(another fingerprint)")
    estado["mesh"] = {"path": pet.solido.ruta, "sha256": pet.solido.sha256, "triangles": P.triangulos,
                       "tolerance_mm": None, "generated": False, "closed": True, "check": None,
                       "is_the_part": True}


def _formato(e):
    with open(e.camino, "rb") as f:
        cabeza = f.read(64).lstrip(b"\xef\xbb\xbf \t\r\n")
    if Path(e.ruta).suffix.lower() not in EXTENSIONES_STEP:
        raise Parada("unsupported_format", path=e.ruta)
    if not cabeza.startswith(CABECERA_STEP):
        from ..comun import malla as M

        try:
            M.leer_stl(e.camino)
        except Parada:
            raise Parada("unsupported_format", path=e.ruta) from None
        raise Parada("unreadable_solid", reason="it is an STL with a STEP extension")


def _malla(S, solido, pet, salida: Path, estado: dict):
    """La malla dada, comparada con el sólido, o la que se saca en output/mesh/; en estado["mesh"]."""
    tol = recibo.TOLERANCIA_MALLA if pet.tolerancia is None else pet.tolerancia
    if pet.malla is not None:
        estado["mesh"] = m = {"path": pet.malla.ruta, "sha256": pet.malla.sha256, "triangles": None,
                               "tolerance_mm": tol, "generated": False, "closed": None, "check": None}
        malla = S.leer_stl(pet.malla.camino, pet.malla.ruta)
        m.update(S.resumen_malla(malla))
        m["check"] = S.comparar_malla(solido, estado["med"], malla, tol, recibo.MUESTRA_VERTICES)
        return
    destino = salida / MALLA / f"{Path(pet.solido.ruta).stem}.stl"
    S.exportar_stl(solido, destino, tol, recibo.ANGULAR_MALLA)
    estado["mesh"] = {"path": f"{SALIDA}/{MALLA}/{destino.name}", "sha256": sha256(destino)[0], "tolerance_mm": tol,
                       "generated": True, **S.resumen_malla(S.leer_stl(destino, destino.name))}


def _numero(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) <= sys.float_info.max   # math.isfinite fails with a huge int


def _masa(pet, malla: dict, es_stl: bool = False) -> tuple:
    """(la masa del recibo de impresión, la densidad de su filamento en g/cm³), o (la de sin laminar, None) si no
    hay. La pieza del recibo: sin `malla`, este mismo STEP; con ella, esa malla; con una pieza en STL, ese STL."""
    if pet.impresion is None:
        return dict(SIN_LAMINAR), None

    def invalida(motivo):
        return Parada("invalid_print_receipt", reason=motivo)
    try:
        r = json.loads(pet.impresion.camino.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise invalida(f"{pet.impresion.ruta} cannot be read as JSON ({type(e).__name__})") from e
    if not isinstance(r, dict):
        raise invalida(f"{pet.impresion.ruta} is not a JSON object")
    if r.get("format") != "talos-receipt/1":
        raise invalida(f"it is not a talos-receipt/1 receipt (format “{r.get('format')!s:.40}”)")
    if r.get("command") != "prints":
        raise invalida(f"it is a receipt of the command “{r.get('command')!s:.40}”, not of prints")
    lam = r["data"].get("slicing") if isinstance(r.get("data"), dict) else None
    if not isinstance(lam, dict) or "error" in lam:
        por_que = f" ({lam.get('error')}: {str(lam.get('reason'))[:200]})" if isinstance(lam, dict) else ""
        raise invalida(f"its slicing did not finish{por_que}")
    gramos = lam.get("part_g")
    if not _numero(gramos) or gramos <= 0:
        raise invalida("its slicing result does not have the grams of the part (part_g)")
    otros = {k: lam.get(k) for k in ("support_g", "brim_g")}
    if any(v is not None and (not _numero(v) or v < 0) for v in otros.values()):
        raise invalida("the support or brim grams in its slicing result are not numbers ≥ 0")
    if lam.get("grams_match") is False:
        raise invalida("the grams of its pieces (part, support, brim, purge…) do not add up to the total weight the "
                       "slicer gives (grams_match is false), so there is no way to know how many belong to the "
                       "part: run prints again on this part and, if it happens again, look at the G-code of "
                       "that slicing")
    densidad = lam.get("filament_density_g_cm3")
    if densidad is None:
        raise invalida("its slicing result does not have the filament density (filament_density_g_cm3), which is "
                       "needed to check whether the grams fit in the fully solid part: run prints again on this "
                       "part with a project whose G-code gives filament_density (prints receipts older than "
                       "0.4.1 do not have it)")
    if isinstance(densidad, list):
        valores = [_num(x) for x in densidad[:10]]
        raise invalida(f"it was sliced with a project of {len(densidad)} filaments (densities "
                       f"{', '.join(valores[:-1])} and {valores[-1]} g/cm³) and there is no way to know which one "
                       "made the part: slice with a project of a single filament")
    if not _numero(densidad) or densidad <= 0:
        raise invalida("the filament density in its slicing result is not a number > 0")
    entradas = r.get("inputs")
    if not isinstance(entradas, list):
        raise invalida("it has no inputs: it is not the receipt that the core publishes")
    piezas = [e for e in entradas if isinstance(e, dict) and e.get("role") == "part"]
    if not piezas:
        raise invalida("it sliced no part (no input with role part)")
    if len(piezas) > 1:
        raise invalida(f"it sliced {len(piezas)} parts ({', '.join(str(e.get('path'))[:80] for e in piezas)}) and "
                       "the grams of just one cannot be told apart in the slicing result")
    huella = piezas[0].get("sha256")
    if not isinstance(huella, str) or not HUELLA.match(huella):
        raise invalida("its part has no sha256 fingerprint")
    if es_stl:
        if huella != pet.solido.sha256:
            raise Parada("print_receipt_of_another_mesh", fingerprint=huella)
    elif pet.malla is None and huella != pet.solido.sha256:
        raise Parada("print_receipt_without_mesh")
    elif pet.malla is not None and huella != malla["sha256"]:
        raise Parada("print_receipt_of_another_mesh", fingerprint=huella)
    return {"value_g": gramos, "origin": "slicing", **otros, "print_receipt_sha256": pet.impresion.sha256}, densidad


def _sin_rutas(texto: str, raices: list) -> str:
    """El texto con las carpetas base y de salida quitadas (D-020)."""
    for r in raices:
        texto = texto.replace(r + "/", "").replace(r, ".")
    return texto


def _recibo(trabajo: dict, pet, codigo: str, valores: dict, estado: dict) -> dict:
    veredicto, _, que = CODIGOS[codigo]
    med, malla = estado["med"] or {}, estado["mesh"]
    con_masa = pet.impresion is not None and codigo in ("measured", "inconsistent_mass")
    limpios = {k: (_sin_rutas(v, estado["roots"]) if isinstance(v, str) else v) for k, v in valores.items()}
    datos = {"solid": estado["count"], "volume_mm3": med.get("volume_mm3"), "box_mm": med.get("box_mm"),
             "center_mm": med.get("center_mm"), "inertia_per_mass_mm2": med.get("inertia_per_mass_mm2"), "mass": estado["mass"],
             "mesh": malla}
    return {"format": "talos-receipt/1", "command": trabajo["command"], "command_version": trabajo["command_version"],
            "verdict": veredicto, "code": codigo, "message": mensaje(codigo, limpios),
            **({"what_would_work": que} if que else {}), "complete": veredicto in ("passes", "to_review"),
            "tools": recibo.herramientas(recibo.BIBLIOTECAS_MALLA if estado["stl"] else None),
            "thresholds": (recibo.umbrales_malla(con_masa) if estado["stl"] else
                         recibo.umbrales(pet.tolerancia, None if malla is None else malla["generated"],
                                         med.get("area_mm2"), con_masa)),
            "scope": recibo.alcance(pet.solido.ruta, malla, pet.impresion and pet.impresion.ruta, codigo,
                                      estado["count"] is not None, estado["stl"]),
            "data": datos}
