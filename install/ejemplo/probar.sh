#!/usr/bin/env bash
# Las cinco pruebas de TALOS sobre esta rodilla, por la terminal. Deja cada recibo en recibos/.
# Sale con 0 si las cinco han dado su recibo y ninguna falla. El programa: $TALOS, el del PATH o el que puso «talos preparar».
set -u
cd "$(dirname "$0")" || exit 3
datos="${TALOS_DATOS:-${XDG_DATA_HOME:-$HOME/.local/share}/talos}"
talos="${TALOS:-$datos/bin/talos}"
[ -x "$talos" ] || talos=$(command -v talos) || { echo "No encuentro talos: ejecuta antes «talos preparar»." >&2; exit 3; }
mal=0

# campo <recibo> <nombre> <sangría>: el de esa profundidad (los recibos salen con dos espacios por nivel)
campo() { sed -n 's/^'"$3"'"'"$2"'": *"\([^"]*\)".*$/\1/p' "$1" | head -1; }

# correr <qué> <orden>: args/<qué>.<orden>.json → recibos/<qué>.<orden>.json
correr() {
  local recibo="recibos/$1.$2.json" codigo inicio=$SECONDS
  "$talos" "$2" "args/$1.$2.json" --hasta-acabar > "$recibo"
  codigo=$?
  printf '%-10s %-9s %-13s %4s s  %s\n' "$2" "$1" "$(campo "$recibo" veredicto '  ')" "$((SECONDS - inicio))" "$(campo "$recibo" mensaje '  ')"
  [ "$codigo" -eq 0 ] || mal=1
  return "$codigo"
}

correr muslo se_imprime
correr tibia se_imprime
correr muslo medir
correr tibia medir
correr conjunto encaja
# Las cargas que calcula simula y su recibo son entradas de aguanta: las cargas están en la carpeta de su trabajo.
correr conjunto simula && cp "$(campo recibos/conjunto.simula.json ruta_detalle '    ')/salida/cargas.json" cargas.json
correr conjunto aguanta
if [ "$mal" -eq 0 ]; then echo "Las cinco pruebas han corrido y ninguna falla."; else echo "Algo ha fallado: míralo arriba y en recibos/." >&2; fi
exit "$mal"
