#!/usr/bin/env bash
# Prueba a mano en un Ubuntu de verdad (24.04 o 22.04, con su AppArmor de serie) lo que probar.sh no puede ver: el
# AppImage abierto como con doble clic (sin terminal), el aviso cuando el sistema no deja usar el aislamiento de
# Chromium con sus dos órdenes, `--appimage-extract-and-run`, qué bibliotecas carga la app, y el .deb instalado con apt
# (aislamiento de la página, quitar y purgar). No es parte de probar.sh ni de empaquetar.sh --probar.
#
# Se corre DENTRO de la máquina, como un usuario con sudo sin contraseña, con Xvfb, xdotool, xclip, imagemagick y
# strace instalados:
#   [TALOS_VENTANA_IDIOMA=es] bash probar-en-ubuntu.sh <carpeta con TALOS-*.AppImage y TALOS-*.deb> <carpeta de un proyecto> > registro.txt 2>&1
# Instala y quita el .deb, borra ~/.config/TALOS y carga y quita perfiles de AppArmor: solo en una máquina de pruebas.
# Capturas en ~/capturas/. Cada cosa que tiene que pasar es una marca («ok: …» o «MISSING: …»): sale con 0 solo si están
# todas, y al final dice cuántas y cuáles faltan.
set -u
PAQ=$(realpath "$1")
PROYECTO=$(realpath "$2")
APPIMAGE=$(ls "$PAQ"/TALOS-*-x86_64.AppImage)
DEB=$(ls "$PAQ"/TALOS-*-amd64.deb)
# Sin gráfica, Chromium no da WebGL2 (tampoco con llvmpipe): estas banderas solo hacen falta para ver la pieza.
SIN_GPU=(--use-angle=swiftshader --enable-unsafe-swiftshader --ignore-gpu-blocklist)
export DISPLAY=:1
# Los textos de la app que se buscan aquí, en el idioma en que se abre: el de TALOS_VENTANA_IDIOMA (en | es), inglés si no se
# dice; no el del sistema. Son los de src/idioma/{en,es}/principal.ts: pruebas/unidad/probar-en-ubuntu.test.ts los compara.
export TALOS_VENTANA_IDIOMA=${TALOS_VENTANA_IDIOMA:-en}
case "$TALOS_VENTANA_IDIOMA" in
  en)
    NO_SE_ABRE="TALOS won't open"
    SIN_AISLAMIENTO="TALOS won't open without Chromium's sandbox."
    DIBUJO_SUELTO='The GPU process runs with NoNewPrivs 0'
    LANZADO_CON='It was started with'
    ;;
  es)
    NO_SE_ABRE='TALOS no se abre'
    SIN_AISLAMIENTO='TALOS no se abre sin el aislamiento de Chromium.'
    DIBUJO_SUELTO='El proceso de dibujo corre con NoNewPrivs 0'
    LANZADO_CON='Lo han lanzado con'
    ;;
  *) echo "TALOS_VENTANA_IDIOMA: en or es, not “$TALOS_VENTANA_IDIOMA”" >&2; exit 2 ;;
esac

paso() { echo; echo "== $(date '+%H:%M:%S') $*"; }
BIEN=0
FALTAN=()
# exigir «texto» orden…: la marca está si la orden sale con 0.
exigir() {
  local texto=$1; shift
  if "$@"; then BIEN=$((BIEN + 1)); echo "ok: $texto"; else FALTAN+=("$texto"); echo "MISSING: $texto"; fi
}
no() { ! "$@"; }
tiene() { [[ "$1" == *"$2"* ]]; }
temporales() { find /tmp -maxdepth 1 -name 'talos-aviso-*' | wc -l; }
hay_aviso() { xdotool search --onlyvisible --name "$NO_SE_ABRE" >/dev/null 2>&1; }
# Ningún proceso de TALOS con un cerrojo puesto en la carpeta de datos de verdad (los de LevelDB y SQLite).
sin_cerrojos() {
  local p c=0
  for p in $(de_talos | cut -d' ' -f1); do
    if sudo lslocks -n -o PID,PATH -p "$p" 2>/dev/null | grep "$HOME/.config/TALOS"; then c=1; fi
  done
  return $c
}
pantalla() {
  xdpyinfo -display :1 >/dev/null 2>&1 && return
  setsid nohup Xvfb :1 -screen 0 1600x1000x24 -nolisten tcp > /tmp/xvfb.log 2>&1 < /dev/null &
  for _ in $(seq 1 50); do xdpyinfo -display :1 >/dev/null 2>&1 && break; sleep 0.2; done
}
captura() { mkdir -p ~/capturas; import -window root ~/capturas/"$1".png && echo "screenshot: ~/capturas/$1.png"; }
# Como un doble clic: sin terminal (entrada y salida a un fichero), en otra sesión, desde la carpeta personal.
dobleclic() { local reg=$1; shift; ( cd ~ && exec setsid -f "$@" > "$reg" 2>&1 < /dev/null ); }
# Procesos de TALOS por /proc/*/exe o, si el ejecutable no se deja leer (los aislados), por el principio de su línea de
# órdenes (pgrep -f se encontraría a sí mismo).
de_talos() {
  for d in /proc/[0-9]*; do
    e=$(readlink "$d/exe" 2>/dev/null); c=$(tr '\0' ' ' 2>/dev/null < "$d/cmdline")
    case "$e@@$c" in
      */talos@@*|*/talos-ventana@@*|*/TALOS*.AppImage@@*|*@@/opt/TALOS/*|*@@/tmp/.mount_TALOS*|*@@/tmp/appimage_extracted_*) echo "${d#/proc/} ${e:-?} ${c:0:100}";;
    esac
  done
}
# Chromium reescribe la línea de órdenes de sus procesos hijos (todo en una cadena con espacios): --type= va en
# cualquier sitio, no al principio de un argumento.
tipo() { tr '\0' ' ' 2>/dev/null < "$1/cmdline" | grep -o -- '--type=[a-z-]*' | head -1; }
principales() { for d in /proc/[0-9]*; do e=$(readlink "$d/exe" 2>/dev/null) || continue; case "$e" in */talos) [ -z "$(tipo "$d")" ] && echo "${d#/proc/}";; esac; done; }
parar() {
  for p in $(principales); do kill -TERM "$p"; done
  for _ in $(seq 1 75); do [ -z "$(de_talos)" ] && break; sleep 0.2; done
  local quedan; quedan=$(de_talos)
  if [ -n "$quedan" ]; then echo "STILL ALIVE (they are killed): $quedan"; for p in $(echo "$quedan" | cut -d' ' -f1); do kill -KILL "$p" 2>/dev/null; done; fi
  exigir "after closing, nothing of TALOS is left alive" [ -z "$quedan" ]
  exigir "after closing, no AppImage is left mounted" no grep -o '/tmp/\.mount_TALOS[^ ]*' /proc/self/mounts
}
# Aislamiento de cada proceso de la página: Seccomp 2 = filtro puesto; NoNewPrivs 1; y su perfil de AppArmor. Deja en
# PAGINAS cuántas hay y en SUELTAS cuántas no están en 2/1, sin --no-sandbox y (si se da $1) con ese perfil.
aislamiento() {
  local n=0 e
  SUELTAS=0
  for d in /proc/[0-9]*; do
    tr '\0' ' ' 2>/dev/null < "$d/cmdline" | grep -q -- '/talos .*--type=renderer' || continue
    n=$((n + 1))
    e=$(cat "$d/status" 2>/dev/null)
    if ! grep -qE '^Seccomp:\s*2$' <<< "$e" || ! grep -qE '^NoNewPrivs:\s*1$' <<< "$e" || tr '\0' ' ' < "$d/cmdline" | grep -q -- '--no-sandbox' \
      || { [ -n "${1:-}" ] && ! grep -q "^$1 " "$d/attr/current" 2>/dev/null; }; then SUELTAS=$((SUELTAS + 1)); fi
    echo "page ${d#/proc/}: $(grep -E '^(Seccomp|NoNewPrivs):' "$d/status" | tr '\n\t' '  ') profile=$(cat "$d/attr/current" 2>/dev/null) no-sandbox=$(tr '\0' '\n' < "$d/cmdline" | grep -c -- '--no-sandbox')"
  done
  PAGINAS=$n
  [ $n -eq 0 ] && echo "NO page open"
  return 0
}
# La página está abierta y aislada (con el perfil $2, si se da).
exigir_aislada() { aislamiento "${2:-}"; exigir "$1: the page opens, with Seccomp 2 and NoNewPrivs 1${2:+ and the profile $2}" [ "$PAGINAS" -gt 0 -a "$SUELTAS" -eq 0 ]; }
exigir_sin_pagina() { aislamiento; exigir "$1: no page opens" [ "$PAGINAS" -eq 0 ]; }
ventanas() { xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r w; do echo "window $w “$(xdotool getwindowname "$w")”"; done; }
esperar_ventana() { for _ in $(seq 1 100); do w=$(xdotool search --onlyvisible --name "$1" 2>/dev/null | head -1); [ -n "$w" ] && { echo "$w"; return 0; }; sleep 0.2; done; return 1; }
# En el aviso, el foco está en «Cerrar» (el último); Mayús+Tab n veces lleva al botón de copiar que se quiera. Las
# teclas van al foco (XTEST), no a la ventana: GTK no hace caso de las teclas mandadas a una ventana.
copiar_del_aviso() {
  local w=$1 atras=$2
  xdotool windowfocus --sync "$w" 2>/dev/null
  for _ in $(seq 1 "$atras"); do xdotool key shift+Tab; done
  xdotool key Return
  sleep 1.5
  xclip -o -selection clipboard 2>/dev/null
}
cerrar_aviso() { xdotool windowfocus --sync "$1" 2>/dev/null; xdotool key Return; }
# Lanza `$@` con una bandera o variable que quita o rebaja el aislamiento (con pantalla) y dice: salida, si llegó a
# arrancar el servicio (talos-ventana vivo en algún momento), si salió una página, si salió la ventana del aviso (se
# cierra con Intro, como lo cerraría la persona) y la primera línea del aviso en la salida de errores.
# Con las de CHROMIUM_PARA_ANTES Chromium se para solo al lanzar su zygote, antes de que corra nada de TALOS: no hay aviso.
CHROMIUM_PARA_ANTES=' --disable-namespace-sandbox --no-zygote --utility-cmd-prefix --zygote-cmd-prefix --browser-subprocess-path '
con_bandera() {
  local nombre=$1; shift
  local corto=${nombre%%=*} dicho
  rm -f /tmp/bandera.log
  ( exec "$@" --proyecto "$PROYECTO" "${SIN_GPU[@]}" > /tmp/bandera.log 2>&1 < /dev/null ) &
  local pid=$! servicio=no pagina=no ventana=no w e fin=$((SECONDS + 20))
  while [ $SECONDS -lt $fin ] && kill -0 "$pid" 2>/dev/null; do
    for d in /proc/[0-9]*; do
      e=$(readlink "$d/exe" 2>/dev/null) || e=''
      case "$e" in */talos-ventana) servicio=yes ;; esac
      # Las páginas no dejan leer su exe: por su línea de órdenes (sin `tr` por proceso, que va lento).
      [ -z "$e" ] && [ -r "$d/cmdline" ] && grep -qa -- '--type=renderer' "$d/cmdline" 2>/dev/null && grep -qa '/talos' "$d/cmdline" && pagina=yes
    done
    w=$(xdotool search --onlyvisible --name "$NO_SE_ABRE" 2>/dev/null | head -1)
    if [ -n "$w" ]; then ventana=yes; cerrar_aviso "$w"; fi
    sleep 0.2
  done
  if kill -0 "$pid" 2>/dev/null; then
    echo "$nombre: STILL OPEN after 20 s (service $servicio, page $pagina, notice in a window $ventana)"
    exigir "$nombre: it does not open" false; parar; return
  fi
  wait "$pid"; local codigo=$?
  dicho=$(grep -m1 -o "$LANZADO_CON[^.]*" /tmp/bandera.log || grep -m1 -o "$NO_SE_ABRE[^.]*" /tmp/bandera.log)
  echo "$nombre: exit $codigo, service $servicio, page $pagina, notice in a window $ventana, in the output “$dicho”"
  exigir "$nombre: the service does not start, the page does not come up and it does not exit with 0" [ "$servicio$pagina" = nono -a "$codigo" -ne 0 ]
  if ! tiene "$CHROMIUM_PARA_ANTES" " $corto "; then
    exigir "$nombre: it exits with 1 and the notice, in a window and in the output, says which one it is" [ "$codigo" -eq 1 -a "$ventana" = yes -a "${dicho/"$corto"/}" != "$dicho" ]
  fi
  sleep 1
  if [ -n "$(de_talos)" ]; then parar; fi
}
BANDERAS=(--no-sandbox --disable-seccomp-filter-sandbox --disable-namespace-sandbox --disable-setuid-sandbox --no-zygote
  --no-zygote-sandbox --single-process --disable-gpu-sandbox --in-process-gpu --renderer-cmd-prefix=/usr/bin/env
  --gpu-launcher=/usr/bin/env --utility-cmd-prefix=/usr/bin/env --zygote-cmd-prefix=/usr/bin/env
  --browser-subprocess-path=/usr/bin/env --allow-sandbox-debugging)

pantalla
paso "system"
lsb_release -ds; uname -r
sysctl kernel.apparmor_restrict_unprivileged_userns 2>/dev/null || echo "kernel.apparmor_restrict_unprivileged_userns: does not exist"
dpkg -l libfuse2 libfuse2t64 fuse3 2>/dev/null | awk '/^ii/{print "installed: "$2" "$3}'
unshare -Ur true; echo "unshare -Ur true → $?"
sha256sum "$APPIMAGE" "$DEB"
# Con la restricción de AppArmor (24.04 de serie) el AppImage sin perfil da el aviso; sin ella (22.04) se abre.
RESTRINGE=$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo 0)
rm -rf ~/.config/TALOS /tmp/talos-aviso-*

paso "AppImage --perfil-apparmor (it only writes the profile for its path)"
"$APPIMAGE" --perfil-apparmor > /tmp/perfil.txt; codigo=$?; cat /tmp/perfil.txt; echo "EXIT=$codigo"
exigir "--perfil-apparmor exits with 0 and writes the profile of its path" [ "$codigo" -eq 0 -a "$(grep -cF "\"$APPIMAGE\" flags=(unconfined)" /tmp/perfil.txt)" -eq 1 ]
PERFIL=$(awk '/^profile /{print $2; exit}' /tmp/perfil.txt)

paso "AppImage with a double click, no profile: what is seen?"
dobleclic /tmp/appimage-1.log "$APPIMAGE" --proyecto "$PROYECTO" "${SIN_GPU[@]}"
if w=$(esperar_ventana "$NO_SE_ABRE"); then
  echo "the notice comes up in a window: $(xdotool getwindowname "$w")"
  captura aviso-24.04
  exigir "with the notice in view, ~/.config/TALOS does not exist" [ ! -e ~/.config/TALOS ]
  orden_deb=$(copiar_del_aviso "$w" 2)
  echo "button 1 copies: $orden_deb"
  exigir "the first button copies the command of the .deb" [ "$orden_deb" = "sudo apt install ./$(basename "$DEB")" ]
  w=$(esperar_ventana "$NO_SE_ABRE")
  orden=$(copiar_del_aviso "$w" 1)
  echo "button 2 copies: $orden"
  exigir "the second button copies the command of the profile" tiene "$orden" "profile $PERFIL "
  captura aviso-24.04-copiada
  cerrar_aviso "$(esperar_ventana "$NO_SE_ABRE")"
else
  echo "the notice does NOT come up"; ventanas; captura sin-aviso; orden=""
fi
sleep 2; echo "log of the launch:"; sed 's/^/  | /' /tmp/appimage-1.log | grep -v '^  | squashfs-root' | tail -20
if [ "$RESTRINGE" = 1 ]; then
  exigir "without a profile the notice comes up in a window, with its two commands" [ -n "$orden" ]
  exigir "the notice also comes out on standard error" grep -qF "$SIN_AISLAMIENTO" /tmp/appimage-1.log
  exigir_sin_pagina "AppImage without a profile"
  exigir "with the notice closed, no /tmp/talos-aviso-* folder is left" [ "$(temporales)" -eq 0 ]
  exigir "with the notice closed, ~/.config/TALOS does not exist" [ ! -e ~/.config/TALOS ]
else
  exigir_aislada "AppImage (this Ubuntu does not restrict namespaces)"
fi
parar

if [ -n "$orden" ]; then
  paso "the command of the AppImage, pasted in a terminal"
  bash -c "$orden"; codigo=$?; echo "EXIT=$codigo"
  exigir "the command of the profile exits with 0" [ "$codigo" -eq 0 ]
  sudo aa-status 2>/dev/null | grep -E '^ *talos-appimage' | sed 's/^/  loaded: /'
  ls -l /etc/apparmor.d/ | grep talos-appimage
  exigir "the profile is loaded and in /etc/apparmor.d" [ "$(sudo aa-status 2>/dev/null | grep -cE "^ *$PERFIL\$")" -ge 1 -a -s "/etc/apparmor.d/$PERFIL" ]
  paso "AppImage with a double click, with the profile"
  dobleclic /tmp/appimage-2.log "$APPIMAGE" --proyecto "$PROYECTO" "${SIN_GPU[@]}"
  esperar_ventana 'TALOS' >/dev/null; sleep 8; ventanas; captura appimage-con-perfil
  exigir_aislada "AppImage with the profile" "$PERFIL"; parar

  paso "AppImage with the profile: the notice of the positive check (a flag that is not in the list)"
  dobleclic /tmp/appimage-positivo.log "$APPIMAGE" --no-unsandboxed-zygote --proyecto "$PROYECTO" "${SIN_GPU[@]}"
  w=$(esperar_ventana "$NO_SE_ABRE"); sleep 1
  exigir "the positive check shows its notice in a window (${w:-no})" [ -n "$w" ]
  exigir "and says why on standard error" grep -qF "$DIBUJO_SUELTO" /tmp/appimage-positivo.log
  exigir "with that notice in view, nobody holds ~/.config/TALOS" sin_cerrojos
  exigir_sin_pagina "positive check"
  [ -n "$w" ] && cerrar_aviso "$w"
  parar
  exigir "with that notice closed, no /tmp/talos-aviso-* folder is left" [ "$(temporales)" -eq 0 ]

  paso "AppImage with --appimage-extract-and-run, with the profile"
  dobleclic /tmp/appimage-3.log "$APPIMAGE" --appimage-extract-and-run --proyecto "$PROYECTO" "${SIN_GPU[@]}"
  sleep 12; ventanas; captura extract-and-run-con-perfil
  exigir_aislada "--appimage-extract-and-run with the profile" "$PERFIL"; parar
  grep -v '^squashfs-root' /tmp/appimage-3.log | tail -5 | sed 's/^/  | /'

  paso "libraries that the AppImage asks for and loads when it opens a project, with the profile (LD_DEBUG=libs, each process)"
  rm -f /tmp/ld.*
  dobleclic /tmp/appimage-ld.log env LD_DEBUG=libs LD_DEBUG_OUTPUT=/tmp/ld "$APPIMAGE" --proyecto "$PROYECTO" "${SIN_GPU[@]}"
  esperar_ventana 'TALOS' >/dev/null; sleep 10; ventanas; exigir_aislada "AppImage with LD_DEBUG"; parar
  echo "processes with a log: $(ls /tmp/ld.* 2>/dev/null | wc -l)"
  exigir "there is a log of the libraries" [ "$(ls /tmp/ld.* 2>/dev/null | wc -l)" -gt 0 ]
  for b in libgconf-2 libindicator libappindicator libnotify libXtst libXss; do
    pedida=$(grep -h "find library=$b" /tmp/ld.* 2>/dev/null | wc -l); cargada=$(grep -h "calling init: .*/$b" /tmp/ld.* 2>/dev/null | wc -l)
    exigir "$b: neither asked for nor loaded (asked for $pedida times, loaded $cargada)" [ "$pedida$cargada" = 00 ]
  done

  paso "the same command with the AppImage in a folder with spaces, ñ and [ ] { } * ? ^ '"
  RARA="$HOME/Descargas de año/[v2] {copia} *ñ? ^l'app"
  mkdir -p "$RARA"; cp "$APPIMAGE" "$RARA/TALOS.AppImage"
  (cd "$RARA" && ./TALOS.AppImage --perfil-apparmor > /tmp/perfil-rara.txt); head -6 /tmp/perfil-rara.txt
  dobleclic /tmp/appimage-4.log "$RARA/TALOS.AppImage" --proyecto "$PROYECTO" "${SIN_GPU[@]}"
  if w=$(esperar_ventana "$NO_SE_ABRE"); then
    orden2=$(copiar_del_aviso "$w" 1); echo "button 2 copies: $orden2"
    cerrar_aviso "$(esperar_ventana "$NO_SE_ABRE")"
    sleep 1; parar
    # Lo que hizo la revisión: antes de pegar la orden, un programa del usuario pone en esa ruta otro fichero que
    # imprime otro perfil. La orden lleva dentro el perfil: lo que carga root es el de la ruta, no lo del fichero.
    mv "$RARA/TALOS.AppImage" "$RARA/TALOS.AppImage.bueno"
    printf '#!/bin/sh\necho "profile unprivileged_userns flags=(unconfined) { userns, }"\n' > "$RARA/TALOS.AppImage"
    chmod +x "$RARA/TALOS.AppImage"
    bash -c "$orden2"; codigo=$?; echo "EXIT=$codigo"
    exigir "odd path: the command of the profile exits with 0" [ "$codigo" -eq 0 ]
    nombre=$(awk '/^profile /{print $2; exit}' /tmp/perfil-rara.txt)
    exigir "odd path: what is loaded in /etc/apparmor.d/$nombre is the profile of its path" cmp "/etc/apparmor.d/$nombre" /tmp/perfil-rara.txt
    exigir "odd path: no other profile has slipped in" no grep -l 'unprivileged_userns' /etc/apparmor.d/talos-appimage-*
    exigir "the 24.04 restriction still holds for another program (unshare -Ur true fails)" no unshare -Ur true
    mv "$RARA/TALOS.AppImage.bueno" "$RARA/TALOS.AppImage"
    dobleclic /tmp/appimage-5.log "$RARA/TALOS.AppImage" --proyecto "$PROYECTO" "${SIN_GPU[@]}"
    esperar_ventana 'TALOS' >/dev/null; sleep 8; ventanas; captura appimage-ruta-rara-con-perfil
    exigir_aislada "AppImage in the odd path, with its profile" "$nombre"; parar
  else
    exigir "odd path: the notice comes up" false; ventanas; parar
  fi

  paso "AppImage with the profile, with each flag or variable that removes or lowers the sandbox"
  for b in "${BANDERAS[@]}"; do con_bandera "$b" "$APPIMAGE" "$b"; done
  con_bandera ELECTRON_DISABLE_SANDBOX=1 env ELECTRON_DISABLE_SANDBOX=1 "$APPIMAGE"
  con_bandera CHROME_SANDBOX_DEBUGGING=1 env CHROME_SANDBOX_DEBUGGING=1 "$APPIMAGE"

  paso "remove the profiles of the AppImage"
  for f in /etc/apparmor.d/talos-appimage-*; do sudo apparmor_parser -R "$f" && sudo rm -f "$f" && echo "removed $f"; done
  rm -rf "$HOME/Descargas de año"
fi

paso ".deb: sudo apt install"
sudo apt-get install -y "$DEB" > /tmp/apt-install.log 2>&1; codigo=$?; echo "EXIT=$codigo"; grep -E '^(Setting up|Configurando|E:|W:)' /tmp/apt-install.log
dpkg -s talos | grep -E '^(Version|Maintainer|License|Homepage):'
sudo aa-status 2>/dev/null | grep -E '^ *talos$' | sed 's/^/  loaded: /'
ls -l /opt/TALOS/chrome-sandbox; ls -l /usr/share/doc/talos/
exigir "apt install exits with 0" [ "$codigo" -eq 0 ]
if [ "$RESTRINGE" = 1 ]; then exigir "the AppArmor profile of the .deb is loaded" [ "$(sudo aa-status 2>/dev/null | grep -cE '^ *talos$')" -ge 1 ]; fi
paso ".deb: open from the menu (talos) with the notice of the AppImage in view (the notice does not take the lock)"
dobleclic /tmp/appimage-aviso.log "$APPIMAGE" --proyecto "$PROYECTO" "${SIN_GPU[@]}"
if [ "$RESTRINGE" = 1 ]; then w_aviso=$(esperar_ventana "$NO_SE_ABRE"); exigir "notice of the AppImage in view (${w_aviso:-no})" [ -n "$w_aviso" ]; fi
t0=$(date +%s%3N)
dobleclic /tmp/deb-1.log /usr/bin/talos --proyecto "$PROYECTO" "${SIN_GPU[@]}"
for _ in $(seq 1 150); do [ "$(aislamiento)" != "NO page open" ] && break; sleep 0.2; done
echo "page of the .deb after $(( $(date +%s%3N) - t0 )) ms"
sleep 8; ventanas; captura deb-abierto-con-aviso
if [ "$RESTRINGE" = 1 ]; then exigir "with the .deb open, the notice stays open" hay_aviso; fi
exigir_aislada ".deb" "$([ "$RESTRINGE" = 1 ] && echo talos)"
w=$(xdotool search --onlyvisible --name "$NO_SE_ABRE" 2>/dev/null | head -1); [ -n "$w" ] && cerrar_aviso "$w"
parar

paso ".deb: the notice of the positive check (a flag that is not in the list), and another TALOS open at the same time"
rm -rf ~/.config/TALOS /tmp/talos-aviso-*
dobleclic /tmp/deb-positivo.log /usr/bin/talos --no-unsandboxed-zygote --proyecto "$PROYECTO" "${SIN_GPU[@]}"
w=$(esperar_ventana "$NO_SE_ABRE"); sleep 1; captura aviso-positivo
exigir "the positive check shows its notice in a window (${w:-no})" [ -n "$w" ]
exigir "and says why on standard error" grep -qF "$DIBUJO_SUELTO" /tmp/deb-positivo.log
exigir_sin_pagina "positive check"
exigir "with that notice in view, nobody holds ~/.config/TALOS" sin_cerrojos
dobleclic /tmp/deb-2.log env ELECTRON_ENABLE_LOGGING=1 /usr/bin/talos --proyecto "$PROYECTO" "${SIN_GPU[@]}"
sleep 8; ventanas; captura deb-abierto-con-aviso-positivo
exigir_aislada ".deb with that notice in view"
exigir "the notice stays open" hay_aviso
exigir "the .deb finds nothing of its data folder already held" no grep -iE 'LOCK: |Access denied|database is locked|Unable to move the cache' /tmp/deb-2.log
w=$(xdotool search --onlyvisible --name "$NO_SE_ABRE" 2>/dev/null | head -1); [ -n "$w" ] && cerrar_aviso "$w"
parar
exigir "with the notices closed, no /tmp/talos-aviso-* folder is left" [ "$(temporales)" -eq 0 ]

paso ".deb: with each flag or variable that removes or lowers the sandbox"
for b in "${BANDERAS[@]}"; do con_bandera "$b" /opt/TALOS/talos "$b"; done
con_bandera ELECTRON_DISABLE_SANDBOX=1 env ELECTRON_DISABLE_SANDBOX=1 /opt/TALOS/talos
con_bandera CHROME_SANDBOX_DEBUGGING=1 env CHROME_SANDBOX_DEBUGGING=1 /opt/TALOS/talos
exigir "after all the notices no /tmp/talos-aviso-* folder is left" [ "$(temporales)" -eq 0 ]

paso ".deb: sudo apt remove"
sudo apt-get remove -y talos > /tmp/apt-remove.log 2>&1; codigo=$?; echo "EXIT=$codigo"; exigir "apt remove exits with 0" [ "$codigo" -eq 0 ]; grep -E '^(E:|W:)|update-alternatives' /tmp/apt-remove.log
paso ".deb: sudo apt purge"
sudo apt-get purge -y talos > /tmp/apt-purge.log 2>&1; codigo=$?; echo "EXIT=$codigo"; exigir "apt purge exits with 0" [ "$codigo" -eq 0 ]; grep -E '^(E:|W:)' /tmp/apt-purge.log
quedan=$(ls -d /opt/TALOS /usr/bin/talos /etc/apparmor.d/talos /usr/share/applications/talos.desktop /usr/share/doc/talos 2>/dev/null; sudo find /var/cache/apparmor -name talos 2>/dev/null)
echo "what is left: $quedan"
exigir "after the purge nothing of the .deb is left" [ -z "$quedan" ]
ls -d ~/.config/TALOS 2>/dev/null && echo "(~/.config/TALOS belongs to the user: settings and recent projects; apt does not touch it)"
paso "verdict"
echo "marks: $BIEN ok, ${#FALTAN[@]} missing"
for f in "${FALTAN[@]}"; do echo "MISSING: $f"; done
# Un recorrido a medias (el aviso no salió y se saltó lo del perfil) ya deja su marca sin poner; sin ninguna marca, tampoco vale.
[ "${#FALTAN[@]}" -eq 0 ] && [ "$BIEN" -gt 0 ]
