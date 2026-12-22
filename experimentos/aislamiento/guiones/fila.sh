#!/usr/bin/env bash
# Una fila de la matriz: talos lanzar/estado dentro de un aislamiento.
# Uso: bash fila.sh <carpeta b5> <fila> [pruebas...]
#   fila: base | bwrap-tipico | bwrap-sin-pid-ni-die | bwrap-solo-die | bwrap-solo-pid | bwrap-tipico-run-user
#         | bwrap-sin-pid-cgroup | bwrap-estado-ro | srt-defecto | srt-unix
#   pruebas (por defecto todas): diagnostico tarda memoria_suelta memoria_viva visibilidad tiempos
AQUI=$(cd "$(dirname "$0")" && pwd)
# Sufijo «+permitir»: el mismo aislamiento con "permitir_sin_tope": true (solo se corre `tarda`: sin tope, come_memoria
# se comería la memoria del equipo).
case "$2" in *+permitir) export PERMITIR_SIN_TOPE=true ;; esac
source "$AQUI/comun.sh" "$1" "$2"
FILA_AISL=${FILA%+permitir}
shift 2
PRUEBAS=("$@")
[ ${#PRUEBAS[@]} -eq 0 ] && PRUEBAS=(diagnostico tarda memoria_suelta memoria_viva visibilidad tiempos)

UIDN=$(id -u)
BASE=(bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net)
MONT=(--ro-bind "$B5/bin" "$B5/bin" --ro-bind "$B5/guiones" "$B5/guiones" --bind "$RUN" "$RUN")

ajustes_srt() { # <extra de network en JSON, sin llaves>
  local f=$RUN/srt-ajustes.json
  printf '{"network":{"allowedDomains":[],"deniedDomains":[]%s},"filesystem":{"denyRead":[],"allowWrite":["%s"],"denyWrite":[]}%s}\n' \
    "$1" "$RUN" "$(srt_rg)" > "$f"
  echo "$f"
}

case "$FILA_AISL" in
  base) DENTRO=() ;;
  bwrap-tipico) DENTRO=("${BASE[@]}" --unshare-pid --die-with-parent "${MONT[@]}") ;;
  bwrap-sin-pid-ni-die) DENTRO=("${BASE[@]}" "${MONT[@]}") ;;
  bwrap-solo-die) DENTRO=("${BASE[@]}" --die-with-parent "${MONT[@]}") ;;
  bwrap-solo-pid) DENTRO=("${BASE[@]}" --unshare-pid "${MONT[@]}") ;;
  bwrap-tipico-run-user)
    DENTRO=("${BASE[@]}" --unshare-pid --die-with-parent "${MONT[@]}" --bind "/run/user/$UIDN" "/run/user/$UIDN") ;;
  bwrap-sin-pid-cgroup)
    DENTRO=("${BASE[@]}" --die-with-parent "${MONT[@]}" --bind /sys/fs/cgroup /sys/fs/cgroup) ;;
  bwrap-estado-ro)
    DENTRO=("${BASE[@]}" --unshare-pid --die-with-parent --ro-bind "$B5/bin" "$B5/bin" --ro-bind "$B5/guiones" "$B5/guiones"
            --ro-bind "$RUN" "$RUN" --bind "$RUN/trabajo" "$RUN/trabajo") ;;
  srt-defecto) DENTRO_SRT=$(ajustes_srt "") ;;
  srt-unix) DENTRO_SRT=$(ajustes_srt ',"allowAllUnixSockets":true') ;;
  *) echo "fila desconocida: $FILA_AISL" >&2; exit 64 ;;
esac

{ echo "fila=$FILA"; echo "inicio=$(date -Iseconds)"; echo "TALOS_ESTADO=$TALOS_ESTADO";
  if [ -n "$DENTRO_SRT" ]; then echo "srt --settings $DENTRO_SRT -c <orden>"; cat "$DENTRO_SRT";
  else printf 'DENTRO='; printf '%q ' "${DENTRO[@]}"; echo; fi; } > "$L/orden.txt"

if [ "${PERMITIR_SIN_TOPE:-false}" = true ]; then PRUEBAS=(tarda); fi
for p in "${PRUEBAS[@]}"; do
  case "$p" in
    diagnostico) diagnostico ;;
    tarda) prueba_tarda ;;
    memoria_suelta) prueba_memoria_suelta ;;
    memoria_viva) prueba_memoria_viva ;;
    visibilidad) prueba_visibilidad ;;
    tiempos) [ -z "${ID_VISTO:-}" ] && prueba_visibilidad; prueba_tiempos ;;
    *) echo "prueba desconocida: $p" >&2 ;;
  esac
done
sleep 1
restos
echo "fin=$(date -Iseconds)" >> "$L/orden.txt"
