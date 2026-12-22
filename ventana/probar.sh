#!/usr/bin/env bash
# La puerta de la ventana: instalar, tipos, unitarias, construir, pruebas en Chromium y con la app
# Electron (las dos sin pantalla). Sale con el código del primer paso que falle.
#
#   bash probar.sh                 todo
#   bash probar.sh --sin-instalar  sin `npm ci` (con node_modules ya puesto)
#
# El CI solo corre los tipos y las unitarias: esto se corre en el equipo y su resultado se escribe en la PR (D-094).
set -u
cd "$(dirname "$0")"

instalar=1
for a in "$@"; do
  case "$a" in
    --sin-instalar) instalar=0 ;;
    *) echo "argumento desconocido: $a" >&2; exit 2 ;;
  esac
done

paso() {
  local nombre="$1"
  shift
  echo "== ${nombre}: $*"
  local t0=$SECONDS
  "$@"
  local salida=$?
  if [ "$salida" -ne 0 ]; then
    echo "== ${nombre}: FALLA (salida ${salida}, $((SECONDS - t0)) s)"
    exit "$salida"
  fi
  echo "== ${nombre}: bien ($((SECONDS - t0)) s)"
}

# Las pruebas no deben abrir nada en la pantalla de quien esté usando el equipo.
export DISPLAY= WAYLAND_DISPLAY=

if [ "$instalar" -eq 1 ]; then
  paso instalar npm ci --no-audit --no-fund
fi
paso tipos npm run --silent tipos
paso unitarias npm run --silent unidad
paso construir npm run --silent construir
paso navegador npx playwright test --config pruebas/navegador/playwright.config.ts
paso electron npx playwright test --config pruebas/electron/playwright.config.ts
echo "== todo bien"
