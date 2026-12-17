"""kyudo v7 ("objetivos con puntos verdes"): todo el clip video_0004 con camara FIJA en los
objetivos (guion del visor: az 2.11, el 2.0, fov_h 54.3, roll 0), 16:9 1920x1080, filmsim
cuban sin grano, 30000/1001 fps, audio original (del clip trasero).

La vista cae ENTERA dentro del circulo de la lente frontal (r/R max 0.35) -> no hay costura ni
mezcla de lentes: un solo remap de la lente frontal con mapas precalculados.

Puntos verdes: 5 flechas llegan a los blancos (detectadas con detect_hits.py y confirmadas a
ojo en frames de alta resolucion); desde el frame de llegada se dibuja un punto verde en el
punto del blanco donde quedo la flecha y se mantiene hasta el final:

    f 1143  blanco 4  (1669, 426)
    f 1250  blanco 1  (205, 479)
    f 1986  blanco 2  (675, 441)
    f 2830  blanco 3  (1180, 445)
    f 3503  blanco 4  (1680, 443)

El grado de color va por una via rapida equivalente a filmsim.grade()+apply_recipe() (tablas LUT
de 256 por canal en vez de np.interp sobre 6 M de puntos: 0.9 s -> 0.08 s por frame; se valida en
--preview contra F.grade).

Uso:
  python kyudo_0004f_render.py --preview 0,1142,1143,3000,5484
  python kyudo_0004f_render.py --video [--desde 0 --hasta 5484]
"""
import argparse
import json
import os
import subprocess
import sys
import time

import cv2
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
import lens as L
import filmsim as F

FRONT = '/Users/ribanez/Movies/360-clips/video_0004/GPFR0004_0257-0600.MP4'
REAR = '/Users/ribanez/Movies/360-clips/video_0004/GPBK0004_0257-0600.MP4'
OUT = os.path.join(REPO, 'out', 'kyudo_0004f')
N_FRAMES = 5485                 # frames decodificables del clip (0..5484)
FPS_NUM, FPS_DEN = 30000, 1001
W, H, SS = 1920, 1080, 2
W0, H0 = 2704, 2624
AZ, EL, FOV, ROLL = 2.11, 2.0, 54.3, 0.0
LENS_F = dict(cx=1341.8, cy=1287.0, R=1349.2, F=190.0, rear=False)
FILMSIM = 'filmsim'
RADIO_PUNTO = 11
HITS = [(1143, 1669, 426), (1250, 205, 479), (1986, 675, 441), (2830, 1180, 445), (3503, 1680, 443)]


# --------------------------------------------------------------------------- grado rapido
def _tabla_grado(p):
    """LUT uint8 de 256 por canal con el camino 'grade' de filmsim (sin la receta)."""
    v = np.arange(256, dtype=np.float32)
    x = np.repeat(v[:, None], 3, axis=1) * (F.WB_BASE ** p['wb'])
    lo, hi = p['levels']
    x = np.clip((x - lo) * (255.0 / (hi - lo)), 0, 255) / 255.0
    c = p['contrast']
    d = np.abs(2.0 * x - 1.0)
    x = 0.5 + np.sign(x - 0.5) * 0.5 * (d ** (1.0 / c))
    x = np.clip(x, 0, 1) ** (1.0 / p['gamma'])
    if p.get('knee'):
        kn = p['knee']
        x = np.where(x <= kn, x, kn + (1.0 - kn) * np.tanh((x - kn) / (1.0 - kn)))
    g = x.mean(axis=1, keepdims=True)
    x = g + (x - g) * p['sat']
    return np.clip(x * 255.0 + 0.5, 0, 255).astype(np.uint8).reshape(256, 1, 3)


def _tabla_receta(r):
    """Tabla 256 por canal de warm+curva, en la entrada ya graduada (0..255)."""
    lut = F._lut(r['curve'])
    grid = np.linspace(0, 1, 1024)
    v = np.arange(256, dtype=np.float32)
    tab = np.empty((256, 1, 3), np.uint8)
    for ch in range(3):                       # canal BGR
        u = v / 255.0 * r['warm'][ch]
        y = np.interp(u, grid, lut).astype(np.float32)
        tab[:, 0, ch] = np.clip(y * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return tab


def _grado_fast(out, p):
    r = F.RECIPES[p['recipe']]
    luts = _tabla_grado(p)
    out = cv2.LUT(out, luts)
    out = cv2.LUT(out, _tabla_receta(r))
    hsv = cv2.cvtColor(out, cv2.COLOR_BGR2HSV)
    h = hsv[..., 0].astype(np.int32)
    s = hsv[..., 1].astype(np.float32) / 255.0
    s = np.clip(s * r['sat'] * F._hue_lut(r['hue_gain'])[h], 0, 1)
    hsv[..., 1] = (s * 255).astype(np.uint8)
    x = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR).astype(np.float32) / 255.0
    y = x.mean(2, keepdims=True)
    sh = np.clip(1.0 - 2.0 * y, 0, 1)
    hi = np.clip(2.0 * y - 1.0, 0, 1)
    x = x * (1.0 + r['split']['amt'] * (sh * (r['split']['shadow'] - 1.0)
                                        + hi * (r['split']['high'] - 1.0)))
    if r.get('clarity'):
        x = x + r['clarity'] * (x - cv2.GaussianBlur(x, (0, 0), 6.0))
    return np.clip(x * 255.0 + 0.5, 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------- render
def mapas():
    mx, my, r = L.maps(W, H, FOV, AZ, EL, ROLL, LENS_F)
    assert r.max() < 0.95 * LENS_F['R'], 'la vista sale del circulo de la lente frontal (r/R %.3f)' % (r.max() / LENS_F['R'])
    mx2 = cv2.resize(mx, (W * SS, H * SS), interpolation=cv2.INTER_CUBIC)
    my2 = cv2.resize(my, (W * SS, H * SS), interpolation=cv2.INTER_CUBIC)
    return mx2, my2


def dibuja_puntos(out, f):
    # solo contorno verde (sin relleno)
    for (fh, cx, cy) in HITS:
        if f >= fh:
            cv2.circle(out, (cx, cy), RADIO_PUNTO, (0, 255, 0), 2, cv2.LINE_AA)


def lote_frames(desde, hasta):
    """Genera frames BGR 2704x2624 desde el MP4 frontal (decodificacion en hardware).

    Con desde>0 hace seek rapido con -ss (desde-0.5)/fps: MEDIDO, -ss exacto entrega el primer
    frame con pts > t, asi que el tiempo util es medio frame antes del inicio de `desde`.
    """
    fps = FPS_NUM / FPS_DEN
    cmd = ['ffmpeg', '-v', 'error', '-hwaccel', 'videotoolbox']
    if desde > 0:
        cmd += ['-ss', '%.5f' % max(0.0, (desde - 0.5) / fps), '-i', FRONT]
    else:
        cmd += ['-i', FRONT]
    cmd += ['-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=W0 * H0 * 3 * 4)
    n = W0 * H0 * 3
    i = desde
    try:
        while i <= hasta:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield i, cv2.cvtColor(np.frombuffer(b, np.uint8).reshape(H0, W0, 3), cv2.COLOR_RGB2BGR)
            i += 1
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def procesa(img, mx2, my2, f, p):
    out = cv2.remap(img, mx2, my2, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    out = cv2.resize(out, (W, H), interpolation=cv2.INTER_AREA)
    out = _grado_fast(out, p)
    dibuja_puntos(out, f)
    return out


def preview(fs):
    os.makedirs(OUT, exist_ok=True)
    mx2, my2 = mapas()
    p = F.GRADES[FILMSIM]
    tiles = []
    for f, img in lote_frames(min(fs), max(fs)):
        if f not in fs:
            continue
        t0 = time.time()
        out = procesa(img, mx2, my2, f, p)
        dt = time.time() - t0
        ref = F.grade(cv2.resize(cv2.remap(img, mx2, my2, cv2.INTER_CUBIC), (W, H),
                                 interpolation=cv2.INTER_AREA), p, seed=f)
        ref2 = ref.copy()
        dibuja_puntos(ref2, f)
        dif = np.abs(out.astype(np.int16) - ref2).astype(np.float32)
        print('f %4d  %.2f s  vs F.grade: media %.2f  p99 %.1f  max %d' % (
            f, dt, dif.mean(), np.percentile(dif, 99), dif.max()))
        cv2.imwrite(os.path.join(OUT, 'preview_%04d.jpg' % f), out, [cv2.IMWRITE_JPEG_QUALITY, 95])
        tiles.append(out)
    if tiles:
        cv2.imwrite(os.path.join(OUT, 'preview_tira.jpg'),
                    cv2.resize(np.hstack(tiles), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))


def video(desde, hasta, salida):
    os.makedirs(OUT, exist_ok=True)
    mx2, my2 = mapas()
    p = F.GRADES[FILMSIM]
    dur = (hasta - desde + 1) / (FPS_NUM / FPS_DEN)
    cmd = ['ffmpeg', '-v', 'error', '-y',
           '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (W, H),
           '-framerate', '%d/%d' % (FPS_NUM, FPS_DEN), '-i', '-',
           '-i', REAR,
           '-map', '0:v:0', '-map', '1:a:0',
           '-c:v', 'libx264', '-preset', 'medium', '-crf', '15',
           '-pix_fmt', 'yuv420p',
           '-vf', 'scale=out_color_matrix=bt709:out_range=tv',
           '-x264-params', 'colorprim=bt709:transfer=bt709:colormatrix=bt709',
           '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
           '-color_range', 'tv', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart',
           salida]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    k = 0
    for f, img in lote_frames(desde, hasta):
        out = procesa(img, mx2, my2, f, p)
        enc.stdin.write(np.ascontiguousarray(out[:, :, ::-1]).tobytes())
        k += 1
        if k % 200 == 0 or f == hasta:
            el = time.time() - t0
            print('f %4d  %d/%d  %.1f s/frame  ETA %.0f min' % (
                f, k, hasta - desde + 1, el / k, (hasta - desde + 1 - k) * el / k / 60), flush=True)
    enc.stdin.close()
    enc.wait()
    print('listo: %s  (%d frames, %.0f s de render)' % (salida, k, time.time() - t0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--preview', help='frames separados por coma')
    ap.add_argument('--video', action='store_true')
    ap.add_argument('--desde', type=int, default=0)
    ap.add_argument('--hasta', type=int, default=N_FRAMES - 1)
    ap.add_argument('--out', default=os.path.join(
        OUT, 'kyudo_0004f_16x9_objetivos_filmsim_cuban_singrano_1920x1080_30fps.mp4'))
    a = ap.parse_args()
    if a.preview:
        preview([int(x) for x in a.preview.split(',')])
    if a.video:
        video(a.desde, a.hasta, a.out)


if __name__ == '__main__':
    main()
