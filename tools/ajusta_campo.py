"""Ajusta las correcciones de la lente trasera a partir del CAMPO DE DESPLAZAMIENTO medido.

Para cada punto de la banda se mide el desplazamiento (plantilla de la frontal buscada en la
trasera, correlacion normalizada, alto umbral). Despues se despeja, por minimos cuadrados lineales,
que (giro sobre el eje, escala radial, dx, dy) de la trasera reproduce ese desplazamiento:

    delta_muestra(p) = J(p) . d_medido          (J = d(muestra)/d(pixel de salida))
    delta_modelo(p)  = A(p) . [alfa, delta_esc, dx, dy]

Solo se usan ventanas con textura y correlacion alta, asi que el ajuste no depende del ojo ni del
ruido del sensor.

    python tools/ajusta_campo.py 340 344 348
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

def mapas_y_renders(src, guion, W, H, giro=0.0, esc=1.0, dx=0.0, dy=0.0):
    g = R.load_guion(guion)
    keys, f0, f1, _, _ = R.plan_del_guion(g)
    f, az, el, fv = [x for x in L.plan_frames(keys, f0, f1, 0.0) if x[0] == src][0]
    img_f = next(L.read_frames(FRONT, src, src))
    img_r = next(L.read_frames(REAR, src, src))
    d = L._rays(W, H, fv, az, el, 0.0)
    rear = dict(L.LENS_REAR)
    rear.update(giro=giro, esc=esc, dx=dx, dy=dy)
    mx_f, my_f, th_f = L._mapa_lente(d, L.LENS_FRONT, False)
    mx_r, my_r, th_r = L._mapa_lente(d, rear, True)
    SW, SH = img_f.shape[1], img_f.shape[0]
    a = cv2.remap(img_f, mx_f, my_f, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                  borderValue=0).astype(np.float32).mean(-1)
    b = cv2.remap(img_r, mx_r, my_r, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                  borderValue=0).astype(np.float32).mean(-1)
    return dict(mx_f=mx_f, my_f=my_f, mx_r=mx_r, my_r=my_r, th_f=np.degrees(th_f),
                a=cv2.GaussianBlur(a, (0, 0), 1.2), b=cv2.GaussianBlur(b, (0, 0), 1.2),
                vf=(mx_f > 8) & (mx_f < SW - 8) & (my_f > 8) & (my_f < SH - 8),
                vr=(mx_r > 8) & (mx_r < SW - 8) & (my_r > 8) & (my_r < SH - 8),
                W=W, H=H)


def mide(M, band=(84.0, 96.0), T=70, SR=170, corr_min=0.6, text_min=5.0):
    a, b, W, H = M['a'], M['b'], M['W'], M['H']
    ok = M['vf'] & M['vr'] & (M['th_f'] > band[0]) & (M['th_f'] < band[1])
    filas = []
    for y in range(40, H - 40, 60):
        for x in range(40, W - 40, 60):
            if not ok[y, x]:
                continue
            tpl = a[y - T // 2:y + T // 2, x - T // 2:x + T // 2]
            if tpl.shape != (T, T) or tpl.std() < text_min:
                continue
            y0, y1, x0, x1 = y - SR, y + SR + T, x - SR, x + SR + T
            if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
                continue
            reg = b[y0:y1, x0:x1]
            if reg.std() < text_min:
                continue
            r = cv2.matchTemplate(reg, tpl, cv2.TM_CCOEFF_NORMED)
            _, mxv, _, ml = cv2.minMaxLoc(r)
            if mxv < corr_min:
                continue
            d = np.array([x0 + ml[0] + T // 2 - x, y0 + ml[1] + T // 2 - y], float)
            if abs(d[0]) >= SR - 2 or abs(d[1]) >= SR - 2:      # pegado al borde: no vale
                continue
            filas.append((x, y, d, mxv))
    return filas


def ajusta(M, filas, verbose=True):
    """Despeja (alfa, delta_esc, dx, dy) por minimos cuadrados lineales."""
    mxf, myf, mxr, myr = M['mx_f'], M['my_f'], M['mx_r'], M['my_r']
    ci, cj = L.LENS_REAR['cx'], L.LENS_REAR['cy']
    A, y = [], []
    for (x, yy, d, cf) in filas:
        # J = d(muestra)/d(pixel de salida) por diferencias centrales de los mapas
        J = np.array([[mxr[yy, x + 1] - mxr[yy, x - 1], mxr[yy + 1, x] - mxr[yy - 1, x]],
                      [myr[yy, x + 1] - myr[yy, x - 1], myr[yy + 1, x] - myr[yy - 1, x]]]) / 2.0
        obj = J @ d                                       # delta de la muestra que hace falta
        u, v = mxr[yy, x] - ci, myr[yy, x] - cj
        A.append([[-(v), u, 1.0, 0.0], [u, v, 0.0, 1.0]])
        y.append(obj)
    A = np.array(A).reshape(-1, 4)
    y = np.array(y).reshape(-1)
    p, res, rk, sv = np.linalg.lstsq(A, y, rcond=None)
    alfa, desc, dx, dy = p
    pred = A @ p
    rms = float(np.sqrt(((pred - y) ** 2).mean()))
    rms0 = float(np.sqrt((y ** 2).mean()))
    if verbose:
        print('   %d ventanas: residuo %.2f px  (sin corregir %.2f px, mejora %.0f%%)' % (
            len(filas), rms, rms0, 100 * (1 - rms / max(rms0, 1e-9))))
        print('   giro %.3f grados   escala %.5f   dx %.2f px   dy %.2f px' % (
            np.degrees(alfa), 1 + desc, dx, dy))
    return dict(giro=float(np.degrees(alfa)), esc=float(1 + desc), dx=float(dx), dy=float(dy)), rms


if __name__ == '__main__':
    for _n, _r in (('frontal', FRONT), ('trasera', REAR)):
        if not os.path.isfile(_r):
            raise SystemExit('no encuentro el clip %s: %r\n  -> pasa FRONTAL=... TRASERA=...,'
                             ' o pon las rutas en `entrada` del guion' % (_n, _r))
    frames = [int(x) for x in sys.argv[1:]] or [340, 342, 344, 346, 348]
    guion = GUION
    M = mapas_y_renders(frames[0], guion, 1080, 1350)
    todas = []
    for src in frames:
        Mi = mapas_y_renders(src, guion, 1080, 1350)
        f = mide(Mi)
        print('f%d: %d ventanas utiles' % (src, len(f)))
        for (x, yy, d, cf) in f:
            todas.append((Mi, x, yy, d, cf))
    print()
    print('=== ajuste por minimos cuadrados sobre %d ventanas de %d frames' % (len(todas), len(frames)))
    M0 = mapas_y_renders(frames[0], guion, 1080, 1350)
    A, y = [], []
    for (Mi, x, yy, d, cf) in todas:
        mxf, myf, mxr, myr = Mi['mx_f'], Mi['my_f'], Mi['mx_r'], Mi['my_r']
        ci, cj = L.LENS_REAR['cx'], L.LENS_REAR['cy']
        J = np.array([[mxr[yy, x + 1] - mxr[yy, x - 1], mxr[yy + 1, x] - mxr[yy - 1, x]],
                      [myr[yy, x + 1] - myr[yy, x - 1], myr[yy + 1, x] - myr[yy - 1, x]]]) / 2.0
        obj = J @ d
        u, v = mxr[yy, x] - ci, myr[yy, x] - cj
        A.append([[-(v), u, 1.0, 0.0], [u, v, 0.0, 1.0]])
        y.append(obj)
    A = np.array(A).reshape(-1, 4)
    y = np.array(y).reshape(-1)
    p, _, _, _ = np.linalg.lstsq(A, y, rcond=None)
    pred = A @ p
    rms = float(np.sqrt(((pred - y) ** 2).mean()))
    rms0 = float(np.sqrt((y ** 2).mean()))
    print('   residuo con el modelo: %.2f px   sin corregir: %.2f px   mejora %.0f%%' % (
        rms, rms0, 100 * (1 - rms / max(rms0, 1e-9))))
    print('   giro (sobre el eje) %+.3f grados' % np.degrees(p[0]))
    print('   escala radial       %.5f' % (1 + p[1]))
    print('   desplazamiento      dx %+.2f px   dy %+.2f px  (de la imagen de la lente)' % (p[2], p[3]))
    # residuo por frame
    print()
    print('--- residuo sin corregir (px) por ventana, primeras 12')
    for (Mi, x, yy, d, cf) in todas[:12]:
        mxf, myf, mxr, myr = Mi['mx_f'], Mi['my_f'], Mi['mx_r'], Mi['my_r']
        ci, cj = L.LENS_REAR['cx'], L.LENS_REAR['cy']
        J = np.array([[mxr[yy, x + 1] - mxr[yy, x - 1], mxr[yy + 1, x] - mxr[yy - 1, x]],
                      [myr[yy, x + 1] - myr[yy, x - 1], myr[yy + 1, x] - myr[yy - 1, x]]]) / 2.0
        obj = J @ d
        u, v = mxr[yy, x] - ci, myr[yy, x] - cj
        a_ = np.array([[-(v), u, 1.0, 0.0], [u, v, 0.0, 1.0]]) @ p
        print('   (%4d,%4d) corr %.2f  objetivo (muestra) %+7.1f %+7.1f   modelo %+7.1f %+7.1f' % (
            x, yy, cf, obj[0], obj[1], a_[0], a_[1]))
