"""Comprobaciones antes de entregar: cortes/tirones, costura y niveles.

    python tools/checks.py video  salida/toma_60fps_bt709.mp4
    python tools/checks.py frames carpeta/de/frames
    python tools/checks.py seam   carpeta/de/frames  guiones/avion_papel.yaml
    python tools/checks.py validez carpeta/de/frames guiones/avion_papel_4x5.yaml

- video:  energia de movimiento por frame fuente. Un corte entre dos tomas o un arranque brusco
          de camara aparece como un salto grande en esa serie.
- frames: brillo, percentiles, saturacion y % de pixeles quemados (clip) de la secuencia.
- seam:   perfil de brillo perpendicular a la costura de las dos lentes en los frames donde
          cae dentro del cuadro; si el salto maximo entre columnas vecinas es <1 nivel, no hay
          escalon visible.
- validez: cuanta luz perderia la costura por mezclar la lente cortada por el sensor (banda
          oscura con forma de hoja/esfera). Dice EN QUE FRAMES mirar el cenit a ojo.
"""
import argparse
import glob
import os
import subprocess
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import filmsim as F
import lens as L


def video_motion(path, w=480, h=270, eff=12, fps=60):
    """Energia de movimiento por frame FUENTE (no por frame de salida).

    Con camara lenta por retencion, 4 de cada 5 frames de salida son identicos: hay que quedarse
    con el primero de cada grupo o la serie sale llena de ceros y los saltos no significan nada.
    """
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', path, '-vf', 'scale=%d:%d' % (w, h),
                          '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], stdout=subprocess.PIPE)
    n = w * h
    prev, d = None, []
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        g = np.frombuffer(b, np.uint8).reshape(h, w).astype(np.float32)
        d.append(0.0 if prev is None else float(np.abs(g - prev).mean()))
        prev = g
    p.stdout.close()
    p.wait()
    d = np.array(d)
    hold = max(1, int(round(fps / eff)))
    src = np.array([d[k * hold] for k in range(1, len(d) // hold)])   # un valor por frame fuente
    jumps = np.abs(np.diff(src)) if len(src) > 1 else np.array([0.0])
    j = int(np.argmax(jumps))
    loc = src[max(0, j - 3):j + 4].mean()
    print('%-40s frames=%4d  movimiento por frame fuente: media=%.2f max=%.2f  |  mayor salto=%.2f '
          'en el frame fuente %d (media vecina %.2f, ratio %.1fx)' % (
              os.path.basename(path), len(d), src.mean(), src.max(), jumps.max(), j, loc,
              jumps.max() / max(loc, 1e-6)))
    print('   serie cada %d frames fuente: %s' % (max(1, len(src) // 24),
                                                 np.round(src[::max(1, len(src) // 24)], 2)))
    return src


def frames_stats(carpeta):
    fs = sorted(glob.glob(os.path.join(carpeta, '*.jpg')) + glob.glob(os.path.join(carpeta, '*.png')))
    if not fs:
        raise SystemExit('sin frames en %s' % carpeta)
    print('%-38s %d frames' % (os.path.basename(carpeta.rstrip('/')), len(fs)))
    for f in fs[::max(1, len(fs) // 6)]:
        s = F.stats(cv2.imread(f), os.path.basename(f))
        print('   %-10s brillo=%5.1f p50=%3.0f p95=%3.0f sat=%5.1f clip255=%4.1f%%' % (
            s['tag'], s['brillo'], s['p50'], s['p95'], s['sat'], s['clip']))


def seam_profile(carpeta, guion):
    import render as R
    g = R.load_guion(guion)
    keys, f0, f1, W, H = R.plan_del_guion(g)
    items = {it[0]: it for it in L.plan_frames(keys, f0, f1, float(g.get('suavizado', 1.6)))}
    fs = sorted(glob.glob(os.path.join(carpeta, '*.jpg')))
    print('frames  costura(px)  salto maximo entre columnas vecinas')
    print('(ojo: este numero es el borde mas fuerte de una ventana ANCHA, no el salto de la costura,')
    print(' y una costura desalineada lo BAJA porque emborrona ese borde. Para el salto de verdad:')
    print(' tools/checks.py costura <carpeta> <guion>)')
    for n, f in enumerate(fs):
        src = f0 + n
        if src not in items:
            continue
        _, az, el, fv = items[src]
        m = L.maps_stitch(W // 4, H // 4, fv, az, el, 0.0)
        th_r = m[5]
        band = np.abs(np.degrees(th_r) - 90.0) < 3.0
        if band.sum() < 200:
            continue
        ys, xs = np.nonzero(band)
        im = cv2.imread(f)
        if im is None:
            continue
        im = cv2.resize(im, (W // 4, H // 4))
        cy, cx = int(ys.mean()), int(xs.mean())
        y0, y1 = max(0, cy - 30), min(im.shape[0], cy + 30)
        x0, x1 = max(0, cx - 50), min(im.shape[1], cx + 50)
        prof = im[y0:y1, x0:x1].mean(axis=(0, 2))
        step = float(np.abs(np.diff(prof)).max()) if len(prof) > 1 else 0.0
        print('  %4d      %6d          %.2f %s' % (src, band.sum(), step,
                                                   '(ok)' if step < 2.0 else '<-- revisar'))


def validez_costura(carpeta, guion):
    """Cuanta luz perderia la costura por mezclar la lente que no tiene datos ahi.

    El sensor corta cada ojo de pez (la Fusion no captura el circulo entero): en la franja junto
    al borde, el mapa muestrea FUERA de la imagen y devuelve negro aunque su peso sea > 0. Un
    cosido que no lo tenga en cuenta oscurece el cuadro ahi y deja una banda/hoja oscura (el
    artefacto que aparecio al pasar a 4:5, porque la ventana llega mas alto que en 16:9).

    `render_stitch` ya pondera por validez y renormaliza, asi que un valor alto NO es un fallo por
    si mismo: es el aviso de EN QUE FRAMES mirar el cenit a ojo (y de que si el cosido vuelve a
    mezclar a peso plano, ahi se vera la banda).
    """
    import render as R
    g = R.load_guion(guion)
    keys, f0, f1, W, H = R.plan_del_guion(g)
    items = {it[0]: it for it in L.plan_frames(keys, f0, f1, float(g.get('suavizado', 1.6)))}
    SW, SH = L.probe(g['entrada']['frontal'])[:2]
    fs = sorted(glob.glob(os.path.join(carpeta, '*.jpg')))
    print('frames  perdida  pixeles  (luz que perderia la costura de peso plano)')
    peor, peor_f = 0.0, 0
    for n, f in enumerate(fs):
        src = f0 + n
        if src not in items:
            continue
        _, az, el, fv = items[src]
        mx_f, my_f, mx_r, my_r, w_f, _ = L.maps_stitch(W // 2, H // 2, fv, az, el, 0.0)
        vf = (mx_f >= 0) & (mx_f < SW) & (my_f >= 0) & (my_f < SH)
        vr = (mx_r >= 0) & (mx_r < SW) & (my_r >= 0) & (my_r < SH)
        perdida = w_f * (1.0 - vf) + (1.0 - w_f) * (1.0 - vr)
        v, p = float(perdida.mean()), float((perdida > 0.02).mean())
        if v > peor:
            peor, peor_f = v, src
        if v > 5e-4:
            print('  %4d    %5.2f%%   %6.2f%%   <-- el cenit entra en cuadro: mirar a 100%%' % (
                src, 100 * v, 100 * p))
    print('peor: %.2f%% de luz en el frame %d (%s). Esos frames son los que hay que mirar a 100%%: '
          'si aparece banda oscura, la costura esta mezclando a peso plano la lente que el sensor '
          'corto.' % (100 * peor, peor_f, 'revisar' if peor > 5e-4 else 'sin riesgo'))


def costura_step(carpeta, guion, cada=25, media=18, lejos=260):
    """El salto de brillo JUSTO en la columna de la costura, contra la textura del entorno.

    `seam` mide el salto maximo entre columnas vecinas en una ventana ancha, y eso premia a una
    costura MAL alineada: si las dos lentes no coinciden, el fundido EMBORRONA el borde que cae ahi
    y el maximo baja. Este chequeo localiza la costura (donde theta_f = 90, que es el 50% del
    fundido) fila por fila y mide ahi, comparando con el salto tipico de la MISMA fila lejos de la
    costura. Un ratio cercano a 1 significa que la costura no se distingue de la textura de la
    escena; un ratio alto es un escalon de verdad.
    """
    import render as R
    g = R.load_guion(guion)
    keys, f0, f1, W, H = R.plan_del_guion(g)
    items = {it[0]: it for it in L.plan_frames(keys, f0, f1, float(g.get('suavizado', 1.6)))}
    fs = sorted(glob.glob(os.path.join(carpeta, '*.jpg')))
    cache = {}

    def linea(az, el, fv):                      # x de la costura en cada fila (la costura es recta:
        k = (round(az, 2), round(el, 2), round(fv, 2))          # un plano por el centro optico)
        if k not in cache:
            d = L._rays(W, H, fv, az, el, 0.0)
            _, _, th_f = L._mapa_lente(d, L.LENS_FRONT, False)
            a = np.degrees(th_f)
            xs = np.full(H, -1, np.int32)
            for y in range(H):
                i = int(np.argmin(np.abs(a[y] - 90.0)))
                if abs(a[y, i] - 90.0) < 0.5:
                    xs[y] = i
            cache[k] = xs
        return cache[k]

    print('frames   salto en la costura   textura lejos   ratio')
    ratios = []
    for n, f in enumerate(fs):
        src = f0 + n
        if src not in items:
            continue
        _, az, el, fv = items[src]
        xs = linea(az, el, fv)
        im = cv2.imread(f, cv2.IMREAD_GRAYSCALE)
        if im is None:
            continue
        cerca, ref = [], []
        for y in range(0, H, cada):
            x = int(xs[y])
            if x < lejos + media or x > W - lejos - media:
                continue
            lin = im[max(0, y - 4):y + 5].mean(axis=0)
            d = np.abs(np.diff(lin))
            cerca.append(d[x - media:x + media].max())
            ref.append(np.median(np.r_[d[x - lejos:x - media], d[x + media:x + lejos]]))
        if len(cerca) < 4:
            continue                                # la costura no cruza este cuadro
        c, r = float(np.median(cerca)), float(np.median(ref))
        ratios.append((src, c, r))
        print('  %4d          %5.2f            %5.2f        %4.1fx %s' % (
            src, c, r, c / max(r, 0.01), '<-- mirar' if c / max(r, 0.01) > 8 else ''))
    if ratios:
        c = float(np.median([x[1] for x in ratios]))
        r = float(np.median([x[2] for x in ratios]))
        peor = max(ratios, key=lambda x: x[1] / max(x[2], 0.01))
        print('mediana: %.2f niveles en la costura contra %.2f de textura (%.1fx) en %d frames.  '
              'peor frame: %d (%.1fx)' % (c, r, c / max(r, 0.01), len(ratios), peor[0],
                                           peor[1] / max(peor[2], 0.01)))
        print('referencia: una costura bien resuelta queda en 1-2 niveles y no mas de ~4x la textura; '
              'un escalon que se ve suele dar >=2.5 niveles y >8x. Lo que importa es el PEOR frame: '
              'la mediana la dominan los cuadros donde la costura cae en contenido de bajo contraste.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('modo', choices=['video', 'frames', 'costura', 'seam', 'validez'])
    ap.add_argument('objetivo')
    ap.add_argument('guion', nargs='?')
    a = ap.parse_args()
    if a.modo == 'video':
        video_motion(a.objetivo)
    elif a.modo == 'frames':
        frames_stats(a.objetivo)
    elif a.modo == 'validez':
        if not a.guion:
            raise SystemExit('validez necesita el guion')
        validez_costura(a.objetivo, a.guion)
    elif a.modo == 'seam':
        if not a.guion:
            raise SystemExit('seam necesita el guion')
        seam_profile(a.objetivo, a.guion)
    else:
        if not a.guion:
            raise SystemExit('costura necesita el guion')
        costura_step(a.objetivo, a.guion)


if __name__ == '__main__':
    main()
