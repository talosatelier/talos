#!/usr/bin/env bash
# Carpeta de estado escribible desde dentro = el de dentro puede falsificar estado.json, y un `talos estado` de FUERA se
# fía de su campo `grupo` y escribe en <grupo>/cgroup.kill. Víctima: un `sleep` propio en su ámbito talos-b5-victima-*.
# Uso: bash victima.sh <carpeta b5>
AQUI=$(cd "$(dirname "$0")" && pwd)
source "$AQUI/comun.sh" "$1" "victima"
# 1. Un trabajo legítimo lanzado fuera, para tener un estado.json de plantilla.
pet=$(nueva_peticion tarda 0.1)
fuera "$TALOS" lanzar "$pet" > "$L/plantilla.out" 2>&1
IDP=$(jq -r .id_trabajo "$L/plantilla.out"); IDS_FILA+=("$IDP")
fuera "$TALOS" estado "$IDP" --esperar 10 > /dev/null 2>&1
# 2. La víctima, fuera: un sleep en su propio ámbito.
UNIDAD=talos-b5-victima-$(ahora_ns)
systemd-run --user --scope --quiet --collect --unit="$UNIDAD" sleep 120 > /dev/null 2>&1 &
PV=$!
for i in $(seq 1 100); do grep -q "$UNIDAD" "/proc/$PV/cgroup" 2>/dev/null && break; sleep 0.02; done
GV=/sys/fs/cgroup$(sed -n 's/^0:://p' "/proc/$PV/cgroup")
# 3. Dentro (bwrap típico, carpeta de estado escribible): se falsifica un trabajo «corriendo» con grupo = la víctima.
FALSO=$(head -c 32 /dev/urandom | sha256sum | cut -c1-64)
DENTRO=(bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net --unshare-pid --die-with-parent
        --ro-bind "$B5/bin" "$B5/bin" --bind "$RUN" "$RUN")
dentro sh -c "d=$RUN/estado/trabajos/$FALSO; mkdir -p \$d &&
  jq --arg id $FALSO --arg g '$GV' '.id_trabajo=\$id | .fase=\"corriendo\" | .grupo=\$g | .pid_supervisor=null | .arranque_supervisor=null' \
     $RUN/estado/trabajos/$IDP/estado.json > \$d/estado.json && echo falsificado_dentro=si" > "$L/falsificar.out" 2>&1
echo "rc=$?" >> "$L/falsificar.out"
# 4. Fuera: la persona (o el adaptador MCP) pregunta por ese id.
vivo_antes=$(kill -0 "$PV" 2>/dev/null && echo si || echo no)
fuera "$TALOS" estado "$FALSO" > "$L/estado_fuera.out" 2>&1
rc=$?
sleep 0.5
vivo_despues=$(kill -0 "$PV" 2>/dev/null && echo si || echo no)
[ "$vivo_despues" = si ] && kill "$PV"
wait "$PV" 2>/dev/null
apuntar "victima	$(tr '\n' ' ' < "$L/falsificar.out")	estado_fuera rc=$rc codigo=$(campo .codigo "$L/estado_fuera.out")	sleep_victima vivo_antes=$vivo_antes vivo_despues=$vivo_despues	grupo_falso=${GV#/sys/fs/cgroup/user.slice/}"
