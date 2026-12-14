"""Sigue un objeto que se mueve por el video 360 y propone los keyframes del guion.

    python track.py GPFR0002.MP4 --frames 320 345 --fondo 230 300 --lente frontal
    python track.py GPBK0002.MP4 --frames 335 400 --fondo 230 320 --lente trasera --salida rear.json

Metodo: fondo = mediana temporal de un tramo sin el sujeto; por frame, |frame - fondo| con
umbral, componentes conexos y el blob mas grande (o el mas cercano al anterior). Devuelve, por
frame, el centroide y la direccion mundo (az/el) usando el modelo de lente -> eso es lo que se
pega en la seccion `camara` del guion.

Un blob grande y borroso pegado a la lente suele ser la mano, no el sujeto: confirmarlo con una
hoja de contacto antes de construir el seguimiento (tools/contact_sheet.sh).
"""
import argparse
import json
import sys
import os

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lens as L


def background(path, f0, f1, step=4):
    acc = []
    for i, img in enumerate(L.read_frames(path, f0, f1)):
        if i % step == 0:
            acc.append(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    return np.median(np.stack(acc), 0).astype(np.uint8)


def static_mask(path, f0, f1, bg, thr=35, frac=0.6):
    """Pixeles que difieren del fondo en casi TODOS los frames: artefactos del fondo (p.ej. la
    ropa del sujeto que quedo tapada cuando se construyo la mediana), no el sujeto que se mueve."""
    acc, n = None, 0
    for img in L.read_frames(path, f0, f1):
        d = cv2.absdiff(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), bg) > thr
        acc = d.astype(np.float32) if acc is None else acc + d
        n += 1
    return (acc / max(n, 1)) > frac


def track(path, f0, f1, bg, lens, min_area=150, bright=True, seed=None, static=None):
    prev = seed
    out = []
    for img in L.read_frames(path, f0, f1):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        d = cv2.absdiff(g, bg)
        m = ((d > 35) & (g > 120 if bright else True)).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        n, lab, st, ce = cv2.connectedComponentsWithStats(m, 8)
        cand = []
        for j in range(1, n):
            if st[j, 4] < min_area:
                continue
            if static is not None:                      # descarta artefactos persistentes
                x, y, w, h = st[j, 0], st[j, 1], st[j, 2], st[j, 3]
                if static[y:y + h, x:x + w].mean() > 0.5:
                    continue
            cand.append((st[j, 4], ce[j]))
        if not cand:
            out.append(None)
            continue
        if prev is None:
            best = max(cand, key=lambda c: c[0])
        else:                                   # el mas cercano al frame anterior
            best = min(cand, key=lambda c: np.hypot(*(c[1] - prev)))
            if best[0] < min_area:
                best = max(cand, key=lambda c: c[0])
        prev = best[1]
        out.append((float(best[1][0]), float(best[1][1]), int(best[0])))
    return out


def to_azel(c, lens):
    dx, dy = c[0] - lens['cx'], c[1] - lens['cy']
    r = np.hypot(dx, dy)
    phi = np.arctan2(-dy, dx)
    th = (r / lens['R']) * np.radians(lens['F'] / 2.0)
    d = np.array([np.sin(th) * np.cos(phi), np.sin(th) * np.sin(phi), np.cos(th)])
    if lens['rear']:
        d[0] *= -1
        d[2] *= -1
    return L.azel_from_dir(d)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('video')
    ap.add_argument('--frames', nargs=2, type=int, required=True, help='inicio fin (fuente)')
    ap.add_argument('--fondo', nargs=2, type=int, required=True, help='tramo sin el sujeto')
    ap.add_argument('--lente', choices=['frontal', 'trasera'], default='frontal')
    ap.add_argument('--min-area', type=int, default=150)
    ap.add_argument('--seed', help='x,y del sujeto en el primer frame (si hay varios objetos)')
    ap.add_argument('--sin-filtro-estatico', action='store_true',
                    help='no descartar los blobs que no se mueven (por defecto si se descartan)')
    ap.add_argument('--salida', default='track.json')
    a = ap.parse_args()
    lens = dict(L.LENS_FRONT if a.lente == 'frontal' else L.LENS_REAR)
    lens['rear'] = a.lente == 'trasera'
    bg = background(a.video, a.fondo[0], a.fondo[1])
    static = None if a.sin_filtro_estatico else static_mask(a.video, a.frames[0], a.frames[1], bg)
    seed = tuple(float(x) for x in a.seed.split(',')) if a.seed else None
    res = track(a.video, a.frames[0], a.frames[1], bg, lens, a.min_area, seed=seed, static=static)
    data = []
    print(' frame   centroide        area   az      el')
    for i, c in enumerate(res):
        f = a.frames[0] + i
        if c is None:
            print('  %4d   (sin deteccion)' % f)
            continue
        az, el = to_azel(c, lens)
        data.append(dict(frame=f, x=c[0], y=c[1], area=c[2], az=az, el=el))
        print('  %4d   (%7.1f,%7.1f) %6d  %7.2f %6.2f' % (f, c[0], c[1], c[2], az, el))
    json.dump(data, open(a.salida, 'w'), indent=1)
    # aviso util: un blob que casi no se mueve es un artefacto del fondo, no el sujeto
    if len(data) > 3:
        pts = np.array([[d['x'], d['y']] for d in data])
        desp = float(np.hypot(*(np.diff(pts, axis=0).T)).mean())
        print('\ndesplazamiento medio del blob: %.1f px/frame' % desp)
        if desp < 4.0:
            print('AVISO: casi no se mueve: es un artefacto del fondo (ropa del sujeto, objetos '
                  'tapados al construir la mediana), no el sujeto.\n'
                  '       Repite con --seed x,y del sujeto en el primer frame (sacalo de la hoja '
                  'de contacto).')
    print('\nseguimiento en %s (%d frames con deteccion)' % (a.salida, len(data)))
    print('Sugerencia: pon el sujeto en el cuadro con un desfase de pocos grados sobre esta '
          'trayectoria y escribe los keyframes cada 2-4 frames.')


if __name__ == '__main__':
    main()
