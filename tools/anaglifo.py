"""Anaglifo limpio (rojo=trasera, verde=frontal) para VER el desalineado de la costura.

Solo dibuja bordes donde la lente tiene datos reales y lejos de su borde de validez, para que no
aparezcan los circulos de imagen como si fueran lineas del techo.
"""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lens as L
import render as R

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)

# De donde salen los dos clips: variables de entorno FRONTAL / TRASERA, o el `entrada` del guion
# (variable GUION; por defecto guiones/avion_papel.yaml). SALIDA = carpeta de las imagenes.
GUION = os.environ.get('GUION', os.path.join(RAIZ, 'guiones/avion_papel.yaml'))
try:
    _entrada = R.load_guion(GUION).get('entrada') or {}
except Exception:                       # guion sin rutas validas: se piden por entorno
    _entrada = {}
FRONT = os.environ.get('FRONTAL') or _entrada.get('frontal', '')
REAR = os.environ.get('TRASERA') or _entrada.get('trasera', '')
OUT = os.environ.get('SALIDA', os.path.join(RAIZ, 'out', '_diag'))


def rendir(src, script, W=None, H=None, giro_r=0.0, esc=1.0):
    """OJO: `esc` y `giro_r` son SOLO de la trasera; la frontal define el mundo (si se aplican a
    las dos, el desalineado cambia al doble y las comparaciones enganan)."""
    g = R.load_guion(script)
    keys, f0, f1, Wg, Hg = R.plan_del_guion(g)
    W, H = (W or Wg), (H or Hg)
    f, az, el, fv = [x for x in L.plan_frames(keys, f0, f1, 0.0) if x[0] == src][0]
    img_f = next(L.read_frames(FRONT, src, src))
    img_r = next(L.read_frames(REAR, src, src))
    d = L._rays(W, H, fv, az, el, 0.0)
    salidas = []
    for lens, flip, giro, e, offs in ((L.LENS_FRONT, False, 0.0, 1.0, (0.0, 0.0)),
                                      (L.LENS_REAR, True, giro_r, esc, (0.0, 0.0))):
        dd = d * np.array([-1.0, 1.0, -1.0], np.float32) if flip else d
        th = np.arccos(np.clip(dd[..., 2], -1, 1))
        ph = np.arctan2(dd[..., 1], dd[..., 0]) + np.radians(giro)
        rr = th / np.radians(lens['F'] / 2) * lens['R'] * e
        mx = (lens['cx'] + rr * np.cos(ph) + offs[0]).astype(np.float32)
        my = (lens['cy'] - rr * np.sin(ph) + offs[1]).astype(np.float32)
        SW, SH = img_f.shape[1], img_f.shape[0]
        # validez con margen: lejos del borde de la imagen fuente
        m = 6.0
        v = (mx > m) & (mx < SW - m) & (my > m) & (my < SH - m)
        o = cv2.remap(img_r if flip else img_f, mx, my, cv2.INTER_LINEAR,
                      borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        salidas.append((o, v))
    return salidas[0], salidas[1], (az, el, fv)


def bordes(g):
    g = np.ascontiguousarray(g, dtype=np.float32)      # np.mean de uint8 da float64: Sobel no lo acepta
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    return np.hypot(gx, gy)


if __name__ == '__main__':
    for _n, _r in (('frontal', FRONT), ('trasera', REAR)):
        if not os.path.isfile(_r):
            raise SystemExit('no encuentro el clip %s: %r\n  -> pasa FRONTAL=... TRASERA=...,'
                             ' o pon las rutas en `entrada` del guion' % (_n, _r))
    src = int(sys.argv[1]) if len(sys.argv) > 1 else 344
    giro = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    (a, va), (b, vb), info = rendir(src, GUION, giro_r=giro)
    ga = cv2.GaussianBlur(a.mean(-1), (0, 0), 1.2)
    gb = cv2.GaussianBlur(b.mean(-1), (0, 0), 1.2)
    ea = bordes(ga) * va
    eb = bordes(gb) * vb
    E = 255.0 / max(1.0, np.percentile(eb[eb > 0], 98))
    img = np.zeros(a.shape, np.uint8)
    img[..., 2] = np.clip(eb * E, 0, 255)          # rojo = trasera
    img[..., 1] = np.clip(ea * E, 0, 255)          # verde = frontal
    tag = 'anag_%d_g%s' % (src, str(giro).replace('.', 'p'))
    os.makedirs(OUT, exist_ok=True)
    cv2.imwrite('%s/%s.png' % (OUT, tag), img)
    print('%s  az %.1f el %.1f fov %.1f  validez f %.0f%% r %.0f%%' % (
        tag, info[0], info[1], info[2], 100 * va.mean(), 100 * vb.mean()))
    print('   verde (frontal) y rojo (trasera) superpuestos: si coinciden se ve amarillo')
