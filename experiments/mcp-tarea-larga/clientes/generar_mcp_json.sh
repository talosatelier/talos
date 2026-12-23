#!/usr/bin/env bash
# Genera SALIDA_DIR/mcp.json a partir de mcp.json.plantilla con rutas absolutas.
#
# Uso: generar_mcp_json.sh SALIDA_DIR [BINARIO]
#   SALIDA_DIR  carpeta fuera del repo; se crea si no existe. Allí quedan
#               mcp.json, estado/ (carpeta de estado) y registro.jsonl.
#   BINARIO     por defecto ../servidor/target/debug/tarea-larga
#
# Las rutas absolutas solo se escriben en SALIDA_DIR, nunca en el repo.
set -euo pipefail

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    echo "uso: $0 SALIDA_DIR [BINARIO]" >&2
    exit 2
fi

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO="$(git -C "$AQUI" rev-parse --show-toplevel)"
PLANTILLA="$AQUI/mcp.json.plantilla"
BINARIO="$(realpath -e "${2:-$AQUI/../servidor/target/debug/tarea-larga}")"

if [ ! -x "$BINARIO" ]; then
    echo "no es ejecutable: $BINARIO (compila con: cd servidor && cargo build --locked)" >&2
    exit 2
fi

SALIDA="$(realpath -m "$1")"
case "$SALIDA/" in
    "$REPO"/*)
        echo "SALIDA_DIR está dentro del repo ($REPO): las rutas absolutas no pueden quedar en él" >&2
        exit 2
        ;;
esac

mkdir -p "$SALIDA/estado"
python3 -I - "$PLANTILLA" "$SALIDA/mcp.json" "$BINARIO" "$SALIDA/estado" "$SALIDA/registro.jsonl" <<'PY'
import json
import sys

plantilla, destino, binario, estado, registro = sys.argv[1:]
cambios = {"@BINARIO@": binario, "@ESTADO@": estado, "@REGISTRO@": registro}


def sustituir(valor):
    if isinstance(valor, str):
        return cambios.get(valor, valor)
    if isinstance(valor, list):
        return [sustituir(v) for v in valor]
    if isinstance(valor, dict):
        return {k: sustituir(v) for k, v in valor.items()}
    return valor


with open(plantilla, encoding="utf-8") as f:
    configuracion = sustituir(json.load(f))
with open(destino, "w", encoding="utf-8") as f:
    json.dump(configuracion, f, indent=2, ensure_ascii=False)
    f.write("\n")
PY
echo "$SALIDA/mcp.json"
