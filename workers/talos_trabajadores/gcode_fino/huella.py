"""Huella de lo que se ha mirado, en tres partes con su hash cada una: geometría del CAD con su orientación en la
cama, reglas de proceso.json y ajustes de laminado. Aislada a propósito: otro bloque la sustituirá por una huella
canónica de B-rep; quien la use solo debe llamar a huella(mallas, reglas, ajustes).

- Geometría: por malla EN LA CAMA, menos su esquina mínima en X e Y (trasladar en la cama no la cambia; girar sí),
  vértices cuantizados a CUANTO mm, cada triángulo girado para empezar por su vértice menor (se conserva la
  orientación), triángulos ordenados; así no depende del orden de escritura del STL. Varias partes: huellas de cada
  una, ordenadas por nombre (copias iguales incluidas), y hash del conjunto.
- Proceso: hash de las reglas de proceso.json en forma canónica, solo los campos que deciden (proceso, regla,
  parametro, valor, unidad, referencia y, si una opción de la orden la sobrescribió en mm, sobrescrita_mm); origen y
  estado son documentación y no la cambian.
- Ajustes: todos los ajustes del bloque de configuración del G-code (los que usó el laminador), los de objeto, parte
  y placa de Metadata/model_settings.config, el perfil de alturas de capa si lo hay y la versión del laminador; menos
  los volátiles de EXCLUIDOS_* (nombres de perfil, de fichero e identificadores)."""
from __future__ import annotations

import hashlib
import json
import re

import numpy as np

CUANTO = 1e-3          # mm: rejilla de los vértices (el STL guarda float32: ≈ 1e-5 mm a 200 mm)
CAMPOS_PROCESO = ("proceso", "regla", "parametro", "valor", "unidad", "referencia", "sobrescrita_mm")
# cabecera del G-code: nombres de perfil o de fichero (cambiarlos no cambia el G-code) y lo que no es un ajuste
EXCLUIDOS_CABECERA = ("print_settings_id", "filament_settings_id", "printer_settings_id", "default_print_profile",
                      "default_filament_profile", "inherits_group", "different_settings_to_system", "filename_format",
                      "_total_layer_number")
# model_settings.config: nombres, rutas, identificadores y la colocación (la orientación ya va en la geometría)
EXCLUIDOS_MODELO = ("name", "matrix", "source_file", "source_object_id", "source_volume_id", "source_offset_x",
                    "source_offset_y", "source_offset_z", "plater_id", "plater_name", "locked", "gcode_file",
                    "thumbnail_file", "thumbnail_no_light_file", "top_file", "pick_file", "pattern_bbox_file",
                    "object_id", "instance_id", "identify_id")


def huella_malla(V, F) -> str:
    q = np.round(np.asarray(V, float) / CUANTO).astype(np.int64)
    tri = q[np.asarray(F, np.int64)]                                   # (n, 3, 3)
    # vértice menor de cada triángulo (lexicográfico x, y, z) → girar sin invertir
    menor = np.zeros(len(tri), np.int64)
    for k in (1, 2):
        a, b = tri[np.arange(len(tri)), menor], tri[:, k]
        es_menor = (b[:, 0] < a[:, 0]) | ((b[:, 0] == a[:, 0]) & ((b[:, 1] < a[:, 1]) |
                                                                   ((b[:, 1] == a[:, 1]) & (b[:, 2] < a[:, 2]))))
        menor = np.where(es_menor, k, menor)
    idx = (menor[:, None] + np.arange(3)[None, :]) % 3
    tri = np.take_along_axis(tri, idx[:, :, None], axis=1).reshape(len(tri), 9)
    tri = tri[np.lexsort(tri.T[::-1])]
    return hashlib.sha256(np.ascontiguousarray(tri).tobytes()).hexdigest()


def huella_proceso(reglas: list) -> str:
    canon = sorted(({k: r.get(k) for k in CAMPOS_PROCESO} for r in reglas), key=lambda r: str(r["regla"]))
    return hashlib.sha256(json.dumps(canon, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def huella_ajustes(cab: dict, modelo: str = "", perfil_capas: str | None = None) -> str:
    canon = {"cabecera": sorted((k, v.strip()) for k, v in cab.items()
                                if k not in EXCLUIDOS_CABECERA and not k.startswith("_")),
             "laminador": cab.get("_laminador"),
             "modelo": sorted(f"{m.group(1)}={m.group(2)}" for m in
                              re.finditer(r'<metadata key="([^"]*)" value="([^"]*)"', modelo or "")
                              if m.group(1) not in EXCLUIDOS_MODELO),
             "perfil_capas": (perfil_capas or "").strip()}
    return hashlib.sha256(json.dumps(canon, ensure_ascii=False).encode()).hexdigest()


def huella(mallas: list, reglas: list, ajustes: dict | None = None) -> dict:
    """mallas: [(nombre, V, F)] en el marco de la CAMA; reglas: las de proceso.json efectivas; ajustes: {cabecera
    (dict del bloque de configuración del G-code), modelo (texto de model_settings.config), perfil_capas}.
    → {"geometria", "proceso", "ajustes": sha256, "partes": {nombre: sha256}, "ajustes_excluidos", "metodo"}."""
    pares = []
    for n, V, F in mallas:
        V = np.asarray(V, float)
        pares.append((str(n), huella_malla(V - np.r_[V[:, :2].min(0), 0.0], F)))
    pares.sort()
    geo = hashlib.sha256("|".join(f"{n}={h}" for n, h in pares).encode()).hexdigest()
    aj = ajustes or {}
    return {"geometria": geo, "proceso": huella_proceso(reglas),
            "ajustes": huella_ajustes(aj.get("cabecera") or {}, aj.get("modelo") or "", aj.get("perfil_capas")),
            "laminador": (aj.get("cabecera") or {}).get("_laminador"), "partes": dict(pares),
            "ajustes_excluidos": list(EXCLUIDOS_CABECERA) + [f"model_settings:{k}" for k in EXCLUIDOS_MODELO],
            "metodo": f"canonical mesh on the bed without its XY translation (vertices to {CUANTO} mm, triangles "
                      "rotated to their lowest vertex and sorted) + rules of proceso.json (proceso, regla, "
                      "parametro, valor, unidad, referencia) + slicing settings (G-code header, "
                      "model_settings.config, layer profile, slicer version; without the volatile ones in "
                      "ajustes_excluidos)"}
