#!/usr/bin/env bash
# The five TALOS checks on this knee, from the terminal. It leaves each receipt in receipts/.
# Exits with 0 if all five have given their receipt and none fails. The program: $TALOS, the one «talos setup» set up or the one in the PATH.
set -u
cd "$(dirname "$0")" || exit 3
datos="${TALOS_DATA:-${XDG_DATA_HOME:-$HOME/.local/share}/talos}"
talos="${TALOS:-$datos/bin/talos}"
[ -x "$talos" ] || talos=$(command -v talos) || { echo "talos was not found: run «talos setup» first." >&2; exit 3; }
mal=0

# campo <receipt> <name> <indent>: the field at that depth (receipts are written with two spaces per level)
campo() { sed -n 's/^'"$3"'"'"$2"'": *"\([^"]*\)".*$/\1/p' "$1" | head -1; }

# correr <what> <command>: args/<what>.<command>.json → receipts/<what>.<command>.json
correr() {
  local recibo="receipts/$1.$2.json" codigo inicio=$SECONDS
  "$talos" "$2" "args/$1.$2.json" --until-done > "$recibo"
  codigo=$?
  printf '%-10s %-9s %-13s %4s s  %s\n' "$2" "$1" "$(campo "$recibo" verdict '  ')" "$((SECONDS - inicio))" "$(campo "$recibo" message '  ')"
  [ "$codigo" -eq 0 ] || mal=1
  return "$codigo"
}

correr muslo prints
correr tibia prints
correr muslo measure
correr tibia measure
correr assembly fits
# The loads that simulate calculates and its receipt are inputs of holds: the loads are in the folder of its job.
correr assembly simulate && cp "$(campo receipts/assembly.simulate.json detail_path '    ')/output/loads.json" loads.json
correr assembly holds
if [ "$mal" -eq 0 ]; then echo "The five checks have run and none fails."; else echo "Something has failed: see above and in receipts/." >&2; fi
exit "$mal"
