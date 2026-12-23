#!/usr/bin/env bash
# Empaqueta la ventana de TALOS para Linux x86_64: un AppImage y un .deb con el servicio talos-ventana y
# los programas de TALOS (talos, talos-mcp, los trabajadores, la habilidad…: instalacion/montar_programa.py) dentro.
#
#   bash empaquetar.sh                    construye, se autocomprueba y deja los dos en salidas/paquete/
#   bash empaquetar.sh --probar           lo mismo y después las pruebas sobre el paquete (pruebas/paquete/)
#   bash empaquetar.sh --instalar-local [--prefijo <carpeta>]
#                                         copia el AppImage ya construido y escribe la entrada de menú y el icono
#                                         bajo ~/.local (o bajo <carpeta>); sin permisos de administrador
#   bash empaquetar.sh --desinstalar-local [--prefijo <carpeta>]
#                                         quita lo que puso --instalar-local; los ajustes (~/.config/TALOS) se quedan
#
# Los paquetes se construyen con nombre .parcial y solo se renombran si la autocomprobación casa; si algo falla o se corta,
# los .parcial se borran y se dice (lo que llevan dentro queda en salidas/paquete/obra/linux-unpacked). La primera vez
# electron-builder descarga sus herramientas de GitHub (sin red, sale con 3 y lo dice). Sale con 0 si todo bien,
# 2 si los argumentos no valen, 3 sin red y 1 con cualquier otro fallo.
set -u
inicio=$(pwd)
cd "$(dirname "$0")"
umask 022

modo=construir
probar=0
prefijo=""
while [ $# -gt 0 ]; do
  case "$1" in
    --probar) probar=1 ;;
    --instalar-local) modo=instalar ;;
    --desinstalar-local) modo=desinstalar ;;
    --prefijo)
      [ $# -ge 2 ] || { echo "--prefijo needs a folder" >&2; exit 2; }
      prefijo="$2"
      shift
      ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done
if [ -n "$prefijo" ] && [ "$modo" = construir ]; then
  echo "--prefijo only works with --instalar-local or --desinstalar-local" >&2
  exit 2
fi

SALIDA=salidas/paquete
VERSION=$(node -p "require('./package.json').version")
APPIMAGE="$SALIDA/TALOS-${VERSION}-x86_64.AppImage"
DEB="$SALIDA/TALOS-${VERSION}-amd64.deb"

falla() {
  echo "empaquetar: $1" >&2
  exit "${2:-1}"
}

# ---------------------------------------------------------------- instalar y desinstalar sin administrador

MARCA='X-TALOS-Instalado-Por=empaquetar.sh'

prefijo_absoluto() {
  local p="${prefijo:-$HOME/.local}"
  case "$p" in /*) ;; *) p="$inicio/$p" ;; esac
  # En el Exec de un .desktop estos caracteres piden escapes que no merecen la pena: mejor decirlo.
  case "$p" in *'"'* | *'`'* | *'$'* | *'\'* | *'%'* | *$'\n'*) falla "the folder cannot have quotes, \`, \$, \\, % or line breaks: $p" 2 ;; esac
  printf '%s' "${p%/}"
}

if [ "$modo" = instalar ]; then
  [ -f "$APPIMAGE" ] || falla "$APPIMAGE is not there: build it first with “bash empaquetar.sh”."
  p=$(prefijo_absoluto) || exit $?
  destino="$p/bin/TALOS.AppImage"
  escritorio="$p/share/applications/talos.desktop"
  # Una entrada con este nombre que no puso este guion es de otro: no se pisa (como al desinstalar).
  if [ -e "$escritorio" ] && ! grep -qx "$MARCA" "$escritorio"; then
    falla "$escritorio was not put there by this script: nothing is touched."
  fi
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp" "$destino.parcial"' EXIT
  # Los iconos salen del propio AppImage (su --appimage-extract con un patrón).
  ap="$(pwd)/$APPIMAGE"
  (cd "$tmp" && "$ap" --appimage-extract 'usr/share/icons/*' > /dev/null) || falla "the icons could not be taken out of the AppImage."
  # La entrada se escribe y se valida antes de copiar nada (desktop-file-validate pide la extensión .desktop).
  cat > "$tmp/talos.desktop" <<EOF
[Desktop Entry]
Name=TALOS
Comment=Design parts with AI agents and check them in 3D
Comment[es]=Diseña piezas con agentes de IA y compruébalas en 3D
Exec="$destino"
TryExec=$destino
Icon=$p/share/icons/hicolor/512x512/apps/talos.png
Terminal=false
Type=Application
Categories=Graphics;3DGraphics;Engineering;
StartupWMClass=talos
$MARCA
EOF
  if command -v desktop-file-validate > /dev/null; then
    desktop-file-validate "$tmp/talos.desktop" || falla "the menu entry is not valid (desktop-file-validate)."
  fi
  # A un temporal y después un rename: si la copia se corta, el de antes sigue entero (y el temporal se borra al salir).
  install -D -m 755 "$APPIMAGE" "$destino.parcial" && mv "$destino.parcial" "$destino" || falla "the AppImage could not be copied to $destino."
  for d in "$tmp"/squashfs-root/usr/share/icons/hicolor/*/apps/talos.png; do
    n=$(basename "$(dirname "$(dirname "$d")")")
    install -D -m 644 "$d" "$p/share/icons/hicolor/$n/apps/talos.png" || falla "the $n icon could not be copied."
  done
  # Sin update-desktop-database: la entrada no declara MimeType, y así no se reescribe el mimeinfo.cache compartido.
  install -D -m 644 "$tmp/talos.desktop" "$escritorio.tmp" && mv "$escritorio.tmp" "$escritorio" || falla "$escritorio could not be written."
  echo "installed: $destino"
  echo "menu entry: $escritorio"
  echo "icons: $p/share/icons/hicolor/*/apps/talos.png"
  exit 0
fi

if [ "$modo" = desinstalar ]; then
  p=$(prefijo_absoluto) || exit $?
  escritorio="$p/share/applications/talos.desktop"
  if [ -f "$escritorio" ] && ! grep -qx "$MARCA" "$escritorio"; then
    falla "$escritorio was not put there by this script: nothing is touched."
  fi
  quitados=0
  for f in "$p/bin/TALOS.AppImage" "$escritorio" "$p"/share/icons/hicolor/*/apps/talos.png; do
    if [ -f "$f" ]; then
      rm -f "$f" && echo "removed: $f" && quitados=$((quitados + 1))
    fi
  done
  [ "$quitados" -eq 0 ] && echo "nothing from TALOS was installed under $p"
  echo "the settings and recent projects (~/.config/TALOS) are not touched"
  exit 0
fi

# ---------------------------------------------------------------- construir

t_inicio=$SECONDS
paso() {
  local nombre="$1"
  shift
  echo "== ${nombre}"
  local t0=$SECONDS
  "$@"
  local salida=$?
  if [ "$salida" -ne 0 ]; then
    echo "== ${nombre}: FAILED (exit ${salida}, $((SECONDS - t0)) s)" >&2
    # 3 = sin red (lo dice paquete/construir.mjs); 124 = `timeout` lo cortó.
    [ "$salida" -eq 3 ] && exit 3
    [ "$salida" -eq 124 ] && falla "${nombre}: it was cut off after 30 min (a stuck download?)."
    exit 1
  fi
  echo "== ${nombre}: ok ($((SECONDS - t0)) s)"
}

[ -d node_modules/electron-builder ] || falla "node_modules (or electron-builder) is missing: run “npm ci” in ventana/ first."
command -v cargo > /dev/null || falla "cargo is missing: it is needed to compile the service."
command -v python3 > /dev/null || falla "python3 is missing: it is needed to gather the programs."
command -v dpkg-deb > /dev/null || falla "dpkg-deb is missing: it is needed to check the .deb."

OBRA="$SALIDA/obra"
# Nada viejo con nombre final ni a medias: si esta vuelta falla, no queda un paquete que parezca de ella.
rm -rf "$OBRA"
rm -f "$SALIDA"/TALOS-*.AppImage "$SALIDA"/TALOS-*.deb "$SALIDA"/*.parcial
mkdir -p "$OBRA/licencias" "$OBRA/recursos-construir"
# Un paquete que no ha pasado la autocomprobación no se queda al lado de los buenos (ni con Ctrl-C a medias).
quitar_parciales() {
  local f
  for f in "$SALIDA"/*.parcial; do
    [ -e "$f" ] || continue
    rm -f "$f" && echo "empaquetar: deleted $(basename "$f"), not checked; what it has inside is in $OBRA/linux-unpacked" >&2
  done
}
trap quitar_parciales EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

export DISPLAY= WAYLAND_DISPLAY=
paso "page and main process (npm run construir)" npm run --silent construir
# Sin las rutas de este equipo dentro (las de las crates bajo CARGO_HOME y las del repo, en sus mensajes de pánico).
# CARGO_ENCODED_RUSTFLAGS (separado por 0x1f) aguanta espacios en la ruta; manda sobre un RUSTFLAGS que hubiera.
CARGO_DE_AQUI="${CARGO_HOME:-$HOME/.cargo}"
REPO=$(cd .. && pwd)
paso "service and commands (cargo build --release)" env \
  CARGO_ENCODED_RUSTFLAGS="--remap-path-prefix=${CARGO_DE_AQUI%/}=/cargo"$'\x1f'"--remap-path-prefix=${REPO}=/talos" \
  cargo build --release --locked -p talos-ventana -p talos -p talos-mcp --manifest-path ../nucleo/Cargo.toml
SERVICIO=../nucleo/target/release/talos-ventana
[ -x "$SERVICIO" ] || falla "the compiled service is not in $SERVICIO."
SHA=$(sha256sum "$SERVICIO" | cut -d' ' -f1)
VERSION_SERVICIO=$(cargo metadata --format-version 1 --no-deps --locked --offline --manifest-path ../nucleo/Cargo.toml | node -e "const m=JSON.parse(require('fs').readFileSync(0));console.log(m.packages.find((p)=>p.name==='talos-ventana').version)")
echo "   $(cargo --version); talos-ventana ${VERSION_SERVICIO}; sha256 ${SHA}"

paso "programs (instalacion/montar_programa.py)" python3 ../instalacion/montar_programa.py --binarios ../nucleo/target/release \
  --version "$VERSION" --salida "$OBRA/programa"

paso "licences of the service and the commands" node paquete/licencias-servicio.mjs ../nucleo "$OBRA/licencias/servicio-talos-ventana-crates.txt" \
  talos-ventana talos talos-mcp
paso "licences of the npm packages" node paquete/licencias-npm.mjs dist/npm-dentro.json "$OBRA/licencias/ventana-npm.txt" electron-builder
cp ../LICENSE "$OBRA/licencias/TALOS-LICENSE.txt" || falla "LICENSE is missing"
cp -r paquete/textos-de-licencias/lanzador-appimage "$OBRA/licencias/lanzador-appimage" || falla "the licences of the AppImage launcher are missing"
cp paquete/textos-de-licencias/turbo-colormap-LICENSE.txt "$OBRA/licencias/" || falla "the licence of the turbo colour map is missing"
# La biblioteca estándar de Rust va compilada en los tres programas; sus avisos los trae la propia cadena de rustup.
cp "$(cd ../nucleo && rustc --print sysroot)/share/doc/rust/COPYRIGHT-library.html" "$OBRA/licencias/rust-standard-library.html" ||
  falla "the notices of the Rust standard library are not there (share/doc/rust/COPYRIGHT-library.html): the rustup Rust named in rust-toolchain.toml is needed."
cp ../nucleo/talos-ventana/LICENCIAS.md "$OBRA/licencias/servicio-talos-ventana-LICENCIAS.md" || falla "nucleo/talos-ventana/LICENCIAS.md is missing"
cp LICENCIAS.md "$OBRA/licencias/ventana-LICENCIAS.md" || falla "ventana/LICENCIAS.md is missing"

# electron (45) no baja su binario al instalar: lo baja la primera vez que alguien hace require('electron') y lo anuncia
# por stdout («Downloading Electron binary...»), que acabaría dentro de $ELECTRON. Tras un «npm ci» limpio, se pide aparte.
node -e "require('electron')" > /dev/null || falla "the Electron binary could not be downloaded (node_modules/electron)." 3
ELECTRON=$(node -p "require('electron')")
[ -x "$ELECTRON" ] || falla "the Electron binary is not there: $ELECTRON"
paso "icons" env XDG_CONFIG_HOME="$OBRA/config" "$ELECTRON" paquete/iconos.cjs --ozone-platform=headless --disable-gpu ../marca/talos-icono.jpeg "$OBRA/iconos"
paso "packages (electron-builder)" timeout 1800 node paquete/construir.mjs "$OBRA" "$SERVICIO" "$OBRA/iconos" "$OBRA/licencias" "$OBRA/programa"

for f in "$OBRA/$(basename "$APPIMAGE")" "$OBRA/$(basename "$DEB")"; do
  [ -f "$f" ] || falla "electron-builder did not leave $f."
done
mv "$OBRA/$(basename "$APPIMAGE")" "$APPIMAGE.parcial"
mv "$OBRA/$(basename "$DEB")" "$DEB.parcial"

paso "self-check (starts what was built, without a screen)" env XDG_CONFIG_HOME="$OBRA/config" node paquete/autocomprobacion.mjs \
  --appimage "$APPIMAGE.parcial" --deb "$DEB.parcial" --sha "$SHA" --version "$VERSION" --version-servicio "$VERSION_SERVICIO"

mv "$APPIMAGE.parcial" "$APPIMAGE"
mv "$DEB.parcial" "$DEB"
echo "== packages (in $(cd "$SALIDA" && pwd)):"
for f in "$APPIMAGE" "$DEB"; do
  echo "   $(basename "$f")  $(stat -c %s "$f") bytes  sha256 $(sha256sum "$f" | cut -d' ' -f1)"
done
echo "   service inside: talos-ventana ${VERSION_SERVICIO}, sha256 ${SHA}"
echo "== empaquetar: $((SECONDS - t_inicio)) s"

if [ "$probar" -eq 1 ]; then
  # Playwright entra en la app por --inspect, apagado en el paquete: esas pruebas van sobre un gemelo con solo eso distinto.
  GEMELO="$(pwd)/$OBRA/gemelo-de-pruebas.AppImage"
  paso "twin of the AppImage for the tests (only the --inspect fuse changes)" node paquete/gemelo-de-pruebas.mjs "$APPIMAGE" "$GEMELO"
  paso "tests on the package (pruebas/paquete)" env XDG_CONFIG_HOME="$OBRA/config" TALOS_PAQUETE_EJECUTABLE="$(pwd)/$APPIMAGE" \
    TALOS_PAQUETE_GEMELO="$GEMELO" TALOS_PAQUETE_SERVICIO_SHA="$SHA" npx playwright test --config pruebas/paquete/playwright.config.ts
  rm -f "$GEMELO"
  echo "== empaquetar and tests: $((SECONDS - t_inicio)) s"
fi
echo "== all ok"
