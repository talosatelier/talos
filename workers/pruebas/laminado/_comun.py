"""Lo común de las pruebas del laminado: un proyecto 3MF mínimo hecho aquí (con la forma del que escribe Bambu Studio
02.08: un objeto hecho de un componente, su malla en 3D/Objects, model_settings.config con objeto y placa), STL de
prueba, laminadores falsos (guiones de bash que imitan a Bambu Studio) y esperas por PID."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
"""
RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""
MODELO_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/Objects/object_1.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""
_NS = ('xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
       'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
       'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p"')
ITEM = '<item objectid="2" p:UUID="00000002-0000-4000-8000-000000000002" transform="1 0 0 0 1 0 0 0 1 95 95 0" printable="1"/>'
MODELO = f"""<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" {_NS}>
 <metadata name="Application">BambuStudio-02.08.02.61</metadata>
 <resources>
  <object id="2" p:UUID="00000001-0000-4000-8000-000000000001" type="model">
   <components>
    <component p:path="/3D/Objects/object_1.model" objectid="1" transform="1 0 0 0 1 0 0 0 1 5 5 5"/>
   </components>
  </object>
 </resources>
 <build>
  {{items}}
 </build>
</model>
"""
_V = [(-5, -5, -5), (-5, 5, -5), (5, 5, -5), (5, -5, -5), (-5, -5, 5), (5, -5, 5), (5, 5, 5), (-5, 5, 5)]
_T = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7), (0, 3, 5), (0, 5, 4), (3, 2, 6), (3, 6, 5), (2, 1, 7), (2, 7, 6),
      (1, 0, 4), (1, 4, 7)]
OBJETO = (f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" {_NS}>\n'
          ' <resources>\n  <object id="1" type="model">\n   <mesh>\n    <vertices>\n'
          + "".join(f'     <vertex x="{x}" y="{y}" z="{z}"/>\n' for x, y, z in _V)
          + "    </vertices>\n    <triangles>\n"
          + "".join(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>\n' for a, b, c in _T)
          + "    </triangles>\n   </mesh>\n  </object>\n </resources>\n <build/>\n</model>\n")
MODEL_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <object id="2">
    <metadata key="name" value="objeto"/>
    <metadata key="extruder" value="1"/>{objeto_meta}
    <metadata face_count="12"/>
    <part id="1" subtype="normal_part" uuid="00000000-0000-4000-8000-000000000001">
      <metadata key="name" value="objeto"/>
      <metadata key="matrix" value="1 0 0 5 0 1 0 5 0 0 1 5 0 0 0 1"/>
      <metadata key="source_file" value="objeto.stl"/>
      <mesh_stat face_count="12" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>
    </part>
  </object>
  <plate>
    <metadata key="plater_id" value="1"/>
    <metadata key="filament_map_mode" value="Auto For Flush"/>
    <model_instance>
      <metadata key="object_id" value="2"/>
      <metadata key="instance_id" value="0"/>
    </model_instance>
  </plate>
  <assemble>
  </assemble>
</config>
"""

# project_settings.config pequeño, con las formas que trae uno de verdad: textos, listas por variante de boquilla, un
# texto de varias líneas, una lista vacía y los identificadores de perfil
AJUSTES = {
    "name": "project_settings",
    "from": "project",
    "version": "02.08.02.61",
    "printable_area": ["0x0", "200x0", "200x200", "0x200"],
    "printable_height": "150",
    "bed_exclude_area": ["0x0", "18x0", "18x28", "0x28"],
    "extruder_printable_area": [],
    "layer_height": "0.2",
    "wall_loops": "2",
    "enable_support": "0",
    "sparse_infill_speed": ["270", "370"],
    "machine_start_gcode": "G28\nG1 Z5 F3000",
    "print_settings_id": "proceso de prueba",
    "printer_settings_id": "impresora de prueba",
    "filament_settings_id": ["filamento de prueba"],
    "print_extruder_variant": ["Direct Drive Standard", "Direct Drive High Flow"],
    "print_extruder_id": ["1", "1"],
}
FECHA_ZIP = (2026, 11, 28, 0, 0, 0)


def proyecto(destino: Path, ajustes: dict | None = None, quitar=(), items: int = 1, objeto_meta: str = "",
             extra: dict | None = None) -> Path:
    """Proyecto 3MF mínimo: un cubo de 10 mm en (95…105, 95…105, 0…10) de una cama de 200 × 200 × 150. Mismos bytes
    con los mismos argumentos: la fecha de cada fichero del ZIP es fija (FECHA_ZIP), no la de la hora de escribirlo."""
    datos = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": RELS,
        "3D/3dmodel.model": MODELO.replace("{items}", "\n  ".join([ITEM] * items)),
        "3D/_rels/3dmodel.model.rels": MODELO_RELS,
        "3D/Objects/object_1.model": OBJETO,
        "Metadata/project_settings.config": json.dumps(AJUSTES if ajustes is None else ajustes, indent=4) + "\n",
        "Metadata/model_settings.config": MODEL_SETTINGS.format(objeto_meta=objeto_meta),
    }
    datos.update(extra or {})
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in datos.items():
            if n not in quitar:
                info = zipfile.ZipInfo(n, FECHA_ZIP)
                info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o600 << 16
                z.writestr(info, d)
    return destino


def stl_caja(ruta: Path, x0: float, y0: float, z0: float, dx: float, dy: float, dz: float) -> Path:
    """STL binario de una caja con normales hacia fuera."""
    v = [(x0 + i * dx, y0 + j * dy, z0 + k * dz) for k in (0, 1) for j in (0, 1) for i in (0, 1)]
    caras = [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4),
             (1, 3, 7), (1, 7, 5), (3, 2, 6), (3, 6, 7), (2, 0, 4), (2, 4, 6)]
    with open(ruta, "wb") as f:
        f.write(b"\0" * 80 + struct.pack("<I", len(caras)))
        for a, b, c in caras:
            pa, pb, pc = v[a], v[b], v[c]
            u = [pb[i] - pa[i] for i in range(3)]
            w = [pc[i] - pa[i] for i in range(3)]
            n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
            ln = sum(x * x for x in n) ** 0.5
            f.write(struct.pack("<3f", *(x / ln for x in n)))
            for p in (pa, pb, pc):
                f.write(struct.pack("<3f", *p))
            f.write(b"\0\0")
    return ruta


# ------------------------------------------------------------------------------------------------------------------
# Laminadores falsos
# ------------------------------------------------------------------------------------------------------------------
ARGS = 'while [ $# -gt 0 ]; do case "$1" in --export-3mf) sal="$2"; shift 2;; *) ent="$1"; shift;; esac; done\n'

# Lo que hace el falso que «lamina»: copia el proyecto de entrada y le añade un G-code con la cabecera
# `; clave = valor` de sus ajustes (listas con «,», saltos de línea como \n) y slice_info.config. `cabecera.json`, al
# lado del guion, cambia o quita (null) claves de esa cabecera. Capas = 4 mm / layer_height.
LAMINA = r'''
import json, sys, zipfile
ent, sal, cambios = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3]))
with zipfile.ZipFile(ent) as z:
    datos = {n: z.read(n) for n in z.namelist()}
cfg = json.loads(datos["Metadata/project_settings.config"])
cab = {k: (",".join(v) if isinstance(v, list) else v.replace("\n", "\\n")) for k, v in cfg.items()}
for k, v in cambios.items():
    if v is None:
        cab.pop(k, None)
    else:
        cab[k] = v
capas = int(round(4.0 / float(cfg.get("layer_height", "0.2"))))
g = ["; HEADER_BLOCK_START", "; BambuStudio 02.08.02.61", "; model printing time: 5m 0s; total estimated time: 10m 0s",
     f"; total layer number: {capas}", "; total filament length [mm] : 500", "; total filament weight [g] : 1.50",
     "; HEADER_BLOCK_END", "", "; CONFIG_BLOCK_START"]
g += [f"; {k} = {v}" for k, v in sorted(cab.items())]
g += ["; CONFIG_BLOCK_END", "M83"]
for i in range(capas):
    g += ["; CHANGE_LAYER", f"; Z_HEIGHT: {(i + 1) * 4.0 / capas:.2f}", "; FEATURE: Outer wall", "G1 X10 Y10 E1.5"]
datos["Metadata/plate_1.gcode"] = ("\n".join(g) + "\n").encode()
datos["Metadata/slice_info.config"] = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n  <plate>\n'
    '    <metadata key="prediction" value="600"/>\n    <metadata key="weight" value="1.50"/>\n'
    '    <metadata key="support_used" value="false"/>\n  </plate>\n</config>\n').encode()
with zipfile.ZipFile(sal, "w", zipfile.ZIP_DEFLATED) as z:
    for n, d in datos.items():
        z.writestr(n, d)
'''


def falso(t: Path, cuerpo: str, nombre: str = "falso.sh") -> Path:
    """Laminador falso: apunta cada llamada en <t>/llamadas y su entorno en <t>/entornos, y hace `cuerpo` (bash;
    $sal = --export-3mf, $ent = el proyecto, el último argumento)."""
    f = t / nombre
    f.write_text("#!/bin/bash\n"
                 f'echo "$@" >> "{t}/llamadas"\n'
                 f'echo "HOME=$HOME|XDG_CONFIG_HOME=$XDG_CONFIG_HOME|XDG_CACHE_HOME=$XDG_CACHE_HOME|'
                 f'XDG_DATA_HOME=$XDG_DATA_HOME|TMPDIR=$TMPDIR|DISPLAY=${{DISPLAY-}}|'
                 f'WAYLAND_DISPLAY=${{WAYLAND_DISPLAY-}}|PWD=$PWD" >> "{t}/entornos"\n'
                 + ARGS + cuerpo + "\n")
    f.chmod(0o755)
    return f


def falso_que_lamina(t: Path, cabecera: dict | None = None, antes: str = "") -> Path:
    """Falso que deja un 3MF con G-code; deja también 1 MB en $TMPDIR/bamboo_model, como Bambu Studio."""
    (t / "lamina.py").write_text(LAMINA)
    (t / "cabecera.json").write_text(json.dumps(cabecera or {}))
    return falso(t, antes + 'mkdir -p "$TMPDIR/bamboo_model" && head -c 1048576 /dev/zero > "$TMPDIR/bamboo_model/m"\n'
                 f'exec "{sys.executable}" -I "{t}/lamina.py" "$ent" "$sal" "{t}/cabecera.json"')


def falso_que_falla(t: Path) -> Path:
    return falso(t, 'echo "[error] fallo inventado" >&2; exit 3')


def falso_sin_gcode(t: Path) -> Path:
    return falso(t, 'cp "$ent" "$sal"')                    # «exporta» el proyecto sin laminar: rc 0, sin G-code


def falso_que_tarda(t: Path) -> Path:
    """Apunta su PID y el de un hijo, ignora SIGTERM y SIGINT, y tarda 60 s."""
    return falso(t, "trap '' TERM INT\n"
                    f'echo $$ > "{t}/pid"\nsleep 60 &\necho $! > "{t}/pid_hijo"\nwait\necho vivo > "{t}/acabo"')


def llamadas(t: Path) -> list:
    f = t / "llamadas"
    return f.read_text().splitlines() if f.exists() else []


def entornos(t: Path) -> list:
    f = t / "entornos"
    return [dict(x.split("=", 1) for x in ln.split("|")) for ln in f.read_text().splitlines()] if f.exists() else []


# ------------------------------------------------------------------------------------------------------------------
# Procesos
# ------------------------------------------------------------------------------------------------------------------
def vivo(pid: int) -> bool:
    """El proceso existe y no es un zombi (un zombi ya no corre: lo recoge su padre o init)."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat[stat.rindex(")") + 2] != "Z"


def esperar(cond, segundos: float = 30.0) -> bool:
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def leer_pid(f: Path, segundos: float = 30.0) -> int:
    if not esperar(lambda: f.exists() and f.read_text().strip(), segundos):
        raise AssertionError(f"no apareció {f.name}")
    return int(f.read_text())


def entorno_sin_bambu(home: Path, extra: dict | None = None) -> dict:
    """Entorno de la orden: HOME y XDG en una carpeta vacía, sin BAMBU_* heredadas (solo las de `extra`)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("BAMBU_")}
    home.mkdir(parents=True, exist_ok=True)
    env.update({"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache"),
                "XDG_DATA_HOME": str(home / ".local" / "share")})
    env.update(extra or {})
    return env


def orden(args: list, t: Path, extra_env: dict | None = None, tiempo: float = 300, salida: Path | None = None,
          json_salida: bool = True) -> tuple:
    """(rc, stdout, stderr, resultado.json o None) de `python -m talos_trabajadores.laminado` como proceso, con HOME
    vacío en t/home y salida en t/salida."""
    salida = salida or t / "salida"
    r = subprocess.run([sys.executable, "-m", "talos_trabajadores.laminado", *map(str, args), "--salida", str(salida)]
                       + (["--json"] if json_salida else []),
                       capture_output=True, text=True, timeout=tiempo, env=entorno_sin_bambu(t / "home", extra_env),
                       cwd=str(t))
    f = salida / "resultado.json"
    return r.returncode, r.stdout, r.stderr, (json.loads(f.read_text()) if f.exists() else None)
