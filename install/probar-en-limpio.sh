#!/usr/bin/env bash
# La prueba entera de instalar TALOS, DENTRO de un Ubuntu recién instalado (máquina virtual) y como un usuario con sudo: hace lo
# que haría una persona con el paquete y su Bambu Studio, y los fallos (sin red, sin sitio, cortado a medias, paquete cambiado).
#
#   bash probar-en-limpio.sh <TALOS-….AppImage | TALOS-….deb> <BambuStudio.AppImage> [<carpeta de datos>]
#
# Baja lo de verdad (416 MB) e instala con apt lo que le pida «talos revisar»: solo en una máquina de pruebas. Con una carpeta de
# datos (TALOS_DATOS), todo va ahí. Cada cosa es una marca («bien: …» o «FALTA: …»); sale con 0 solo si están todas.
set -u
export LC_ALL=C.UTF-8
PAQUETE=$(realpath "$1"); BAMBU=$(realpath "$2"); AQUI=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 3 ] && export TALOS_DATOS="$3"
DATOS="${TALOS_DATOS:-$HOME/.local/share/talos}"
BIEN=0; FALTAN=()
paso() { echo; echo "== $(date '+%H:%M:%S') $*"; }
exigir() { local t=$1; shift; if "$@"; then BIEN=$((BIEN + 1)); echo "bien: $t"; else FALTAN+=("$t"); echo "FALTA: $t"; fi; }
no() { ! "$@"; }
tiene() { grep -qF -- "$2" <<< "$1"; }
# orden <salida esperada> <texto> orden…: corre, enseña lo que dice y exige el código.
DICHO=
orden() { local espera=$1 t=$2; shift 2; DICHO=$("$@" 2>&1 < /dev/null); local c=$?; echo "$DICHO" | tail -40; exigir "$t (sale con $c, se espera $espera)" [ "$c" -eq "$espera" ]; }
sin_red() { sudo unshare -n sudo -u "$USER" env HOME="$HOME" ${TALOS_DATOS:+TALOS_DATOS="$TALOS_DATOS"} "$@"; }

paso "el equipo"
. /etc/os-release; echo "$PRETTY_NAME, $(uname -r), $(nproc) núcleos, $(free -h | awk '/Mem/{print $2}'), libres $(df -h --output=avail "$HOME" | tail -1)"
for p in cargo rustc uv pip node talos; do exigir "sin $p" no command -v "$p"; done
exigir "sin el repo ni nada preparado" [ ! -e "$DATOS" ]

paso "instalar"
case "$PAQUETE" in
  *.deb) orden 0 "apt instala el .deb" sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$PAQUETE"; TALOS=/usr/bin/talos ;;
  *) mkdir -p "$HOME/Mis programas ñ"; TALOS="$HOME/Mis programas ñ/TALOS.AppImage"; cp "$PAQUETE" "$TALOS"; chmod +x "$TALOS"
    if ! ldconfig -p | grep -q libgtk-3.so.0; then
      echo "-- este Ubuntu no tiene escritorio: se ponen las bibliotecas que la ventana pide y un escritorio trae (el .deb las pide solo)"
      sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq libgtk-3-0t64 libnss3 libasound2t64 libgbm1 > /dev/null 2>&1
    fi ;;
esac
chmod +x "$BAMBU"

paso "revisar, antes de preparar"
t0=$(date +%s%N); "$TALOS" revisar > /dev/null 2>&1; echo "revisar tarda $((($(date +%s%N) - t0) / 1000000)) ms"
orden 1 "revisar dice que falta" "$TALOS" revisar
exigir "dice qué hacer" tiene "$DICHO" "talos preparar"
echo '{"solido": "a.step"}' > /tmp/medir.json
orden 3 "medir sin preparar no corre" "$TALOS" medir /tmp/medir.json --hasta-acabar
exigir "y manda a preparar" tiene "$DICHO" "talos preparar"

paso "preparar: sin permiso, sin red, sin sitio"
orden 2 "sin --si no hace nada" "$TALOS" preparar
exigir "dice cuánto baja y cuánto ocupa" tiene "$DICHO" "Ocupan:"
orden 2 "en una terminal pregunta, y con «n» no hace nada" bash -c 'printf "n\n" | script -qec "\"$1\" preparar" /dev/null' _ "$TALOS"
exigir "lo ha preguntado" tiene "$DICHO" "De acuerdo"
"$TALOS" revisar 2> /tmp/roto.txt | true; exigir "con la tubería cerrada no revienta" no grep -q panicked /tmp/roto.txt
orden 3 "sin red lo dice" sin_red "$TALOS" preparar --si
exigir "y no deja nada" [ ! -e "$DATOS" ]
mkdir -p /tmp/chico
sudo mount -t tmpfs -o size=500m,mode=777 tmpfs /tmp/chico
orden 4 "sin sitio lo dice antes de empezar" env TALOS_DATOS=/tmp/chico/talos "$TALOS" preparar --si
exigir "y no deja nada" [ -z "$(ls -A /tmp/chico)" ]

paso "cortado a medias, con SIGKILL, y otra vez"
"$TALOS" preparar --si --bambu "$BAMBU" > /tmp/cortado.txt 2>&1 < /dev/null &
for _ in $(seq 1 600); do [ "$(ls "$DATOS/descargas" 2>/dev/null | grep -vc parcial)" -ge 12 ] && break; sleep 0.2; done
pkill -KILL -x talos; wait; sleep 1
echo "bajado al cortar: $(du -sh "$DATOS/descargas" | cut -f1) en $(ls "$DATOS/descargas" | wc -l) ficheros"
exigir "cortado: no queda nada bajando" no pgrep -x 'curl|wget'
orden 1 "cortado: revisar dice que falta" "$TALOS" revisar
exigir "cortado: no parece listo" tiene "$DICHO" "FALTA  Python de TALOS"
"$TALOS" preparar --si > /tmp/cortado.txt 2>&1 < /dev/null &
for _ in $(seq 1 1200); do ls -d "$DATOS"/python/*.parcial/python/lib/python3.10/site-packages/numpy > /dev/null 2>&1 && break; sleep 0.1; done
pkill -KILL -x talos; wait; sleep 1
exigir "cortado montando: había algo a medias" [ -n "$(ls -d "$DATOS"/python/*.parcial 2>/dev/null)" ]
exigir "cortado montando: no sigue nadie escribiendo" no pgrep -f "$DATOS/python"
orden 1 "cortado montando: revisar dice que falta" "$TALOS" revisar
t0=$SECONDS
orden 0 "preparar otra vez acaba" "$TALOS" preparar --si --bambu "$BAMBU"
exigir "aprovecha lo bajado" tiene "$DICHO" "de antes"
exigir "no queda nada a medias" [ -z "$(find "$DATOS" -maxdepth 2 -name '*.parcial')" ]
echo "preparar (lo que faltaba): $((SECONDS - t0)) s; ocupa $(du -sm "$DATOS" | cut -f1) MB ($(du -s --block-size=1 "$DATOS"/python | cut -f1) bytes el Python)"
exigir "las descargas se borran" [ ! -e "$DATOS/descargas" ]
orden 0 "preparar con todo hecho, sin red" sin_red "$TALOS" preparar --si

paso "revisar, después"
"$TALOS" revisar | tee /tmp/revisar.txt
for _ in 1 2 3; do
  falta=$(grep -v bubblewrap /tmp/revisar.txt | grep -oP 'sudo apt install \K[^(]*')
  [ -n "$falta" ] || break
  echo "-- la persona instala lo que se le dice: $falta"
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $falta > /dev/null 2>&1
  "$TALOS" revisar | tee /tmp/revisar.txt
done
orden 0 "revisar: las cinco se pueden correr" "$TALOS" revisar
"$TALOS" revisar --json > /tmp/revision.json; exigir "y en JSON" python3 -c "import json; assert json.load(open('/tmp/revision.json'))['todo']"

paso "el ejemplo por la terminal"
P="$HOME/proyectos ñ/mi rodilla"
orden 0 "talos ejemplo" "$TALOS" ejemplo "$P"
orden 0 "las cinco pruebas por la terminal" "$P/probar.sh"
exigir "siete recibos y ninguno falla" [ "$(grep -lE '^  "veredicto": "(pasa|a_mirar)"' "$P"/recibos/*.json | wc -l)" -eq 7 ]

paso "el ejemplo por MCP, desde cero (otra carpeta de trabajos)"
Q="$HOME/proyectos ñ/por MCP"
orden 0 "talos ejemplo, otra vez" "$TALOS" ejemplo "$Q"
orden 0 "las cinco pruebas por MCP" env TALOS_ESTADO="$HOME/trabajos-mcp" python3 "$AQUI/cliente_mcp.py" --servidor "$DATOS/bin/talos-mcp" --proyecto "$Q"

paso "el paquete, por su cuenta"
orden 0 "el talos del paquete corre con lo preparado" bash -c 'cd "$1" && "$2" medir args/muslo.medir.json --hasta-acabar > /dev/null' _ "$P" "$TALOS"
exigir "los ejecutores no nombran el montaje del AppImage" no grep -q '\.mount_' "$DATOS/ejecutores.json"
orden 1 "con la carpeta de trabajos con espacios, revisar avisa de Bambu Studio" env TALOS_ESTADO="$HOME/mis trabajos" "$TALOS" revisar
exigir "y solo quita se_imprime" [ "$(grep -c '^  NO ' <<< "$DICHO")" -eq 1 ]

paso "un paquete nuevo con lo viejo preparado"
I="$DATOS/instalado.json"; cp "$I" /tmp/instalado.json
ID=$(sed -n 's/.*"paquete": "\(.*\)".*/\1/p' "$I")
sed -i "s/\"paquete\": \"$ID\"/\"paquete\": \"00000000000000ff\"/" "$I"; mv "$DATOS/programa/$ID" "$DATOS/programa/00000000000000ff"
orden 1 "revisar lo nota" "$TALOS" revisar
exigir "y lo dice" tiene "$DICHO" "Lo preparado es de otro TALOS"
orden 3 "y las pruebas no corren mezcladas" bash -c 'cd "$1" && "$2" medir args/muslo.medir.json --hasta-acabar' _ "$P" "$TALOS"
orden 0 "ponerlo al día no toca la red" sin_red "$TALOS" preparar --si
orden 0 "y vuelve a estar todo" "$TALOS" revisar

paso "disco lleno a mitad"
sudo mount -o remount,size=2500m /tmp/chico
TALOS_DATOS=/tmp/chico/talos "$TALOS" preparar --si > /tmp/lleno.txt 2>&1 < /dev/null & pid=$!
for _ in $(seq 1 600); do [ "$(ls /tmp/chico/talos/descargas 2>/dev/null | wc -l)" -ge 6 ] && break; sleep 0.2; done
fallocate -l "$(($(df --output=avail -B1 /tmp/chico | tail -1) - 120000000))" /tmp/chico/relleno
wait $pid; c=$?; tail -3 /tmp/lleno.txt
exigir "disco lleno: sale con 4 (salió con $c)" [ "$c" -eq 4 ]
orden 1 "disco lleno: no parece listo" env TALOS_DATOS=/tmp/chico/talos "$TALOS" revisar
rm /tmp/chico/relleno
TALOS_DATOS=/tmp/chico/talos "$TALOS" preparar --si > /tmp/lleno.txt 2>&1 < /dev/null & pid=$!
for _ in $(seq 1 1200); do grep -q Montando /tmp/lleno.txt && break; sleep 0.1; done
fallocate -l "$(($(df --output=avail -B1 /tmp/chico | tail -1) - 300000000))" /tmp/chico/relleno
wait $pid; c=$?; tail -2 /tmp/lleno.txt
exigir "disco lleno montando: sale con 4 (salió con $c)" [ "$c" -eq 4 ]
orden 1 "disco lleno montando: no parece listo" env TALOS_DATOS=/tmp/chico/talos "$TALOS" revisar
sudo umount /tmp/chico

paso "quitar"
orden 0 "talos quitar" "$TALOS" quitar
exigir "no queda nada en $DATOS" [ ! -e "$DATOS" ]
exigir "los proyectos siguen" [ -f "$P/recibos/conjunto.aguanta.json" ]

echo; echo "== $BIEN bien, ${#FALTAN[@]} faltan"; printf '   FALTA: %s\n' ${FALTAN[@]+"${FALTAN[@]}"}
[ "${#FALTAN[@]}" -eq 0 ]
