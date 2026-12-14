"""Renderiza el video a partir de un guion de frames.

    python render.py guiones/avion_papel.yaml            # render completo
    python render.py guiones/avion_papel.yaml --preview  # solo los frames del guion, con datos
    python render.py guiones/avion_papel.yaml --vel      # perfil de velocidad (caza tirones)
    python render.py guiones/avion_papel.yaml --dry      # valida el guion sin renderizar

El guion es un YAML (o JSON) asi:

    entrada:
      frontal: /ruta/GPFR0002.MP4        # lente frontal
      trasera: /ruta/GPBK0002.MP4        # lente trasera (opcional: sin ella se usa una sola)
    ventana: [270, 392]                  # frames fuente, inclusive
    salida:
      carpeta: out/avion
      formato: 16:9                      # 16:9 | 9:16 | 4:5 | 1:1 | 4:3 | 3:2 | [ancho, alto]
      ancho: 1920                        # opcional: sobreescribe el ancho del formato
      alto: 1080
      fov_eje: h                         # a que eje corresponde el fov de la camara:
                                         #   h (horizontal, por defecto) | v (vertical)
                                         #   | largo (el lado mayor del cuadro)
      fps_efectivo: 12                   # 5-15 (camara lenta por retencion de frame)
      filmsim: filmsim                   # clave de GRADES en filmsim.py
    camara:                              # (frame, azimut, elevacion, fov)
      - [270, 14, 16, 100]
      - [318, 15, 20, 89]
    suavizado: 1.6                       # sigma del suavizado temporal (frames)
    roll: 0

Mismo trabajo en 16:9 y en vertical: escribir el guion UNA vez con `fov_eje: largo` y cambiar solo
`formato`. Asi el fov se aplica al lado mayor del cuadro y la magnificacion del sujeto se mantiene
al cambiar de formato (con `fov_eje: h` los numeros son fov horizontal, que en vertical dan otro
encuadre). Ojo: el encuadre vertical muestra mucho mas arriba/abajo, asi que los keyframes de
azimut/elevacion puede que haya que retocarlos igual.

Los frames del guion son los del video 360 ORIGINAL (no del video final). La camara virtual se
interpola entre ellos con Catmull-Rom (velocidad continua) + suavizado, y cada frame se
renderiza desde la esfera cosida de las dos lentes.
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filmsim as F
import lens as L

try:
    import yaml
except ImportError:                                        # pragma: no cover
    yaml = None

FORMATOS = {'16:9': (1920, 1080), '9:16': (1080, 1920), '4:5': (1080, 1350),
            '1:1': (1080, 1080), '4:3': (1440, 1080), '3:2': (1620, 1080)}
# YAML 1.1 interpreta `4:5` sin comillas como sexagesimal (4*60+5 = 245) y `16:9` como 969:
# hay que aceptar tambien ese entero, o el formato se ignora en silencio.
_FORMATOS_SEX = {int(k.split(':')[0]) * 60 + int(k.split(':')[1]): k for k in FORMATOS}


def formato_wh(f):
    """(ancho, alto) a partir de un nombre de formato, un [ancho, alto] o el entero sexagesimal."""
    if isinstance(f, str):
        if f in FORMATOS:
            return FORMATOS[f]
        if f.replace('x', ':') in FORMATOS:                 # 1080x1350 -> 1080:1350 no, pero 4x5 si
            return FORMATOS[f.replace('x', ':')]
    if isinstance(f, bool):                                 # ojo: bool es int en Python
        raise SystemExit('formato invalido: %r' % (f,))
    if isinstance(f, int):
        if f in _FORMATOS_SEX:
            print('nota: el guion trae el formato sin comillas (YAML lo lee como %d); '
                  'se interpreta como %s. Mejor escribirlo entre comillas: formato: "%s"'
                  % (f, _FORMATOS_SEX[f], _FORMATOS_SEX[f]))
            return FORMATOS[_FORMATOS_SEX[f]]
        raise SystemExit('formato %d no corresponde a ninguno de: %s. Si querias un formato, '
                         'escribilo entre comillas (formato: "4:5"); si querias un tamano, '
                         'usa una lista: formato: [1080, 1350]' % (f, ', '.join(FORMATOS)))
    if isinstance(f, (list, tuple)) and len(f) == 2:
        return int(f[0]), int(f[1])
    raise SystemExit('formato invalido: %r. Opciones: %s, [ancho, alto]' % (f, ', '.join(FORMATOS)))


def load_guion(path):
    with open(path) as f:
        txt = f.read()
    if path.endswith(('.yaml', '.yml')):
        if yaml is None:
            raise SystemExit('Falta pyyaml: pip install pyyaml  (o usa un guion .json)')
        return yaml.safe_load(txt)
    return json.loads(txt)


def salida_wh(g):
    """(ancho, alto) de salida: del formato, con ancho/alto como override."""
    s = g.get('salida', {})
    f = s.get('formato')
    if f is None:
        W, H = 1920, 1080
    else:
        W, H = formato_wh(f)
    return int(s.get('ancho', W)), int(s.get('alto', H))


def fov_a_horizontal(fov, W, H, eje):
    """Convierte el fov del guion al fov HORIZONTAL que usan los mapas (pixeles cuadrados)."""
    eje = (eje or 'h').lower()
    if eje in ('h', 'horizontal'):
        return float(fov)
    if eje in ('v', 'vertical'):
        return float(np.degrees(2 * np.arctan((W / H) * np.tan(np.radians(fov) / 2))))
    if eje in ('largo', 'l', 'mayor'):
        if W >= H:
            return float(fov)
        return float(np.degrees(2 * np.arctan((W / H) * np.tan(np.radians(fov) / 2))))
    raise SystemExit('fov_eje "%s" no existe: usa h, v o largo' % eje)


def parse_camera(entries):
    """Acepta keyframes [frame, az, el, fov] o tramos [f0, f1, az0, az1, el0, el1, fov0, fov1]."""
    keys = []
    for e in entries:
        if isinstance(e, dict):                            # {frame:, az:, el:, fov:}
            keys.append((e['frame'], e['az'], e['el'], e['fov']))
        elif len(e) == 4:
            keys.append(tuple(float(x) for x in e))
        elif len(e) == 8:                                  # tramo con rampa
            f0, f1, a0, a1, e0, e1, v0, v1 = [float(x) for x in e]
            keys.append((f0, a0, e0, v0))
            keys.append((f1, a1, e1, v1))
        else:
            raise SystemExit('Entrada de camara invalida: %r (usa 4 o 8 numeros)' % (e,))
    keys.sort()
    return keys


def validate(g):
    for k in ('entrada', 'ventana', 'camara'):
        if k not in g:
            raise SystemExit('El guion no tiene "%s"' % k)
    f0, f1 = g['ventana']
    keys = parse_camera(g['camara'])
    if keys[0][0] > f0 or keys[-1][0] < f1:
        print('AVISO: la camara no cubre toda la ventana (%d..%d): se mantiene el valor extremo'
              % (f0, f1))
    for a, b in zip(keys, keys[1:]):
        if b[0] == a[0]:
            raise SystemExit('Dos keyframes en el frame %d' % b[0])
    return keys, f0, f1


def plan_del_guion(g):
    """Keyframes con el fov ya convertido a horizontal + (frame_ini, frame_fin, ancho, alto)."""
    keys, f0, f1 = validate(g)
    W, H = salida_wh(g)
    eje = g.get('salida', {}).get('fov_eje', 'h')
    keys = [(f, az, el, fov_a_horizontal(fv, W, H, eje)) for f, az, el, fv in keys]
    return keys, f0, f1, W, H


def render(g, outdir=None, preview=False, mark=False):
    keys, f0, f1, W, H = plan_del_guion(g)
    lens_f = dict(L.LENS_FRONT)
    lens_r = dict(L.LENS_REAR)
    for src, dst in ((g.get('lente', {}).get('frontal'), lens_f),
                     (g.get('lente', {}).get('trasera'), lens_r)):
        if src:
            dst.update({k: float(v) for k, v in src.items()})
    gname = g['salida'].get('filmsim', 'filmsim')
    if gname not in F.GRADES:
        raise SystemExit('filmsim "%s" no existe. Opciones: %s' % (gname, ', '.join(F.GRADES)))
    gpar = F.GRADES[gname]
    # opciones de la costura (todas opcionales; sin ellas se comporta como siempre)
    cos = g.get('costura') or {}
    banda = tuple(float(x) for x in cos.get('banda', L.BAND))
    forma = cos.get('forma', 'suave')
    suavizar = float(cos.get('suavizado', 0.0))
    nivel = float(cos.get('nivel', 0.13))
    if nivel > 0.5:
        # `nivel` es el DELTA de ganancia (k de lens.rear_gain), no el multiplicador: el
        # desbalance medido es del 13-26%. Un valor > 0.5 no puede ser un delta (seria corregir
        # mas del 50%) y casi siempre significa que se escribio el multiplicador (1.08 en vez de
        # 0.08). Interpretarlo asi avisando, en vez de sobreexponer la costura en silencio.
        print('nota: costura.nivel=%.3f parece el MULTIPLICADOR; se interpreta como delta k=%.3f'
              % (nivel, nivel - 1.0))
        nivel = max(0.0, nivel - 1.0)
    outdir = outdir or g['salida'].get('carpeta', 'out/toma')
    os.makedirs(outdir, exist_ok=True)

    items = L.plan_frames(keys, f0, f1, sigma=float(g.get('suavizado', 1.6)))
    sel = None
    if preview:
        want = [k[0] for k in keys]
        items = [it for it in items if it[0] in want]
        # solo se piden esos frames a ffmpeg (si no, decodifica toda la ventana para nada)
        sel = 'select=' + '+'.join('eq(n\\,%d)' % it[0] for it in items)
    grano = bool(F.RECIPES.get(gpar.get('recipe', ''), {}).get('grain')) if gpar else False
    print('toma %s: %d frames (%d..%d), %dx%d, filmsim=%s, grano=%s' % (
        outdir, len(items), items[0][0], items[-1][0], W, H, gname, grano))

    src_f = g['entrada']['frontal']
    src_r = g['entrada'].get('trasera')
    roll = float(g.get('roll', 0.0))
    t0 = time.time()
    gen_f = L.read_frames(src_f, items[0][0], items[-1][0], sel=sel)
    gen_r = L.read_frames(src_r, items[0][0], items[-1][0], sel=sel) if src_r else None
    for n, (it, img_f) in enumerate(zip(items, gen_f)):
        f, az, el, fv = it
        if src_r:
            img_r = next(gen_r)
            m = L.maps_stitch(W, H, fv, az, el, roll, lens_f, lens_r, band=banda, forma=forma)
            out = L.render_stitch(img_f, img_r, m, W, H, ss=2, gain=nivel, suavizar=suavizar)
        else:
            mx, my, r = L.maps(W, H, fv, az, el, roll, lens_f)
            out = L.render(img_f, mx, my, W, H, ss=2, rmap=r)
        out = F.grade(out, gpar, seed=f)
        if mark:
            cv2.putText(out, 'src %d  az %.1f el %.1f fov %.1f' % (f, az, el, fv), (20, 46),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
        cv2.imwrite('%s/%04d.jpg' % (outdir, n), out, [cv2.IMWRITE_JPEG_QUALITY, 96])
        if n % 20 == 0 or n == len(items) - 1:
            print('  %3d/%d  src=%3d  az=%7.1f el=%6.1f fov=%5.1f  (%.1f s)' % (
                n + 1, len(items), f, az, el, fv, time.time() - t0))
    meta = dict(frames=len(items), f0=items[0][0], f1=items[-1][0], ancho=W, alto=H,
                formato=g['salida'].get('formato', [W, H]), fov_eje=g['salida'].get('fov_eje', 'h'),
                fps_efectivo=float(g['salida'].get('fps_efectivo', 12)), filmsim=gname,
                carpeta=outdir)
    json.dump(meta, open(os.path.join(outdir, '_meta.json'), 'w'), indent=1)
    print('listo: %d frames en %s (%.1f s)' % (len(items), outdir, time.time() - t0))
    return meta


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('guion')
    ap.add_argument('--out', help='carpeta de salida (por defecto la del guion)')
    ap.add_argument('--preview', action='store_true', help='solo los frames del guion, con datos')
    ap.add_argument('--vel', action='store_true', help='perfil de velocidad angular')
    ap.add_argument('--dry', action='store_true', help='valida sin renderizar')
    a = ap.parse_args()
    g = load_guion(a.guion)
    if a.vel:
        keys, f0, f1, W, H = plan_del_guion(g)
        items = L.plan_frames(keys, f0, f1, sigma=float(g.get('suavizado', 1.6)))
        prev = None
        for f, v in L.plan_velocity(items):
            flag = ''
            if prev is not None and abs(v - prev) > 1.0:
                flag = '  <-- salto brusco'
            prev = v
            print('  f%4d  vel=%5.2f grados/frame  %s%s' % (f, v, '#' * int(v * 5), flag))
        return
    if a.dry:
        keys, f0, f1, W, H = plan_del_guion(g)
        print('guion valido: %d keyframes, ventana %d..%d (%d frames), salida %dx%d, fov en eje %s'
              % (len(keys), f0, f1, f1 - f0 + 1, W, H, g.get('salida', {}).get('fov_eje', 'h')))
        return
    render(g, a.out, preview=a.preview, mark=a.preview)


if __name__ == '__main__':
    main()
