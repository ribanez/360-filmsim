---
name: 360-filmsim-reel
description: Use when 360 footage + frame guion becomes the final video.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [360, gopro-fusion, doble-lente, filmsim, remotion, guion, video]
    related_skills: [video-360-reframe, manim-video]
---

# Del video 360 al video final: dos lentes + guion de frames

## When to Use

Trabajo de edición: llegan **los dos videos de una camara 360** (toma frontal y trasera, p.ej.
GoPro Fusion `GPFRXXXX.MP4` / `GPBKXXXX.MP4`) y **un guion basado en frames**, y hay que producir
**el video final 16:9 en camara lenta con el look filmsim (sin grano)**.

Toolkit en **este repo** (Python + proyecto Remotion + venv; `./setup_venv.sh` la primera vez).
El detalle tecnico de cada decision esta en la skill `video-360-reframe`.

## Flujo (6 pasos)

Los nombres de los clips cambian en cada toma (`GPFR0002`, `GPFR0003`...): **nunca escribirlos a
mano** en los comandos. Se pasan por variable y el guion se genera con las rutas ya puestas.

```bash
cd 360-filmsim && PY=./.venv/bin/python

# 0. Identificar el par y crear el guion (nuevo_guion.py busca la trasera por el numero de clip)
FRONT=/ruta/al/GPFRXXXX.MP4
REAR=/ruta/al/GPBKXXXX.MP4
$PY nuevo_guion.py guiones/tomaX.yaml "$FRONT" --ventana 100 260 --formato 16:9

# 1. MIRAR el material antes de escribir nada. El usuario describe lo que cree que hay;
#    el material manda. Hoja de contacto densa de la ventana, en LAS DOS lentes.
tools/contact_sheet.sh "$FRONT" 100 260 8 6 4 /tmp/hoja_f.png
tools/contact_sheet.sh "$REAR"  100 260 8 6 4 /tmp/hoja_b.png

# 2. Localizar el sujeto y sacar su trayectoria (az/el por frame) -> materia prima del guion.
#    Si hay objetos blancos quietos en la escena, pasar --seed x,y del sujeto en el primer
#    frame (se saca de la hoja de contacto) o el tracker se engancha a ellos (avisa al final).
$PY track.py "$FRONT" --frames 150 175 --fondo 60 130 --lente frontal --seed 828,371 --salida /tmp/f.json
$PY track.py "$REAR"  --frames 165 230 --fondo 60 150 --lente trasera --salida /tmp/b.json

# 3. Escribir los keyframes en el guion y validarlo
$PY render.py guiones/tomaX.yaml --dry
$PY render.py guiones/tomaX.yaml --vel      # perfil de velocidad: caza arranques bruscos
$PY render.py guiones/tomaX.yaml --preview  # frames sueltos con az/el/fov quemados

# 4. Renderizar la secuencia y montar (render.sh lee formato y fps del _meta.json)
$PY render.py guiones/tomaX.yaml            # -> out/toma3/0000.jpg ... 0NNN.jpg
remotion/render.sh out/tomaX tomaX          # -> out/toma3_{60fps,12fps}_bt709.mp4

# 5. Comprobar antes de entregar
$PY tools/checks.py video   out/tomaX_60fps_bt709.mp4
$PY tools/checks.py costura out/tomaX guiones/tomaX.yaml   # el salto REAL en la costura
$PY tools/checks.py validez out/tomaX guiones/tomaX.yaml   # frames con el cenit en cuadro
$PY tools/checks.py seam    out/tomaX guiones/tomaX.yaml   # solo para comparar con entregas viejas
```

Remotion necesita `node_modules` (1,3 GB): clonarlos de un proyecto ya instalado
(`cp -Rc <otro>/node_modules remotion/node_modules`), nunca `npm i`.

Las herramientas de diagnostico (`alinear_costura.py`, `anaglifo.py`, `ajusta_campo.py`) toman los
dos clips de `--frontal`/`--trasera`, de las variables `FRONTAL`/`TRASERA`, o del `entrada` del guion.

## Formato de salida: 16:9, 9:16, 4:5...

Lo define el guion (`salida.formato`), no el codigo: `render.py` escribe el tamano en `_meta.json`
y `remotion/render.sh` lo lee para montar a ese tamano (las composiciones de Remotion sacan
ancho/alto de los props).

- **El formato va ENTRE COMILLAS**: `formato: "4:5"`. Sin comillas YAML lo lee como sexagesimal
  (4:5 -> 245, 16:9 -> 969) y el formato se ignoraba en silencio. `render.py` ahora lo detecta y
  lo interpreta igual, pero avisa; escribirlo con comillas evita la sorpresa.
- Escribir el guion **una vez** con `fov_eje: largo` y cambiar solo `formato`:
  `sed 's/formato: "16:9"/formato: "4:5"/' guiones/<toma>.yaml > guiones/<toma>_4x5.yaml`
- **`fov_eje: largo` = "grados cubiertos por el lado mayor"**, asi que la magnificacion depende de
  cuantos pixeles tenga ese lado: 9:16 (1080x1920) conserva la magnificacion del 16:9, pero 4:5
  (1080x1350) da 30% menos (1350 px de lado mayor en vez de 1920) y mucho mas techo/piso. Si hace
  falta la misma magnificacion que en 16:9, multiplicar los fov por la razon de lados mayores
  (0.70 en 4:5), o escribir el guion con `fov_eje: v`/`h` pensado para ese cuadro.
- Revisar con `--preview` en el formato nuevo antes de renderizar todo (30 s): el encuadre cambia.
- **El formato vertical SUBE el techo del cuadro y mete el cenit en escena**: el borde superior
  llega a ~95° de elevacion en 4:5 contra ~86° en 16:9. Ahi queda a la vista la franja donde el
  sensor corto el ojo de pez; si la costura no pondera por validez, sale una banda oscura con
  forma de hoja/esfera en el techo (ver el pitfall del sensor). Antes de dar la entrega por buena,
  comprobar el cenit en el formato nuevo.
- Formato vertical = `9:16` (1080x1920) para reels/TikTok, `4:5` (1080x1350) para feed.
- Nombrar la entrega con el formato y el tamano: `<proyecto>_<formato>_filmsim_cuban_singrano_
  <ancho>x<alto>_{60fps,12fps}.mp4` (p.ej. `avion_papel_4x5_filmsim_cuban_singrano_1080x1350_60fps.mp4`).

## Cortar fragmentos del material original (stream copy)

Las tomas de la Fusion se nombran por el numero de clip (`10004` = `GF010004`/`GB010004`, `0004` =
`GPFR0004`/`GPBK0004`, `20003` = `GF020003`/`GB020003`). Copiar el fragmento con stream copy:

```bash
ffmpeg -ss <inicio_s> -i ORIGEN.MP4 -t <dur_s> -map 0:v:0 -map 0:a:0 -c copy -write_tmcd 0 DEST.MP4
```

- `-map 0` completo **falla** (`Could not find tag for codec none`): mapear solo `0:v:0` y `0:a:0`.
- `-write_tmcd 0` evita la pista de timecode (1 frame con duracion absurda que infla el duration).
- `-ss` antes de `-i` da **inicio exacto al frame** incluso con `-c copy` (ffmpeg lo recorta con la
  edit list; el primer packet queda con pts negativo). Verificar con md5 de frames gray, no de
  framemd5 (que mezcla orden de decode y pre-roll).
- El fragmento **pierde la caja `fdsc`** (calibracion GPMF): guardar al lado la salida de
  `tools/lee_metadata.py` del original; no hace falta recodificar.
- El WAV de 4 canales (~6 Mbps) no lo usa el pipeline: el MP4 ya trae AAC estereo. Comprobar `df`
  antes de copiar (6 clips de 250 s ~5.7 GiB) y no llenar el disco.

## Modo 5.2K (2704x2624) y el truco de «esfera completa»

- Las lentes en modo 5.2K (2704x2624, 30000/1001 fps) son la calibracion de 1568x1504 **escalada por
  k = 2704/1568 = 1.7245** (cx, cy, R; F sigue 190) + las correcciones de la trasera. En una Fusion
  en 5.2K el ajuste de la trasera por keypoints SIFT en la banda de solape (minimos cuadrados sobre
  el error de reproyeccion) da **giro 1.179, esc 0.952, dx -12.0, dy 7.76** (rms 13 px): buen punto
  de partida por toma; los del 1568 (1.32/0.94/0/6) tambien sirven y se afinan despues.
- **Ojo con la pluma de `L.render`**: `feather=(750,795)` esta en px del 1568. Para el 2704 hay que
  pasar `feather=(0.958*R, 1.016*R)` o recorta los bordes del encuadre (parece un viñeteo).
- **`ffmpeg -ss` con `select=between` no sirve para lecturas aleatorias**: `L.read_frames` decodifica
  desde el frame 0 (lento en 5.2K). Para previews usar un lector con `-ss <frame/fps>` (seek rapido).
  El audio **solo esta en el clip trasero** (GB…): el AAC del frontal es silencio (md5 igual, rms 0).
- **Vista de la esfera completa (360)**: el pinhole no puede pasar de ~180; para el zoom-out a «toda
  la esfera» se renderiza una **ventana equirect** (az_c, el_c, ancho w; alto = w*9/16; con w>=320
  el alto se topa a 180 y quedan bandas negras). Construir `d = (cos lat sin lon, sin lat, cos lat
  cos lon)` y usar `lens._mapa_lente` para las dos lentes + `L.render_stitch` con el mismo `band`/
  `gain` (el mapa se pasa como `(mx_f,my_f,mx_r,my_r,w_f,th_r)`).
- **El pinhole y el equirect no empalman por si solos**: la identidad de escala en el centro es
  `w_equirect = W / z` con `z = (W/2)/tan(fov/2)*pi/180` px/grado; a fov 96 el equirect equivalente
  es 127° (no 96: el pinhole amplia 30% el centro). Para un zoom-out continuo: mantener z
  (96°→144.6° en pinhole = 127°→360° en equirect) y **disolver** entre las dos imagenes durante
  los primeros frames; al final queda la esfera 360x180 centrada en az 0. Un corte de proyeccion
  a pelo se ve como un salto de escala.
- **Upscale barato por fal.ai con crop**: si el zoom final solo muestra una zona del encuadre, se
  **recorta** el clip antes de subir (crop multiplo de 16 en ambos lados, para que el modelo no
  redondee la salida) y se llama a `tools/fal_upscale.py` sobre ese recorte; el coste escala con el
  area, asi que sube una fraccion de lo que costaria el frame completo. Verificar el resultado con
  `phaseCorrelate` (desplazamiento subpixel) y medias de color; el detalle de alta frecuencia se
  juzga a 1:1.
- **Audio del fragmento y `-shortest`**: el AAC solo existe en el clip trasero (el del frontal es
  silencio) y un fragmento de stream-copy puede arrastrar preroll: `ffmpeg -ss` sobre el audio
  arranca ~0.8 s tarde y dura ~0.8 s de menos. Cortar por indice de muestra del PCM decodificado
  completo (`ffmpeg -i clip -vn -f s16le` da el PCM ya sin preroll: `B[round(f0/fps*48000) : ...]`).
  Y **no usar `-shortest`** en el mux final: si el audio queda corto recorta el video (faltan
  frames) sin avisar; escribir el numero de frames exacto y punto.
- **Recorte exacto de frames de un clip a otro**: `ffmpeg -i IN -vf "select='between(n,A,B)',crop=...,
  setpts=N/30.03/TB" -r 30000/1001 -fps_mode cfr -an ...` — **sin `-an` se cuela el audio entero del
  clip y la duracion del recorte sale la del clip completo** (el modelo estima por frames, pero el
  archivo subido queda raro). Con `select` los PTS conservan el origen; `setpts=N/...` los
  renumeriza desde 0.

## Tiny planet (estereografico) dentro del pipeline

- **Formulas**: con `f` = px/rad en el centro, `rho = r_px/f`; estereografico `theta = 2*atan(rho/2)`,
  pinhole `theta = atan(rho)` (con `f = (W/2)/tan(fov/2)`). La direccion es
  `d = cos(theta)*C + sin(theta)/rho * (x*R + y*U)` con `(R, U, C)` ortonormal (derecha, arriba, centro)
  y la misma escala central px/grado = `f*pi/180` en los dos (por eso el pinhole y el esferico empalman
  con solo igualar `f` y disolver unos frames). Los mapas salen con `lens._mapa_lente(d, lente, flip)`
  + `render_stitch`, igual que en cualquier otra vista.
- **Basis y giros**: el nadir es `C=(0,-1,0)`. La base `(R, U, C)` se arma con la camara apuntando al
  nadir y una `X` fija como vector derecha: girar sobre X hasta poner `C` en el nadir centra el
  planeta; rotar en el plano (psi en la base R,U) 180 grados invierte arriba/abajo, y un giro
  posterior sobre X (pitch) lleva a la camara opuesta con la misma `X` como derecha en todo el
  recorrido, asi que se encadenan zoom-out+giro, hold del planeta y pitch-up sin cortes ni roll.
  Los angulos exactos salen de la calibracion de la camara y la direccion del sujeto (van en el guion
  de la toma, no en la herramienta).
- **Escala del planeta**: `f=170 px/rad` (r90 = 2f = 340 px, el piso ocupa ~63% de la altura). Probado:
  f=150 (300) queda chico con mucho techo, 190 (380) ok, **230 (460) corta el sujeto** en los bordes.
  En 16:9 el estereografico no muestra un casquete alrededor del cenit (esquina = 146 grados desde el nadir
  con f=170): para verlo TODO habria que usar equidistante azimutal (theta lineal), pero pierde el look
  de tiny planet.
- **Pitfall**: la `f` del pinhole es `z*180/pi` (px/rad), no `(W/2)*pi/180/z`; con esta ultima da un
  estallido radial (f ~ 1.1 px) que parece del renderer.
- **Coste**: calcular los rayos y los mapas a 1x y dejar que `render_stitch(ss=2)`/`L.render(ss=2)` haga
  el supersample: calcularlos directamente a 3840x2160 es 3-4x mas lento (3-10 s/frame vs 1.2-2.8 s).
  Cachear los mapas cuando la camara no se mueve (holds de camara fija).

## Render largo: que sea reanudable

Un render de 100 s (3000 frames) se corta si el gateway o la sesion se reinicia, y un mp4 a medio
hacer no sirve (sin moov con `+faststart` no se puede leer). Patron que funciona: `--jpeg` que escribe
`frames/f%05d.jpg` uno por uno (escritura atomica `.tmp.jpg` + rename, saltando los que ya existen) y
reanuda desde el primer frame que falta. Para no decodificar desde el frame 0 al reanudar, el lector
con seek rapido `ffmpeg -ss (k0-0.5)/fps -i clip -frames:v N -f rawvideo rgb24` da EXACTAMENTE los
mismos pixeles que `select=between(n,k0,k1)` (verificado diff 0 en k=140 y k=1500). Despues se monta
con `-framerate 30000/1001 -i frames/f%05d.jpg` y `scale=in_color_matrix=bt601:in_range=pc:
out_color_matrix=bt709:out_range=tv` (el JPEG de cv2 es JFIF 601 full range): quedan ~2 niveles de
diferencia de media contra el render directo, aceptable. Un reanudable '.'tmp' con extension .tmp no
lo abre `cv2.imwrite` ('could not find a writer'): terminar en `.tmp.jpg`.

## Camara fija: precalcular TODO una vez por render

Con camara fija (tiny planet, hold, pinhole fijo) el render generico de esfera recalcula por frame lo
que no cambia y sale ~1.7 s/frame: rayos (np.interp LUT ~1.0 s), resize x2 de los 6 mapas y la mezcla
en float32 (clip+astype 0.2 s, multiply 0.1 s, add 0.1 s). Precalcular una vez mapas 2x, validez,
pesos F=waf/tot y R=war*rear_gain/tot en punto fijo 10 bits (uint16, 3 canales) y por frame dejar solo
remap cubico x2 (lente front + rear) + multiply/add en uint16 (dtype=CV_16U, scale=1/1024) +
np.minimum(o,255).astype(uint8) + resize INTER_AREA + jpeg: 0.32-0.37 s/frame (~5x) y verificado
contra el camino de referencia (0.18 niveles de media; comparar SIEMPRE con el mismo cuadro de origen,
con frames distintos da 1.3 falsos). `R` puede pasar de 1 (lleva la ganancia de la trasera) por eso
uint16 y no uint8. Cachear tambien los rayos: en el modo planet no rehacer `rays()` por frame.

## El guion

YAML con `entrada` (los dos MP4), `ventana` [frame_ini, frame_fin] del **video 360 original**,
`salida` (carpeta, `formato`, `fov_eje`, `fps_efectivo` 5-15, `filmsim`), y `camara`: lista de
`[frame, azimut, elevacion, fov]` (o tramos de 8 numeros con rampa). `suavizado` (sigma temporal,
1.6 por defecto) y `roll`. `nuevo_guion.py` escribe el esqueleto con las rutas y el formato ya
puestos: no hace falta copiar a mano el ejemplo.

Direcciones en mundo: `az` desde el eje frontal hacia la derecha, `el` sobre el horizonte. Los
keyframes cada 2-4 frames en los tramos rapidos y cada 10-20 en los lentos. **Poner el sujeto a
unos grados del centro, no clavado**: el encuadre va por detras/debajo de la trayectoria que da
`track.py`, asi el objeto entra por el borde y el movimiento se lee.

## Entregables y convencion

- Renderizar los dos fps con el mismo contenido: **60 fps** (cuerpo con el movimiento a 12 fps
  efectivos, se ve parejo en cualquier reproductor) y **12 fps** (archivo literal).
- Nombrar `<proyecto>_<formato>_filmsim_cuban_singrano_<tamano>_{60fps,12fps}.mp4`, con el
  tamano como `<ancho>x<alto>` (o `1080p` en horizontal):
  `avion_papel_360_16x9_filmsim_cuban_singrano_1080p_60fps.mp4`,
  `avion_papel_360_4x5_filmsim_cuban_singrano_1080x1350_60fps.mp4`. Si el usuario pide grano,
  el nombre lleva `filmsim_cuban` sin `singrano`; el neutro sin receta no lleva `filmsim`.
- **Al re-renderizar con valores de lente nuevos, no pisar la entrega anterior**: moverla a un
  subdirectorio (`entrega_anterior_<valores>/`) y dejar los archivos nuevos con el nombre de siempre.
  El usuario compara versiones y quiere poder volver atras.
- Antes de renderizar, **los dos guiones del mismo trabajo** (16:9 y 4:5) se actualizan juntos: son
  dos archivos con el mismo `entrada`, `ventana` y `camara`, y solo cambia `salida.formato`. Tocar uno
  y olvidar el otro deja una de las dos entregas con la calibracion vieja.
- Fades: 0.15 s de entrada y 0.25 s de salida (los pone el componente Remotion).
- Decir siempre el peso y que el grano cuesta ~3x de bitrate.

## Checklist antes de entregar

1. `tools/checks.py video` -> sin saltos grandes de energia entre frames fuente (eso seria un
   corte o un arranque brusco de camara). Los frames repetidos de la camara lenta dan 0: es normal.
2. `tools/checks.py costura <carpeta> <guion>` -> **el salto de brillo en la columna exacta de la
   costura** (localizada donde θ_f=90, el 50% del fundido), normalizado por la textura de la misma
   fila lejos de ella. Es la medida que sirve para comparar versiones.
   **`seam` mide otra cosa y enganya**: su numero es el salto maximo entre columnas vecinas en una
   ventana ANCHA, o sea el borde mas fuerte del contenido que caiga ahi, y **premia el desenfoque**
   — una costura desalineada emborrona ese borde y da un salto MAS BAJO, asi que puede reportar
   mejor una version peor (paso comparando dos entregas y casi llevo a revertir la mejora real).
   Ordenes de magnitud (frame 392 mirando al piso, la entrega del 14/12): **1.22 niveles = 3.7x la
   textura** con `esc 0.94` y `nivel 0.13`; con los valores viejos (`esc 1.011`, `nivel 1.08`)
   2.56 niveles = 23x. Mediana sobre los 34 frames donde la costura cruza el cuadro: 1.11 (3.3x)
   contra 1.25 (7.5x); **el peor frame es el numero que importa**, la mediana la dominan los cuadros
   donde la costura cae en contenido de bajo contraste. Un escalon que se ve suele dar >=2.5 niveles
   y >8x. Y el ojo manda sobre cualquier numero.
3. Hoja de contacto del video final alrededor de cada transicion y del ultimo frame.
4. `ffprobe` del archivo: las medidas del formato (1920x1080, 1080x1350...), rango `tv` y
   `color_space/transfer/primaries` en `bt709` (en ffmpeg 9 hay que forzarlos por
   `-x264-params colorprim=bt709:transfer=bt709:colormatrix=bt709`: los flags
   `-color_trc`/`-color_primaries` solos se pierden y quedan en `unknown`).
5. El primer frame del video final = el primer frame del guion (con el fade de entrada encima).
6. `tools/guion_efectivo.py <guion>` -> que los valores de lente y costura esten ESCRITOS en el
   guion (no heredados del default del codigo) y sean los que se querian. Correrlo en los dos
   guiones antes de renderizar.
6. `tools/checks.py validez <carpeta> <guion>`: si marca frames, mirarlos a 100% en el cenit
   (banda oscura = la costura mezclando el negro de la lente cortada por el sensor).
7. Abrir la pagina de alineacion (`$PY tools/alinear_costura.py` -> `tools/alinear_costura.html`):
   las lineas que cruzan la
   costura tienen que continuarse. Si quiebran, ajustar `lente.trasera` (`esc`/`giro`/`dx`/`dy`) antes
   de dar la entrega por buena — **salvo que el quiebre caiga en el primer plano sobre el anillo**, que
   es paralaje y no se corrige con parametros (ver los pitfalls).
   Revisar **la sección 4 (costura completa)**: la tira de φ 0…360° con scroll, a 1:1 si hace falta,
   para recorrer TODO el anillo y no sólo el frame que quedó en pantalla. Los cuatro sitios críticos son
   cenit, nadir y los dos horizontes laterales (por ahí pasa el anillo de mezcla). Y guardar como preset
   los valores que el usuario haya encontrado a mano, para no perderlos.

## Pitfalls que ya costaron tiempo

- **No leer los frames con `cv2.imread`** si vienen de jpg: aplica la matriz 601 de JFIF a material
  709 (~6% menos saturacion, tono corrido). `lens.read_frames` los saca por pipe de ffmpeg en rgb24.
- **Nunca interpolar la camara con smoothstep por tramos**: deja la velocidad en cero en cada
  keyframe y el tramo rapido siguiente arranca de golpe. Catmull-Rom + suavizado gaussiano, y
  mirar `--vel` antes de renderizar.
- **El cenit esta sobre la costura** de las dos lentes: es la zona a revisar cuando el sujeto pasa
  por encima. Con el cosido no hay corte ni borde negro, pero hay que comprobarlo ahi.
- **Cada lente esta CORTADA por el sensor** (~36 px arriba y ~25 abajo la frontal, ~33 abajo la
  trasera: el circulo de 190° no cabe en 1568x1504). En esa franja el mapa muestrea FUERA de la
  imagen. Si la costura mezcla a peso plano, mete negro con peso > 0 y OSCURECE el cuadro: sale una
  banda oscura con forma de hoja/esfera en el techo. Aparecio al pasar a 4:5 y no en 16:9 porque el
  cuadro 4:5 llega a ~95° de elevacion y entra esa franja, y el 16:9 se queda en ~86°.
  `lens.render_stitch` ya pesa cada lente por su validez real (distancia al borde de la imagen) y
  renormaliza, asi donde una no tiene datos la otra toma el 100%. Diagnostico barato:
  `tools/checks.py validez` dice en que frames hay riesgo (`tools/costura_vista.py <frame> <guion>`
  dibuja el antes/despues de un frame). **Al cambiar de formato, revisar el cenit a 100%.**
- **Las dos lentes NO estan alineadas exactamente.** El modelo supone que la trasera es la frontal
  girada 180 sobre Y: basta un error de decimas de grado (o un `cx, cy` de la trasera mal ajustado,
  porque el sensor corta el circulo y sesga el ajuste) para que las lineas rectas se **quiebren al
  cruzar la costura** — se ve como si una de las dos imagenes estuviera corrida o rotada. Se corrige
  por lente desde el guion:
  `lente: {trasera: {giro: <grados>, esc: <escala radial>, dx: <px>, dy: <px>}}`
  (`giro` = rotacion sobre su propio eje, `esc` = radio/fov, `dx/dy` = centro).
  Para encontrarlos: **`tools/alinear_costura.py`** genera un HTML autocontenido con el cosido en
  vivo y la trasera en sliders, modos mezcla / frontal / trasera / diferencia / **bordes**
  (rojo=trasera, verde=frontal: si esta bien alineado las dos lineas coinciden) y una lupa 1:1 que
  se arrastra. En la vista de bordes la **franja azul marca DONDE pasa la costura**: fuera de ahi
  se usa una sola lente, asi que un desfase lejos de la franja no se ve en el video y no hay que
  gastar tiempo en el. El panel "parametros" devuelve un JSON que entra tal cual en el guion.
  **El ojo es la referencia**: este material es ruidoso y el techo es una grilla periodica, asi que
  los ajustes automaticos (correlacion, matchTemplate) dan respuestas contradictorias. Medido a
  mano, el desfase es sobre todo **radial**: pedir `esc` antes que `giro`.
  Ya se probaron y NO sirven para decidir solos (no perder tiempo repitiendolos): descenso por
  coordenadas sobre pasa-banda (roll 2.06 / yaw -1.28 / pitch 1.19 / esc 0.9925, mejora 3%) y
  correlacion de Pearson (esc 1.075 / dx 25, correlacion 0.14). Dan signos opuestos. **Pero los
  minimos cuadrados sobre el campo de desplazamiento apuntaban a `esc` 0.94-0.97, que es justo el
  valor que el ojo confirmo despues**: cuando una medicion automatica coincide con lo que se ve,
  creerle. Lo que no discrimina es la metrica GLOBAL del anillo (96-103 con cualquier juego), no
  todas las medidas. Lo que resulta estable es el perfil por filas **dentro de la banda** (desfase
  horizontal = 0 en `esc` 0.92-0.93), y aun asi hay que confirmarlo a ojo en la pagina.
  La busqueda de 6 parametros con inclinacion del eje (yaw ~ -4°,
  pitch ~ +4.6°) daba una mejora aparente del 40% que se desvanece al fijar la mascara: no repetirla
  como si fuera la solucion.
  (`tools/anaglifo.py <frame> [esc]` dibuja el rojo/verde sobre el render de Python, y
  `tools/ajusta_campo.py` separa el desfase en radial y tangencial.)
- **Interpolacion y ruido de la costura.** El guion acepta
  `costura: {banda: [a, b], forma: suave|lineal|suave2|cos, suavizado: 0..1, nivel: 0.13}`:
  `banda` son los grados desde el eje frontal donde se funde, `forma` el perfil, `suavizado`
  promedia localmente **solo dentro del fundido** (pesa por el centro de la banda) para limpiar el
  ruido de esa zona sin tocar el resto del cuadro, y `nivel` es el **DELTA de ganancia de la trasera
  (k), no el multiplicador** (`0.13` = +13% en la costura). El ejemplo `nivel: 1.13` que estaba
  escrito en la skill y en el README estaba en la convencion de la APP (multiplicador); al copiarlo
  asi al guion, donde se lee como delta, quedaba k=1.13 — y el guion traia 1.08, o sea la trasera
  x2.08 en su borde. Ver el pitfall de `nivel`: una ganancia copiada entre la app y el guion hay que
  traducirla, no trasplantarla.
  **La banda angosta NO es la solucion**: con las lentes ya alineadas, una banda de 2° deja un
  ESCALON DE TONO visible (el desbalance de nivel entre las dos lentes se cruza en pocos pixeles).
  Un fundido ancho (10-20°) suaviza ese escalon y no duplica las lineas, porque el contenido ya
  coincide. **El ancho EFECTIVO esta limitado por el corte del sensor**: donde una lente no tiene
  datos su peso va a 0, asi que abrir la banda mas alla de ~[85, 97] casi no cambia nada (en la
  direccion en que la lente esta cortada el fundido real termina en th≈90.6, no en el borde de la
  banda). Se decide mirando en la pagina de alineacion.
- **Valores medidos para ESTA camara** (GoPro Fusion `GPFR0002`/`GPBK0002`, frame 342): `lente.trasera:
  {giro: 1.32, esc: 0.94, dx: 0, dy: 6}` y `costura: {banda: [83, 97], forma: suave, suavizado: 0.21,
  nivel: 0.13}`. `giro` = 1.32 lo confirma la calibracion de fabrica del archivo (`ANGZ`), que ademas
  dice que **el eje esta bien** (`ANGY` 179.994°, `ANGX` −0.13°: no hay inclinacion que corregir) y que
  la separacion entre centros opticos es **37.5 mm** (norma de `SHF`) — de ahi sale el paralaje, que NO
  se corrige con parametros. **El desfase es RADIAL**: ver el pitfall de `esc` mas abajo.
  Todo eso lo lee `tools/lee_metadata.py <clip.MP4>` de la caja `fdsc` / pista GPMF del propio archivo:
  antes de medir nada con el calibre o de buscar especificaciones en internet, mirar ahi.
- **`costura.nivel` es el DELTA de ganancia (k), no el multiplicador.** `lens.rear_gain(th_r, k)`
  multiplica la trasera por `1 + k*[s(65,90,θr) + s(90,96,θr)]`, asi que el valor correcto para
  esta camara es **0.13** (+13% en la costura). Con `nivel: 1.08` el k era 1.08 y la trasera salia
  hasta **×2.08** en el borde: medido, la banda de costura quedaba **+55% mas brillante** que su
  entorno, o sea una linea visible — justo el sintoma de "la costura no queda bien definida".
  `render.py` ahora avisa e interpreta `nivel > 0.5` como multiplicador (1.08 → k 0.08), pero al
  comparar una ganancia entre la app y el guion hay que traducir: la app usa el MULTIPLICADOR
  (`1.13` en modo angular = k `0.13`), el guion usa el delta.
- **El desfase dominante es RADIAL, y se corrige con `esc`.** El `giro` no es el parametro a mover: los
  valores viejos (`esc` 1.011, `dx` −40, `dy` 55.5) movian el centro decenas de px para compensar un
  error que era de radio y dejaban las lineas quebradas. Encontrar `esc` a ojo sobre la costura
  completa y comprobarlo midiendo el salto en la columna exacta (pitfall de `checks.py seam`):
  `esc` 0.94 baja el salto de ~2.9 a ~1.3 niveles (de 11-14x la textura del entorno a 4x).
- **Antes de dar por buena la costura, pasarla por la pagina de alineacion**
  (`tools/alinear_costura.py`; banda desplegada, anaglifo, medicion y aviso de paralaje en vivo).
  Hay que separar dos cosas que se ven igual y
  no se arreglan igual: **calibracion** (eso si va en `lente.trasera`) y **paralaje** (no lo arregla
  ningun parametro: el primer plano que cae sobre el anillo de mezcla va a doblar siempre). Y
  comparar juegos de parametros **con mascara fija y sobre todo el anillo**, nunca sobre una ventana:
  con mascara fija, sin corregir / con centro+giro+escala / con la inclinacion del eje / con los
  valores tomados a ojo quedan todos entre 96 y 103, indistinguibles. Si el usuario dice que una
  configuracion sin corregir se ve mejor, eso vale mas que la metrica.
- **El anillo de mezcla pasa siempre por el cenit y el nadir**: el piso justo debajo y el techo justo
  encima estan SIEMPRE en la zona costurada, y ahi la distancia es la altura de la camara — con la
  camara a 0.2 m del piso son ~140 px de doblez por paralaje (`base·sen(θ)/D`; con la base real de
  esta camara, 37.5 mm: 28 px a 1 m, 14 px a 2 m, 5.6 px a 5 m). Se arregla subiendo la camara,
  sacando el primer plano del cuadro, o compensando por fotograma con flujo optico. No gastar horas en
  `esc`/`giro`/`dx`/`dy` por un quiebre que cae en el primer plano sobre el anillo.
- **Antes de reportar un ajuste automatico, fijar la mascara**: una metrica que solo compara los
  pixeles que siguen siendo validos cambia de mascara con el parametro y fabrica mejoras que no
  existen (inclinar el eje bajaba el solape valido de 14k a 4k px y "mejoraba 40%"; con mascara fija
  la ventaja desaparece). Y un optimo que cae en el borde del rango barrido no es un optimo.
- **El fundido no puede meter negro**: el peso de cada lente tiene que ser 0 fuera de su circulo de
  imagen (`r > 0.985·R`). `lens.render_stitch` ya pesa por validez; verificar igualmente al cambiar
  de formato o de encuadre.
- **La trasera sale 13-26% mas oscura** en las mismas direcciones; lo corrige `lens.rear_gain`.
  Recalibrar con `calibrate.py --seam` si cambia la camara.
- **El grano se calibra midiendo** (desviacion de alta frecuencia en zona plana), lleva semilla por
  frame, y necesita crf 14 al exportar o el codificador se lo come. Por defecto: sin grano.
- Si el sujeto es un objeto pequeno y rapido, comprobar a resolucion completa que no es la mano
  antes de seguirlo (un blob grande y borroso pegado a la lente suele ser la mano).
- **Recetas filmsim**: la receta es un conjunto de ajustes de camara, no un LUT; se emula la
  respuesta. `filmsim.py` ya trae `cuban` (Classic Cuban Neg: WB R+4/B-5, DR400, H-2, S+1, Color
  +4, Color Chrome, Clarity -4) y `street`. Para una receta nueva, traducir ajuste por ajuste.
- El id de composicion de Remotion **no admite guion bajo** (`Video-12fps` si, `Video_12fps` no).
- **Validar el guion no basta: comprobar los valores EFECTIVOS** antes de renderizar, con
  `tools/guion_efectivo.py <guion>`. Un bloque reemplazado a mano puede dejar una clave FUERA sin que
  el YAML se queje, y entonces el valor entra por el DEFAULT del codigo: el render sale igual, pero el
  guion deja de documentar lo que se hizo y la entrega deja de ser reproducible. Paso con
  `costura.nivel` (el default 0.13 coincidia, asi que la entrega salio bien por casualidad). El
  chequeo tiene que correr sobre **los dos guiones** (16:9 y 4:5): se editan juntos y es facil tocar
  uno solo.
- **Etiquetas de color al exportar**: en ffmpeg 9 `-color_trc`/`-color_primaries` no llegan al mp4
  (quedan en `unknown` aunque el filtro si ponga `color_space=bt709`). Forzarlas por
  `-x264-params colorprim=bt709:transfer=bt709:colormatrix=bt709` (ya esta en `render.sh`) o el
  editor tendra que adivinar el color. Comprobar con `ffprobe ... | grep color_`.

## Upscaling por API (fal.ai / SeedVR2)

Cuando el material se queda corto de detalle (la Fusion graba 1568x1504 por ojo: el 4:5 de 1080x1350
esta ya casi 1:1 con la fuente), se prueba restauracion, no interpolacion. `tools/fal_upscale.py`
sube el clip al CDN de fal, encola el upscale, baja el resultado y deja stills 1:1; la clave va en
`FAL_KEY` o en `~/.fal_key` (preset `API` de fal basta). Medido el 16/12/2026 sobre
`avion_4x5_12fps_bt709.mp4` (1080x1350, 12 fps, 123 frames):

- **Precio**: SeedVR2 (`fal-ai/seedvr/upscale/video`) cobra $0.001 por megapixel de SALIDA
  (ancho x alto x frames), asi que depende del tamano final y de los frames: 3 s a 2x = 210 MP =
  $0.21 y 99 s de computo; el clip completo a 2x (2160x2700) = $0.72. **La variante de 60 fps del
  mismo clip cuesta 5x** ($3.6): el upscale va sobre el 12 fps. Alternativas mas baratas si el
  presupuesto manda: ByteDance ($0.30, tope 4K) y Topaz por segundo ($0.82).
- **Respeta el encuadre** (desplazamiento medido con `phaseCorrelate`: 0.13 px a 2x) pero **redondea
  la salida a multiplo de 16**: 1080x1350 a 2x sale 2160x**2704**, no 2700 (0.15% de aspecto). Si la
  entrega tiene que medir exacto, reescalar al final.
- **Gana detalle real donde hay estructura** (pelo, montura de gafas, cuadros, bordes: textura de
  alta frecuencia x1.8) y **anade micro-textura a las superficies lisas** (pared/yeso: 0.61 -> 1.15).
  Eso NO es el `noise_scale`: con `noise_scale 0` sale casi igual (1.28 vs 1.15), es del modelo.
  En un look filmsim sin grano hay que mirarlo: puede leerse como detalle o como suciedad.
- **La salida sale SIN etiquetas de color** (`color_range/space/transfer/primaries` = unknown). Se
  arregla **sin recodificar**: `ffmpeg -i up.mp4 -c copy -color_primaries bt709 -color_trc bt709
  -colorspace bt709 -color_range tv up_bt709.mp4`. Ojo con el pitfall del export: al RECODIFICAR con
  x264 en ffmpeg 9 esos flags solos se pierden, pero con `-c copy` si quedan escritos. Comprobar con
  `ffprobe ... | grep color_`.
- Clip completo medido: 123 frames a 2x = **349 s de computo, $0.72, 30.7 MB** (2.56x el peso del
  original, 12 MB). El look cambia por zona: el techo en sombra del f90 sale mas limpio y con la
  veta de la madera mas marcada, mientras que la pared lisa del arranque gana punteado fino. Se juzga
  con el clip entero, no con un frame suelto.
- **La comparacion se hace a 1:1 y contra un Lanczos del original**: sin eso "se ve mejor" es solo el
  tamano. `tools/upscale_compara.py <original> <upscaleado> --frames ... --video` arma los pares 1:1
  (centro y zona lisa) y el video lado a lado. Medir HF/parpadeo entre frames solo ayuda como apoyo;
  con la camara moviendose la diferencia entre frames consecutivos mezcla movimiento y ruido.
- Para recuperar detalle de verdad hay que upscalear **las lentes antes de coser** (1568x1504 ->
  3136x3008): ~$1.51 por lente con solo la ventana de frames que se usa (~$3.02 las dos).

## Coste medido (M1)

- Reencuadre cosido a 1080p con supersample 2x: ~0.9-1.6 s por frame fuente. 123 frames = ~2-3 min.
  Con `costura.suavizado > 0` sube a ~1.5-2.3 s por frame (hay un blur por frame): 123 frames =
  ~3-5 min.
- **Los dos formatos del mismo trabajo van en PARALELO**: son `render.py` independientes y entre los
  dos tardan lo que tarda uno (medido: 123 frames 16:9 en 382 s + 123 frames 4:5 en 288 s, a la vez).
  Los `remotion/render.sh` **no**: los dos copian los frames a `remotion/public/toma`, asi que van en
  serie (si se lanzan juntos, uno le pisa los frames al otro).
- Export Remotion 60 fps + 12 fps + conversion bt709: ~3-4 min por variante.
- Disco: cada frame jpg 1080p ~0.4 MB; el video con grano ~40 MB, sin grano ~15 MB.

## Aplicacion: toma kyudo_0004 (solo rama kyudo-edit)

Notas, numeros y decisiones de la edicion del video de kyudo (fragmento del clip 0004, Fusion en
5.2K). Los guiones y render de la toma viven en `guiones/local/kyudo_0004*.{yaml,py}` y las notas de
cada entrega en `out/kyudo_0004*/NOTAS.md` (estas notas no se versionan). En esta rama estan
versionados los de la entrega **kyudo_0004f** (objetivos con puntos verdes):
`guiones/local/kyudo_0004f.{yaml,py}`, `detect_hits.py`, `scan_blocks.py`, `scan_targets.py`.
Nada de esto es parte del toolkit.

### Material original (disco KINGSTON)

- Las tomas viven en `/Volumes/KINGSTON/DCIM/100GFRNT` (frontal) y `100GBACK` (trasera).
- Fragmentos cortados en `~/Movies/360-clips/video_<clip>/<ORIGINAL>_<mmss>-<mmss>.MP4` + `README.md`.
- El disco interno de la Mac anda en ~6-9 GB libres: comprobar `df` antes de copiar (6 clips ~5.7 GiB).

### 5.2K, calibracion de esta camara y audio

- Ajuste de la trasera en 5.2K por keypoints SIFT en la banda de solape: **giro 1.179, esc 0.952,
  dx -12.0, dy 7.76** (rms 13 px). Los del 1568 (1.32/0.94/0/6) eran casi iguales: se pueden
  trasladar tal cual y afinar despues. Van en `lente.trasera` de `guiones/local/kyudo_0004c.yaml`.
- El PCM decodificado del fragmento da 183.000 s ya sin preroll (el AAC solo existe en el clip
  trasero; el del frontal es silencio). Sin `-an` el recorte de frames cruzado de un clip a otro
  duraba 183 s; con `-shortest` el mux final recorto el video de 2752 a 2728 frames (escribir 2752
  frames y punto).

### Secuencia (v3/v5, 3000 frames)

- Vista trasera: az 181.2, el 12.3, fov 99.5 (encuadre corrido ~"mas lejos, 50 cm mas arriba y
  30 cm a la derecha" respecto de az 180, el 9, fov 96). Camara frontal: az 0, el 5.
- Tiny planet: base de la camara trasera (az 180, el 9) rotada **-99 grados sobre X** da el nadir
  con `U=-Z` (objetivos abajo, arqueros arriba). Psi 180 en la base (R,U) deja `U=+Z` y desde ahi
  **-95 grados sobre X** lleva exacto a la camara frontal, con X fija como derecha: encadena
  zoom-out+giro, hold del planeta y pitch-up a los objetivos sin cortes ni roll.
- Escala: `f=170 px/rad` (r90 = 340 px); f=150 (300) queda chico con mucho techo, 190 (380) ok,
  **230 (460) corta a los arqueros** en los bordes. En v3/v4d se uso f=150 con el centro bajado
  110 px (sesgo a la trasera).
- Zoom a los blancos: ventana equirect que baja a w=60, az 0, el 5 (los 4-5 mato + las planchas
  rosas caben con margen; a 44-50 se cortan). La ventana se encuadra con los parametros de la
  lente frontal escalados o, si viene del crop upscaleado, con `cx'=(cx-x0)*2, R'=R*2`.
- Upscale barato por fal.ai: solo hace falta la zona de los blancos -> recorte de la lente frontal
  (crop multiplo de 16 en ambos lados, 1728x848 -> 2x = 3456x1696 sin redondeos del modelo) y
  `tools/fal_upscale.py` sobre ese clip: 47 frames a 2x = 5.86 MP/frame = **$0.28** contra ~$1.3 del
  frame completo. SeedVR2 devolvio el clip a 30 fps (`r_frame_rate=30/1`): se leen por indice;
  `phaseCorrelate` 0.05/0.11 px de desplazamiento, medias de color 111.7 vs 112.7, HF x1.25.
- Entrega `kyudo_0004e` ("vista roja"): una sola toma fija de la trasera (ventana equirect
  az 111.6..250.0, el -19.8..58.0), 1920x1080, 30000/1001 fps, audio original.

### Entrega kyudo_0004f: objetivos con puntos verdes donde llegan las flechas

- Guion del visor: camara FIJA en los objetivos, az 2.11, el 2.0, fov_h 54.3, roll 0; 16:9; filmsim
  cuban sin grano. De la ventana del guion ([0,29]) se paso a TODO el clip (f 0..5484) y la
  cadencia a 30000/1001 (el guion traia fps_efectivo 12). Audio del clip trasero.
- La vista cae entera dentro del circulo de la lente frontal (r/R max 0.35) -> sin costura: un
  solo remap (ss=2) de la lente frontal. Comprobar `r.max() < 0.95 R` de `L.maps`.
- **Deteccion de los impactos** (`detect_hits.py`, `scan_blocks.py`, `scan_targets.py`): escena
  estatica -> flecha clavada = cambio local PERSISTENTE. `detect_hits.py` compara cada frame con
  la media de los 12 frames de hace 14..3, acepta un blob si 12 frames despues sigue distinto
  (flecha en vuelo = 1-2 frames, se descarta sola) y marca como primer frame el primero del blob.
  Con `--thr 8 --area 60` salen 4 de las 5 flechas: bajar a `--thr 5 --area 30` para los puntos
  oscuros sutiles. Confirmar siempre a ojo (recortes 2-3x de f-3..f+3). Tras una flecha aceptada
  NO suprimir un radio grande (cayeron 2 a 20 px en el mismo blanco); 24 px durante 60 frames.
- **Impactos** (x,y en la vista 1920x1080): f 1143 (1669,426) blanco 4; f 1250 (205,479) blanco 1;
  f 1986 (675,441) blanco 2; f 2830 (1180,445) blanco 3; f 3503 (1680,443) blanco 4. Descarte:
  f 4941, cambio a ras del piso junto al soporte. Marcador: circulo verde radio 11, **solo
  contorno** (grosor 2), dibujado DESPUES del grado, desde el frame de llegada hasta el final.
- **Decode**: `-hwaccel videotoolbox` en la pasada secuencial (0.013 s/frame a 5.2K contra 0.24 en
  software). Para seek: `-ss (f-0.5)/fps` (el -ss exacto entrega el primer frame con pts > t).
- **Grado rapido**: `apply_recipe` gasta 0.51 s/frame en `np.interp` sobre 6 M de puntos; se
  reemplaza por LUTs uint8 de 256 por canal (`_tabla_grado` y `_tabla_receta` + `cv2.LUT`) y el
  resto en arrays: 0.9 -> 0.08 s/frame; contra `F.grade`: media 1.6, max 7 niveles. La tabla de
  warm+curva indexa el valor YA graduado (0..255), no el mapeo entrada->salida.
- Salida: pipe de RGB24 a ffmpeg (x264 crf 15 bt709 + AAC del trasero), ~0.3 s/frame -> 5485 frames
  en ~25 min, 432 MB. Entrega en `out/kyudo_0004f/kyudo_0004f_16x9_objetivos_filmsim_cuban_singrano_1920x1080_30fps.mp4`.
