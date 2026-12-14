import React from 'react';
import { Composition, CalculateMetadataFunction } from 'remotion';
import { Toma, TomaProps } from './Toma';

const DUR = 123;      // frames fuente del guion (lo sobreescribe --props)
const EFF = 12;       // fps efectivos (camara lenta)

// El tamaño del cuadro y la duracion salen de los props: render.sh los lee del _meta.json que
// deja render.py, asi que el formato (16:9, 9:16, 4:5...) lo define el guion, no este archivo.
const calc: CalculateMetadataFunction<TomaProps> = ({ props, defaultProps }) => {
  const fps = 60;      // ojo: debe coincidir con el fps de la composicion de abajo
  const frames = props.frames ?? defaultProps.frames;
  const eff = props.effFps ?? defaultProps.effFps;
  return {
    durationInFrames: Math.round((frames / eff) * fps),
    width: props.ancho ?? defaultProps.ancho,
    height: props.alto ?? defaultProps.alto,
  };
};

export const RemotionRoot: React.FC = () => {
  const base: TomaProps = {
    carpeta: 'toma', frames: DUR, effFps: EFF, fadeIn: 0.15, fadeOut: 0.25, ancho: 1920, alto: 1080,
  };
  return (
    <>
      <Composition
        id="Video"
        component={Toma}
        fps={60}
        width={1920}
        height={1080}
        defaultProps={base}
        calculateMetadata={calc}
      />
      <Composition
        id="Video-12fps"
        component={Toma}
        fps={EFF}
        width={1920}
        height={1080}
        defaultProps={base}
        calculateMetadata={({ props, defaultProps }) => ({
          durationInFrames: Math.round(props.frames ?? defaultProps.frames),
          width: props.ancho ?? defaultProps.ancho,
          height: props.alto ?? defaultProps.alto,
        })}
      />
    </>
  );
};
