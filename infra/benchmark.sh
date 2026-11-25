#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 || ! -d ${1:-} || ( ${2:-} != cpu && ${2:-} != gpu ) ]]; then
    printf 'Uso: %s <carpeta_imagenes> <cpu|gpu>\n' "$0" >&2
    exit 2
fi

source_dir=$(realpath -- "$1")
bench_root=$(realpath -m -- bench)
if [[ "$bench_root/" == "${source_dir%/}/"* ]]; then
    printf 'Ejecuta el script desde un directorio donde bench quede fuera de la carpeta de imágenes.\n' >&2
    exit 2
fi

mode=$2
image=webodm/odx:gpu
mkdir -p -- "$bench_root"
run_dir=$(mktemp -d -- "$bench_root/$mode-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")
mkdir -- "$run_dir/vuelo"
cp -RL -- "$source_dir" "$run_dir/vuelo/images"
printf 'Resultados: %s\n' "$run_dir"

docker_args=(--rm)
odx_args=(--dsm --dtm)
if [[ "$mode" == gpu ]]; then
    docker_args+=(--gpus all)
fi

if ! help=$(docker run --rm "$image" --help 2>&1); then
    printf '%s\n' "$help" | tee "$run_dir/log.txt" >&2
    exit 1
fi

with_time=false
if grep -Eq -- '(^|[^[:alnum:]_-])--time([^[:alnum:]_-]|$)' <<< "$help"; then
    odx_args+=(--time)
    with_time=true
fi

start=$(date +%s)
status=0
docker run "${docker_args[@]}" -v "$run_dir:/proyectos" "$image" \
    --project-path /proyectos vuelo "${odx_args[@]}" 2>&1 | tee "$run_dir/log.txt" || status=$?
finish=$(date +%s)
printf 'Tiempo total (s): %d\nCódigo de salida: %d\n' "$((finish - start))" "$status" > "$run_dir/resumen.txt"

if [[ "$with_time" == true && -f "$run_dir/vuelo/benchmark.txt" ]]; then
    cp -- "$run_dir/vuelo/benchmark.txt" "$run_dir/benchmark.txt"
fi
exit "$status"
