#!/usr/bin/env python3
"""Fabrica un proyecto 3MF «neutro» de Bambu Studio a partir de los perfiles DE SERIE del Bambu Studio instalado.

Impresora, proceso y filamento salen de los perfiles que trae el propio programa (resources/profiles/BBL dentro del
AppImage), con su herencia (`inherits`) e inclusiones (`include`) resueltas aquí, porque Bambu Studio por línea de
órdenes no las resuelve (carga solo las claves del fichero y el resto lo deja en el valor por defecto del programa).
El proyecto lo escribe el propio Bambu Studio (`--load-settings … --load-filaments … --export-3mf`, sin laminar) con un
cubo de 10 mm que fabrica este guion; después se normaliza: un objeto llamado `test_part`, sin miniaturas ni
relaciones a ficheros que no están, sin fechas ni UUID aleatorios, zip sin comprimir y con fecha fija (mismos bytes
cada vez con el mismo Bambu Studio). Las aceleraciones de máquina que la línea de órdenes rebaja «por seguridad» al
cargar perfiles (BBL/cli_config.json: A1, A1 mini, A2L) vuelven al valor del perfil de serie; al laminar el proyecto
ya no se rebajan (comprobado con A1 en 02.08.02.61).

Uso:
  python3 test_parts/proyecto_neutro.py --appimage PATH --output project.3mf
      [--printer "Bambu Lab X1 Carbon 0.4 nozzle"] [--process NAME] [--filament NAME] [--filaments N]
      [--bed NAME] [--profiles DIR] [--work-dir DIR] [--max-time S] [--keep-work-dir]
  --appimage   Bambu Studio (si no, la variable BAMBU_APPIMAGE). Se lanza con HOME, XDG_*, TMPDIR y --datadir en una
               carpeta de trabajo nueva, sin DISPLAY ni WAYLAND_DISPLAY: no lee ni escribe la configuración del usuario.
  --process    por defecto, `default_print_profile` de la impresora; --filament, su `default_filament_profile`;
               --bed (curr_bed_type), `default_bed_type` de su modelo de impresora.
  --filaments cuántas veces se carga ese filamento (por defecto 1): con 2, un proyecto de dos filamentos iguales.
  --profiles   carpeta con BBL.json y BBL/ (resources/profiles); si no, se extraen del AppImage a la de trabajo.
Salida: el 3MF y, por stdout, un JSON con versión, perfiles, cadenas de herencia, ficheros del zip y sha256.
Código: 0 = hecho; 2 = error (mensaje en stderr). Solo biblioteca estándar (Python 3.10+).
Desde Python: `generar(appimage, salida, impresora=…, proceso=…, …)` devuelve el mismo diccionario o lanza ErrorNeutro.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

NOMBRE_OBJETO = "test_part"
LADO_CUBO = 10.0
FECHA_ZIP = (1980, 1, 1, 0, 0, 0)
UUID_PARTE = "00000000-0000-4000-8000-000000000001"
TIPOS = ("machine", "process", "filament")
# claves de identidad de un perfil que no se heredan desde una plantilla de `include`
NO_DESDE_INCLUDE = {"name", "instantiation", "inherits", "from", "setting_id", "include", "type"}


class ErrorNeutro(RuntimeError):
    pass


# ----------------------------------------------------------------------------------------------------------------
# Perfiles de serie
# ----------------------------------------------------------------------------------------------------------------
def indice(perfiles: Path, tipo: str) -> dict:
    """{name: fichero} de perfiles/BBL/<type> (el nombre va dentro del JSON: no siempre es el del fichero)."""
    out = {}
    for f in sorted((perfiles / "BBL" / tipo).glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and isinstance(d.get("name"), str):
            if d["name"] in out:
                raise ErrorNeutro(f"{tipo} profile «{d['name']}» appears twice: {out[d['name']]} and {f}")
            out[d["name"]] = f
    return out


def resolver(idx: dict, tipo: str, nombre: str, cadena: list) -> dict:
    """Perfil plano: padre (`inherits`) → plantillas (`include`, sin sus claves de identidad) → claves propias."""
    if nombre not in idx:
        pide = f" (asked for by «{cadena[-1]}»)" if cadena else ""
        raise ErrorNeutro(f"there is no default {tipo} profile called «{nombre}»{pide}")
    if nombre in cadena:
        raise ErrorNeutro(f"circular inheritance in {tipo}: {' → '.join(cadena + [nombre])}")
    cadena.append(nombre)
    propio = json.loads(idx[nombre].read_text(encoding="utf-8"))
    plano = {}
    if propio.get("inherits"):
        plano.update(resolver(idx, tipo, propio["inherits"], cadena))
    for inc in propio.get("include", []):
        plano.update({k: v for k, v in resolver(idx, tipo, inc, cadena).items() if k not in NO_DESDE_INCLUDE})
    plano.update(propio)
    return plano


def aplanar(perfiles: Path, tipo: str, nombre: str) -> tuple:
    idx = indice(perfiles, tipo)
    cadena: list = []
    plano = resolver(idx, tipo, nombre, cadena)
    if plano.get("type") != tipo:
        raise ErrorNeutro(f"«{nombre}» is of type {plano.get('type')!r}, not {tipo}")
    if str(plano.get("instantiation")) != "true":
        raise ErrorNeutro(f"«{nombre}» is a base (instantiation = {plano.get('instantiation')!r}): it cannot be chosen")
    plano.pop("include", None)
    plano["inherits"] = ""          # ya resuelta: Bambu Studio por línea de órdenes no la resuelve
    return plano, cadena


def modelo_impresora(perfiles: Path, modelo: str) -> dict:
    f = perfiles / "BBL" / "machine" / f"{modelo}.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ErrorNeutro(f"cannot read the printer model «{modelo}» ({f}): {e}") from e
    if d.get("type") != "machine_model":
        raise ErrorNeutro(f"{f} is not a printer model")
    return d


def primero(v):
    return v[0] if isinstance(v, list) and v else v


def compatible(perfil: dict, impresora: str) -> bool:
    lista = perfil.get("compatible_printers") or []
    return not lista or impresora in lista


# ----------------------------------------------------------------------------------------------------------------
# Bambu Studio
# ----------------------------------------------------------------------------------------------------------------
def entorno_aislado(raiz: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    home = raiz / "home"
    for d in (home, raiz / "tmp"):
        d.mkdir(parents=True, exist_ok=True)
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"), XDG_CACHE_HOME=str(home / ".cache"),
               XDG_DATA_HOME=str(home / ".local" / "share"), TMPDIR=str(raiz / "tmp"))
    return env


GRUPO_ESPERA_S = 3.0               # lo que se deja al resto del grupo (el FUSE del AppImage) para salir y desmontar


def _grupo_vivo(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def ejecutar(orden: list, env: dict, cwd: Path, tiempo_max: int) -> tuple:
    """(código o "timeout", salida). El grupo de procesos entero muere si se agota el tiempo o llega una excepción.
    Si el principal sale solo, al resto del grupo (el proceso FUSE del AppImage, que desmonta su imagen al acabar) se
    le dejan GRUPO_ESPERA_S para salir antes de matarlo: matarlo antes deja el montaje colgado («Transport endpoint is
    not connected») dentro de la carpeta de trabajo."""
    p = subprocess.Popen(orden, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                         cwd=str(cwd), env=env, start_new_session=True)
    try:
        out, _ = p.communicate(timeout=tiempo_max)
        hasta = time.monotonic() + GRUPO_ESPERA_S
        while _grupo_vivo(p.pid) and time.monotonic() < hasta:
            time.sleep(0.05)
        return p.returncode, out or ""
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, _ = p.communicate()
        return "timeout", out or ""
    except BaseException:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        raise
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)       # hijos que sigan vivos tras salir el principal
        except ProcessLookupError:
            pass


def extraer_perfiles(appimage: Path, trabajo: Path, env: dict, tiempo_max: int) -> Path:
    dest = trabajo / "extraido"
    dest.mkdir(parents=True, exist_ok=True)
    rc, out = ejecutar([str(appimage), "--appimage-extract", "resources/profiles/BBL*"], env, dest, tiempo_max)
    perfiles = dest / "squashfs-root" / "resources" / "profiles"
    if rc != 0 or not (perfiles / "BBL.json").is_file():
        raise ErrorNeutro(f"the default profiles could not be extracted from {appimage} (code {rc}): {out[-500:]}")
    return perfiles


def version_bambu(appimage: Path, env: dict, cwd: Path) -> str:
    rc, out = ejecutar([str(appimage), "--help"], env, cwd, 120)
    m = re.search(r"BambuStudio-([\d.]+)", out)
    if rc != 0 or not m:
        raise ErrorNeutro(f"`{appimage} --help` does not say the version (code {rc})")
    return m.group(1)


# ----------------------------------------------------------------------------------------------------------------
# Probeta y normalización del 3MF
# ----------------------------------------------------------------------------------------------------------------
def escribir_cubo_stl(ruta: Path, lado: float):
    """STL binario de un cubo con esquina en el origen y normales calculadas (Bambu Studio 02.08 rechaza normales 0)."""
    v = [(x, y, z) for z in (0, lado) for y in (0, lado) for x in (0, lado)]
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


def limites_cli(perfiles: Path, modelo: str) -> dict:
    """{clave de máquina: valor «seguro»} que Bambu Studio por línea de órdenes impone al cargar `--load-settings` para
    este modelo (BBL/cli_config.json, machine_limits: cli_safe_X → machine_max_X; "0,0" = sin límite)."""
    f = perfiles / "BBL" / "cli_config.json"
    try:
        lim = json.loads(f.read_text(encoding="utf-8"))["printer"][modelo]["machine_limits"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return {k.replace("cli_safe_", "machine_max_", 1): v for k, v in lim.items() if v != "0,0"}


def normalizar(entrada: Path, salida: Path, maquina: dict | None = None, limites: dict | None = None) -> list:
    """Copia determinista del 3MF que exportó Bambu Studio. Con `limites` (limites_cli), las claves de máquina que el
    programa rebajó al valor «seguro» vuelven al valor del perfil de serie. Devuelve los cambios hechos."""
    hechos = []
    with zipfile.ZipFile(entrada) as z:
        nombres = z.namelist()
        datos = {n: z.read(n) for n in nombres}
    if any(n.lower().endswith(".png") for n in nombres):
        raise ErrorNeutro("Bambu Studio put PNG thumbnails in the project: " + ", ".join(nombres))
    if "Metadata/project_settings.config" not in datos:
        raise ErrorNeutro("the exported 3MF has no Metadata/project_settings.config")
    texto = datos["Metadata/project_settings.config"].decode("utf-8")
    cfg = json.loads(texto)
    if json.dumps(cfg, indent=4) + "\n" != texto:
        raise ErrorNeutro("project_settings.config does not have the expected format (JSON with an indent of 4)")
    vueltos = {}
    for k in sorted(limites or {}):
        if maquina is not None and k in maquina and k in cfg and cfg[k] != maquina[k]:
            vueltos[k] = {"exported": cfg[k], "profile": maquina[k]}
            cfg[k] = maquina[k]
    if vueltos:
        datos["Metadata/project_settings.config"] = (json.dumps(cfg, indent=4) + "\n").encode("utf-8")
        hechos.append("project_settings.config: machine limits that the command line lowers (cli_config.json) "
                      "put back to the default profile: " + json.dumps(vueltos, ensure_ascii=False))
    ms = datos["Metadata/model_settings.config"].decode("utf-8")
    if len(re.findall(r"<object id=", ms)) != 1:
        raise ErrorNeutro("the exported 3MF does not have exactly one object")
    ms2 = re.sub(r'(<metadata key="name" value=")[^"]*(")', rf'\g<1>{NOMBRE_OBJETO}\g<2>', ms)
    ms2 = re.sub(r'(<metadata key="source_file" value=")[^"]*(")', rf'\g<1>{NOMBRE_OBJETO}.stl\g<2>', ms2)
    ms2 = re.sub(r'(<part [^>]*uuid=")[^"]*(")', rf'\g<1>{UUID_PARTE}\g<2>', ms2)
    if ms2 != ms:
        hechos.append(f"model_settings.config: name of the object and of the part = «{NOMBRE_OBJETO}», fixed UUID "
                      "for the part")
    datos["Metadata/model_settings.config"] = ms2.encode("utf-8")
    mod = datos["3D/3dmodel.model"].decode("utf-8")
    mod2 = re.sub(r'(<metadata name="(?:CreationDate|ModificationDate)">)[^<]*(</metadata>)', r"\1\2", mod)
    if mod2 != mod:
        hechos.append("3dmodel.model: CreationDate and ModificationDate left empty")
    datos["3D/3dmodel.model"] = mod2.encode("utf-8")
    rels = datos["_rels/.rels"].decode("utf-8")
    quitadas = [t for t in re.findall(r'<Relationship Target="/([^"]+)"', rels) if t not in datos]
    rels2 = re.sub(r'[ \t]*<Relationship Target="/([^"]+)"[^>]*/>\r?\n?',
                   lambda m: "" if m.group(1) not in datos else m.group(0), rels)
    if quitadas:
        hechos.append("_rels/.rels: removed the relationships to files that are not "
                      "there: " + ", ".join(sorted(set(quitadas))))
    datos["_rels/.rels"] = rels2.encode("utf-8")
    salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = salida.with_name(f".{salida.name}.parcial")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as out:
        for n in nombres:
            zi = zipfile.ZipInfo(n, date_time=FECHA_ZIP)
            zi.compress_type = zipfile.ZIP_STORED
            zi.create_system = 0
            zi.external_attr = 0
            out.writestr(zi, datos[n])
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise ErrorNeutro("the normalised 3MF does not pass the zip integrity test")
    os.replace(tmp, salida)
    hechos.append("zip: same file order, uncompressed, date 1980-01-01, no attributes")
    return hechos


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ----------------------------------------------------------------------------------------------------------------
def generar(appimage: Path | None, salida: Path, **opciones) -> dict:
    """Lo mismo que la orden. `appimage` None = la variable BAMBU_APPIMAGE. `opciones`: las de la orden con `_` en vez
    de `-` (impresora, proceso, filamento, filamentos, placa, perfiles, trabajo, tiempo_max, conservar_trabajo)."""
    a = _parser().parse_args(["--output", str(salida)])
    for clave, valor in opciones.items():
        if clave in ("appimage", "salida") or not hasattr(a, clave):
            raise TypeError(f"unknown option: {clave}")
        setattr(a, clave, valor)
    a.appimage = str(appimage) if appimage else None
    return _generar(a)


def _generar(a) -> dict:
    if a.filamentos < 1:
        raise ErrorNeutro(f"--filaments has to be 1 or more (got {a.filamentos})")
    appimage = Path(a.appimage or os.environ.get("BAMBU_APPIMAGE") or "")
    if not str(appimage) or not appimage.is_file():
        raise ErrorNeutro("--appimage PATH (or BAMBU_APPIMAGE) with the Bambu Studio AppImage is required")
    appimage = appimage.resolve()
    salida = Path(a.salida).resolve()
    trabajo = Path(a.trabajo).resolve() if a.trabajo else Path(tempfile.mkdtemp(prefix="neutro_"))
    trabajo.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    try:
        env = entorno_aislado(trabajo)
        version = version_bambu(appimage, env, trabajo)
        perfiles = Path(a.perfiles).resolve() if a.perfiles else extraer_perfiles(appimage, trabajo, env, a.tiempo_max)
        version_perfiles = json.loads((perfiles / "BBL.json").read_text(encoding="utf-8")).get("version")
        maquina, cad_m = aplanar(perfiles, "machine", a.impresora)
        nom_proc = a.proceso or primero(maquina.get("default_print_profile"))
        nom_fil = a.filamento or primero(maquina.get("default_filament_profile"))
        if not nom_proc or not nom_fil:
            raise ErrorNeutro(f"«{a.impresora}» does not say its default process or filament: give them with "
                              "--process/--filament")
        proceso, cad_p = aplanar(perfiles, "process", nom_proc)
        filamento, cad_f = aplanar(perfiles, "filament", nom_fil)
        for nombre, p in (("process", proceso), ("filament", filamento)):
            if not compatible(p, a.impresora):
                raise ErrorNeutro(f"the {nombre} «{p['name']}» is not compatible with «{a.impresora}» "
                                  "(compatible_printers)")
        placa = a.placa or modelo_impresora(perfiles, maquina["printer_model"]).get("default_bed_type")
        if placa:
            proceso["curr_bed_type"] = placa
        dperf = trabajo / "perfiles_planos"
        dperf.mkdir(exist_ok=True)
        rutas = {}
        for tipo, plano in (("machine", maquina), ("process", proceso), ("filament", filamento)):
            rutas[tipo] = dperf / f"{tipo}.json"
            rutas[tipo].write_text(json.dumps(plano, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        stl = trabajo / f"{NOMBRE_OBJETO}.stl"
        escribir_cubo_stl(stl, LADO_CUBO)
        bruto = trabajo / "exportado_por_bambu.3mf"
        datadir = trabajo / "datadir"
        datadir.mkdir(exist_ok=True)
        orden = [str(appimage), "--datadir", str(datadir), "--debug", "2",
                 "--load-settings", f"{rutas['machine']};{rutas['process']}",
                 "--load-filaments", ";".join([str(rutas["filament"])] * a.filamentos),
                 "--orient", "0", "--arrange", "1", "--export-3mf", str(bruto), str(stl)]
        rc, texto = ejecutar(orden, env, trabajo, a.tiempo_max)
        (trabajo / "bambu.log").write_text(" ".join(orden) + "\n\n" + texto, encoding="utf-8")
        if rc != 0 or not bruto.is_file():
            ult = [ln for ln in texto.splitlines() if ln.strip()][-3:]
            raise ErrorNeutro(f"Bambu Studio did not export the project (code {rc}): " + " | ".join(ult))
        hechos = normalizar(bruto, salida, maquina, limites_cli(perfiles, maquina.get("printer_model", "")))
        b = salida.read_bytes()
        with zipfile.ZipFile(salida) as z:
            ficheros = [(i.filename, i.file_size) for i in z.infolist()]
            cfg = z.read("Metadata/project_settings.config")
        return {"ok": True, "output": str(salida), "sha256": sha256(b), "bytes": len(b),
                "sha256_project_settings": sha256(cfg), "bambu_studio": version, "perfiles_serie_version": version_perfiles,
                "profiles": {"printer": maquina["name"], "process": proceso["name"], "filament": filamento["name"],
                             "plate": placa},
                "herencia": {"printer": cad_m, "process": cad_p, "filament": cad_f},
                "object": NOMBRE_OBJETO, "files": ficheros, "normalizacion": hechos,
                "seconds": round(time.time() - t0, 2),
                "trabajo": str(trabajo) + ("" if a.conservar_trabajo else " (deleted)")}
    finally:
        if not a.conservar_trabajo:
            queda = borrar_trabajo(trabajo)
            if queda:
                print(f"proyecto_neutro: the working folder {trabajo} could not be deleted completely: {queda}",
                      file=sys.stderr)


def _montajes_bajo(raiz: Path) -> list:
    """Los puntos de montaje que hay dentro de `raiz` (de /proc/self/mountinfo), los más hondos primero."""
    raiz = os.path.realpath(raiz)
    out = []
    try:
        lineas = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for ln in lineas:
        campos = ln.split(" ")
        if len(campos) < 5:
            continue
        mp = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), campos[4])
        if mp == raiz or mp.startswith(raiz + os.sep):
            out.append(mp)
    return sorted(out, key=len, reverse=True)


def borrar_trabajo(trabajo: Path, espera_max: float = 5.0) -> str:
    """Desmonta lo que quede montado dentro de `trabajo` (el AppImage monta su imagen en trabajo/tmp/.mount_*) y la
    borra, reintentando hasta `espera_max` s. → "" si quedó borrada; si no, qué queda (para decirlo)."""
    trabajo = Path(trabajo)
    hasta = time.monotonic() + espera_max
    ultimo = ""
    while True:
        for mp in _montajes_bajo(trabajo):
            for orden in (["fusermount", "-u", "-z", mp], ["fusermount3", "-u", "-z", mp]):
                try:
                    if subprocess.run(orden, capture_output=True, timeout=5).returncode == 0:
                        break
                except (OSError, subprocess.TimeoutExpired):
                    continue
        try:
            shutil.rmtree(trabajo)
        except FileNotFoundError:
            pass
        except OSError as e:
            ultimo = f"{type(e).__name__}: {e}"
        if not trabajo.exists():
            return ""
        if time.monotonic() >= hasta:
            montajes = _montajes_bajo(trabajo)
            return ultimo + (f"; still mounted: {', '.join(montajes)}" if montajes else "")
        time.sleep(0.1)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Neutral Bambu Studio 3MF project with default profiles.")
    p.add_argument("--appimage")
    p.add_argument("--output", dest="salida", metavar="OUTPUT", required=True)
    p.add_argument("--printer", dest="impresora", metavar="PRINTER", default="Bambu Lab X1 Carbon 0.4 nozzle")
    p.add_argument("--process", dest="proceso", metavar="PROCESS")
    p.add_argument("--filament", dest="filamento", metavar="FILAMENT")
    p.add_argument("--filaments", dest="filamentos", metavar="FILAMENTS", type=int, default=1)
    p.add_argument("--bed", dest="placa", metavar="BED")
    p.add_argument("--profiles", dest="perfiles", metavar="PROFILES")
    p.add_argument("--work-dir", dest="trabajo", metavar="WORK_DIR")
    p.add_argument("--max-time", dest="tiempo_max", metavar="MAX_TIME", type=int, default=300)
    p.add_argument("--keep-work-dir", dest="conservar_trabajo", action="store_true")
    return p


def main(argv=None) -> int:
    a = _parser().parse_args(argv)
    try:
        res = _generar(a)
    except ErrorNeutro as e:
        print(f"The neutral project was not generated: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
