"""Detecta eventos (flechas que llegan a los blancos) en TODO el clip, en la vista de los objetivos.

Pasa una vez en hardware (videotoolbox) el MP4 frontal, remapea a la vista rectilinea a 960x540 y
guarda el MEDIANO de cada bloque de B frames. La escena es estatica: una flecha que se clava es un
cambio local que PERSISTE, asi que se ve comparando los medianos de bloques consecutivos.

    python scan_blocks.py --out /tmp/blocks960.npy [--bloque 30]
"""
import argparse, os, subprocess, sys, time
import cv2
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
import lens as L

FRONT = '/Users/ribanez/Movies/360-clips/video_0004/GPFR0004_0257-0600.MP4'
K = 2704 / 1568
LF = dict(cx=778.1 * K, cy=746.3 * K, R=782.4 * K, F=190.0, rear=False)
ESC = 0.5
WD, HD = int(2704 * ESC), int(2624 * ESC)      # 1352x1312 (multiplo de 8)
W, H = 960, 540
AZ, EL, FOV = 2.11, 2.0, 54.3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bloque', type=int, default=30)
    ap.add_argument('--out', default='/tmp/blocks960.npy')
    a = ap.parse_args()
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
    B = a.bloque
    buf, meds, frames = [], [], []
    i = 0
    t0 = time.time()
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        img = np.frombuffer(b, np.uint8).reshape(HD, WD)
        v = cv2.remap(img, mxs, mys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        v = cv2.resize((v * peso).astype(np.uint8), (W, H), interpolation=cv2.INTER_AREA)
        buf.append(v)
        if len(buf) == B:
            meds.append(np.median(np.stack(buf), axis=0).astype(np.uint8))
            frames.append((i - B + 1, i))
            buf = []
            if len(meds) % 20 == 0:
                print('bloque %d  f %d  (%.0f s)' % (len(meds), i, time.time() - t0), flush=True)
        i += 1
    p.stdout.close(); p.wait()
    if buf:
        meds.append(np.median(np.stack(buf), axis=0).astype(np.uint8))
        frames.append((i - len(buf), i - 1))
    M = np.stack(meds)
    np.save(a.out, M)
    np.save(a.out.replace('.npy', '_frames.npy'), np.array(frames))
    print('medianos', M.shape, 'frames', frames[0], frames[-1], '(%.0f s)' % (time.time() - t0))


if __name__ == '__main__':
    main()
