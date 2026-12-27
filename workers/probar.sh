#!/usr/bin/env bash
# Pruebas de workers/ y de test_parts/ con el entorno de .venv (Python 3.10, las versiones de requirements.lock y
# las de las pruebas, requirements-pruebas.lock). Crea el entorno si no existe o si cambió alguno de los dos ficheros;
# si ya está al día, no usa la red.
# Las pruebas que lanzan Bambu Studio solo corren con BAMBU_APPIMAGE=<ruta del AppImage>; sin ella se saltan, y el
# resumen final dice cuántas no corrieron. Las que lanzan el trabajador por el núcleo necesitan además el binario
# talos (TALOS_BIN o core/target/debug/talos): sin él se saltan y el resumen las cuenta aparte. Las que mallan de
# verdad necesitan gmsh (workers/montar_gmsh.sh): igual.
# Sale con 0 si todo pasa y con el código del primer grupo de pruebas que falle; un grupo que no corre ninguna prueba
# (carpeta vacía o que unittest no encuentra) también falla, con 5.
# --setup-only: deja .venv al día y sale con 0, sin correr pruebas (lo usa el CI antes de scripts/check.sh).
# The tests of machining and those of electronics take long: they go apart, by files and several at once (`at_once`). In the CI each of the
# two has its own job, so each job says which part is its own: --only-machining, --only-electronics; --without-apart, everything else.
# Without any of them, everything.
set -euo pipefail

apart=(machining electronics)
case "${1:-}" in
    "") mine=("${apart[@]}") ;;
    --setup-only|--without-apart) mine=() ;;
    --only-machining|--only-electronics) mine=("${1#--only-}") ;;
    *) echo "usage: workers/probar.sh [--setup-only | --without-apart | --only-machining | --only-electronics]" >&2; exit 2 ;;
esac

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
venv="$raiz/.venv"
py="$venv/bin/python"
bloqueo="$raiz/workers/requirements.lock"
pruebas="$raiz/workers/requirements-pruebas.lock"
marca="$venv/.talos-requirements.sha256"
quiere="$(cat "$bloqueo" "$pruebas" | sha256sum | cut -d' ' -f1)"

montar() {
    echo "== setting up $venv (Python 3.10, requirements.lock and requirements-pruebas.lock)"
    if command -v uv >/dev/null 2>&1; then
        uv venv --allow-existing --python 3.10 "$venv"
        # Otra vez, con la versión entera: con «3.10», el intérprete que baja uv llega por una carpeta que es un enlace y el
        # encierro del agente no lo monta (D-279); con «3.10.x», por su carpeta de verdad.
        uv venv --allow-existing --python "$("$py" -c 'import platform; print(platform.python_version())')" "$venv"
        uv pip sync --python "$py" "$bloqueo" "$pruebas"
        uv pip install --python "$py" --no-deps -e "$raiz/workers"
    else
        python3.10 -m venv "$venv"
        "$py" -m pip install --quiet -r "$bloqueo" -r "$pruebas"
        "$py" -m pip install --quiet --no-deps -e "$raiz/workers"
    fi
    echo "$quiere" > "$marca"
}

if [ ! -x "$py" ] || [ "$(cat "$marca" 2>/dev/null || true)" != "$quiere" ]; then
    montar
fi
if [ "${1:-}" = "--setup-only" ]; then
    echo "== $venv up to date; no tests (--setup-only)"
    exit 0
fi

cd "$raiz"
"$py" --version
registro="$(mktemp)"
parts="$(mktemp -d)"
trap 'rm -rf "$registro" "$parts"' EXIT
codigo=0
at_once() {     # as many as cores, if they fit in the free memory at 2 GB each (the two longest reach about 1 GB); from 1 to 4
    local n room
    n="$(nproc)"
    room=$(( $(awk '/^MemAvailable:/ {print $2}' "${1:-/proc/meminfo}") / 2097152 ))
    [ "$room" -ge "$n" ] || n=$room
    [ "$n" -le 4 ] || n=4
    [ "$n" -ge 1 ] || n=1
    echo "$n"
}
ninguna() {     # ¿el grupo que empezó en la línea $1 del registro no corrió ninguna prueba? (Python 3.10 sale con 0)
    [ "$(tail -n +"$1" "$registro" | grep -oP '^Ran \K[0-9]+' | awk '{s += $1} END {print s + 0}')" -eq 0 ]
}
if [[ "${1:-}" != --only-* ]]; then
    echo "== workers/pruebas (without ${apart[*]})"
    "$py" workers/tests_without.py "${apart[@]}" 2>&1 | tee -a "$registro" || codigo=${PIPESTATUS[0]}
    if ninguna 1; then
        echo "WARNING: workers/pruebas ran no tests"
        [ "$codigo" -ne 0 ] || codigo=5
    fi
    desde=$(( $(wc -l < "$registro") + 1 ))
    echo "== test_parts/pruebas"
    "$py" -m unittest discover -s test_parts/pruebas -t . -v 2>&1 | tee -a "$registro" \
        || { r=${PIPESTATUS[0]}; [ "$codigo" -ne 0 ] || codigo=$r; }
    if ninguna "$desde"; then
        echo "WARNING: test_parts/pruebas ran no tests"
        [ "$codigo" -ne 0 ] || codigo=5
    fi
fi

one_file() {    # folder, file: in its process; what it says is shown whole when it ends, so that the lines of two do not mix.
    local name log r; name="$(basename "$2" .py)"; log="$parts/$1/$name.log"
    "$py" -m unittest discover -s "workers/pruebas/$1" -t workers/pruebas -p "$name.py" -v > "$log" 2>&1
    r=$?
    if [ "$r" -eq 0 ] && ! grep -qE '^Ran [1-9]' "$log"; then
        echo "WARNING: $2 ran no tests" >> "$log"
        r=5
    fi
    echo "$r" > "$parts/$1/$name.code"
    flock "$parts/turn" bash -c 'echo "== $1: code $2"; cat "$3"' _ "$2" "$r" "$log"
}
export -f one_file
export py parts
for folder in ${mine[@]+"${mine[@]}"}; do
    together="$(at_once)"
    echo "== workers/pruebas/$folder, $together files at once"
    mkdir "$parts/$folder"
    mapfile -t files < <(find "workers/pruebas/$folder" -name 'test_*.py' | sort)
    # The longest first, so that it does not start when the others are ending.
    printf '%s\n' "${files[@]}" | awk '/test_(planner|pipeline|sweeps|rules|blind|example)\.py$/ {print; next} {rest = rest $0 "\n"} END {printf "%s", rest}' \
        | xargs -P "$together" -I{} bash -c 'one_file "$1" "$2"' _ "$folder" {} || true
    for f in ${files[@]+"${files[@]}"}; do
        name="$(basename "$f" .py)"
        r="$(cat "$parts/$folder/$name.code" 2>/dev/null || echo 1)"
        [ "$r" = 0 ] || { echo "WARNING: $f failed (code $r)"; [ "$codigo" -ne 0 ] || codigo=$r; }
        cat "$parts/$folder/$name.log" >> "$registro" 2>/dev/null || true
    done
    [ "${#files[@]}" -gt 0 ] || { echo "WARNING: there are no tests of $folder"; [ "$codigo" -ne 0 ] || codigo=5; }
done

# Resumen: lo cuenta de la salida de unittest -v («Ran N tests», una línea «… skipped '<motivo>'» por prueba saltada)
total=$({ grep -oP '^Ran \K[0-9]+' "$registro" || true; } | awk '{s += $1} END {print s + 0}')
saltadas=$(grep -c " skipped '" "$registro" || true)
sin_bambu=$(grep -c " skipped 'falta la variable BAMBU_APPIMAGE" "$registro" || true)
sin_talos=$(grep -c " skipped 'falta el binario talos" "$registro" || true)
sin_gmsh=$(grep -c " skipped 'falta gmsh" "$registro" || true)
esperados=$(grep -c " \.\.\. expected failure$" "$registro" || true)
echo "== summary: $total tests, $((total - saltadas)) ran, $saltadas skipped ($sin_bambu for lack of" \
     "BAMBU_APPIMAGE, $sin_talos for lack of the talos binary, $sin_gmsh for lack of gmsh), $esperados expected" \
     "failures; code $codigo"
if [ "$sin_bambu" -gt 0 ]; then
    echo "WARNING: $sin_bambu tests did not run: BAMBU_APPIMAGE is missing"
fi
if [ "$sin_talos" -gt 0 ]; then
    echo "WARNING: $sin_talos tests did not run: the talos binary is missing (TALOS_BIN or core/target/debug/talos)"
fi
if [ "$sin_gmsh" -gt 0 ]; then
    echo "WARNING: $sin_gmsh tests did not run: gmsh is missing (workers/montar_gmsh.sh)"
fi
if [ "$esperados" -gt 0 ]; then
    echo "WARNING: $esperados expected failures (marked with their reason in the test; they do not count as passed)"
fi
exit "$codigo"
