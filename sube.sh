#!/usr/bin/env bash
set -eu

rpi_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
destino='guiador@192.168.0.208:/home/guiador/'

origenes=("$rpi_dir/config" "$rpi_dir/dist" "$rpi_dir/Espejo")
for carpeta in "${origenes[@]}"; do
    if [[ ! -d "$carpeta" ]]; then
        printf 'No se encontro la carpeta: %s\n' "$carpeta" >&2
        exit 1
    fi
done

exec scp -o BatchMode=no -r "${origenes[@]}" "$destino"
