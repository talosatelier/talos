#!/usr/bin/env bash
# Runs `claude -p` against the experiment's server and saves what happened.
#
# Usage: claude_p.sh [options] CARA SEGUNDOS SALIDA_DIR
#   CARA        A (tarea_falsa, the job lives in the server) | B (lanzar + estado)
#               | D (diagnostico, B10: where the server runs)
#   SEGUNDOS    length of the fake job (not used with D)
#   SALIDA_DIR  folder outside the repo, new or empty, one per run
#
# Options (no variable is set unless asked for):
#   --negociacion auto|legacy  MCP_PROTOCOL_NEGOTIATION
#   --sdk v1|v2                MCP_SDK_GENERATION
#   --segundo-plano-ms N       CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS
#   --inactividad-ms N         CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT
#   --tope-herramienta-ms N    MCP_TOOL_TIMEOUT
#   --env VAR=VALUE            any other variable (can be repeated)
#   --depurar                  adds --debug=mcp and saves it in SALIDA_DIR/depuracion.log
#   --binario PATH             server binary (by default, the one in target/debug)
#   --claude PATH              Claude Code executable (by default `claude`)
#   --ajustes JSON             settings for this command only (`--settings JSON`), e.g. the isolation
#   --bash-diagnostico         allows Bash and also asks what Bash sees (seccomp, ns/pid, systemd-run)
#
# Leaves in SALIDA_DIR: mcp.json, estado/, registro.jsonl (evidence from the server),
# orden.txt, entorno.txt, stdout.json, stderr.txt, codigo.txt and tiempos.txt.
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
                *) echo "--env expects VAR=VALUE" >&2; exit 2 ;;
            esac
            shift 2 ;;
        --depurar) DEPURAR=1; shift ;;
        --binario) BINARIO="${2:?}"; shift 2 ;;
        --claude) CLAUDE="${2:?}"; shift 2 ;;
        --ajustes) AJUSTES="${2:?}"; shift 2 ;;
        --bash-diagnostico) BASH_DIAGNOSTICO=1; shift ;;
        -h|--help) uso ;;
        --*) echo "unknown option: $1" >&2; uso ;;
        *) break ;;
    esac
done

[ "$#" -eq 3 ] || uso
CARA="$1"
SEGUNDOS="$2"
SALIDA_DIR="$3"

case "$SEGUNDOS" in
    ''|*[!0-9]*) echo "SEGUNDOS has to be a positive integer: $SEGUNDOS" >&2; exit 2 ;;
esac
case "$CARA" in
    A) PROMPT="call tarea_falsa with segundos=$SEGUNDOS and tell me the literal result" ;;
    B) PROMPT="call lanzar with segundos=$SEGUNDOS and then estado with esperar_s=30 as many times as needed until it finishes; tell me the literal result" ;;
    D) PROMPT="call diagnostico and tell me the literal result" ;;
    *) echo "CARA has to be A, B or D: $CARA" >&2; exit 2 ;;
esac
HERRAMIENTAS="mcp__tarea_larga__*"
if [ "$BASH_DIAGNOSTICO" -eq 1 ]; then
    ORDEN_BASH='cat /proc/self/status | grep -E '"'"'Seccomp|NoNewPrivs'"'"'; readlink /proc/self/ns/pid; systemd-run --user --scope --quiet -- true; echo rc=$?'
    PROMPT="$PROMPT; also run with your Bash tool, in a single command and exactly as it is: $ORDEN_BASH and paste its literal output"
    HERRAMIENTAS="$HERRAMIENTAS,Bash"
fi
if ! command -v "$CLAUDE" > /dev/null; then
    echo "Claude Code was not found: $CLAUDE" >&2
    exit 2
fi
if [ -e "$SALIDA_DIR" ] && [ -n "$(ls -A "$SALIDA_DIR")" ]; then
    echo "SALIDA_DIR is not empty: $SALIDA_DIR (use a new folder for each run)" >&2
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

echo "output in $SALIDA"
echo "exit code of claude:"
echo "$CODIGO"
exit "$CODIGO"
