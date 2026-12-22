#!/usr/bin/env bash
# Pruebas de trabajadores/ y de probetas/ con el entorno de .venv (Python 3.10, las versiones de requirements.lock y
# las de las pruebas, requirements-pruebas.lock). Crea el entorno si no existe o si cambió alguno de los dos ficheros;
# si ya está al día, no usa la red.
# Las pruebas que lanzan Bambu Studio solo corren con BAMBU_APPIMAGE=<ruta del AppImage>; sin ella se saltan, y el
# resumen final dice cuántas no corrieron. Las que lanzan el trabajador por el núcleo necesitan además el binario
# talos (TALOS_BIN o nucleo/target/debug/talos): sin él se saltan y el resumen las cuenta aparte. Las que mallan de
# verdad necesitan gmsh (trabajadores/montar_gmsh.sh): igual.
# Sale con 0 si todo pasa y con el código del primer grupo de pruebas que falle; un grupo que no corre ninguna prueba
# (carpeta vacía o que unittest no encuentra) también falla, con 5.
# --solo-montar: deja .venv al día y sale con 0, sin correr pruebas (lo usa el CI antes de scripts/check.sh).
set -euo pipefail

case "${1:-}" in
    ""|--solo-montar) ;;
    *) echo "uso: trabajadores/probar.sh [--solo-montar]" >&2; exit 2 ;;
esac

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
venv="$raiz/.venv"
py="$venv/bin/python"
bloqueo="$raiz/trabajadores/requirements.lock"
pruebas="$raiz/trabajadores/requirements-pruebas.lock"
marca="$venv/.talos-requirements.sha256"
quiere="$(cat "$bloqueo" "$pruebas" | sha256sum | cut -d' ' -f1)"

montar() {
    echo "== montando $venv (Python 3.10, requirements.lock y requirements-pruebas.lock)"
    if command -v uv >/dev/null 2>&1; then
        uv venv --allow-existing --python 3.10 "$venv"
        # Otra vez, con la versión entera: con «3.10», el intérprete que baja uv llega por una carpeta que es un enlace y el
        # encierro del agente no lo monta (D-279); con «3.10.x», por su carpeta de verdad.
        uv venv --allow-existing --python "$("$py" -c 'import platform; print(platform.python_version())')" "$venv"
        uv pip sync --python "$py" "$bloqueo" "$pruebas"
        uv pip install --python "$py" --no-deps -e "$raiz/trabajadores"
    else
        python3.10 -m venv "$venv"
        "$py" -m pip install --quiet -r "$bloqueo" -r "$pruebas"
        "$py" -m pip install --quiet --no-deps -e "$raiz/trabajadores"
    fi
    echo "$quiere" > "$marca"
}

if [ ! -x "$py" ] || [ "$(cat "$marca" 2>/dev/null || true)" != "$quiere" ]; then
    montar
fi
if [ "${1:-}" = "--solo-montar" ]; then
    echo "== $venv al día; sin pruebas (--solo-montar)"
    exit 0
fi

cd "$raiz"
"$py" --version
registro="$(mktemp)"
trap 'rm -f "$registro"' EXIT
codigo=0
ninguna() {     # ¿el grupo que empezó en la línea $1 del registro no corrió ninguna prueba? (Python 3.10 sale con 0)
    [ "$(tail -n +"$1" "$registro" | grep -oP '^Ran \K[0-9]+' | awk '{s += $1} END {print s + 0}')" -eq 0 ]
}
echo "== trabajadores/pruebas"
"$py" -m unittest discover -s trabajadores/pruebas -v 2>&1 | tee -a "$registro" || codigo=${PIPESTATUS[0]}
if ninguna 1; then
    echo "ATENCIÓN: trabajadores/pruebas no corrió ninguna prueba"
    [ "$codigo" -ne 0 ] || codigo=5
fi
desde=$(( $(wc -l < "$registro") + 1 ))
echo "== probetas/pruebas"
"$py" -m unittest discover -s probetas/pruebas -t . -v 2>&1 | tee -a "$registro" \
    || { r=${PIPESTATUS[0]}; [ "$codigo" -ne 0 ] || codigo=$r; }
if ninguna "$desde"; then
    echo "ATENCIÓN: probetas/pruebas no corrió ninguna prueba"
    [ "$codigo" -ne 0 ] || codigo=5
fi

# Resumen: lo cuenta de la salida de unittest -v («Ran N tests», una línea «… skipped '<motivo>'» por prueba saltada)
total=$(grep -oP '^Ran \K[0-9]+' "$registro" | awk '{s += $1} END {print s + 0}')
saltadas=$(grep -c " skipped '" "$registro" || true)
sin_bambu=$(grep -c " skipped 'falta la variable BAMBU_APPIMAGE" "$registro" || true)
sin_talos=$(grep -c " skipped 'falta el binario talos" "$registro" || true)
sin_gmsh=$(grep -c " skipped 'falta gmsh" "$registro" || true)
esperados=$(grep -c " \.\.\. expected failure$" "$registro" || true)
echo "== resumen: $total pruebas, $((total - saltadas)) corrieron, $saltadas saltadas ($sin_bambu por falta de" \
     "BAMBU_APPIMAGE, $sin_talos por falta del binario talos, $sin_gmsh por falta de gmsh), $esperados fallos" \
     "esperados; código $codigo"
if [ "$sin_bambu" -gt 0 ]; then
    echo "ATENCIÓN: $sin_bambu pruebas no corrieron: falta BAMBU_APPIMAGE"
fi
if [ "$sin_talos" -gt 0 ]; then
    echo "ATENCIÓN: $sin_talos pruebas no corrieron: falta el binario talos (TALOS_BIN o nucleo/target/debug/talos)"
fi
if [ "$sin_gmsh" -gt 0 ]; then
    echo "ATENCIÓN: $sin_gmsh pruebas no corrieron: falta gmsh (trabajadores/montar_gmsh.sh)"
fi
if [ "$esperados" -gt 0 ]; then
    echo "ATENCIÓN: $esperados fallos esperados (marcados con su motivo en la prueba; no cuentan como pasadas)"
fi
exit "$codigo"
