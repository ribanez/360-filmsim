"""Detecta cuando una flecha LLEGA a un blanco en todo el clip (vista fija de los objetivos).

Escena estatica => una flecha clavada es un cambio local que PERSISTE. Por frame:
  ref   = media de los 12 frames de hace 14..3 (los ultimos 2 se excluyen para no morder el evento)
  d     = |v - ref| suavizado (sigma 2); blobs d>8 fuera de zonas ya ocupadas
  se acepta un blob cuando 12 frames despues la zona sigue distinta de la misma ref
  (una flecha en vuelo atraviesa la zona en 1-2 frames y se descarta solo)
El primer frame del blob aceptado es el de llegada.

    python detect_hits.py --out out/_diag/hits.json [--vista 960x540]
"""
import argparse, json, os, subprocess, sys, time
import cv2
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
import lens as L

FRONT = '/Users/ribanez/Movies/360-clips/video_0004/GPFR0004_0257-0600.MP4'
K = 2704 / 1568
LF = dict(cx=778.1 * K, cy=746.3 * K, R=782.4 * K, F=190.0, rear=False)
ESC = 0.5
WD, HD = int(2704 * ESC), int(2624 * ESC)
W, H = 960, 540
AZ, EL, FOV = 2.11, 2.0, 54.3
THR = 8.0
AREA_MIN = 60
PERSIST = 12
ZONA = 55            # radio (px del view 960) que queda ocupado tras una flecha


def main():
    global THR, AREA_MIN
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(REPO, 'out', '_diag', 'hits.json'))
    ap.add_argument('--thr', type=float, default=THR)
    ap.add_argument('--area', type=int, default=AREA_MIN)
    a = ap.parse_args()
    THR, AREA_MIN = a.thr, a.area
    os.makedirs(os.path.dirname(a.out), exist_ok=True)

    mx, my, r = L.maps(W, H, FOV, AZ, EL, 0.0, LF)
    mxs = (mx * ESC).astype(np.float32)
    mys = (my * ESC).astype(np.float32)
    rs = r * ESC
    peso = np.clip((780.0 * ESC + 8 - rs) / 16.0, 0, 1).astype(np.float32)

    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-hwaccel', 'videotoolbox', '-i', FRONT,
                          '-vf', 'scale=%d:%d' % (WD, HD), '-fps_mode', 'passthrough',
                          '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], stdout=subprocess.PIPE,
                         bufsize=WD * HD * 8)
    n = WD * HD
    buf = []                 # (frame, float32 view sin suavizar)
    pend = []
    fin = np.ones((7, 7), np.uint8)
    kernel = np.ones((9, 9), np.uint8)
    recientes = []           # (cx, cy, frame_aceptado): zonas que NO se re-detectan durante 60 frames
    hits = []
    i = 0
    t0 = time.time()
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        img = np.frombuffer(b, np.uint8).reshape(HD, WD)
        v = cv2.remap(img, mxs, mys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        v = cv2.resize((v * peso).astype(np.float32), (W, H), interpolation=cv2.INTER_AREA)
        if len(buf) >= 14:
            ref = np.mean([x[1] for x in buf[:12]], axis=0)
            d = cv2.GaussianBlur(np.abs(v - ref), (0, 0), 2.0)
            m = (d > THR).astype(np.uint8)
            m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, kernel)
            nlab, lab, st, cen = cv2.connectedComponentsWithStats(m, 8)
            for k in range(1, nlab):
                x, y, w, h, area = st[k]
                if area < AREA_MIN or w > 260 or h > 260:
                    continue
                cx_, cy_ = x + w / 2.0, y + h / 2.0
                if any((cx_ - rx) ** 2 + (cy_ - ry) ** 2 < 24 ** 2 for rx, ry, rf in recientes if i - rf < 60):
                    continue
                if any(not (x > q['x1'] or x + w < q['x0'] or y > q['y1'] or y + h < q['y0']) for q in pend):
                    continue
                pend.append(dict(f0=i, x0=x, y0=y, x1=x + w, y1=y + h,
                                 ref=ref[y:y + h, x:x + w].copy(), snaps=[(i, v[y:y + h, x:x + w].copy())],
                                 v0=v[y:y + h, x:x + w].copy()))
            # actualizar pendientes con el frame actual (snap para refinar el primer frame)
            keep = []
            for q in pend:
                y0, y1, x0, x1 = q['y0'], q['y1'], q['x0'], q['x1']
                cur = v[y0:y1, x0:x1]
                q['snaps'].append((i, cur.copy()))
                dd = cv2.GaussianBlur(np.abs(cur - q['ref']), (0, 0), 2.0)
                frac = float((dd > THR).mean())
                if frac < 0.25:
                    continue                                  # murio: era una flecha en vuelo
                if i - q['f0'] >= PERSIST:
                    # primer frame en que la zona ya cambio de forma persistente
                    f_hit = q['f0']
                    for (fi, sn) in q['snaps']:
                        fr = float((cv2.GaussianBlur(np.abs(sn - q['ref']), (0, 0), 2.0) > THR).mean())
                        if fr > 0.25:
                            f_hit = fi
                            break
                    hits.append(dict(frame=int(f_hit), x0=int(x0), y0=int(y0), x1=int(x1), y1=int(y1),
                                     cx=float((x0 + x1) / 2), cy=float((y0 + y1) / 2)))
                    print('FLECHA f %d  bbox x %d..%d y %d..%d  (%.2f s)' % (
                        f_hit, x0, x1, y0, y1, f_hit / (30000 / 1001.0)), flush=True)
                    recientes.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0, i))
                    continue
                keep.append(q)
            recientes = [r for r in recientes if i - r[2] < 90]
            pend = [q for q in keep if not any(
                (q['x0'] + q['x1']) / 2 - rx < 24 and abs((q['y0'] + q['y1']) / 2 - ry) < 24
                for rx, ry, rf in recientes if i - rf < 60)]
        buf.append((i, v))
        if len(buf) > 14:
            buf.pop(0)
        if i % 500 == 0:
            print('f %d  (%.0f s)  hits %d' % (i, time.time() - t0, len(hits)), flush=True)
        i += 1
    p.stdout.close(); p.wait()
    hits.sort(key=lambda h: h['frame'])
    json.dump(dict(vista=[W, H], hits=hits), open(a.out, 'w'), indent=1)
    print('hits', len(hits), '->', a.out, '(%.0f s)' % (time.time() - t0))


if __name__ == '__main__':
    main()
