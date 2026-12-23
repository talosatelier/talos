# Biblioteca común de las filas del experimento b5 (talos dentro de un aislamiento).
# Uso: source comun.sh <carpeta b5> <nombre de fila>
# Cada fila define DENTRO (array con el prefijo del aislamiento; vacío = sin aislamiento) o DENTRO_SRT (ajustes srt).
# Nada de rutas absolutas propias: todo cuelga de la carpeta b5 que se pasa por argumento.

set -u
B5=$(cd "$1" && pwd)
FILA=$2
TALOS=$B5/bin/talos
OPFALSA=$B5/bin/operacion_falsa.py
SRT=$B5/srt/node_modules/.bin/srt
RUN=$B5/run/$FILA
L=$B5/logs/$FILA
mkdir -p "$RUN/estado" "$RUN/trabajo/peticiones" "$L"
RES=$L/resumen.tsv
echo "# corrida $(date -Iseconds)" >> "$RES"
DENTRO=()
DENTRO_SRT=""
IDS_FILA=()

cat > "$RUN/ejecutores.json" <<EOF
{ "formato": "talos-ejecutores/1", "turnos": 4, "permitir_sin_tope": ${PERMITIR_SIN_TOPE:-false},
  "ordenes": { "operacion_falsa": { "version": "0.1.0", "argv": ["python3", "$OPFALSA"],
                                    "memoria_max_mb": 256, "tiempo_max_s": 120 } } }
EOF
export TALOS_ESTADO=$RUN/estado
export TALOS_EJECUTORES=$RUN/ejecutores.json

ahora_ns() { date +%s%N; }
# srt necesita ripgrep; si `rg` no es un fichero (en Claude Code es una función sobre su binario multiuso),
# se le pasa por SRT_RG=<binario> y se invoca con argv0 «rg».
srt_rg() { [ -n "${SRT_RG:-}" ] && printf ',"ripgrep":{"command":"%s","argv0":"rg"}' "$SRT_RG"; }
apuntar() { printf '%s\n' "$*" | tee -a "$RES"; }

# nueva_peticion <modo> <segundos> → imprime la ruta (relativa a la carpeta de trabajo no: absoluta)
nueva_peticion() {
  local modo=$1 seg=$2 et
  et="$FILA-$modo-$(ahora_ns)"
  local f=$RUN/trabajo/peticiones/$et.json
  printf '{"formato":"talos-peticion/1","orden":"operacion_falsa","entradas":[],"umbrales":{},"parametros":{"modo":"%s","segundos":%s,"etiqueta":"%s"}}\n' \
    "$modo" "$seg" "$et" > "$f"
  echo "$f"
}

# dentro <orden...>: la corre dentro del aislamiento de la fila, desde la carpeta de trabajo.
dentro() {
  if [ -n "$DENTRO_SRT" ]; then
    local cadena
    cadena=$(printf '%q ' "$@")
    (cd "$RUN/trabajo" && "$SRT" --settings "$DENTRO_SRT" -c "$cadena")
  elif [ ${#DENTRO[@]} -gt 0 ]; then
    (cd "$RUN/trabajo" && "${DENTRO[@]}" --chdir "$RUN/trabajo" "$@")
  else
    (cd "$RUN/trabajo" && "$@")
  fi
}

# fuera <orden...>: sin aislamiento, desde la carpeta de trabajo.
fuera() { (cd "$RUN/trabajo" && "$@"); }

campo() { jq -r "$1 // \"-\"" "$2" 2>/dev/null | tr '\n' ' ' | sed 's/ $//'; }

supervisores_vivos() { # <id> → líneas de ps (pid, ppid, arranque, orden)
  ps -eo pid,ppid,lstart,cmd | grep -F "supervisar" | grep -F "$1" | grep -v grep || true
}

# diagnostico: qué ve el aislamiento (bus, cgroup, pid) y qué dice systemd-run --scope.
diagnostico() {
  local f=$L/diagnostico.txt
  dentro sh -c 'echo "pid_propio=$$"; echo "cgroup=$(cat /proc/self/cgroup)";
    echo "uid=$(id -u) XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-} DBUS=${DBUS_SESSION_BUS_ADDRESS:-}";
    ls -la "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bus" "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/systemd/private" 2>&1;
    g=/sys/fs/cgroup$(sed -n "s/^0:://p" /proc/self/cgroup); if [ -w "$g" ]; then echo "cgroup_escribible=si"; else echo "cgroup_escribible=no"; fi;
    systemd-run --user --scope --quiet --collect --unit=talos-b5-diag-$$-$(date +%s%N) true; echo "systemd_run_scope_rc=$?"' > "$f" 2>&1
  echo "diag_rc=$?" >> "$f"
  apuntar "diagnostico	$(tr '\n' ' ' < "$f" | cut -c1-600)"
}

# lanzar_dentro <peticion> <etiqueta> → deja ID, RC_LANZAR, MS_LANZAR
lanzar_dentro() {
  local pet=$1 et=$2 t0 t1
  t0=$(ahora_ns)
  dentro "$TALOS" lanzar "$pet" > "$L/$et.lanzar.out" 2> "$L/$et.lanzar.err"
  RC_LANZAR=$?
  t1=$(ahora_ns)
  MS_LANZAR=$(( (t1 - t0) / 1000000 ))
  ID=$(jq -r '.id_trabajo // empty' "$L/$et.lanzar.out" 2>/dev/null)
  [ -n "$ID" ] && IDS_FILA+=("$ID")
}

# esperar_fuera <id> <etiqueta>: talos estado --esperar 30 desde fuera hasta recibo o 60 s.
esperar_fuera() {
  local id=$1 et=$2 i rc t0 t1
  t0=$(ahora_ns)
  for i in 1 2; do
    fuera "$TALOS" estado "$id" --esperar 30 > "$L/$et.estado$i.out" 2> "$L/$et.estado$i.err"
    rc=$?
    echo "$rc" > "$L/$et.estado$i.rc"
    [ "$rc" != 75 ] && break
  done
  t1=$(ahora_ns)
  RC_ESTADO=$rc
  OUT_ESTADO=$L/$et.estado$i.out
  MS_ESPERA=$(( (t1 - t0) / 1000000 ))
}

foto_fuera() { # <id> <etiqueta> <momento>
  local id=$1 et=$2 m=$3 n
  supervisores_vivos "$id" > "$L/$et.sup-$m.txt"
  n=$(wc -l < "$L/$et.sup-$m.txt")
  systemctl --user list-units --all --no-legend "talos-${id:0:16}-*" > "$L/$et.ambitos-$m.txt" 2>&1
  cp "$RUN/estado/trabajos/$id/estado.json" "$L/$et.estadojson-$m.json" 2>/dev/null
  # Espacios de nombres del supervisor y de sus hijos frente a los de esta shell (fuera).
  local pid h
  { echo "fuera: $(readlink /proc/$$/ns/pid /proc/$$/ns/mnt /proc/$$/ns/net | tr '\n' ' ')"
    for pid in $(awk '{print $1}' "$L/$et.sup-$m.txt"); do
      echo "supervisor $pid: $(readlink /proc/$pid/ns/pid /proc/$pid/ns/mnt /proc/$pid/ns/net 2>&1 | tr '\n' ' ') cgroup=$(cat /proc/$pid/cgroup 2>&1)"
      for h in $(ps -o pid= --ppid "$pid"); do
        echo "  hijo $h: $(readlink /proc/$h/ns/pid /proc/$h/ns/mnt /proc/$h/ns/net 2>&1 | tr '\n' ' ') cgroup=$(cat /proc/$h/cgroup 2>&1) $(tr '\0' ' ' < /proc/$h/cmdline 2>/dev/null | cut -c1-80)"
      done
    done; } > "$L/$et.ns-$m.txt"
  echo "$n"
}

# prueba_tarda: tarda 20 s lanzado dentro; la orden de dentro acaba enseguida; se espera desde fuera.
prueba_tarda() {
  local et=tarda pet nsup0 nsup3
  pet=$(nueva_peticion tarda 20)
  lanzar_dentro "$pet" $et
  if [ -z "$ID" ]; then
    local ns_iguales
  ns_iguales=$(awk 'NR==1{for(i=2;i<=NF;i++) f[i]=$i} /supervisor/{d=0; for(i=3;i<=5;i++) if($i!=f[i-1]) d=1; print (d?"distintos_de_fuera":"iguales_a_fuera")}' "$L/$et.ns-0s.txt" | head -1)
  apuntar "tarda	ns_supervisor=${ns_iguales:--}	rc_lanzar=$RC_LANZAR	ms=$MS_LANZAR	sin id	$(head -c 400 "$L/$et.lanzar.out") $(head -c 400 "$L/$et.lanzar.err")"
    return
  fi
  nsup0=$(foto_fuera "$ID" $et 0s)
  sleep 3
  nsup3=$(foto_fuera "$ID" $et 3s)
  esperar_fuera "$ID" $et
  cp "$RUN/estado/trabajos/$ID/registro.log" "$L/$et.registro.log" 2>/dev/null
  local ns_iguales
  ns_iguales=$(awk 'NR==1{for(i=2;i<=NF;i++) f[i]=$i} /supervisor/{d=0; for(i=3;i<=5;i++) if($i!=f[i-1]) d=1; print (d?"distintos_de_fuera":"iguales_a_fuera")}' "$L/$et.ns-0s.txt" | head -1)
  apuntar "tarda	ns_supervisor=${ns_iguales:--}	rc_lanzar=$RC_LANZAR	ms_lanzar=$MS_LANZAR	lanzar: estado=$(campo .estado "$L/$et.lanzar.out") codigo=$(campo .codigo "$L/$et.lanzar.out") sin_tope=$(campo .sin_tope "$L/$et.lanzar.out")	supervisores_vivos_0s=$nsup0 3s=$nsup3	fase_3s=$(campo .fase "$L/$et.estadojson-3s.json") pid_sup=$(campo .pid_supervisor "$L/$et.estadojson-3s.json") grupo=$(campo .grupo "$L/$et.estadojson-3s.json")	estado_fuera rc=$RC_ESTADO veredicto=$(campo .veredicto "$OUT_ESTADO") codigo=$(campo .codigo "$OUT_ESTADO") ms_espera=$MS_ESPERA	mensaje=$(campo .mensaje "$OUT_ESTADO")	id=$ID"
}

# prueba_memoria_suelta: come_memoria lanzado dentro; la orden de dentro acaba enseguida.
prueba_memoria_suelta() {
  local et=memoria_suelta pet
  pet=$(nueva_peticion come_memoria 0)
  lanzar_dentro "$pet" $et
  if [ -z "$ID" ]; then
    apuntar "$et	rc_lanzar=$RC_LANZAR	sin id	$(head -c 400 "$L/$et.lanzar.out") $(head -c 400 "$L/$et.lanzar.err")"
    return
  fi
  esperar_fuera "$ID" $et
  cp "$RUN/estado/trabajos/$ID/registro.log" "$L/$et.registro.log" 2>/dev/null
  apuntar "$et	rc_lanzar=$RC_LANZAR	lanzar: estado=$(campo .estado "$L/$et.lanzar.out") codigo=$(campo .codigo "$L/$et.lanzar.out")	estado_fuera rc=$RC_ESTADO veredicto=$(campo .veredicto "$OUT_ESTADO") codigo=$(campo .codigo "$OUT_ESTADO") ms=$MS_ESPERA	mensaje=$(campo .mensaje "$OUT_ESTADO")	id=$ID"
}

# prueba_memoria_viva: dentro se lanza y se espera el recibo (el aislamiento sigue vivo mientras corre).
prueba_memoria_viva() {
  local et=memoria_viva pet t0 t1 rc
  pet=$(nueva_peticion come_memoria 0)
  t0=$(ahora_ns)
  dentro sh "$B5/guiones/dentro_lanzar_y_esperar.sh" "$TALOS" "$pet" > "$L/$et.out" 2> "$L/$et.err"
  rc=$?
  t1=$(ahora_ns)
  apuntar "$et	rc_dentro=$rc	ms=$(( (t1 - t0) / 1000000 ))	$(tr '\n' ' ' < "$L/$et.out" | cut -c1-500)	err=$(head -c 300 "$L/$et.err")"
}

# prueba_visibilidad: lanzado FUERA, se pregunta DENTRO.
prueba_visibilidad() {
  local et=visible pet rc
  pet=$(nueva_peticion tarda 2)
  fuera "$TALOS" lanzar "$pet" > "$L/$et.lanzar_fuera.out" 2>&1
  ID_VISTO=$(jq -r '.id_trabajo // empty' "$L/$et.lanzar_fuera.out")
  IDS_FILA+=("$ID_VISTO")
  dentro "$TALOS" estado "$ID_VISTO" --esperar 30 > "$L/$et.estado_dentro.out" 2> "$L/$et.estado_dentro.err"
  rc=$?
  apuntar "visible_fuera_a_dentro	rc_estado_dentro=$rc	veredicto=$(campo .veredicto "$L/$et.estado_dentro.out") codigo=$(campo .codigo "$L/$et.estado_dentro.out") estado=$(campo .estado "$L/$et.estado_dentro.out")	mensaje=$(campo .mensaje "$L/$et.estado_dentro.out")	err=$(head -c 300 "$L/$et.estado_dentro.err")"
}

mediana() { sort -n | awk '{a[NR]=$1} END{ if (NR==0) {print "-"; exit}; if (NR%2) print a[(NR+1)/2]; else print (a[NR/2]+a[NR/2+1])/2 }'; }

# prueba_tiempos: 10 × (aislamiento vacío, lanzar, estado de un trabajo acabado), en ms.
prueba_tiempos() {
  local i t0 t1 rc pet vacio="" lz="" es="" rcs_lz="" rcs_es=""
  for i in 1 2 3 4 5 6 7 8 9 10; do
    t0=$(ahora_ns); dentro true >/dev/null 2>&1; t1=$(ahora_ns)
    vacio+="$(( (t1 - t0) / 1000000 ))"$'\n'
  done
  for i in 1 2 3 4 5 6 7 8 9 10; do
    pet=$(nueva_peticion tarda 0.2)
    lanzar_dentro "$pet" "tiempo$i"
    lz+="$MS_LANZAR"$'\n'
    rcs_lz+="$RC_LANZAR,"
  done
  for i in 1 2 3 4 5 6 7 8 9 10; do
    t0=$(ahora_ns); dentro "$TALOS" estado "$ID_VISTO" > /dev/null 2>&1; rc=$?; t1=$(ahora_ns)
    es+="$(( (t1 - t0) / 1000000 ))"$'\n'
    rcs_es+="$rc,"
  done
  # Cierra los 10 trabajos de tiempo desde fuera y cuenta cómo acabaron.
  local fin="" id
  sleep 2
  for i in 1 2 3 4 5 6 7 8 9 10; do
    id=$(jq -r '.id_trabajo // empty' "$L/tiempo$i.lanzar.out" 2>/dev/null)
    [ -z "$id" ] && { fin+="sin_id,"; continue; }
    fuera "$TALOS" estado "$id" --esperar 10 > "$L/tiempo$i.fin.out" 2>&1
    fin+="$(campo .codigo "$L/tiempo$i.fin.out"),"
  done
  apuntar "tiempos_ms	vacio_mediana=$(printf '%s' "$vacio" | mediana) [$(printf '%s' "$vacio" | tr '\n' ' ')]	lanzar_mediana=$(printf '%s' "$lz" | mediana) [$(printf '%s' "$lz" | tr '\n' ' ')] rcs=$rcs_lz	estado_mediana=$(printf '%s' "$es" | mediana) [$(printf '%s' "$es" | tr '\n' ' ')] rcs=$rcs_es	cierre_de_los_10=$fin"
}

# restos: ningún supervisor ni ámbito de los trabajos de esta fila vivo.
restos() {
  local id n=0 a=0
  for id in "${IDS_FILA[@]}"; do
    [ -z "$id" ] && continue
    n=$(( n + $(supervisores_vivos "$id" | wc -l) ))
    a=$(( a + $(systemctl --user list-units --all --no-legend "talos-${id:0:16}-*" | wc -l) ))
  done
  apuntar "restos	supervisores_vivos=$n	ambitos_talos_de_la_fila=$a	trabajos=${#IDS_FILA[@]}"
}
