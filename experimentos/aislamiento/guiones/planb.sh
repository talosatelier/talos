#!/usr/bin/env bash
# Plan B: un atendedor FUERA (el de la persona) hace `talos lanzar`; DENTRO solo se deja la petición en la cola (disco)
# y se lee el estado. Uso: bash planb.sh <carpeta b5> <bwrap-tipico|srt-defecto> <rw|ro>  (rw/ro = carpeta de estado)
AQUI=$(cd "$(dirname "$0")" && pwd)
AISL=$2; MODO=$3
source "$AQUI/comun.sh" "$1" "planb-$AISL-$MODO"
COLA=$RUN/cola
mkdir -p "$COLA" "$B5/secreto"
rm -f "$COLA"/*
[ -s "$B5/secreto/clave.txt" ] || head -c 64 /dev/urandom | base64 > "$B5/secreto/clave.txt"

case "$AISL" in
  bwrap-tipico)
    DENTRO=(bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net --unshare-pid --die-with-parent
            --ro-bind "$B5/bin" "$B5/bin" --ro-bind "$B5/guiones" "$B5/guiones" --ro-bind "$RUN" "$RUN"
            --bind "$COLA" "$COLA" --bind "$RUN/trabajo" "$RUN/trabajo")
    [ "$MODO" = rw ] && DENTRO+=(--bind "$RUN/estado" "$RUN/estado") ;;
  srt-defecto)
    W="\"$COLA\",\"$RUN/trabajo\""; [ "$MODO" = rw ] && W="$W,\"$RUN/estado\""
    DENTRO_SRT=$RUN/srt-ajustes.json
    printf '{"network":{"allowedDomains":[],"deniedDomains":[]},"filesystem":{"denyRead":["%s"],"allowWrite":[%s],"denyWrite":[]}%s}\n' \
      "$B5/secreto" "$W" "$(srt_rg)" > "$DENTRO_SRT" ;;
  *) echo "aislamiento desconocido" >&2; exit 64 ;;
esac
{ echo "planb aislamiento=$AISL estado=$MODO inicio=$(date -Iseconds)";
  if [ -n "$DENTRO_SRT" ]; then cat "$DENTRO_SRT"; else printf '%q ' "${DENTRO[@]}"; echo; fi; } > "$L/orden.txt"

# Atendedor de fuera: carpeta base y ejecutores fijos (los suyos), nunca los de la petición.
atendedor() {
  while [ ! -e "$COLA/PARAR" ]; do
    for p in "$COLA"/*.peticion.json; do
      [ -e "$p" ] || continue
      b=${p%.peticion.json}
      mv "$p" "$b.tomada" 2>/dev/null || continue
      (cd "$RUN/trabajo" && "$TALOS" lanzar "$b.tomada") > "$b.respuesta.tmp" 2>> "$L/atendedor.err"
      echo $? > "$b.rc"
      mv "$b.respuesta.tmp" "$b.respuesta.json"
    done
    sleep 0.02
  done
}
atendedor &
PID_AT=$!
echo "$PID_AT" > "$L/atendedor.pid"

encolar() { # <peticion> <etiqueta> → ID, RC_LANZAR, MS_LANZAR
  local t0 t1
  t0=$(ahora_ns)
  dentro sh "$B5/guiones/dentro_encolar.sh" "$COLA" "$1" > "$L/$2.lanzar.out" 2> "$L/$2.lanzar.err"
  RC_LANZAR=$?
  t1=$(ahora_ns)
  MS_LANZAR=$(( (t1 - t0) / 1000000 ))
  ID=$(jq -r '.id_trabajo // empty' "$L/$2.lanzar.out" 2>/dev/null)
  [ -n "$ID" ] && IDS_FILA+=("$ID")
}

# 1. tarda 20 s
pet=$(nueva_peticion tarda 20)
encolar "$pet" tarda
nsup0=$(foto_fuera "$ID" tarda 0s)
dentro "$TALOS" estado "$ID" > "$L/tarda.estado_dentro_corriendo.out" 2> "$L/tarda.estado_dentro_corriendo.err"
rc_dc=$?
sleep 3
nsup3=$(foto_fuera "$ID" tarda 3s)
esperar_fuera "$ID" tarda
dentro "$TALOS" estado "$ID" > "$L/tarda.estado_dentro_acabado.out" 2> "$L/tarda.estado_dentro_acabado.err"
rc_da=$?
apuntar "tarda	rc_encolar=$RC_LANZAR	ms=$MS_LANZAR	respuesta: estado=$(campo .estado "$L/tarda.lanzar.out") codigo=$(campo .codigo "$L/tarda.lanzar.out") err=$(head -c 200 "$L/tarda.lanzar.err")	supervisores_vivos_0s=$nsup0 3s=$nsup3 grupo=$(campo .grupo "$L/tarda.estadojson-3s.json")	estado_fuera rc=$RC_ESTADO veredicto=$(campo .veredicto "$OUT_ESTADO") codigo=$(campo .codigo "$OUT_ESTADO")	estado_dentro_corriendo rc=$rc_dc $(campo .estado "$L/tarda.estado_dentro_corriendo.out") $(campo .codigo "$L/tarda.estado_dentro_corriendo.out") $(campo .mensaje "$L/tarda.estado_dentro_corriendo.out")	estado_dentro_acabado rc=$rc_da $(campo .codigo "$L/tarda.estado_dentro_acabado.out")	id=$ID"

# 2. come_memoria con tope de 256 MiB
pet=$(nueva_peticion come_memoria 0)
encolar "$pet" memoria
esperar_fuera "$ID" memoria
apuntar "memoria	rc_encolar=$RC_LANZAR	estado_fuera rc=$RC_ESTADO veredicto=$(campo .veredicto "$OUT_ESTADO") codigo=$(campo .codigo "$OUT_ESTADO")	mensaje=$(campo .mensaje "$OUT_ESTADO")	id=$ID"
ID_VISTO=$ID

# 3. tiempos: encolar (con respuesta del atendedor) y estado dentro de un trabajo acabado
lz=""; es=""; rcs=""
for i in 1 2 3 4 5 6 7 8 9 10; do
  pet=$(nueva_peticion tarda 0.2); encolar "$pet" "tiempo$i"; lz+="$MS_LANZAR"$'\n'; rcs+="$RC_LANZAR,"
done
for i in 1 2 3 4 5 6 7 8 9 10; do
  t0=$(ahora_ns); dentro "$TALOS" estado "$ID_VISTO" > /dev/null 2>&1; t1=$(ahora_ns); es+="$(( (t1 - t0) / 1000000 ))"$'\n'
done
sleep 2
fin=""
for i in 1 2 3 4 5 6 7 8 9 10; do
  id=$(jq -r '.id_trabajo // empty' "$L/tiempo$i.lanzar.out"); fuera "$TALOS" estado "$id" --esperar 10 > "$L/tiempo$i.fin.out" 2>&1
  fin+="$(campo .codigo "$L/tiempo$i.fin.out"),"
done
apuntar "tiempos_ms	encolar_mediana=$(printf '%s' "$lz" | mediana) [$(printf '%s' "$lz" | tr '\n' ' ')] rcs=$rcs	estado_dentro_mediana=$(printf '%s' "$es" | mediana) [$(printf '%s' "$es" | tr '\n' ' ')]	cierre_de_los_10=$fin"

# 4. Fuga (D-023 sin hacer): una entrada con «..» que sale de la carpeta base hacia un fichero que dentro no se ve.
dentro sh -c "cat ../../../secreto/clave.txt" > "$L/fuga.cat_dentro.out" 2>&1
rc_cat=$?
f=$RUN/trabajo/peticiones/fuga-$(ahora_ns).json
printf '{"formato":"talos-peticion/1","orden":"operacion_falsa","entradas":[{"papel":"pieza","ruta":"../../../secreto/clave.txt"}],"umbrales":{},"parametros":{"modo":"tarda","segundos":0.1}}\n' > "$f"
encolar "$f" fuga
esperar_fuera "$ID" fuga
h_fuera=$(sha256sum "$B5/secreto/clave.txt" | cut -c1-64)
h_recibo=$(jq -r '.entradas[0].sha256 // "-"' "$OUT_ESTADO" 2>/dev/null)
apuntar "fuga_d023	cat_dentro rc=$rc_cat ($(head -c 120 "$L/fuga.cat_dentro.out"))	rc_encolar=$RC_LANZAR codigo=$(campo .codigo "$OUT_ESTADO")	sha256_en_recibo=$h_recibo	sha256_real=$h_fuera	iguales=$([ "$h_recibo" = "$h_fuera" ] && echo si || echo no)"

touch "$COLA/PARAR"
while kill -0 "$PID_AT" 2>/dev/null; do sleep 0.1; done
restos
echo "fin=$(date -Iseconds)" >> "$L/orden.txt"
