#!/usr/bin/env bash
# Corre `claude -p` contra el servidor del experimento y guarda lo que pasó.
#
# Uso: claude_p.sh [opciones] CARA SEGUNDOS SALIDA_DIR
#   CARA        A (tarea_falsa, el trabajo vive en el servidor) | B (lanzar + estado)
#               | D (diagnostico, B10: dónde corre el servidor)
#   SEGUNDOS    duración del trabajo falso (con D no se usa)
#   SALIDA_DIR  carpeta fuera del repo, nueva o vacía, una por ejecución
#
# Opciones (ninguna variable se fija si no se pide):
#   --negociacion auto|legacy  MCP_PROTOCOL_NEGOTIATION
#   --sdk v1|v2                MCP_SDK_GENERATION
#   --segundo-plano-ms N       CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS
#   --inactividad-ms N         CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT
#   --tope-herramienta-ms N    MCP_TOOL_TIMEOUT
#   --env VAR=VALOR            cualquier otra variable (se puede repetir)
#   --depurar                  añade --debug=mcp y lo guarda en SALIDA_DIR/depuracion.log
#   --binario RUTA             binario del servidor (por defecto el de target/debug)
#   --claude RUTA              ejecutable de Claude Code (por defecto `claude`)
#   --ajustes JSON             ajustes solo para esta orden (`--settings JSON`), p. ej. el aislamiento
#   --bash-diagnostico         permite Bash y pide además lo que ve Bash (seccomp, ns/pid, systemd-run)
#
# Deja en SALIDA_DIR: mcp.json, estado/, registro.jsonl (evidencias del servidor),
# orden.txt, entorno.txt, stdout.json, stderr.txt, codigo.txt y tiempos.txt.
set -euo pipefail

uso() {
    sed -n '2,24p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
    exit 2
}

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
CLAUDE=claude
BINARIO=""
DEPURAR=0
ENTORNO=()
AJUSTES=""
BASH_DIAGNOSTICO=0

while [ "$#" -gt 0 ]; do
    case "$1" in
        --negociacion) ENTORNO+=("MCP_PROTOCOL_NEGOTIATION=${2:?}"); shift 2 ;;
        --sdk) ENTORNO+=("MCP_SDK_GENERATION=${2:?}"); shift 2 ;;
        --segundo-plano-ms) ENTORNO+=("CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS=${2:?}"); shift 2 ;;
        --inactividad-ms) ENTORNO+=("CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT=${2:?}"); shift 2 ;;
        --tope-herramienta-ms) ENTORNO+=("MCP_TOOL_TIMEOUT=${2:?}"); shift 2 ;;
        --env)
            case "${2:-}" in
                [A-Za-z_]*=*) ENTORNO+=("$2") ;;
                *) echo "--env espera VAR=VALOR" >&2; exit 2 ;;
            esac
            shift 2 ;;
        --depurar) DEPURAR=1; shift ;;
        --binario) BINARIO="${2:?}"; shift 2 ;;
        --claude) CLAUDE="${2:?}"; shift 2 ;;
        --ajustes) AJUSTES="${2:?}"; shift 2 ;;
        --bash-diagnostico) BASH_DIAGNOSTICO=1; shift ;;
        -h|--help) uso ;;
        --*) echo "opción desconocida: $1" >&2; uso ;;
        *) break ;;
    esac
done

[ "$#" -eq 3 ] || uso
CARA="$1"
SEGUNDOS="$2"
SALIDA_DIR="$3"

case "$SEGUNDOS" in
    ''|*[!0-9]*) echo "SEGUNDOS debe ser un entero positivo: $SEGUNDOS" >&2; exit 2 ;;
esac
case "$CARA" in
    A) PROMPT="llama a tarea_falsa con segundos=$SEGUNDOS y dime el resultado literal" ;;
    B) PROMPT="llama a lanzar con segundos=$SEGUNDOS y luego a estado con esperar_s=30 las veces que haga falta hasta que acabe; dime el resultado literal" ;;
    D) PROMPT="llama a diagnostico y dime el resultado literal" ;;
    *) echo "CARA debe ser A, B o D: $CARA" >&2; exit 2 ;;
esac
HERRAMIENTAS="mcp__tarea_larga__*"
if [ "$BASH_DIAGNOSTICO" -eq 1 ]; then
    ORDEN_BASH='cat /proc/self/status | grep -E '"'"'Seccomp|NoNewPrivs'"'"'; readlink /proc/self/ns/pid; systemd-run --user --scope --quiet -- true; echo rc=$?'
    PROMPT="$PROMPT; además ejecuta con tu herramienta Bash, en una sola orden y tal cual: $ORDEN_BASH y pega su salida literal"
    HERRAMIENTAS="$HERRAMIENTAS,Bash"
fi
if ! command -v "$CLAUDE" > /dev/null; then
    echo "no se encuentra Claude Code: $CLAUDE" >&2
    exit 2
fi
if [ -e "$SALIDA_DIR" ] && [ -n "$(ls -A "$SALIDA_DIR")" ]; then
    echo "SALIDA_DIR no está vacía: $SALIDA_DIR (usa una carpeta nueva por ejecución)" >&2
    exit 2
fi

if [ -n "$BINARIO" ]; then
    MCP_JSON="$("$AQUI/generar_mcp_json.sh" "$SALIDA_DIR" "$BINARIO")"
else
    MCP_JSON="$("$AQUI/generar_mcp_json.sh" "$SALIDA_DIR")"
fi
SALIDA="$(dirname "$MCP_JSON")"

ORDEN=("$CLAUDE" -p "$PROMPT"
    --strict-mcp-config --mcp-config "$MCP_JSON"
    --allowedTools "$HERRAMIENTAS"
    --model opus
    --output-format json)
if [ -n "$AJUSTES" ]; then
    ORDEN+=(--settings "$AJUSTES")
fi
if [ "$DEPURAR" -eq 1 ]; then
    ORDEN+=(--debug=mcp --debug-file "$SALIDA/depuracion.log")
fi

printf '%q ' "${ORDEN[@]}" > "$SALIDA/orden.txt"
echo >> "$SALIDA/orden.txt"
: > "$SALIDA/entorno.txt"
for variable in "${ENTORNO[@]}"; do
    echo "$variable" >> "$SALIDA/entorno.txt"
done

INICIO_ISO="$(date --iso-8601=ns)"
INICIO_S="$(date +%s.%N)"
set +e
# Desde SALIDA_DIR, para que no cargue el CLAUDE.md ni la configuración del repo.
(cd "$SALIDA" && env "${ENTORNO[@]}" "${ORDEN[@]}") > "$SALIDA/stdout.json" 2> "$SALIDA/stderr.txt" < /dev/null
CODIGO=$?
set -e
FIN_S="$(date +%s.%N)"
FIN_ISO="$(date --iso-8601=ns)"

echo "$CODIGO" > "$SALIDA/codigo.txt"
{
    echo "inicio $INICIO_ISO"
    echo "fin $FIN_ISO"
    echo "segundos $(python3 -I -c 'import sys; print(f"{float(sys.argv[2]) - float(sys.argv[1]):.3f}")' "$INICIO_S" "$FIN_S")"
} > "$SALIDA/tiempos.txt"

echo "salida en $SALIDA"
echo "codigo de claude:"
echo "$CODIGO"
exit "$CODIGO"
