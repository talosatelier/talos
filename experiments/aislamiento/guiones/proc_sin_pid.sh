#!/usr/bin/env bash
# Qué se ve sin --unshare-pid: el /proc del equipo. ¿Lee el entorno de un proceso propio de FUERA? (solo cuenta nombres)
# Uso: bash proc_sin_pid.sh <carpeta b5>
B5=$(cd "$1" && pwd)
sleep 30 & V=$!
for modo in sin-pid con-pid; do
  extra=(); [ "$modo" = con-pid ] && extra=(--unshare-pid)
  r=$(bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net --die-with-parent "${extra[@]}" \
      sh -c "n=\$(ls -d /proc/[0-9]* | wc -l); e=\$(tr '\0' '\n' < /proc/$V/environ 2>&1 | grep -c '=' ); echo procesos_visibles=\$n entorno_de_un_proceso_de_fuera_variables=\$e" 2>&1)
  echo "$modo: $r"
done
echo "ptrace_scope=$(cat /proc/sys/kernel/yama/ptrace_scope)"
kill $V; wait $V 2>/dev/null
# ¿Puede matar (kill) un proceso propio de FUERA? Víctima: un sleep nuestro.
sleep 30 & V=$!
bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net --die-with-parent sh -c "kill -TERM $V; echo kill_desde_dentro_rc=\$?" 2>&1
sleep 0.3
if kill -0 $V 2>/dev/null; then echo "victima_viva=si"; kill $V; else echo "victima_viva=no"; fi
wait $V 2>/dev/null
true
