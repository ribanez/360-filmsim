"""Vista del antes/despues de la costura: caza la banda oscura de la lente cortada.

Para un frame fuente, renderiza el cosido con la formula INGENUA (peso plano, la que oscurecia el
cuadro) y con la de `lens.render_stitch` (peso por validez). Guarda los dos jpg y un mapa del
cambio, y marca donde el cosido se aparta de las dos lentes.

    python tools/costura_vista.py 344 guiones/avion_papel_4x5.yaml
    python tools/costura_vista.py 344 guiones/avion_papel_4x5.yaml /tmp/vista

El mapa del cambio tiene forma de hoja/esfera: es exactamente la zona que el bug oscurecia. Si al
cambiar de formato aparece ahi una banda, `render_stitch` esta mezclando a peso plano.
"""
import argparse
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lens as L
import render as R


def cosido_ingenuo(img_f, img_r, m, gain=0.13):
    """La formula vieja: peso plano por angulo, sin mirar si la lente tiene datos."""
    mx_f, my_f, mx_r, my_r, w_f, th_r = m
    a = cv2.remap(img_f, mx_f.astype(np.float32), my_f.astype(np.float32),
                  cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    b = cv2.remap(img_r, mx_r.astype(np.float32), my_r.astype(np.float32),
                  cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    b = np.clip(b.astype(np.float32) * L.rear_gain(th_r, gain)[..., None], 0, 255)
    out = a.astype(np.float32) * w_f[..., None] + b * (1.0 - w_f[..., None])
    return np.clip(out, 0, 255).astype(np.uint8)


def run(src_frame, guion, outdir):
    os.makedirs(outdir, exist_ok=True)
    g = R.load_guion(guion)
    keys, f0, f1, W, H = R.plan_del_guion(g)
    hit = [x for x in L.plan_frames(keys, f0, f1, sigma=0.0) if x[0] == src_frame]
    if not hit:
        raise SystemExit('el frame %d no esta en la ventana %d..%d' % (src_frame, f0, f1))
    f, az, el, fv = hit[0]
    img_f = next(L.read_frames(g['entrada']['frontal'], src_frame, src_frame))
    img_r = next(L.read_frames(g['entrada']['trasera'], src_frame, src_frame))
    m = L.maps_stitch(W, H, fv, az, el, float(g.get('roll', 0.0)))

    antes = cosido_ingenuo(img_f, img_r, m)
    ahora = L.render_stitch(img_f, img_r, m, W, H, ss=1)
    d = np.abs(antes.astype(np.int16) - ahora.astype(np.int16)).mean(-1)
    tag = 'f%04d' % f
    cv2.imwrite('%s/%s_ingenuo.jpg' % (outdir, tag), antes, [cv2.IMWRITE_JPEG_QUALITY, 92])
    cv2.imwrite('%s/%s_validez.jpg' % (outdir, tag), ahora, [cv2.IMWRITE_JPEG_QUALITY, 92])
    cv2.imwrite('%s/%s_cambio.png' % (outdir, tag), np.clip(d * 4, 0, 255).astype(np.uint8))
    print('%s  %dx%d  src=%d az=%.1f el=%.1f fov_v=%.1f' % (
        os.path.basename(guion), W, H, f, az, el, fv))
    print('  cambio: medio %.2f niveles, max %d, pixeles>10: %.2f%%' % (
        d.mean(), d.max(), 100 * (d > 10).mean()))
    print('  -> %s/%s_{ingenuo,validez}.jpg y _cambio.png' % (outdir, tag))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('frame', type=int)
    ap.add_argument('guion')
    ap.add_argument('salida', nargs='?', default='/tmp/costura_vista')
    a = ap.parse_args()
    run(a.frame, a.guion, a.salida)
