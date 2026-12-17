#!/usr/bin/env python
"""Compara un video con su version upscaleada (fal/SeedVR2 u otra): stills 1:1 y video lado a lado.

El baseline es SIEMPRE el original reescalado con Lanczos al tamano de la salida: comparar contra
el original a su tamano no dice nada (el upscale "se ve mejor" solo por ser mas grande).

    python tools/upscale_compara.py out/clip.mp4 out/upscale/clip_2160x2700.mp4
    python tools/upscale_compara.py out/clip.mp4 out/upscale/clip_2160x2700.mp4 \
        --frames 0 20 50 90 120 --video --crop 700 700 980 980

- `--region W H [X Y]` recortes 1:1 para los stills (por defecto cara/centro y una zona lisa, que
  es donde se ve si el modelo inventa textura).
- `--video` escribe el lado a lado con el recorte `--crop` (izq Lanczos, der modelo) a 1:1.
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

REGIONES = [("centro", None, None, 50, 45), ("liso", None, None, 6, 6)]


def probe(path):
    import json
    st = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,r_frame_rate,nb_frames", "-of", "json", str(path)],
        capture_output=True, text=True, check=True).stdout)["streams"][0]
    num, den = (st.get("r_frame_rate") or "0/1").split("/")
    return {"w": int(st["width"]), "h": int(st["height"]),
            "fps": float(num) / float(den or 1),
            "frames": int(st.get("nb_frames") or 0)}


def main():
    ap = argparse.ArgumentParser(description="stills 1:1 y video lado a lado de un upscale")
    ap.add_argument("original")
    ap.add_argument("upscalado")
    ap.add_argument("--frames", nargs="*", type=int, default=[0, 20, 50, 90, 120],
                    help="indices de frame para los stills")
    ap.add_argument("--region", nargs=4, type=int, action="append", metavar=("W", "H", "X", "Y"),
                    help="recorte 1:1 (repetible)")
    ap.add_argument("--video", action="store_true", help="escribir el lado a lado en movimiento")
    ap.add_argument("--crop", nargs=4, type=int, default=[700, 700, None, None], metavar=("W", "H", "X", "Y"),
                    help="recorte del video lado a lado (X/Y por defecto: centro)")
    ap.add_argument("--tope", type=int, help="ultimo frame del video lado a lado")
    ap.add_argument("--out", default=None, help="carpeta (def: junto al upscalado)")
    args = ap.parse_args()

    import cv2
    import numpy as np

    orig, up = Path(args.original), Path(args.upscalado)
    for p in (orig, up):
        if not p.exists():
            sys.exit(f"no encuentro {p}")
    oi, ui = probe(orig), probe(up)
    print(f"original  {oi['w']}x{oi['h']} {oi['frames']} frames")
    print(f"upscalado {ui['w']}x{ui['h']} {ui['frames']} frames  (sin modelo: solo el encuadre)")
    out = Path(args.out) if args.out else up.parent / f"cmp_{up.stem}"
    out.mkdir(parents=True, exist_ok=True)

    if (ui["w"], ui["h"]) != (oi["w"] * 2, oi["h"] * 2):
        print(f"aviso: el upscalado no es exactamente 2x ({oi['w']*2}x{oi['h']*2} seria lo limpio); "
              f"el baseline se reescala al tamano real de la salida")

    tmp = Path(tempfile.mkdtemp(prefix="cmpup_"))
    base = tmp / "base.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(orig), "-vf",
                    f"scale={ui['w']}:{ui['h']}:flags=lanczos", "-c:v", "libx264", "-crf", "12",
                    "-pix_fmt", "yuv420p", str(base)], check=True)

    def frames(video, tag, idxs):
        d = tmp / tag
        d.mkdir(exist_ok=True)
        for i in idxs:
            p = d / f"{i:04d}.png"
            if not p.exists():
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf",
                                f"select=eq(n\\,{i})", "-fps_mode", "passthrough", "-frames:v", "1",
                                str(p)], check=True)
        return d

    regiones = []
    for nom, rw, rh, fx, fy in REGIONES:
        w = rw or max(300, ui["w"] // 3)
        h = rh or max(300, ui["h"] // 4)
        regiones.append((nom, w, h, min(int(ui["w"] * fx / 100), ui["w"] - w),
                         min(int(ui["h"] * fy / 100), ui["h"] - h)))
    for r in (args.region or []):
        regiones.append((f"r{r[0]}x{r[1]}_{r[2]}_{r[3]}", r[0], r[1], r[2], r[3]))

    idxs = [i for i in args.frames if i < min(oi["frames"], ui["frames"])]
    fa = frames(base, "base", idxs)
    fb = frames(up, "up", idxs)
    for nom, w, h, x0, y0 in regiones:
        hechos = 0
        for i in idxs:
            a = cv2.imread(str(fa / f"{i:04d}.png"))[y0:y0 + h, x0:x0 + w]
            b = cv2.imread(str(fb / f"{i:04d}.png"))[y0:y0 + h, x0:x0 + w]
            if a is None or b is None or a.shape != b.shape:
                print(f"  ! frame {i} fuera de cuadro para {nom}", file=sys.stderr)
                continue
            esc = max(0.6, w / 1100)
            for im, t in ((a, "Lanczos (sin modelo)"), (b, "modelo")):
                cv2.putText(im, f"{t}  f{i}", (12, int(esc * 42)), cv2.FONT_HERSHEY_SIMPLEX, esc,
                            (0, 0, 0), max(1, round(esc * 3)) + 3, cv2.LINE_AA)
                cv2.putText(im, f"{t}  f{i}", (12, int(esc * 42)), cv2.FONT_HERSHEY_SIMPLEX, esc,
                            (255, 255, 255), max(1, round(esc * 3)), cv2.LINE_AA)
            cv2.imwrite(str(out / f"par_{nom}_{i:04d}.png"),
                        np.hstack([a, np.full((h, 4, 3), 255, np.uint8), b]))
            hechos += 1
        print(f"  {nom} ({w}x{h} en {x0},{y0}): {hechos} pares")

    if args.video:
        cw, ch, cx, cy = args.crop
        cx = (ui["w"] - cw) // 2 if cx is None else cx
        cy = (ui["h"] - ch) // 2 if cy is None else cy
        dst = out / "sbs_1a1_izqLanczos_derModelo.mp4"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(base), "-i", str(up), "-filter_complex",
               f"[0:v]crop={cw}:{ch}:{cx}:{cy},pad={cw+6}:{ch}:3:0:white[a];"
               f"[1:v]crop={cw}:{ch}:{cx}:{cy},pad={cw+6}:{ch}:3:0:white[b];[a][b]hstack=inputs=2"]
        if args.tope:
            cmd += ["-frames:v", str(args.tope)]
        subprocess.run(cmd + ["-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(dst)],
                       check=True)
        print(f"  video lado a lado {cw}x{ch} en {cx},{cy} -> {dst}")
    print(f"salida: {out}")


if __name__ == "__main__":
    main()
