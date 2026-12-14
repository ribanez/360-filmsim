"""Crea un guion nuevo a partir de los dos videos, para no escribir rutas a mano.

    python nuevo_guion.py guiones/toma3.yaml /ruta/GPFR0003.MP4
    python nuevo_guion.py guiones/toma3.yaml /ruta/GPFR0003.MP4 --formato 9:16 --ventana 100 260

Si no se le pasa la trasera, la busca en la misma carpeta por el numero de clip (GPFR0003 <->
GPBK0003, o cualquier archivo que comparta los digitos). Rellena la ventana con el clip completo
(o la que se le pase), deja una camara de arranque (plano fijo al frente) y el formato elegido.
Despues hay que escribir la camara de verdad con la trayectoria de track.py.
"""
import argparse
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lens as L
import render as R


def buscar_par(frontal):
    """Busca la lente trasera del mismo clip en la misma carpeta."""
    d = os.path.dirname(os.path.abspath(frontal))
    num = re.findall(r'(\d+)', os.path.basename(frontal))
    num = num[-1] if num else None
    cands = [f for f in glob.glob(os.path.join(d, '*.MP4')) + glob.glob(os.path.join(d, '*.mp4'))
             if f != frontal]
    for f in cands:                                   # mismo numero de clip y nombre "trasero"
        if num and num in os.path.basename(f) and re.search(r'(GPBK|GB|BK|BACK|REAR)', f, re.I):
            return f
    for f in cands:                                   # mismo numero de clip, cualquier nombre
        if num and num in os.path.basename(f):
            return f
    return None


PLANTILLA = """# Guion de la toma "{nombre}"  (generado por nuevo_guion.py)
# Los frames son los del video 360 ORIGINAL. La camara se interpola entre los keyframes.
# Direcciones en mundo: az 0 = al frente, + hacia la derecha; el 0 = horizonte, + arriba.
# Escribir los keyframes cada 2-4 frames en los tramos rapidos y cada 10-20 en los lentos,
# con el sujeto a unos grados del centro (que entre por el borde, no clavado).

entrada:
  frontal: {frontal}
  trasera: {trasera}

ventana: [{f0}, {f1}]                  # frames fuente, inclusive

salida:
  carpeta: out/{nombre}
  formato: "{formato}"                   # 16:9 | 9:16 | 4:5 | 1:1 | 4:3 | 3:2 | [ancho, alto]
                                       # (entre comillas: sin comillas YAML lee 4:5 como 245)
  fov_eje: largo                       # el fov es del lado mayor del cuadro: el mismo guion
                                       # sirve para 16:9 y para vertical cambiando `formato`
  fps_efectivo: {fps}                  # 5-15: camara lenta por retencion de frame
  filmsim: {filmsim}                   # filmsim (cuban sin grano) | filmsim-grano | filmsim-street
                                       # | final | neutro | calido | brillo | vibrante | none

camara:                                # (frame, azimut, elevacion, fov)
  - [{f0}, 0, 0, 90]                   # <- reemplazar por la trayectoria real (track.py)
  - [{fm}, 0, 0, 90]
  - [{f1}, 0, 0, 90]

# Correcciones de montaje de las lentes. Los valores de abajo son los MEDIDOS para esta camara
# (GoPro Fusion): vienen de recorrer la costura entera a 1:1 con tools/alinear_costura.py. SI el
# clip es de otra camara o de otro montaje, hay que volver a medirlos; si es de la misma, van tal cual.
lente:
  trasera:
    giro: 1.32           # rotacion sobre su propio eje, grados (ANGU/ANGZ del propio archivo)
    esc: 0.94            # escala radial -- el parametro que manda (el desfase es radial)
    dx: 0                # desplazamiento del centro, px de la imagen de la lente
    dy: 6

costura:
  banda: [83, 97]        # grados desde el eje frontal: el fundido va de 83 (frontal) a 97 (trasera)
  forma: suave           # suave | lineal | suave2 | cos
  suavizado: 0.21        # limpia el ruido SOLO dentro del fundido
  nivel: 0.13            # DELTA de ganancia (k) de la trasera, NO el multiplicador: 0.13 = +13%.
                         # Si se escribe 1.08 se lee como k=1.08 (x2.08 en el borde) y la banda de
                         # costura sale +55% mas brillante que su entorno, o sea una linea visible.

suavizado: 1.6                         # sigma del suavizado temporal (frames)
roll: 0
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('salida', help='ruta del guion .yaml a crear')
    ap.add_argument('frontal', help='video de la lente frontal')
    ap.add_argument('--trasera', help='video de la lente trasera (si no, se busca)')
    ap.add_argument('--ventana', nargs=2, type=int, help='frames inicio fin (por defecto todo)')
    ap.add_argument('--formato', default='16:9', help='16:9 | 9:16 | 4:5 | 1:1 | ... (por defecto 16:9)')
    ap.add_argument('--filmsim', default='filmsim', help='clave de GRADES (por defecto filmsim)')
    ap.add_argument('--fps', type=float, default=12.0, help='fps efectivos (5-15, por defecto 12)')
    a = ap.parse_args()

    if not os.path.exists(a.frontal):
        raise SystemExit('no existe %s' % a.frontal)
    w, h, fps, nf = L.probe(a.frontal)
    trasera = a.trasera or buscar_par(a.frontal)
    if trasera and not os.path.exists(trasera):
        raise SystemExit('no existe %s' % trasera)
    if trasera:
        w2, h2, fps2, nf2 = L.probe(trasera)
        if nf2 != nf:
            print('AVISO: la trasera tiene %d frames y la frontal %d (¿son del mismo clip?)' % (nf2, nf))
    else:
        print('AVISO: no encontre la lente trasera; el guion saldra con una sola lente')

    f0, f1 = a.ventana if a.ventana else (0, nf - 1)
    if f1 >= nf:
        print('AVISO: el frame final %d esta fuera del clip (%d frames): se recorta a %d' % (f1, nf, nf - 1))
        f1 = nf - 1
    if a.formato not in R.FORMATOS and not (a.formato.startswith('[') and a.formato.endswith(']')):
        raise SystemExit('formato "%s" no existe. Opciones: %s' % (a.formato, ', '.join(R.FORMATOS)))
    W, H = R.FORMATOS.get(a.formato, (1920, 1080))

    txt = PLANTILLA.format(nombre=os.path.splitext(os.path.basename(a.salida))[0],
                           frontal=os.path.abspath(a.frontal), trasera=trasera or 'null',
                           f0=f0, f1=f1, fm=(f0 + f1) // 2, formato=a.formato,
                           fps=a.fps, filmsim=a.filmsim)
    os.makedirs(os.path.dirname(os.path.abspath(a.salida)), exist_ok=True)
    open(a.salida, 'w').write(txt)
    print('%s: %s (%dx%d, %.2f fps, %d frames)' % (
        os.path.basename(a.frontal), 'frontal+trasera' if trasera else 'solo frontal', w, h, fps, nf))
    print('escrito %s  (ventana %d..%d = %d frames, salida %s = %dx%d)' % (
        a.salida, f0, f1, f1 - f0 + 1, a.formato, W, H))
    print('\nsiguiente:')
    print('  1) tools/contact_sheet.sh %s %d %d 8 6 4 /tmp/hoja_f.png' % (a.frontal, f0, f1))
    print('  2) ./.venv/bin/python track.py %s --frames <ini> <fin> --fondo <a> <b> --lente frontal'
          % os.path.basename(a.frontal))
    print('  3) escribir los keyframes en %s y validar con --dry / --vel' % a.salida)


if __name__ == '__main__':
    main()
