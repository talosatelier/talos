#!/usr/bin/env python3
"""Qué trabajos largos del CI hacen falta para lo que cambia entre una base y HEAD.

    python3 scripts/ci_que_correr.py <commit base>

Escribe `motor=si|no` y `ventana=si|no`, la forma de $GITHUB_OUTPUT. Ante la duda (carpeta que no conoce, base que no
existe, ningún cambio), todo corre: este guion solo puede ahorrar minutos, nunca dejar sin probar algo que no entiende.
Las comprobaciones cortas (prohibidos, scripts, contratos) corren siempre y no pasan por aquí.
"""

import re
import subprocess
import sys

TRABAJOS = ("motor", "ventana")
TODO = frozenset(TRABAJOS)
NADA = frozenset()
MOTOR = frozenset({"motor"})
VENTANA = frozenset({"ventana"})

# Carpeta de primer nivel → trabajos que la prueban.
CARPETAS = {
    # También la ventana: dos de sus pruebas usan, dentro del encierro del agente, el entorno de probar.sh y el `talos` compilado.
    "nucleo": TODO,
    "trabajadores": TODO,
    "probetas": MOTOR,
    "instalacion": MOTOR,  # talos/tests/instalar.rs; scripts/pruebas/test_instalacion.py corre siempre
    "contratos": TODO,
    "fichas": TODO,
    "ventana": VENTANA,
    "marca": VENTANA,  # la página lleva el icono
    "docs": NADA,
    "experimentos": NADA,
    "habilidad": NADA,  # la prueba scripts/pruebas/test_habilidad.py, que corre siempre
    "scripts": NADA,  # sus pruebas corren siempre, salvo las de abajo
}
SUELTOS = {
    "rust-toolchain.toml": TODO,  # la versión de Rust con la que se compila y se prueba nucleo/
    "scripts/check.sh": MOTOR,
    "scripts/dibujar_conjunto.py": MOTOR,  # sus pruebas piden el entorno de trabajadores
    "scripts/rasterizar.py": MOTOR,
    "scripts/pruebas/test_dibujar_conjunto.py": MOTOR,
    "scripts/ci_que_correr.py": TODO,
    # Documentos de la raíz para quien llega al repo: texto que no corre en el CI.
    "README.md": NADA,
    "CONTRIBUTING.md": NADA,
    "CODE_OF_CONDUCT.md": NADA,
    "SECURITY.md": NADA,
    "ROADMAP.md": NADA,
    # Plantillas de PR, etiquetas y dueños de GitHub: texto que no corre en el CI. El resto de .github/ (los flujos) lo
    # corre todo.
    ".github/pull_request_template.md": NADA,
    ".github/CODEOWNERS": NADA,
    ".github/labels.yml": NADA,
    "DECISIONES.md": NADA,
}
# Carpetas de .github/ enteras que son solo texto: las plantillas de issues (sus nombres cambian a menudo).
PREFIJOS = {
    ".github/ISSUE_TEMPLATE/": NADA,
}


def de_un_fichero(ruta):
    if ruta in SUELTOS:
        return SUELTOS[ruta]
    for prefijo, trabajos in PREFIJOS.items():
        if ruta.startswith(prefijo):
            return trabajos
    carpeta, _, resto = ruta.partition("/")
    if not resto or carpeta not in CARPETAS:
        return TODO
    if carpeta == "contratos" and ruta.endswith(".md"):
        return NADA
    return CARPETAS[carpeta]


def decidir(ficheros):
    """Los trabajos que hacen falta para esos ficheros; sin ficheros, todos."""
    return set().union(*map(de_un_fichero, ficheros)) if ficheros else set(TODO)


def cambiados(base):
    """Ficheros cambiados desde `base` (los movidos, en sus dos sitios), o None si no se puede saber."""
    if not re.fullmatch(r"[0-9a-f]{40}", base):
        return None
    r = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD"], capture_output=True, text=True)
    return [f for f in r.stdout.split("\0") if f] if r.returncode == 0 else None


def main(argv):
    ficheros = cambiados(argv[1] if len(argv) > 1 else "")
    if ficheros is None:
        print("Cannot tell what has changed: everything runs.", file=sys.stderr)
    hacen_falta = decidir(ficheros or [])
    for t in TRABAJOS:
        print(f"{t}={'si' if t in hacen_falta else 'no'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
