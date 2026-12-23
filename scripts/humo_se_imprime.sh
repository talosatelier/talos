#!/usr/bin/env bash
# Humo de se_imprime para personas: monta una carpeta base temporal (fuera del repo) con la probeta bloque_sano y el
# proyecto neutro, llama por la terminal `talos se_imprime argumentos.json --hasta-acabar` con el fichero de ejecutores
# de ejemplo e imprime el recibo. Sale con el código de la orden (D-022: 0 pasa o a mirar, 1 falla, 2 no evaluable o
# rechazado, 3 error sin trabajo) y con 64 si no se pudo preparar (falta Bambu Studio, .venv o el binario).
#
# Necesita BAMBU_APPIMAGE=<ruta del AppImage> (el proyecto neutro y el laminado los hace Bambu Studio), el entorno de
# trabajadores (`bash trabajadores/probar.sh --solo-montar`; otro Python: TALOS_PYTHON_PROBETAS) y el binario
# (TALOS_BIN, o nucleo/target/debug/talos: `cd nucleo && cargo build`). La carpeta de estado es una temporal: se
# borra al acabar con todo lo demás.
set -euo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
py="${TALOS_PYTHON_PROBETAS:-$raiz/.venv/bin/python}"
talos="${TALOS_BIN:-$raiz/nucleo/target/debug/talos}"

no_se_puede() {
    echo "humo_se_imprime: $1" >&2
    exit 64
}

[ -n "${BAMBU_APPIMAGE:-}" ] || no_se_puede "BAMBU_APPIMAGE=<path of the Bambu Studio AppImage> is missing"
"$py" -c "import talos_trabajadores" 2>/dev/null \
    || no_se_puede "the workers' environment is missing in $py: bash trabajadores/probar.sh --solo-montar"
[ -x "$talos" ] || no_se_puede "the binary $talos is missing: cd nucleo && cargo build"

tmp="$(mktemp -d)"
# Las copias de las entradas de cada trabajo son de solo lectura.
trap 'chmod -R u+w "$tmp" 2>/dev/null; rm -rf "$tmp"' EXIT
base="$tmp/base"
mkdir "$base"
"$py" "$raiz/probetas/bloque_sano.py" --salida "$base" > /dev/null || no_se_puede "the test part bloque_sano was not generated"
"$py" "$raiz/probetas/proyecto_neutro.py" --salida "$base/proyecto.3mf" --trabajo "$tmp/neutro" > /dev/null \
    || no_se_puede "the neutral project was not generated"
printf '{"piezas": ["bloque_sano.stl"], "proyecto": "proyecto.3mf"}\n' > "$tmp/argumentos.json"

codigo=0
(
    cd "$base"
    PATH="$raiz/.venv/bin:$PATH" TALOS_EJECUTORES="$raiz/trabajadores/ejecutores.ejemplo.json" \
        TALOS_ESTADO="$tmp/estado" "$talos" se_imprime "$tmp/argumentos.json" --hasta-acabar
) || codigo=$?
echo "humo_se_imprime: talos se_imprime exited with $codigo" >&2
exit "$codigo"
