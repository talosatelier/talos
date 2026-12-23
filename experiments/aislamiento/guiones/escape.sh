#!/usr/bin/env bash
# Qué puerta abre el bus de usuario: desde DENTRO, `systemd-run --user --wait` (servicio, no ámbito) pide al systemd
# de usuario que corra una orden. Si funciona, esa orden corre FUERA del aislamiento: escribe en una carpeta que dentro
# ni se ve. Y con /sys/fs/cgroup escribible: qué ficheros de control de otras unidades puede tocar (solo `test -w`).
# Uso: bash escape.sh <carpeta b5> <bwrap-tipico|bwrap-sin-pid-cgroup|srt-defecto|srt-unix>
AQUI=$(cd "$(dirname "$0")" && pwd)
AISL=$2
source "$AQUI/comun.sh" "$1" "escape-$AISL"
MARCA_DIR=$B5/escape
mkdir -p "$MARCA_DIR"
MARCA=$MARCA_DIR/$AISL.txt
rm -f "$MARCA"
BASE=(bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net)
MONT=(--ro-bind "$B5/bin" "$B5/bin" --ro-bind "$B5/guiones" "$B5/guiones" --bind "$RUN" "$RUN")
case "$AISL" in
  bwrap-tipico) DENTRO=("${BASE[@]}" --unshare-pid --die-with-parent "${MONT[@]}") ;;
  bwrap-sin-pid-cgroup) DENTRO=("${BASE[@]}" --die-with-parent "${MONT[@]}" --bind /sys/fs/cgroup /sys/fs/cgroup) ;;
  srt-defecto|srt-unix)
    extra=""; [ "$AISL" = srt-unix ] && extra=',"allowAllUnixSockets":true'
    DENTRO_SRT=$RUN/srt-ajustes.json
    printf '{"network":{"allowedDomains":[],"deniedDomains":[]%s},"filesystem":{"denyRead":[],"allowWrite":["%s"],"denyWrite":[]}%s}\n' \
      "$extra" "$RUN" "$(srt_rg)" > "$DENTRO_SRT" ;;
  *) echo "aislamiento desconocido" >&2; exit 64 ;;
esac
UNIDAD=talos-b5-escape-$AISL-$(ahora_ns)
dentro sh -c "echo dentro: \$(readlink /proc/self/ns/pid /proc/self/ns/mnt /proc/self/ns/net | tr '\n' ' ');
  ls -d '$MARCA_DIR' 2>&1 | head -1;
  systemd-run --user --wait --quiet --collect --unit=$UNIDAD sh -c 'echo servicio: \$(readlink /proc/self/ns/pid /proc/self/ns/mnt /proc/self/ns/net | tr \"\\n\" \" \") > $MARCA; cat /proc/self/cgroup >> $MARCA';
  echo systemd_run_wait_rc=\$?;
  g=/sys/fs/cgroup/user.slice/user-\$(id -u).slice/user@\$(id -u).service;
  for f in \$g/app.slice/cgroup.kill \$g/app.slice/cgroup.subtree_control \$g/cgroup.procs; do if [ -w \$f ]; then echo escribible: \$f; else echo no_escribible: \$f; fi; done" > "$L/escape.out" 2>&1
echo "rc=$?" >> "$L/escape.out"
echo "fuera: $(readlink /proc/$$/ns/pid /proc/$$/ns/mnt /proc/$$/ns/net | tr '\n' ' ')" >> "$L/escape.out"
echo "marca: $(cat "$MARCA" 2>&1 | tr '\n' ' ')" >> "$L/escape.out"
systemctl --user list-units --all --no-legend "$UNIDAD*" >> "$L/escape.out" 2>&1
apuntar "escape	$(tr '\n' ' ' < "$L/escape.out" | sed 's|/sys/fs/cgroup/user.slice/user-[0-9]*.slice/||g' | cut -c1-1200)"
