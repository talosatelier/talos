#!/usr/bin/env bash
# Compila el servidor y corre las pruebas de control (Rust + cliente crudo en Python).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
# Con CARGO_TARGET_DIR (ruta absoluta) las pruebas usan el binario de esa carpeta.
if [ -n "${CARGO_TARGET_DIR:-}" ]; then
    export TAREA_LARGA_BIN="${TAREA_LARGA_BIN:-$CARGO_TARGET_DIR/debug/tarea-larga}"
fi
(cd servidor && cargo build --locked && cargo test --locked)
python3 -m unittest discover -s pruebas -v
