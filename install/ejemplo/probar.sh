#!/usr/bin/env bash
# The five TALOS checks on this knee, from the terminal. It leaves each receipt in recibos/.
# Exits with 0 if all five have given their receipt and none fails. The program: $TALOS, the one «talos preparar» set up or the one in the PATH.
set -u
cd "$(dirname "$0")" || exit 3
datos="${TALOS_DATOS:-${XDG_DATA_HOME:-$HOME/.local/share}/talos}"
talos="${TALOS:-$datos/bin/talos}"
[ -x "$talos" ] || talos=$(command -v talos) || { echo "talos was not found: run «talos preparar» first." >&2; exit 3; }
mal=0

# campo <receipt> <name> <indent>: the field at that depth (receipts are written with two spaces per level)
campo() { sed -n 's/^'"$3"'"'"$2"'": *"\([^"]*\)".*$/\1/p' "$1" | head -1; }

# correr <what> <command>: args/<what>.<command>.json → recibos/<what>.<command>.json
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
# The loads simula calculates and its receipt are inputs of aguanta: the loads are in the folder of its job.
correr conjunto simula && cp "$(campo recibos/conjunto.simula.json ruta_detalle '    ')/salida/cargas.json" cargas.json
correr conjunto aguanta
if [ "$mal" -eq 0 ]; then echo "The five checks have run and none fails."; else echo "Something has failed: see above and in recibos/." >&2; fi
exit "$mal"
