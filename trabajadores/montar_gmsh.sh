#!/usr/bin/env bash
# Monta gmsh (el mallador de `generar`, GPL) en su propio entorno, `.gmsh/`, con la versión de requirements-gmsh.lock.
# Es un programa aparte (D-006): no entra en `.venv` y nada de TALOS lo importa; `generar` lo lanza como proceso.
# Se arranca por `.gmsh/gmsh`: el `bin/gmsh` de la rueda empieza por `env python` y cogería el Python del sistema.
# Si ya está al día no usa la red. Sale con 0 solo si al acabar contesta con la versión del fichero.
set -euo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
destino="$raiz/.gmsh"
bloqueo="$raiz/trabajadores/requirements-gmsh.lock"
marca="$destino/.talos-requirements.sha256"
quiere="$(sha256sum < "$bloqueo" | cut -d' ' -f1)"

if [ ! -x "$destino/gmsh" ] || [ "$(cat "$marca" 2>/dev/null || true)" != "$quiere" ]; then
    echo "== setting up $destino (gmsh, a separate program)"
    if command -v uv >/dev/null 2>&1; then
        uv venv --allow-existing --python 3.10 "$destino"
        uv pip sync --python "$destino/bin/python" "$bloqueo"
    else
        python3.10 -m venv "$destino"
        "$destino/bin/python" -m pip install --quiet -r "$bloqueo"
    fi
    printf '%s\n' '#!/bin/sh' 'aqui="$(cd "$(dirname "$0")" && pwd)"' 'exec "$aqui/bin/python" "$aqui/bin/gmsh" "$@"' \
        > "$destino/gmsh"
    chmod +x "$destino/gmsh"
    echo "$quiere" > "$marca"
fi
version="$("$destino/gmsh" -version 2>&1)" || { echo "gmsh does not start: $version" >&2; exit 1; }
if ! grep -qxF "gmsh==$version" "$bloqueo"; then
    echo "gmsh answers “$version” and that is not the version in $bloqueo" >&2
    exit 1
fi
echo "== gmsh $version in $destino"
