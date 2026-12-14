import React from 'react';
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig, interpolate } from 'remotion';

/**
 * Toma 16:9 montada desde la secuencia de frames que exporta render.py.
 *
 *   public/<carpeta>/0000.jpg ... 00NN.jpg   (un jpg por frame fuente del guion)
 *
 * Camara lenta por retencion de frame: cada frame fuente dura (fps / effFps) frames de salida,
 * asi que la accion avanza a effFps reales (5-15 pedido). La misma composicion sirve a 60 fps
 * (para que se vea parejo en cualquier reproductor) y a effFps (archivo literal).
 */
export type TomaProps = {
  carpeta: string;
  frames: number;
  effFps: number;
  fadeIn: number;
  fadeOut: number;
  ancho: number;      // 1920 en 16:9, 1080 en 9:16, etc. (lo usa calculateMetadata)
  alto: number;
};

export const Toma: React.FC<TomaProps> = ({ carpeta, frames, effFps, fadeIn, fadeOut }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const idx = Math.min(Math.floor((f / fps) * effFps), frames - 1);
  const total = Math.round((frames / effFps) * fps);
  const fi = Math.max(1, Math.round(fps * fadeIn));
  const fo = Math.max(1, Math.round(fps * fadeOut));
  const opacity =
    interpolate(f, [0, fi], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) *
    interpolate(f, [total - fo, total - 1], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill style={{ backgroundColor: 'black' }}>
      <AbsoluteFill style={{ opacity }}>
        <Img
          src={staticFile(`${carpeta}/${String(idx).padStart(4, '0')}.jpg`)}
          style={{ width: '100%', height: '100%', objectFit: 'fill' }}
        />
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
