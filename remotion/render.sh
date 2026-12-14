#!/bin/bash
# Monta y exporta el video final a partir de los frames que dejo render.py.
#
#   ./render.sh <carpeta_frames> [nombre_salida]
#
# La duracion, los fps efectivos y el TAMANO del cuadro (16:9, 9:16, 4:5...) se leen del
# _meta.json que escribe render.py: el formato lo define el guion, no este script.
#
# Ej: ./render.sh /ruta/out/avion avion
# Requiere: node_modules (clonar de otro proyecto Remotion: cp -Rc ../otro/node_modules .)
set -e
cd "$(dirname "$0")"
FRAMES_DIR="${1:?falta la carpeta de frames}"
NAME="${2:-salida}"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
META="$FRAMES_DIR/_meta.json"
[ -f "$META" ] || { echo "falta $META (lo escribe render.py)"; exit 1; }

read -r N EFF W H < <(python3 -c "
import json;m=json.load(open('$META'))
print(m['frames'], m['fps_efectivo'], m['ancho'], m['alto'])")
echo "frames=$N  fps_efectivo=$EFF  salida=${W}x${H}"

rm -rf public/toma
mkdir -p public out
cp -R "$FRAMES_DIR" public/toma
PROPS="{\"carpeta\":\"toma\",\"frames\":$N,\"effFps\":$EFF,\"fadeIn\":0.15,\"fadeOut\":0.25,\"ancho\":$W,\"alto\":$H}"

for id in Video Video-12fps; do
  suf=60fps; [ "$id" = "Video-12fps" ] && suf=12fps
  npx remotion render src/index.ts "$id" "out/${NAME}_${suf}.mp4" \
    --props="$PROPS" --codec=h264 --crf=14 --pixel-format=yuv420p \
    --browser-executable="$CHROME" | tail -1
done

# etiquetas de color: Remotion exporta bt470bg full-range (consistente pero raro de etiqueta);
# bt709 rango limitado es lo que cualquier reproductor interpreta igual.
# OJO: en ffmpeg 9 los flags -color_trc/-color_primaries NO llegan al mp4 (salen como unknown);
# hay que escribirlos por -x264-params o el NLE tiene que adivinar el color.
for src in out/${NAME}_60fps.mp4 out/${NAME}_12fps.mp4; do
  ffmpeg -hide_banner -loglevel error -y -i "$src" \
    -vf "scale=in_color_matrix=bt601:in_range=pc:out_color_matrix=bt709:out_range=tv" \
    -c:v libx264 -crf 14 -preset slow -pix_fmt yuv420p \
    -x264-params colorprim=bt709:transfer=bt709:colormatrix=bt709 \
    -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv \
    -movflags +faststart "${src%.mp4}_bt709.mp4"
  echo "  -> ${src%.mp4}_bt709.mp4"
done
