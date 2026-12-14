#!/usr/bin/env python3
"""Lee la calibracion de las lentes que la camara escribe DENTRO de cada MP4.

La Fusion (y la Max) guardan en los archivos su propia geometria, en la caja `fdsc` / la pista GPMF
`gpmd`. No hace falta buscar en internet ni medir con el calibre: los numeros estan aca.

    python3 lee_metadata.py                       # los MP4 de esta carpeta
    python3 lee_metadata.py ruta/GPFR0003.MP4

Claves (GoPro):

| clave | que es | unidad |
|---|---|---|
| `SHFX/SHFY/SHFZ` | desplazamiento del centro optico de la lente respecto del centro de la camara | mm |
| `ANGX/ANGY/ANGZ` | rotacion del eje de esa lente | grados |
| `CALW/CALH` | resolucion de la rejilla de calibracion | px |
| `CAPW/CAPH` | ventana de captura de ese modo | px |
| `CTRX/CTRY` | punto principal respecto del centro de la rejilla | px |
| `POLY` | polinomio de distorsion | — |
| `ACLS/ACLB/GYRB/TMPC` | ejes del acelerometro/giroscopio y temperatura de calibracion | — |

La distancia entre los dos CENTROS OPTICOS (lo que produce el paralaje) es la norma de SHF; el
paralaje en la costura vale aproximadamente esa distancia dividida por la distancia al objeto.

OJO: en las dos tarjetas el bloque es el mismo (es UNA calibracion por camara, no una por lente), y
lo que identifica cada lente es su posicion en el archivo, no un campo distinto.
"""
import math
import os
import re
import struct
import sys

CLAVES = (b'SHFX', b'SHFY', b'SHFZ', b'ANGX', b'ANGY', b'ANGZ', b'CALW', b'CALH', b'CAPH', b'CAPW',
          b'SIZW', b'SIZH', b'CTRX', b'CTRY', b'MFOV', b'POLY', b'FOVC', b'KLNS')
TIPOS = {b'd': (8, '>d'), b'f': (4, '>f'), b'L': (4, '>i'), b'l': (4, '<i'),
         b'S': (2, '>h'), b's': (2, '>h'), b'B': (1, '>B'), b'b': (1, '>b'),
         b'J': (8, '>q'), b'j': (8, '<q'), b'F': (4, '>f')}


def lee(ruta, cuantos=64 << 10):
    d = open(ruta, 'rb').read(cuantos)
    out = {}
    for clave in CLAVES:
        for m in re.finditer(re.escape(clave) + rb'([a-zA-Z])(.)(..)', d, re.S):
            t = m.group(1)
            if t not in TIPOS:
                continue
            tam_t, fmt = TIPOS[t]
            elem = m.group(2)[0] or tam_t        # el tamaño de UN elemento (POLY: 32 bytes = 4 doubles)
            n = struct.unpack('>H', m.group(3))[0]
            por = max(1, elem // tam_t)
            if not (1 <= n * por <= 64):
                continue
            ini = m.end()
            vals = []
            for i in range(n * por):
                b = d[ini + i * tam_t: ini + (i + 1) * tam_t]
                if len(b) < tam_t:
                    break
                vals.append(struct.unpack(fmt, b)[0])
            if len(vals) == n * por:
                out.setdefault(clave.decode(), (t.decode(), vals))
                break
    return out


def main():
    rutas = sys.argv[1:]
    if not rutas:
        for carpeta in ('.', '..'):
            rutas += [os.path.join(carpeta, f) for f in sorted(os.listdir(carpeta)) if f.upper().endswith('.MP4')]
    for r in rutas:
        if not os.path.exists(r):
            continue
        v = lee(r)
        if not v:
            print('%s: no encontre el bloque de calibracion' % r)
            continue
        print('=== %s' % r)
        for k, (t, vals) in v.items():
            print('   %-5s %s  %s' % (k, t, '  '.join('%.6g' % x for x in vals)))
        if 'SHFX' in v and 'SHFZ' in v:
            x, y, z = v['SHFX'][1][0], v['SHFY'][1][0], v['SHFZ'][1][0]
            n = math.sqrt(x * x + y * y + z * z)
            print('   -> separacion entre los centros opticos: %.2f mm  (lateral %.2f, axial %.2f)'
                  % (n, abs(x), abs(z)))
            print('   -> paralaje en la costura (mm de separacion / m de distancia): %.1f px a 1 m, '
                  '%.1f px a 2 m, %.1f px a 5 m  (%.2f px/grado)'
                  % (n / 1000 * 57.2958 * 12.94, n / 2000 * 57.2958 * 12.94,
                     n / 5000 * 57.2958 * 12.94, 12.94))
            print('   -> escala que introduce el desplazamiento axial: %.2f%% a 1 m, %.2f%% a 5 m '
                  '(esto es lo que intenta arreglar `esc`, y por eso no puede ser un valor fijo)'
                  % (abs(z) / 1000 * 100, abs(z) / 5000 * 100))
        print()


if __name__ == '__main__':
    main()
