#!/usr/bin/env bash
# La prueba entera de instalar TALOS, DENTRO de un Ubuntu recién instalado (máquina virtual) y como un usuario con sudo: hace lo
# que haría una persona con el paquete y su Bambu Studio, y los fallos (sin red, sin sitio, cortado a medias, paquete cambiado).
#
#   bash probar-en-limpio.sh <TALOS-….AppImage | TALOS-….deb> <BambuStudio.AppImage> [<carpeta de datos>]
#
# Baja lo de verdad (416 MB) e instala con apt lo que le pida «talos revisar»: solo en una máquina de pruebas. Con una carpeta de
# datos (TALOS_DATOS), todo va ahí. Cada cosa es una marca («ok: …» o «MISSING: …»); sale con 0 solo si están todas.
set -u
export LC_ALL=C.UTF-8
PAQUETE=$(realpath "$1"); BAMBU=$(realpath "$2"); AQUI=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 3 ] && export TALOS_DATOS="$3"
DATOS="${TALOS_DATOS:-$HOME/.local/share/talos}"
BIEN=0; FALTAN=()
paso() { echo; echo "== $(date '+%H:%M:%S') $*"; }
exigir() { local t=$1; shift; if "$@"; then BIEN=$((BIEN + 1)); echo "ok: $t"; else FALTAN+=("$t"); echo "MISSING: $t"; fi; }
no() { ! "$@"; }
tiene() { grep -qF -- "$2" <<< "$1"; }
# orden <salida esperada> <texto> orden…: corre, enseña lo que dice y exige el código.
DICHO=
orden() { local espera=$1 t=$2; shift 2; DICHO=$("$@" 2>&1 < /dev/null); local c=$?; echo "$DICHO" | tail -40; exigir "$t (exits with $c, expected $espera)" [ "$c" -eq "$espera" ]; }
sin_red() { sudo unshare -n sudo -u "$USER" env HOME="$HOME" ${TALOS_DATOS:+TALOS_DATOS="$TALOS_DATOS"} "$@"; }

paso "the computer"
. /etc/os-release; echo "$PRETTY_NAME, $(uname -r), $(nproc) cores, $(free -h | awk '/Mem/{print $2}'), free $(df -h --output=avail "$HOME" | tail -1)"
for p in cargo rustc uv pip node talos; do exigir "without $p" no command -v "$p"; done
exigir "without the repo or anything set up" [ ! -e "$DATOS" ]

paso "installing"
case "$PAQUETE" in
  *.deb) orden 0 "apt installs the .deb" sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$PAQUETE"; TALOS=/usr/bin/talos ;;
  *) mkdir -p "$HOME/Mis programas ñ"; TALOS="$HOME/Mis programas ñ/TALOS.AppImage"; cp "$PAQUETE" "$TALOS"; chmod +x "$TALOS"
    if ! ldconfig -p | grep -q libgtk-3.so.0; then
      echo "-- this Ubuntu has no desktop: installing the libraries that the app needs and a desktop brings (the .deb asks for them itself)"
      sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq libgtk-3-0t64 libnss3 libasound2t64 libgbm1 > /dev/null 2>&1
    fi ;;
esac
chmod +x "$BAMBU"

paso "revisar, before preparar"
t0=$(date +%s%N); "$TALOS" revisar > /dev/null 2>&1; echo "revisar takes $((($(date +%s%N) - t0) / 1000000)) ms"
orden 1 "revisar says something is missing" "$TALOS" revisar
exigir "it says what to do" tiene "$DICHO" "talos preparar"
echo '{"solido": "a.step"}' > /tmp/medir.json
orden 3 "medir does not run before setting up" "$TALOS" medir /tmp/medir.json --hasta-acabar
exigir "and sends the person to preparar" tiene "$DICHO" "talos preparar"

paso "preparar: without permission, without network, without space"
orden 2 "without --si it does nothing" "$TALOS" preparar
exigir "it says how much it downloads and how much space it takes" tiene "$DICHO" "On disk:"
orden 2 "in a terminal it asks, and with «n» it does nothing" bash -c 'printf "n\n" | script -qec "\"$1\" preparar" /dev/null' _ "$TALOS"
exigir "it asked" tiene "$DICHO" "All right"
"$TALOS" revisar 2> /tmp/roto.txt | true; exigir "with the pipe closed it does not crash" no grep -q panicked /tmp/roto.txt
orden 3 "without network it says so" sin_red "$TALOS" preparar --si
exigir "and it leaves nothing" [ ! -e "$DATOS" ]
mkdir -p /tmp/chico
sudo mount -t tmpfs -o size=500m,mode=777 tmpfs /tmp/chico
orden 4 "without space it says so before starting" env TALOS_DATOS=/tmp/chico/talos "$TALOS" preparar --si
exigir "and it leaves nothing" [ -z "$(ls -A /tmp/chico)" ]

paso "cut halfway, with SIGKILL, and again"
"$TALOS" preparar --si --bambu "$BAMBU" > /tmp/cortado.txt 2>&1 < /dev/null &
for _ in $(seq 1 600); do [ "$(ls "$DATOS/descargas" 2>/dev/null | grep -vc parcial)" -ge 12 ] && break; sleep 0.2; done
pkill -KILL -x talos; wait; sleep 1
echo "downloaded when cut: $(du -sh "$DATOS/descargas" | cut -f1) in $(ls "$DATOS/descargas" | wc -l) files"
exigir "cut: nothing is still downloading" no pgrep -x 'curl|wget'
orden 1 "cut: revisar says something is missing" "$TALOS" revisar
exigir "cut: it does not look ready" tiene "$DICHO" "MISSING  TALOS Python"
"$TALOS" preparar --si > /tmp/cortado.txt 2>&1 < /dev/null &
for _ in $(seq 1 1200); do ls -d "$DATOS"/python/*.parcial/python/lib/python3.10/site-packages/numpy > /dev/null 2>&1 && break; sleep 0.1; done
pkill -KILL -x talos; wait; sleep 1
exigir "cut while setting up: there was something half done" [ -n "$(ls -d "$DATOS"/python/*.parcial 2>/dev/null)" ]
exigir "cut while setting up: nobody is still writing" no pgrep -f "$DATOS/python"
orden 1 "cut while setting up: revisar says something is missing" "$TALOS" revisar
t0=$SECONDS
orden 0 "preparar again finishes" "$TALOS" preparar --si --bambu "$BAMBU"
exigir "it uses what was already downloaded" tiene "$DICHO" "from before"
exigir "nothing is left half done" [ -z "$(find "$DATOS" -maxdepth 2 -name '*.parcial')" ]
echo "preparar (what was missing): $((SECONDS - t0)) s; takes $(du -sm "$DATOS" | cut -f1) MB ($(du -s --block-size=1 "$DATOS"/python | cut -f1) bytes for Python)"
exigir "the downloads are deleted" [ ! -e "$DATOS/descargas" ]
orden 0 "preparar with everything done, without network" sin_red "$TALOS" preparar --si

paso "revisar, afterwards"
"$TALOS" revisar | tee /tmp/revisar.txt
for _ in 1 2 3; do
  falta=$(grep -v bubblewrap /tmp/revisar.txt | grep -oP 'sudo apt install \K[^(]*')
  [ -n "$falta" ] || break
  echo "-- the person installs what they are told: $falta"
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $falta > /dev/null 2>&1
  "$TALOS" revisar | tee /tmp/revisar.txt
done
orden 0 "revisar: the five checks can be run" "$TALOS" revisar
"$TALOS" revisar --json > /tmp/revision.json; exigir "and as JSON" python3 -c "import json; assert json.load(open('/tmp/revision.json'))['todo']"

paso "the example through the terminal"
P="$HOME/proyectos ñ/mi rodilla"
orden 0 "talos ejemplo" "$TALOS" ejemplo "$P"
orden 0 "the five checks through the terminal" "$P/probar.sh"
exigir "seven receipts and none fails" [ "$(grep -lE '^  "veredicto": "(pasa|a_mirar)"' "$P"/recibos/*.json | wc -l)" -eq 7 ]

paso "the example through MCP, from scratch (another jobs folder)"
Q="$HOME/proyectos ñ/por MCP"
orden 0 "talos ejemplo, again" "$TALOS" ejemplo "$Q"
orden 0 "the five checks through MCP" env TALOS_ESTADO="$HOME/trabajos-mcp" python3 "$AQUI/cliente_mcp.py" --servidor "$DATOS/bin/talos-mcp" --proyecto "$Q"

paso "the package, on its own"
orden 0 "the talos of the package runs with what was set up" bash -c 'cd "$1" && "$2" medir args/muslo.medir.json --hasta-acabar > /dev/null' _ "$P" "$TALOS"
exigir "the executors do not name the mount of the AppImage" no grep -q '\.mount_' "$DATOS/ejecutores.json"
orden 1 "with spaces in the jobs folder, revisar warns about Bambu Studio" env TALOS_ESTADO="$HOME/mis trabajos" "$TALOS" revisar
exigir "and it only takes away se_imprime" [ "$(grep -c '^  NO ' <<< "$DICHO")" -eq 1 ]

paso "a new package with the old one set up"
I="$DATOS/instalado.json"; cp "$I" /tmp/instalado.json
ID=$(sed -n 's/.*"paquete": "\(.*\)".*/\1/p' "$I")
sed -i "s/\"paquete\": \"$ID\"/\"paquete\": \"00000000000000ff\"/" "$I"; mv "$DATOS/programa/$ID" "$DATOS/programa/00000000000000ff"
orden 1 "revisar notices it" "$TALOS" revisar
exigir "and says so" tiene "$DICHO" "What is set up is from another TALOS"
orden 3 "and the checks do not run mixed" bash -c 'cd "$1" && "$2" medir args/muslo.medir.json --hasta-acabar' _ "$P" "$TALOS"
orden 0 "updating it does not touch the network" sin_red "$TALOS" preparar --si
orden 0 "and everything is there again" "$TALOS" revisar

paso "disk full halfway"
sudo mount -o remount,size=2500m /tmp/chico
TALOS_DATOS=/tmp/chico/talos "$TALOS" preparar --si > /tmp/lleno.txt 2>&1 < /dev/null & pid=$!
for _ in $(seq 1 600); do [ "$(ls /tmp/chico/talos/descargas 2>/dev/null | wc -l)" -ge 6 ] && break; sleep 0.2; done
fallocate -l "$(($(df --output=avail -B1 /tmp/chico | tail -1) - 120000000))" /tmp/chico/relleno
wait $pid; c=$?; tail -3 /tmp/lleno.txt
exigir "disk full: exits with 4 (it exited with $c)" [ "$c" -eq 4 ]
orden 1 "disk full: it does not look ready" env TALOS_DATOS=/tmp/chico/talos "$TALOS" revisar
rm /tmp/chico/relleno
TALOS_DATOS=/tmp/chico/talos "$TALOS" preparar --si > /tmp/lleno.txt 2>&1 < /dev/null & pid=$!
for _ in $(seq 1 1200); do grep -q "Setting up" /tmp/lleno.txt && break; sleep 0.1; done
fallocate -l "$(($(df --output=avail -B1 /tmp/chico | tail -1) - 300000000))" /tmp/chico/relleno
wait $pid; c=$?; tail -2 /tmp/lleno.txt
exigir "disk full while setting up: exits with 4 (it exited with $c)" [ "$c" -eq 4 ]
orden 1 "disk full while setting up: it does not look ready" env TALOS_DATOS=/tmp/chico/talos "$TALOS" revisar
sudo umount /tmp/chico

paso "uninstalling"
orden 0 "talos quitar" "$TALOS" quitar
exigir "nothing is left in $DATOS" [ ! -e "$DATOS" ]
exigir "the projects are still there" [ -f "$P/recibos/conjunto.aguanta.json" ]

echo; echo "== $BIEN ok, ${#FALTAN[@]} missing"; printf '   MISSING: %s\n' ${FALTAN[@]+"${FALTAN[@]}"}
[ "${#FALTAN[@]}" -eq 0 ]
