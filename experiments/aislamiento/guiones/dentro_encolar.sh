# Corre DENTRO del aislamiento (plan B): deja la petición en la cola y espera la respuesta del atendedor de fuera.
# No suelta nada: solo escribe un fichero y lee otro. Uso: sh dentro_encolar.sh <carpeta cola> <peticion.json>
C=$1; P=$2
n=$(date +%s%N)-$$
cp "$P" "$C/$n.tmp" || exit 10
mv "$C/$n.tmp" "$C/$n.peticion.json" || exit 11
i=0
while [ ! -e "$C/$n.respuesta.json" ]; do
  i=$((i + 1)); [ $i -gt 500 ] && { echo '{"error":"the attendant did not answer in 10 s"}'; exit 12; }
  sleep 0.02
done
cat "$C/$n.respuesta.json"
exit "$(cat "$C/$n.rc")"
