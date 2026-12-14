#!/usr/bin/env python3
"""Muestra los valores EFECTIVOS que va a usar render.py con un guion, y avisa de los que entran
por el valor por defecto del codigo en vez de estar escritos en el guion.

    ./.venv/bin/python tools/guion_efectivo.py guiones/avion_papel.yaml

Existe porque un bloque mal pegado puede dejar una clave FUERA del guion sin que el YAML se queje
(validar solo dice que el archivo es correcto, no que diga lo que uno cree), y entonces el valor
entra por el default de `render.py`: el render sale igual, pero el guion deja de documentar lo que
se hizo. Paso con `costura.nivel` (el default 0.13 coincidia con lo que se queria) y con cualquier
clave que se agregue en el futuro.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lens as L
import render as R

# clave del guion -> (valor por defecto en el codigo, de donde sale)
DEFAULTS = {
    'lente.trasera.giro': (0.0, 'lens._mapa_lente: sin rotacion'),
    'lente.trasera.esc': (1.0, 'lens._mapa_lente: escala radial neutra'),
    'lente.trasera.dx': (0.0, 'lens._mapa_lente: centro nominal'),
    'lente.trasera.dy': (0.0, 'lens._mapa_lente: centro nominal'),
    'costura.banda': (L.BAND, 'lens.BAND'),
    'costura.forma': ('suave', 'render.py'),
    'costura.suavizado': (0.0, 'render.py: sin suavizado'),
    'costura.nivel': (0.13, 'render.py / lens.rear_gain(k=0.13)'),
    'suavizado': (1.6, 'render.py: sigma temporal'),
    'salida.fps_efectivo': (12.0, 'render.py'),
}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('guion')
    a = ap.parse_args()
    g = R.load_guion(a.guion)

    print('%s' % a.guion)
    print('  formato %s   ventana %s   filmsim %s' % (
        g.get('salida', {}).get('formato'), g.get('ventana'), g.get('salida', {}).get('filmsim')))
    print('  %-24s %-14s %s' % ('parametro', 'valor efectivo', 'origen'))
    sin_escribir = []
    for clave, (por_defecto, origen) in DEFAULTS.items():
        rama = g
        for parte in clave.split('.'):
            rama = (rama or {}).get(parte) if isinstance(rama, dict) else None
        escrito = rama is not None
        valor = rama if escrito else por_defecto
        # el efecto del aviso de render.py sobre nivel
        nota = ''
        if clave == 'costura.nivel' and isinstance(valor, (int, float)) and valor > 0.5:
            nota = '  <- se interpreta como multiplicador: k=%.3f' % (valor - 1.0)
        print('  %-24s %-14s %s%s' % (clave, valor,
                                      'el guion' if escrito else 'DEFAULT del codigo (%s)' % origen,
                                      nota))
        if not escrito:
            sin_escribir.append(clave)
    if sin_escribir:
        print('AVISO: %d clave(s) no estan escritas en el guion: %s' % (
            len(sin_escribir), ', '.join(sin_escribir)))
        print('       el render las toma del codigo: si mas adelante cambia el default, esta entrega '
              'no se puede reproducir. Escribirlas en el guion.')
    else:
        print('todo escrito en el guion: la entrega es reproducible.')


if __name__ == '__main__':
    main()
