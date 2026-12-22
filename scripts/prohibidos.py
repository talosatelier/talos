#!/usr/bin/env python3
"""Comprueba que en el repo no hay nada de lo que «no entra nunca» (D-003, D-004, D-020).

Mira los ficheros registrados en HEAD o, con --indice, los del índice (lo que
iría en el próximo commit). Lee el contenido de git, no de la carpeta de
trabajo: un fichero borrado del disco pero aún registrado sigue contando.

Los nombres privados que no pueden salir (D-298) no están en este guion ni en
el repo: se leen de una lista fuera del árbol, cuya ruta da la variable
TALOS_TERMINOS_PRIVADOS (una expresión regular de Python por línea, sin
distinguir mayúsculas). Sin la variable corren solo las reglas públicas y el
guion lo dice. Ningún mensaje escribe un término de la lista: se cita por su
número de línea, y en las rutas que se enseñan lo que casa sale tapado.

Códigos de salida: 0 limpio · 1 hay algo prohibido · 2 no se pudo comprobar.
Solo biblioteca estándar (Python 3.10).
"""

import argparse
import json
import os
import re
import subprocess
import sys

EXCEPCIONES = "scripts/prohibidos-permitidos.txt"
DECISIONES = "DECISIONES.md"
LIMITE_BYTES = 1024 * 1024
MUESTRA_BINARIO = 8000

EXTENSIONES = (".gcode.3mf", ".3mf", ".gcode", ".step", ".stp", ".brep", ".stl")
DECISION_EXTENSION = "D-003, D-004"

# Nombres que pueden estar a la vista: los privados van en la lista de fuera (D-298).
NOMBRES = (
    ("ref-visual", "D-004"),
)
VARIABLE_TERMINOS = "TALOS_TERMINOS_PRIVADOS"
DECISION_TERMINOS = "D-003, D-004"
TAPADO = "***"
CONFIG_BAMBU = re.compile(r"bambu[\s_.-]*studio", re.IGNORECASE)
EXT_CONFIG_BAMBU = ("", ".conf", ".ini", ".cfg", ".json")

EXT_IMAGEN_O_BINARIO = (
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".ico", ".heic", ".svg",
    ".pdf", ".zip", ".tar", ".gz", ".tgz", ".xz", ".7z", ".rar", ".whl", ".exe", ".dll", ".so",
    ".dylib", ".bin", ".o", ".a",
    ".mp4", ".mov", ".webm", ".mkv", ".avi", ".mp3", ".wav",  # el vídeo va como adjunto de la release (D-297)
)

# Rutas de la máquina de alguien (D-020), en cualquier fichero de texto (código, pruebas, .md, .yml...).
# Carpeta personal de un usuario que no es uno de los nombres de ejemplo de las pruebas y los documentos.
RUTA_DE_USUARIO = re.compile(r"(?<![\w.-])(?:/home|/Users)/([A-Za-z_][\w.-]*)")
USUARIOS_DE_EJEMPLO = frozenset((
    "a", "x", "ana", "quien", "user", "usuario", "usuaria", "persona", "ejemplo", "alguien", "nadie", "runner",
))
# «~/» (o $HOME/) seguido de una carpeta personal: copias y carpetas de trabajo de TALOS fuera del repo («talos-»
# o «talos_» y algo más), copias de seguridad y notas, y lo que guarda Claude Code de quien lo usa (sesiones, memoria,
# reglas propias). «~/.config», «~/.local», «~/Downloads» o «~/.claude/skills» son sitios de serie y no cuentan.
RUTA_PERSONAL = re.compile(
    r"(?:~|\$HOME|\$\{HOME\})/(?:talos[-_][\w.-]+|backups?\b|obsidian\b|Documents\b|Documentos\b|Desktop\b|Escritorio\b"
    r"|\.claude/(?:projects|rules|memory[\w-]*)\b)"
)

MODO_ENLACE_GIT = "160000"


class NoSePudoComprobar(Exception):
    pass


def git(repo, *args, entrada=None):
    try:
        r = subprocess.run(["git", "-C", repo, *args], input=entrada,
                           capture_output=True, check=False)
    except FileNotFoundError as e:
        raise NoSePudoComprobar(f"no se encuentra git: {e}") from e
    if r.returncode != 0:
        detalle = r.stderr.decode("utf-8", "replace").strip()
        raise NoSePudoComprobar(f"git {' '.join(args)} falló ({r.returncode}): {detalle}")
    return r.stdout


def texto(ruta_bytes):
    return ruta_bytes.decode("utf-8", "surrogateescape")


def visible(ruta):
    return ruta.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def raiz_del_repo(directorio):
    salida = git(directorio, "rev-parse", "--show-toplevel")
    return texto(salida.rstrip(b"\n"))


def entradas(repo, indice):
    """Lista de (modo, objeto, ruta) de HEAD o del índice."""
    resultado = []
    if indice:
        for registro in git(repo, "ls-files", "--stage", "-z").split(b"\0"):
            if not registro:
                continue
            cabecera, ruta = registro.split(b"\t", 1)
            modo, objeto, _etapa = cabecera.split(b" ")
            resultado.append((modo.decode(), objeto.decode(), texto(ruta)))
        return resultado
    try:
        git(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    except NoSePudoComprobar as e:
        raise NoSePudoComprobar(
            "el repo no tiene commits (HEAD no existe); para mirar lo que va a entrar usa --indice"
        ) from e
    for registro in git(repo, "ls-tree", "-r", "-z", "--full-tree", "HEAD").split(b"\0"):
        if not registro:
            continue
        cabecera, ruta = registro.split(b"\t", 1)
        modo, _tipo, objeto = cabecera.split(b" ")
        resultado.append((modo.decode(), objeto.decode(), texto(ruta)))
    return resultado


def contenidos(repo, objetos):
    """Devuelve {objeto: bytes} leyendo de git con cat-file --batch."""
    unicos = sorted(set(objetos))
    if not unicos:
        return {}
    salida = git(repo, "cat-file", "--batch", entrada=("\n".join(unicos) + "\n").encode())
    resultado = {}
    pos = 0
    for objeto in unicos:
        fin = salida.index(b"\n", pos)
        cabecera = salida[pos:fin].decode("utf-8", "replace").split(" ")
        if len(cabecera) != 3 or cabecera[0] != objeto:
            raise NoSePudoComprobar(f"git cat-file no devolvió el objeto {objeto}: {' '.join(cabecera)}")
        tamano = int(cabecera[2])
        resultado[objeto] = salida[fin + 1:fin + 1 + tamano]
        pos = fin + 1 + tamano + 1
    return resultado


def leer_decisiones(contenido):
    if contenido is None:
        raise NoSePudoComprobar(f"no está {DECISIONES}: no se puede saber qué decisión ampara cada excepción")
    return set(re.findall(r"^\|\s*(D-\d{3})\s*\|", contenido.decode("utf-8", "replace"), re.MULTILINE))


def leer_excepciones(contenido, decisiones):
    """Devuelve {ruta: decisión}. Una línea sin decisión válida es error de configuración."""
    if contenido is None:
        return {}
    excepciones = {}
    for n, linea in enumerate(contenido.decode("utf-8", "surrogateescape").splitlines(), 1):
        limpia = linea.strip()
        if not limpia or limpia.startswith("#"):
            continue
        ruta, _, comentario = limpia.partition("#")
        ruta = ruta.strip()
        citadas = re.findall(r"D-\d{3}", comentario)
        if not citadas:
            raise NoSePudoComprobar(
                f"{EXCEPCIONES}:{n}: «{visible(limpia)}» no dice qué decisión la ampara (formato: ruta  # D-NNN)"
            )
        desconocidas = [d for d in citadas if d not in decisiones]
        if desconocidas:
            raise NoSePudoComprobar(
                f"{EXCEPCIONES}:{n}: {', '.join(desconocidas)} no está en {DECISIONES}"
            )
        excepciones[ruta] = ", ".join(citadas)
    return excepciones


def es_binario(datos):
    if b"\0" in datos[:MUESTRA_BINARIO]:
        return True
    try:
        datos.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def leer_terminos(entorno=None):
    """Lista de (número de línea, patrón) de la lista privada, o None si no está configurada."""
    entorno = os.environ if entorno is None else entorno
    ruta = entorno.get(VARIABLE_TERMINOS, "")
    if not ruta:
        return None
    try:
        with open(ruta, encoding="utf-8") as f:
            lineas = f.read().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        raise NoSePudoComprobar(f"{VARIABLE_TERMINOS}: no se puede leer la lista privada ({type(e).__name__})") from e
    terminos = []
    for n, linea in enumerate(lineas, 1):
        limpia = linea.strip()
        if not limpia or limpia.startswith("#"):
            continue
        try:
            terminos.append((n, re.compile(limpia, re.IGNORECASE)))
        except re.error as e:
            # Sin el texto de la línea: el mensaje puede acabar en un registro público.
            raise NoSePudoComprobar(f"{VARIABLE_TERMINOS}: la línea {n} no es una expresión regular válida ({e.msg})") from e
    if not terminos:
        raise NoSePudoComprobar(f"{VARIABLE_TERMINOS}: la lista privada no tiene ningún término")
    return terminos


def tapar(texto_visible, terminos):
    """El texto con lo que casa con la lista privada tapado, para poder enseñarlo."""
    for _n, patron in terminos or ():
        texto_visible = patron.sub(TAPADO, texto_visible)
    return texto_visible


def linea_de(texto_entero, posicion):
    return texto_entero.count("\n", 0, posicion) + 1


def revisar(ruta, modo, datos, terminos=None):
    """Lista de (regla, decisión) que incumple un fichero."""
    hallazgos = []
    baja = ruta.lower()
    nombre = baja.rsplit("/", 1)[-1]

    if modo == MODO_ENLACE_GIT:
        return [("submódulo: repo de terceros enlazado", "D-004")]

    for n, patron in terminos or ():
        if patron.search(ruta):
            hallazgos.append((f"la ruta contiene el término de la línea {n} de la lista privada", DECISION_TERMINOS))

    for ext in EXTENSIONES:
        if baja.endswith(ext):
            hallazgos.append((f"extensión prohibida {ext}", DECISION_EXTENSION))
            break

    for palabra, decision in NOMBRES:
        if palabra in baja:
            hallazgos.append((f"la ruta contiene «{palabra}»", decision))

    base, punto, ext = nombre.rpartition(".")
    if not punto:
        base, ext = nombre, ""
    else:
        ext = "." + ext
    if CONFIG_BAMBU.search(base) and ext in EXT_CONFIG_BAMBU:
        hallazgos.append(("configuración de Bambu Studio", "D-004"))

    binario = es_binario(datos)
    if baja.endswith(EXT_IMAGEN_O_BINARIO):
        hallazgos.append(("imagen o binario por extensión, fuera de la lista de permitidos", "D-004"))
    elif binario:
        hallazgos.append(("binario por contenido, fuera de la lista de permitidos", "D-004"))

    if len(datos) > LIMITE_BYTES:
        hallazgos.append((f"pesa {len(datos)} bytes, más de {LIMITE_BYTES} (1 MiB)", "D-004"))

    if not binario:
        contenido = datos.decode("utf-8")
        for m in RUTA_DE_USUARIO.finditer(contenido):
            if m.group(1).lower() not in USUARIOS_DE_EJEMPLO:
                hallazgos.append((f"carpeta personal de un usuario (/home/… o /Users/…) en la línea "
                                  f"{linea_de(contenido, m.start())}", "D-020"))
                break
        m = RUTA_PERSONAL.search(contenido)
        if m:
            hallazgos.append((f"carpeta personal con «~/» en la línea {linea_de(contenido, m.start())}", "D-020"))
        for n, patron in terminos or ():
            m = patron.search(contenido)
            if m:
                hallazgos.append((f"contiene el término de la línea {n} de la lista privada (primera vez en la "
                                  f"línea {linea_de(contenido, m.start())})", DECISION_TERMINOS))

    return hallazgos


def comprobar(directorio, indice, exigir_privados=False):
    terminos = leer_terminos()
    if terminos is None and exigir_privados:
        raise NoSePudoComprobar(f"se pidió la lista privada y {VARIABLE_TERMINOS} no está puesta")
    repo = raiz_del_repo(directorio)
    lista = entradas(repo, indice)
    if not lista:
        raise NoSePudoComprobar("git no devolvió ningún fichero: no hay nada que comprobar")
    datos = contenidos(repo, [obj for modo, obj, _ in lista if modo != MODO_ENLACE_GIT])
    por_ruta = {ruta: datos.get(obj) for modo, obj, ruta in lista if modo != MODO_ENLACE_GIT}

    excepciones = {}
    if EXCEPCIONES in por_ruta:
        decisiones = leer_decisiones(por_ruta.get(DECISIONES))
        excepciones = leer_excepciones(por_ruta[EXCEPCIONES], decisiones)

    hallazgos, vistos, usadas = [], set(), set()
    for modo, _obj, ruta in lista:
        if ruta in excepciones:
            usadas.add(ruta)
            continue
        for regla, decision in revisar(ruta, modo, por_ruta.get(ruta, b""), terminos):
            if (ruta, regla) in vistos:
                continue
            vistos.add((ruta, regla))
            hallazgos.append({"fichero": tapar(visible(ruta), terminos), "regla": regla, "decision": decision})

    avisos = [
        f"excepción huérfana: {tapar(visible(ruta), terminos)} ({decision}) no corresponde a ningún fichero; "
        f"quítala de {EXCEPCIONES}"
        for ruta, decision in excepciones.items() if ruta not in usadas
    ]
    return {
        "modo": "indice" if indice else "HEAD",
        "ficheros": len({ruta for _, _, ruta in lista}),
        "excepciones": len(excepciones),
        "lista_privada": len(terminos) if terminos else None,
        "hallazgos": hallazgos,
        "avisos": avisos,
        "errores": [],
        "codigo": 1 if hallazgos else 0,
    }


def imprimir(informe, como_json):
    if como_json:
        print(json.dumps(informe, ensure_ascii=False, indent=2))
        return
    for error in informe["errores"]:
        print(f"ERROR     {error}", file=sys.stderr)
    for aviso in informe["avisos"]:
        print(f"AVISO     {aviso}")
    for h in informe["hallazgos"]:
        print(f"PROHIBIDO {h['fichero']}: {h['regla']} ({h['decision']})")
    if informe["codigo"] == 2:
        print("NO COMPROBADO: no se pudo mirar el repo; esto no es un «limpio».", file=sys.stderr)
        return
    if informe["codigo"] == 1:
        print(f"{len(informe['hallazgos'])} hallazgo(s) en {informe['ficheros']} ficheros ({informe['modo']}).")
    else:
        print(f"Limpio: {informe['ficheros']} ficheros mirados ({informe['modo']}), "
              f"{informe['excepciones']} excepción(es).")
    if informe.get("lista_privada"):
        print(f"Lista privada: {informe['lista_privada']} término(s) buscados en rutas y contenido.")
    else:
        print(f"Lista privada: sin configurar ({VARIABLE_TERMINOS}); solo se miran las reglas públicas.")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--indice", action="store_true",
                   help="mirar el índice (lo que iría en el próximo commit) en vez de HEAD")
    p.add_argument("--json", action="store_true", help="salida en JSON")
    p.add_argument("--repo", default=".", help="carpeta dentro del repo (por defecto, la actual)")
    p.add_argument("--exigir-privados", action="store_true",
                   help=f"salir con 2 si {VARIABLE_TERMINOS} no está puesta (para comprobar antes de publicar)")
    args = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        informe = comprobar(args.repo, args.indice, args.exigir_privados)
    except Exception as e:  # cualquier fallo es «no comprobado», nunca «limpio» ni «prohibido»
        mensaje = str(e) if isinstance(e, NoSePudoComprobar) else f"fallo inesperado: {type(e).__name__}: {e}"
        informe = {"modo": "indice" if args.indice else "HEAD", "ficheros": 0, "excepciones": 0,
                   "lista_privada": None, "hallazgos": [], "avisos": [], "errores": [mensaje], "codigo": 2}
    imprimir(informe, args.json)
    return informe["codigo"]


if __name__ == "__main__":
    sys.exit(main())
