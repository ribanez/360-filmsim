"""Calibracion de las dos lentes: circulo de imagen, fov de la lente y desbalance de la costura.

    python calibrate.py --video GPFR0002.MP4 GPBK0002.MP4 --frame 300
    python calibrate.py --video ... --seam          # solo el desbalance de nivel
    python calibrate.py --fov pares.json            # fov por consistencia de elevacion

1) Circulo de imagen: el circulo esta recortado por los cuatro lados, asi que minEnclosingCircle,
   flood fill y umbrales fallan. Lo que converge: contorno del area de imagen, descartar los
   puntos que tocan el borde del frame y RANSAC de circulo + refit por minimos cuadrados.

2) Fov de la lente: R y F son degenerados (r = theta/(F/2)*R), asi que hay que fijar el modelo.
   El modo objetivo: el MISMO objeto visto por las dos lentes da dos elevaciones
   (el = asin(sin(theta)*sin(phi))); igualarlas por minimos cuadrados sobre varios frames da F.
   Necesita un objeto que cruce el cenit (visible en las dos lentes). Alternativa: comparar a ojo
   la rectitud de lineas rectas con F=180/190/200.

3) Desbalance de la costura: el anillo theta_f=90 de una lente y el theta_r=90 de la otra son el
   MISMO conjunto de direcciones, asi que compararlos da la ganancia relativa directa (el
   contenido se cancela). Es lo que corrige lens.rear_gain().
"""
import argparse
import json
import sys
import os

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lens as L


def fit_circles(path, frame=300):
    img = next(iter(L.read_frames(path, frame, frame)))
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    lum = cv2.GaussianBlur(g, (0, 0), 2)
    inner = cv2.morphologyEx((~(lum < 28)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    n, lab = cv2.connectedComponents(inner, 8)
    sizes = sorted(((np.count_nonzero(lab == i), i) for i in range(1, n)), reverse=True)
    big = cv2.morphologyEx((lab == sizes[0][1]).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    cnt = max(cv2.findContours(big, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0],
              key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    edge = (cnt[:, 0] <= 1) | (cnt[:, 0] >= W - 2) | (cnt[:, 1] <= 1) | (cnt[:, 1] >= H - 2)
    P = cnt[~edge]
    rng = np.random.default_rng(0)
    best = (0,)
    for _ in range(4000):
        p1, p2, p3 = P[rng.choice(len(P), 3, replace=False)]
        d = 2 * (p1[0] * (p2[1] - p3[1]) + p2[0] * (p3[1] - p1[1]) + p3[0] * (p1[1] - p2[1]))
        if abs(d) < 1e-6:
            continue
        ux = ((p1 ** 2).sum() * (p2[1] - p3[1]) + (p2 ** 2).sum() * (p3[1] - p1[1])
              + (p3 ** 2).sum() * (p1[1] - p2[1])) / d
        uy = ((p1 ** 2).sum() * (p3[0] - p2[0]) + (p2 ** 2).sum() * (p1[0] - p3[0])
              + (p3 ** 2).sum() * (p2[0] - p1[0])) / d
        r = np.hypot(p1[0] - ux, p1[1] - uy)
        if not (600 < r < 1000):
            continue
        k = int((np.abs(np.hypot(P[:, 0] - ux, P[:, 1] - uy) - r) < 2.5).sum())
        if k > best[0]:
            best = (k, ux, uy, r)
    k, cx, cy, r = best
    Q = P[np.abs(np.hypot(P[:, 0] - cx, P[:, 1] - cy) - r) < 2.5]
    A = np.c_[2 * Q[:, 0], 2 * Q[:, 1], np.ones(len(Q))]
    sol, *_ = np.linalg.lstsq(A, (Q ** 2).sum(1), rcond=None)
    cx, cy = sol[0], sol[1]
    r = np.sqrt(sol[2] + cx * cx + cy * cy)
    res = np.hypot(Q[:, 0] - cx, Q[:, 1] - cy) - r
    return dict(cx=round(float(cx), 1), cy=round(float(cy), 1), R=round(float(r), 1),
                inliers=int(len(Q)), resid_std=round(float(res.std()), 2))


def ring(img, lens, th_deg, n=2000):
    th = np.radians(th_deg)
    r = th / np.radians(lens['F'] / 2.0) * lens['R']
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    x = np.clip((lens['cx'] + r * np.cos(a)).astype(int), 0, img.shape[1] - 1)
    y = np.clip((lens['cy'] - r * np.sin(a)).astype(int), 0, img.shape[0] - 1)
    v = img[y, x].astype(np.float32)
    return v[(v > 25).all(axis=1)]


def seam_gain(path_f, path_r, frames=(280, 300, 320, 356, 372, 386)):
    print('  frame  theta  brillo frontal  brillo trasera  ratio F/T')
    rs = []
    for f in frames:
        a = next(iter(L.read_frames(path_f, f, f)))
        b = next(iter(L.read_frames(path_r, f, f)))
        for th in (86, 88, 90, 92):
            ra, rb = ring(a, L.LENS_FRONT, th), ring(b, L.LENS_REAR, th)
            if len(ra) < 50 or len(rb) < 50:
                continue
            ratio = ra.mean() / max(rb.mean(), 1e-6)
            rs.append(ratio)
            print('  %5d  %4d   %12.1f   %12.1f   %.3f' % (f, th, ra.mean(), rb.mean(), ratio))
    if rs:
        print('\nk medido = %.3f  (ponerlo en lens.rear_gain(k=...))' % float(np.mean(rs) - 1.0))
    return float(np.mean(rs) - 1.0) if rs else None


def fov_from_pairs(path_pairs):
    """pares.json: [{"frame":337,"frontal":[x,y],"trasera":[x,y]}, ...]"""
    pairs = json.load(open(path_pairs))
    best, berr = None, None
    for F in np.arange(150, 240, 0.5):
        e = 0.0
        for p in pairs:
            els = []
            for key, lens, flip in (('frontal', L.LENS_FRONT, False), ('trasera', L.LENS_REAR, True)):
                dx = p[key][0] - lens['cx']
                dy = p[key][1] - lens['cy']
                r = np.hypot(dx, dy)
                phi = np.arctan2(-dy, dx)
                th = (r / lens['R']) * np.radians(F / 2.0)
                d = np.array([np.sin(th) * np.cos(phi), np.sin(th) * np.sin(phi), np.cos(th)])
                if flip:
                    d[0] *= -1
                    d[2] *= -1
                els.append(np.degrees(np.arcsin(np.clip(d[1], -1, 1))))
            e += (els[0] - els[1]) ** 2
        e /= len(pairs)
        if berr is None or e < berr:
            berr, best = e, F
    print('mejor F = %.1f  (rmse de elevacion entre lentes = %.2f grados)' % (best, np.sqrt(berr)))
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--video', nargs=2, help='frontal trasera')
    ap.add_argument('--frame', type=int, default=300)
    ap.add_argument('--seam', action='store_true')
    ap.add_argument('--fov', help='json con pares de centroides del mismo objeto en las dos lentes')
    a = ap.parse_args()
    if a.fov:
        fov_from_pairs(a.fov)
        return
    if not a.video:
        raise SystemExit('hace falta --video o --fov')
    pf, pr = a.video
    if not a.seam:
        cf = fit_circles(pf, a.frame)
        cr = fit_circles(pr, a.frame)
        print('frontal: %s' % cf)
        print('trasera: %s' % cr)
        print('\npegar en el guion (seccion lente) si difiere de los valores por defecto:')
        print('  lente:\n    frontal: %s\n    trasera: %s' % (
            {k: cf[k] for k in ('cx', 'cy', 'R')}, {k: cr[k] for k in ('cx', 'cy', 'R')}))
    seam_gain(pf, pr)


if __name__ == '__main__':
    main()
