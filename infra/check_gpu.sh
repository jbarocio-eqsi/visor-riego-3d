#!/usr/bin/env bash
set -euo pipefail

if (( $# != 0 )); then
    printf 'Uso: %s\n' "$0" >&2
    exit 2
fi

status=0
nvidia-smi || status=1
free -h || status=1
df -h || status=1
# Consumir toda la salida para evitar SIGPIPE con pipefail.
lscpu | { head -20; cat >/dev/null; } || status=1
docker run --rm --gpus all ubuntu:24.04 nvidia-smi || status=1
exit "$status"
