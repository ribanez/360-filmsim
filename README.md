# 360 → 16:9 con filmsim

Toolkit para el trabajo recurrente: entran **los dos videos de la cámara 360** (toma frontal y
trasera) **y un guion de frames**, y sale el **video final 16:9 en cámara lenta con el look
filmsim**.

```
360-filmsim/
├── README.md          este archivo
├── SKILL.md           skill de Hermes
├── lens.py            geometría: modelo de ojo de pez, cosido de las dos lentes, render,
│                      interpolación de la cámara (Catmull-Rom), lectura de frames por ffmpeg
├── filmsim.py         color: balance del material + recetas de film simulation (cuban, street)
├── render.py          lee el guion y renderiza la secuencia de frames   <-- entrada principal
├── nuevo_guion.py     genera un guion nuevo desde los dos videos (rutas, ventana, formato)
├── track.py           sigue un objeto en el video 360 y propone keyframes (az/el por frame)
├── calibrate.py       círculo de imagen, fov de la lente y desbalance de nivel de la costura
├── guiones/           guiones (YAML). avion_papel.yaml es el ejemplo completo (rellenar `entrada`)
├── tools/checks.py    comprobaciones: cortes/tirones, COSTURA (salto real), niveles, validez
├── tools/lee_metadata.py  la calibracion de las lentes que la camara escribe DENTRO del MP4
├── tools/guion_efectivo.py  que valores va a usar render.py de verdad (y si son del guion o del codigo)
├── tools/alinear_costura.py   genera la página HTML para alinear la costura con sliders
├── tools/anaglifo.py  rojo(trasera)/verde(frontal) sobre el render, para ver el desalineado
├── tools/ajusta_campo.py      separa el desfase de la costura en radial y tangencial
├── tools/costura_vista.py   antes/despues de la costura de un frame (banda oscura de la lente cortada)
├── tools/contact_sheet.sh   hoja de contacto densa para mirar el material
├── tools/fal_upscale.py     upscaling por API (fal.ai / SeedVR2) + stills comparativos 1:1
├── tools/upscale_compara.py pares 1:1 y video lado a lado de un original contra su upscale
├── remotion/          montaje y export (16:9, cámara lenta, fades, bt709)
└── setup_venv.sh      crea .venv con opencv + numpy + pyyaml
```

Las herramientas de diagnóstico (`alinear_costura.py`, `anaglifo.py`, `ajusta_campo.py`) toman los
dos clips de `--frontal`/`--trasera`, de las variables `FRONTAL`/`TRASERA`, o del `entrada` del
guion (ver [Rutas de los clips](#rutas-de-los-clips)).

## Requisitos

- Python 3.9+ (`./setup_venv.sh` instala opencv, numpy y pyyaml en `.venv`)
- `ffmpeg`/`ffprobe` en el PATH (decodificar el 360, `bt709`, `ffprobe` de control)
- Node 18+ y un Chromium para Remotion (`remotion/render.sh` usa Chrome de macOS; ajustar `CHROME`)
- Los dos clips de la cámara 360 (p. ej. GoPro Fusion: `GPFR####.MP4` frontal + `GPBK####.MP4` trasera)

## Flujo

```bash
./setup_venv.sh                                  # una vez
PY=./.venv/bin/python

# 0. Identificar el par de clips y crear el guion. Los nombres cambian en cada clip, asi que
#    no se escriben a mano: se pasan por variable (o se deja que nuevo_guion.py busque la
#    trasera por el numero de clip) y el guion se genera con las rutas ya puestas.
FRONT=/ruta/al/GPFRXXXX.MP4                      # lente frontal
REAR=/ruta/al/GPBKXXXX.MP4                       # lente trasera (opcional: la busca sola)
$PY nuevo_guion.py guiones/tomaX.yaml "$FRONT" --ventana 100 260 --formato 16:9

# 1. MIRAR el material antes de escribir nada (el sujeto tiene que estar donde crees)
tools/contact_sheet.sh "$FRONT" 100 260 8 6 4 /tmp/hoja_f.png
tools/contact_sheet.sh "$REAR"  100 260 8 6 4 /tmp/hoja_b.png

# 2. (opcional) seguir el objeto y sacar su trayectoria az/el
#    Si el sujeto es pequeno y hay objetos blancos quietos en la escena, pasar --seed x,y del
#    sujeto en el primer frame (se saca de la hoja de contacto): si no, el tracker puede
#    engancharse a un artefacto del fondo y lo avisa al final.
$PY track.py "$FRONT" --frames 150 175 --fondo 60 130 --lente frontal --seed 828,371 --salida /tmp/front.json
$PY track.py "$REAR"  --frames 165 230 --fondo 60 150 --lente trasera --salida /tmp/rear.json

# 3. (opcional, una vez por cámara) calibrar
$PY calibrate.py --video "$FRONT" "$REAR" --frame 130

# 4. escribir los keyframes en guiones/toma3.yaml y validarlo
$PY render.py guiones/tomaX.yaml --dry
$PY render.py guiones/tomaX.yaml --vel     # perfil de velocidad: caza arranques bruscos
$PY render.py guiones/tomaX.yaml --preview # unos frames sueltos, con az/el/fov quemados

# 5. renderizar los frames y montar (render.sh lee el formato del _meta.json que deja render.py)
$PY tools/guion_efectivo.py guiones/tomaX.yaml    # <- ANTES de renderizar: los valores efectivos
$PY render.py guiones/tomaX.yaml
remotion/render.sh out/tomaX tomaX         # -> out/toma3_{60fps,12fps}_bt709.mp4

# 6. comprobar antes de entregar
$PY tools/checks.py video out/tomaX_60fps_bt709.mp4
$PY tools/checks.py costura out/tomaX guiones/tomaX.yaml   # <- el salto REAL en la costura
$PY tools/checks.py validez out/tomaX guiones/tomaX.yaml   # frames con el cenit en cuadro
$PY tools/checks.py seam   out/tomaX guiones/tomaX.yaml    # (ver aviso abajo)
$PY tools/anaglifo.py 344                                  # rojo(trasera)/verde(frontal)

# 7. si las lineas rectas quiebran al cruzar la costura, alinear la trasera a ojo:
$PY tools/alinear_costura.py        # -> tools/alinear_costura.html (sliders + bordes + lupa 1:1)
#    y pegar el JSON del panel "parametros" en lente.trasera / costura del guion
```

**`seam` no mide lo que parece.** Su número es el salto máximo entre columnas vecinas en una
ventana ANCHA alrededor de la costura, o sea el borde más fuerte del contenido que caiga ahí. Y una
costura **mal alineada emborrona** ese borde, así que da un número *más bajo*: puede mejorar mientras
el cuadro empeora. 
`costura` localiza la costura (donde θ_f = 90°, el 50% del fundido) fila por fila
y mide ahí contra la textura de la misma fila lejos de ella, así que el número es comparable consigo
mismo y con otras versiones. `seam` queda sólo para comparar contra entregas viejas.

Dos renders de `render.py` en paralelo (16:9 y 4:5 del mismo trabajo) tardan la mitad: son
independientes. Los `render.sh` NO se pueden paralelizar: los dos copian los frames a
`remotion/public/toma`, así que van en serie.

Remotion necesita `node_modules` (1,3 GB).

```bash
cp -Rc /ruta/a/otro/proyecto-remotion/node_modules remotion/node_modules
```

## El guion

```yaml
entrada:
  frontal: /ruta/GPFRXXXX.MP4
  trasera: /ruta/GPBKXXXX.MP4        # si se omite, se renderiza solo con la frontal
ventana: [270, 392]                  # frames del video 360 ORIGINAL, inclusive
salida:
  carpeta: out/avion
  formato: "16:9"                    # 16:9 | 9:16 | 4:5 | 1:1 | 4:3 | 3:2 | [ancho, alto]
                                     # ENTRE COMILLAS: sin comillas YAML lee 4:5 como 245
  fov_eje: largo                     # a que eje corresponde el fov: h | v | largo
  fps_efectivo: 12                   # 5-15: cada frame fuente dura (fps_salida / esto)
  filmsim: filmsim                   # clave de GRADES en filmsim.py
lente:                               # correcciones de montaje por lente (opcional)
  trasera:                           # VALORES DE ESTA CÁMARA (GPFRXXXX/GPBKXXXX, 14/12):
    giro: 1.32                       # rotación sobre su propio eje, grados (ANGZ del archivo)
    esc: 0.94                        # escala radial -- EL parámetro que cierra la costura
    dx: 0                            # desplazamiento del centro, px de la imagen de la lente
    dy: 6
costura:                             # fundido de la costura (opcional)
  banda: [83, 97]                    # grados desde el eje frontal donde se funde
  forma: suave                        # suave | lineal | suave2 | cos
  suavizado: 0.21                    # limpia el ruido SOLO dentro de la banda (0..1)
  nivel: 0.13                        # OJO: DELTA de ganancia (k), NO el multiplicador:
                                     # la trasera se multiplica por 1 + k*[s(65,90,θr)+s(90,96,θr)]
                                     # 0.13 = +13% en la costura. 1.08 aquí sería k=1.08 -> x2.08.
camara:                              # (frame, azimut, elevación, fov)
  - [270, 14, 16, 100]
  - [318, 15, 20, 89]
  # o un tramo con rampa: [f0, f1, az0, az1, el0, el1, fov0, fov1]
suavizado: 1.6
roll: 0
```

### Formato de salida (16:9 / 9:16 / 4:5)

El formato lo define el guion, no el código: `render.py` escribe el tamaño en `_meta.json` y
`remotion/render.sh` lo lee de ahí para montar el video a ese tamaño.

Para entregar el mismo trabajo en horizontal y vertical, escribir el guion **una sola vez** con
`fov_eje: largo` (el fov se aplica al lado mayor del cuadro) y cambiar solo `formato`:

```bash
sed 's/formato: "16:9"/formato: "4:5"/' guiones/avion_papel.yaml > guiones/avion_papel_4x5.yaml
```

`guiones/avion_papel_4x5.yaml` es justo eso: el mismo guion en 4:5 (1080x1350), entregado y
verificado. Ojo con el detalle del `fov_eje`:

| formato | lado mayor | el fov se aplica a | que pasa con el encuadre |
|---|---|---|---|
| 16:9 (1920x1080) | horizontal | la horizontal | el caso base |
| 9:16 (1080x1920) | vertical | la vertical | misma magnificación que 16:9 (el lado mayor también son 1920 px) |
| 4:5 (1080x1350) | vertical | la vertical | **30% menos magnificación**: el lado mayor son 1350 px, no 1920 |

O sea: con `largo` el fov es "grados cubiertos por el lado mayor", y la magnificación depende de
cuántos píxeles tenga ese lado. En 4:5 el cuadro cubre 100° en vertical (mucho techo y piso) y el
sujeto sale más chico. Si querés la misma magnificación que en 16:9, multiplicá los fov del guion
por la razón de lados mayores (1350/1920 = 0.70) o usá `fov_eje: v`/`h` con los números ya
pensados para ese cuadro. Con `--preview` se ve en 30 segundos.

Direcciones en **mundo**: `az` desde el eje frontal (+Z) hacia la derecha (+X), `el` sobre el
horizonte. `az=0, el=0` es "mirando al frente"; `az=±180` es atrás; `el=90` el cenit. Para saber
dónde está el sujeto, `track.py` da (az, el) por frame y eso se pega en `camara`.

`filmsim`: `filmsim` (receta cuban sin grano, el de producción), `filmsim-grano`, `filmsim-street`
(Cuban Street Neg: menos saturación y sombras más profundas, para escenas con gente), `final`
(neutro), `calido`, `neutro`, `brillo`, `vibrante`, `none`.

## Lo que hay que respetar (si no, se rompe)

- **Decodificar con ffmpeg, no con cv2.imread**: el material va etiquetado bt709 y rango completo
  (`yuvj420p` con `color_range=tv` miente: el plano Y tiene p1<16). Leer jpgs con OpenCV aplica la
  matriz 601 de JFIF y el color sale ~6% menos saturado con el tono corrido.
- **Cámara lenta = retención de frame**, no interpolación: cada frame fuente se repite
  `fps_salida/12` veces. La misma composición sirve a 60 fps (se ve parejo en cualquier
  reproductor) y a 12 fps (archivo literal). El id de composición de Remotion no admite `_`.
- **Nunca interpolar la cámara con smoothstep por tramos**: deja la velocidad en cero en cada
  keyframe y si el tramo siguiente es rápido arranca de golpe. Catmull-Rom + suavizado, y mirar
  `--vel` antes de renderizar.
- **El cenit está sobre la costura** de las dos lentes (`theta=90` ⟺ `d_z=0`). Con el cosido no se
  ve, pero es la zona a comprobar cuando el sujeto pasa por encima.
- **Validar el guion no basta.** Un bloque reemplazado a mano puede dejar una clave FUERA sin que el
  YAML se queje, y entonces el valor entra por el **default del código**: el render sale igual, pero el
  guion deja de documentar lo que se hizo y la entrega deja de ser reproducible. `tools/guion_efectivo.py`
  imprime los valores que va a usar `render.py` y marca los que vienen del código. Pasó con
  `costura.nivel`: el default 0.13 coincidía con lo que se quería, así que la entrega salió bien por
  casualidad. Correrlo sobre **los dos guiones** (16:9 y 4:5), que se editan juntos.
- **Cada lente está CORTADA por el sensor**: el círculo de 190° no cabe en 1568x1504 (a la frontal
  le faltan ~36 px arriba y ~25 abajo; a la trasera ~33 abajo), así que en esa franja el mapa
  muestrea FUERA de la imagen. Si el cosido mezcla a peso plano, mete negro con peso > 0 y oscurece
  el cuadro: sale una banda oscura con forma de hoja/esfera en el techo (el artefacto que apareció
  al pasar a 4:5 y no estaba en 16:9). `lens.render_stitch` pesa cada lente por su validez real
  (distancia al borde de la imagen) y renormaliza, así donde una no tiene datos la otra toma el
  100%. `tools/checks.py validez` dice en qué frames hay riesgo; esos frames se miran a 100%.
- **La trasera sale 13-26% más oscura** que la frontal en las mismas direcciones
  (`calibrate.py --seam`); se corrige con `lens.rear_gain` (o `costura.nivel`, con las unidades que
  se explican abajo).
- **`costura.nivel` es el DELTA de ganancia (k), NO el multiplicador.** La trasera se multiplica por
  `1 + k*[s(65,90,θr) + s(90,96,θr)]`, así que para esta cámara el valor es **0.13** (+13%).
  Escribir `1.08` (el multiplicador) se lee como k=1.08 y la trasera sale hasta ×2.08 en su borde:
  medido, la banda de costura queda **+55% más brillante** que su entorno, o sea una línea visible.
  Ése fue el defecto que arrastraron las entregas anteriores en 16:9 y en 4:5. `render.py` ahora
  avisa e interpreta `nivel > 0.5` como multiplicador, pero conviene no confiarse: al comparar una
  ganancia entre una app y el guion, traducir (la app usa el multiplicador).
- **Las dos lentes no están alineadas exactamente**: el modelo supone que la trasera es la frontal
  girada 180° sobre Y, y basta un error de décimas de grado (o un `cx, cy` de la trasera sesgado,
  porque el sensor corta el círculo) para que las líneas rectas se **quiebren al cruzar la costura**.
  Se corrige con `lente.trasera: {giro, esc, dx, dy}`.
  **Lo que manda es `esc` (la escala radial), no el centro.** El desfase es *radial*: los `dx/dy` de
  decenas de píxeles que se usaron antes (`dx -40, dy 55.5`) movían el centro para compensar un error
  que era de radio, y las líneas seguían quebrando. Valores medidos para esta cámara (14/12):
  **`{giro: 1.32, esc: 0.94, dx: 0, dy: 6}`**. Se encuentran mirando **la costura entera a 1:1** en
  la costura entera a 1:1 en la página de alineación (`tools/alinear_costura.py`, sección 4: tira
  desplazable de φ 0° a 360°), y
  coinciden con el mínimo del ajuste por mínimos cuadrados del campo de desplazamiento (esc
  0.94-0.97): cuando una medición automática y el ojo coinciden, creerle. `giro` = 1.32 lo confirma
  `ANGZ` del propio MP4. También sirve `tools/alinear_costura.py` (HTML con sliders y bordes
  rojo/verde), pero mirando la costura **entera**: en una ventana fija el ojo se engaña.
- **La Fusion escribe su calibración dentro del MP4** (caja `fdsc` / pista GPMF): la separación entre
  centros ópticos `SHF` (**37.5 mm**), `ANGX/ANGY/ANGZ` (−0.13° / 179.994° / −1.32°), `MFOV` 100°, la
  rejilla y el polinomio de distorsión. Se lee con `tools/lee_metadata.py` (no hay que buscar en
  internet ni medir con el calibre: la cámara escribe su geometría en el archivo). Dos cosas salen de
  ahí: `ANGY` ≈ 180 y `ANGX` ≈ 0 dicen que **el eje está bien** (no hay inclinación que corregir), y
  el `SHF` explica el residuo que queda — **paralaje** (~base·sen θ / distancia), que NO se corrige
  con parámetros: se resuelve alejando el sujeto del anillo de mezcla al planificar la toma, o con
  flujo óptico por fotograma (no implementado).
- **Con las lentes alineadas, la banda ANGOSTA no sirve**: un fundido de 2° deja un escalón de tono
  visible (el desbalance de nivel entre lentes se cruza en pocos píxeles). Un fundido ancho
  (10-20°) lo suaviza y no duplica las líneas, porque el contenido ya coincide.
- **Grano**: si se pide, calibrarlo midiendo (desviación de alta frecuencia en zona plana) y con
  semilla por frame; y bajar el crf al exportar (14) o el codificador se lo come.
- **Etiquetas de color**: en ffmpeg 9 `-color_trc`/`-color_primaries` **no llegan al mp4** (salen
  como `unknown` aunque el filtro sí ponga `color_space=bt709`). Hay que forzarlas por
  `-x264-params colorprim=bt709:transfer=bt709:colormatrix=bt709` (ya está en `render.sh`), o el
  editor de video tiene que adivinar el color. Se comprueba con `ffprobe ... | grep color_`.

El detalle técnico largo de cada uno de estos puntos está en `SKILL.md` (el mismo documento, en
formato de skill).

## Upscaling por API (fal.ai / SeedVR2)

Las lentes de la Fusion graban 1568x1504 por ojo, así que el recorte 4:5 a 1080x1350 ya está cerca de
1:1 con el material: el detalle que falta no se recupera con un escalado clásico. SeedVR2 es un
modelo de restauración (quita ruido y compresión y reconstruye detalle, con consistencia temporal),
y se usa por API desde `tools/fal_upscale.py`.

```bash
$PY tools/fal_upscale.py out/clip_4x5_12fps_bt709.mp4 --dry          # que haria y cuanto cuesta
$PY tools/fal_upscale.py out/clip_4x5_12fps_bt709.mp4 \
    --desde 0 --durando 3 --compare 0 18 30                          # prueba barata (~0.20 USD)
$PY tools/fal_upscale.py out/clip_4x5_12fps_bt709.mp4 --compare 0 60 120   # el clip completo
```

- Clave: `FAL_KEY` en el entorno, o el texto de la clave en `~/.fal_key` (`chmod 600`). El script
  nunca imprime la clave.
- Entorno: `pip install -r requirements-upscale.txt` dentro de `.venv`.
- `--target 2160p` (lado corto) o `--factor 2`; `--model seedvr|topaz|bytedance` para comparar
  proveedores en el mismo endpoint.
- Coste (SeedVR2): **$0.001 por megapixel de SALIDA** (`ancho x alto x frames`). Medido: 3 s a 2x =
  210 MP = **$0.21** y 99 s de cómputo; el clip completo (10,25 s, 123 frames) a 2x = **$0.72** y
  349 s, y deja 30,7 MB (2,56x el original). La variante de 60 fps del mismo clip cuesta 5x ($3.6),
  así que el upscale va sobre el 12 fps. El script estima antes de llamar y aborta si supera
  `--max-cost` (1.5 USD por defecto).
- **La salida no trae las etiquetas de color del proyecto** (`color_space/transfer/primaries` =
  unknown). Se arregla **sin recodificar**:
  `ffmpeg -i up.mp4 -c copy -color_primaries bt709 -color_trc bt709 -colorspace bt709 -color_range tv
  up_bt709.mp4` (al recodificar con x264 en ffmpeg 9 esos flags solos se pierden; con `-c copy` sí
  quedan escritos). Comprobar con `ffprobe ... | grep color_`.
- Redondea la salida a múltiplo de 16: 1080x1350 a 2x sale **2160x2704**, no 2700 (0,15% de aspecto).
  Si la entrega tiene que medir exacto, hay que reescalar (y eso ya implica recodificar).
- La comparación va **a 1:1 y contra un Lanczos del original**: `tools/upscale_compara.py
  <original> <upscaleado> --frames 0 20 50 --video` deja los pares 1:1 (centro y zona lisa) y el video
  lado a lado. Sin eso "se ve mejor" es solo el tamaño.
- `out/upscale/` está dentro de `out/` (ignorado por git): no se versiona el material subido.

## Rutas de los clips

Ningún script lleva rutas de clips escritas dentro: `render.py`, `nuevo_guion.py`,
`tools/checks.py` y `tools/costura_vista.py` las leen del guion, y las herramientas de diagnóstico
(`alinear_costura.py`, `anaglifo.py`, `ajusta_campo.py`) las toman de:

1. `--frontal` / `--trasera` (alinear_costura.py),
2. las variables de entorno `FRONTAL` / `TRASERA`,
3. el `entrada` del guion que se les pasa (por defecto `guiones/avion_papel.yaml`).

```bash
FRONTAL=$HOME/videos/GPFR0003.MP4 TRASERA=$HOME/videos/GPBK0003.MP4 \
  $PY tools/anaglifo.py 342                  # -> out/_diag/anag_342_*.png
```

Los guiones del repo traen `/ruta/al/GPFR####.MP4` como marcador: hay que reemplazarlo por el clip
real antes de renderizar. Para no ensuciar los ejemplos versionados, los guiones con rutas reales
van en `guiones/local/`, que está en `.gitignore`.

## La skill

`SKILL.md` de este repo **es** la skill de Hermes: copiarlo a
`~/.hermes/skills/creative/360-filmsim-reel/SKILL.md` la deja disponible para que el agente la cargue
sola cuando la tarea encaja (`skill_view(name='360-filmsim-reel')`). Es el documento que hay que
editar cuando el flujo cambie; el README es la referencia para una persona.

## Qué no se versiona

`.gitignore` deja fuera lo que se regenera o es material propio:

| ruta | qué es | cómo se recupera |
|---|---|---|
| `.venv/` | entorno de Python | `./setup_venv.sh` |
| `remotion/node_modules/` | dependencias (~1,3 GB) | `npm i` en `remotion/` (o `cp -Rc` de otro proyecto) |
| `out/`, `remotion/out/`, `remotion/public/toma/` | frames y videos renderizados | `render.py` + `remotion/render.sh` |
| `tools/alinear_costura.html` | página de alineación con los frames embebidos | `$PY tools/alinear_costura.py` |
| `out/_diag/`, `*.png` | salidas de diagnóstico | se regeneran |

## Rama `kyudo-edit`

La edición concreta del video de kyudo (calibración de esa toma en 5.2K, secuencia de cámaras, zoom
a los blancos, upscale del recorte) vive en la rama `kyudo-edit`, como sección final de `SKILL.md`.
`main` es el toolkit general y no lleva datos de una toma concreta.
