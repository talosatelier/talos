# Corre DENTRO del aislamiento: lanza y espera el recibo sin salir (el aislamiento vive mientras corre el trabajo).
# Uso: sh dentro_lanzar_y_esperar.sh <talos> <peticion.json>
T=$1; P=$2
salida=$("$T" lanzar "$P"); rc=$?
echo "rc_lanzar=$rc lanzar: estado=$(printf '%s' "$salida" | jq -r '.estado // "-"') codigo=$(printf '%s' "$salida" | jq -r '.codigo // "-"')"
id=$(printf '%s' "$salida" | jq -r '.id_trabajo // empty')
[ -z "$id" ] && { echo "sin id: $salida" | head -c 400; exit 9; }
for i in 1 2 3; do
  fin=$("$T" estado "$id" --esperar 30); rc=$?
  [ "$rc" != 75 ] && break
done
echo "estado_dentro rc=$rc veredicto=$(printf '%s' "$fin" | jq -r '.veredicto // "-"') codigo=$(printf '%s' "$fin" | jq -r '.codigo // "-"') mensaje=$(printf '%s' "$fin" | jq -r '.mensaje // "-"') id=$id"
