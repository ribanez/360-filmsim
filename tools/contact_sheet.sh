#!/bin/bash
# Hoja de contacto densa de un tramo, para MIRAR el material antes de escribir el guion.
#   ./contact_sheet.sh GPFR0002.MP4 300 400 8 6 4 salida.png
#   (video, frame_ini, frame_fin, cada_cuantos_frames, columnas, filas, salida)
set -e
V="${1:?falta el video}"
F0="${2:?falta frame inicial}"
F1="${3:?falta frame final}"
STEP="${4:-8}"
COLS="${5:-6}"
ROWS="${6:-4}"
OUT="${7:-hoja.png}"
ffmpeg -hide_banner -loglevel error -y -i "$V" \
  -vf "select='between(n\,$F0\,$F1)*not(mod(n\,$STEP))',scale=300:-1,tile=${COLS}x${ROWS}" \
  -fps_mode passthrough -frames:v 1 "$OUT"
echo "$OUT"
