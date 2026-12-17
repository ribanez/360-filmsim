"""Muestreo rapido de la vista de los objetivos (camara del guion pegado) para ubicar las flechas.

    python scan_targets.py --inicio 0 --fin 5509 --paso 120 --sheet 4x4 --out out/_diag/scan.png
"""
import argparse, os, subprocess, sys
import cv2
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
import lens as L

FRONT = '/Users/ribanez/Movies/360-clips/video_0004/GPFR0004_0257-0600.MP4'
REAR = '/Users/ribanez/Movies/360-clips/video_0004/GPBK0004_0257-0600.MP4'
FPS = 30000 / 1001
W, H = 640, 360
K = 2704 / 1568
LF = dict(cx=778.1 * K, cy=746.3 * K, R=782.4 * K, F=190.0, rear=False)
LR = dict(cx=788.5 * K, cy=751.5 * K, R=785.7 * K, F=190.0, rear=True, giro=1.179, esc=0.952, dx=-12.0, dy=7.76)


def lee_frame(path, f):
    """Frame f (por seek rapido -ss (f-0.5)/fps) en RGB24 -> BGR."""
    w, h, _, _ = L.probe(path)
    t = max(0.0, (f - 0.5) / FPS)
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.5f' % t, '-i', path, '-frames:v', '1',
                        '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True)
    b = np.frombuffer(p.stdout, np.uint8)
    if b.size < w * h * 3:
        return None
    return b[:w * h * 3].reshape(h, w, 3)[:, :, ::-1].copy()


def vista(f, az, el, fov, w=W, h=H, roll=0.0):
    img_f = lee_frame(FRONT, f)
    img_r = lee_frame(REAR, f)
    if img_f is None:
        return None
    m = L.maps_stitch(w, h, fov, az, el, roll, LF, LR, band=(85.0, 95.0), forma='suave')
    return L.render_stitch(img_f, img_r, m, w, h, ss=1, gain=0.13, suavizar=0.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--inicio', type=int, default=0)
    ap.add_argument('--fin', type=int, default=5509)
    ap.add_argument('--paso', type=int, default=120)
    ap.add_argument('--az', type=float, default=2.11)
    ap.add_argument('--el', type=float, default=2.0)
    ap.add_argument('--fov', type=float, default=54.3)
    ap.add_argument('--cols', type=int, default=4)
    ap.add_argument('--desde', type=int, default=None, help='primer frame explicito (comma list)')
    ap.add_argument('--out', default=os.path.join(REPO, 'out', '_diag', 'scan.png'))
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    fs = [int(x) for x in a.desde.split(',')] if a.desde else list(range(a.inicio, a.fin + 1, a.paso))
    tiles = []
    for f in fs:
        v = vista(f, a.az, a.el, a.fov)
        if v is None:
            print('sin frame', f)
            continue
        cv2.putText(v, 'f %d  (%.2fs)' % (f, f / FPS), (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
        tiles.append(v)
        print('f', f, 'ok')
    if not tiles:
        return
    tw, th = tiles[0].shape[1], tiles[0].shape[0]
    cols = a.cols
    rows = (len(tiles) + cols - 1) // cols
    sheet = np.zeros((rows * th, cols * tw, 3), np.uint8)
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        sheet[r * th:(r + 1) * th, c * tw:(c + 1) * tw] = t
    cv2.imwrite(a.out, sheet)
    print('hoja', a.out, sheet.shape)


if __name__ == '__main__':
    main()
