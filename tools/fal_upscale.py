#!/usr/bin/env python
"""Upscaling de video por API (fal.ai). SeedVR2 por defecto.

Sube el clip al CDN de fal, encola el upscale, espera y baja el resultado, con
estimacion de coste ANTES de gastar y un tope de seguridad (--max-cost).

La clave se lee de FAL_KEY, o de un archivo (~/.fal_key por defecto, o --key-file).

Ejemplos
--------
# 1. Ver que haria y cuanto costaria, sin llamar a la API
python tools/fal_upscale.py remotion/out/avion_4x5_12fps_bt709.mp4 --dry

# 2. Prueba barata: solo 3 s del clip, 2x (2160x2700)
python tools/fal_upscale.py remotion/out/avion_4x5_12fps_bt709.mp4 \
    --desde 0 --durando 3 --compare 0 18 30

# 3. El clip completo
python tools/fal_upscale.py remotion/out/avion_4x5_12fps_bt709.mp4 --compare 0 60 120

Notas
-----
- SeedVR2 cobra **$0.001 por megapixel de SALIDA** (ancho x alto x frames). El
  precio depende del tamano final, no del de entrada: 1080x1350 x123 frames a 2x
  (2160x2700) son 717 MP ~ 0.72 USD.
- Alternativas en el mismo endpoint-style: --model topaz (Topaz Proteus/Artemis/
  Starlight, cobra por segundo) y --model bytedance (mas barato, tope 4K).
- --desde/--durando recortan antes de subir (recodifica a crf 8 para no arrastrar
  artefactos de compresion al modelo) y es la forma de probar por ~0.20 USD.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

MODELS = {
    "seedvr": "fal-ai/seedvr/upscale/video",
    "topaz": "fal-ai/topaz/upscale/video",
    "bytedance": "fal-ai/bytedance-upscaler/upscale/video",
}

# precio por segundo de salida (USD), segun la tabla publica del modelo
TOPaz_RATE = {"720p": 0.01, "1080p": 0.02, "mayor": 0.08}
BYTE_RATE = {"1080p": 0.0072, "2k": 0.0144, "4k": 0.0288, "6k": 0.0574, "8k": 0.1148}
BYTE_RATE_PRO = 10.0  # enhancement_tier 'pro'


# --------------------------------------------------------------------------- #
# utilidades de video
# --------------------------------------------------------------------------- #
def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=width,height,r_frame_rate,nb_frames,codec_name,pix_fmt",
         "-select_streams", "v:0", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    data = json.loads(out)
    st = data["streams"][0]
    dur = float(data["format"]["duration"])
    num, den = (st.get("r_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den or 1)
    frames = int(st["nb_frames"]) if st.get("nb_frames") not in (None, "N/A") else round(dur * fps)
    return {"w": int(st["width"]), "h": int(st["height"]), "fps": fps,
            "frames": frames, "dur": dur, "codec": st.get("codec_name"),
            "pix_fmt": st.get("pix_fmt")}


def recorta(src, dst, desde=None, durando=None, rotulo=None):
    """Recorta (y opcionalmente quema rotulo para no confundir versiones)."""
    if desde is None and durando is None:
        return str(src)
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if desde is not None:
        cmd += ["-ss", f"{desde}"]
    cmd += ["-i", str(src)]
    if durando is not None:
        cmd += ["-t", f"{durando}"]
    if rotulo:
        cmd += ["-vf", f"drawtext=text='{rotulo}':x=12:y=12:fontsize=h/30:fontcolor=white:box=1:boxcolor=black@0.5"]
    cmd += ["-c:v", "libx264", "-crf", "8", "-preset", "fast", "-pix_fmt", "yuv420p", str(dst)]
    subprocess.run(cmd, check=True)
    return str(dst)


# --------------------------------------------------------------------------- #
# coste
# --------------------------------------------------------------------------- #
def tam_salida(info, factor=None, target=None):
    w, h = info["w"], info["h"]
    if factor:
        ow, oh = round(w * factor), round(h * factor)
    else:  # target_resolution = lado CORTO (1080p -> 1080 de lado menor)
        k = float(target.rstrip("p")) / min(w, h)
        ow, oh = round(w * k), round(h * k)
    ow, oh = ow - ow % 2, oh - oh % 2
    return ow, oh, ow / info["w"]


def estima_coste(args, info, ow, oh):
    frames = round(info["frames"] * (args.durando / info["dur"])) if args.durando else info["frames"]
    dur = args.durando or info["dur"]
    if args.model == "seedvr":
        mp = ow * oh * frames / 1e6
        return mp * 0.001, f"{mp:.1f} MP de salida x $0.001/MP"
    if args.model == "topaz":
        if max(ow, oh) <= 1280:
            rate = TOPaz_RATE["720p"]
        elif max(ow, oh) <= 1920:
            rate = TOPaz_RATE["1080p"]
        else:
            rate = TOPaz_RATE["mayor"]
        if args.target_fps and args.target_fps >= 60:
            rate *= 2
        return dur * rate, f"{dur:.1f} s x ${rate}/s"
    # bytedance
    key = {720: "1080p", 1080: "1080p", 1440: "2k", 2160: "4k"}.get(min(ow, oh), "4k")
    rate = BYTE_RATE[key]
    if args.enhancement_tier == "pro":
        rate *= BYTE_RATE_PRO
    if args.target_fps and args.target_fps > 30:
        rate *= 2
    return dur * rate, f"{dur:.1f} s x ${rate}/s ({key})"


# --------------------------------------------------------------------------- #
# clave
# --------------------------------------------------------------------------- #
def lee_clave(key_file):
    if os.environ.get("FAL_KEY"):
        return os.environ["FAL_KEY"].strip()
    p = Path(key_file).expanduser()
    if p.exists():
        return p.read_text().strip()
    return None


# --------------------------------------------------------------------------- #
# comparacion visual
# --------------------------------------------------------------------------- #
def extrae_frame(video, idx, dst):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf",
         f"select=eq(n\\,{idx})", "-fps_mode", "passthrough", "-frames:v", "1", str(dst)],
        check=True,
    )
    return str(dst)


def compara(entrada, salida, info, salida_info, frames, carpeta, region):
    import cv2
    import numpy as np

    carpeta.mkdir(parents=True, exist_ok=True)
    ow, oh = salida_info["w"], salida_info["h"]
    # recorte 1:1 en coordenadas de la SALIDA; por defecto el centro
    rw = min(region[0] or ow // 2, ow)
    rh = min(region[1] or oh // 2, oh)
    x0 = (ow - rw) // 2 if region[0] is None else region[2]
    y0 = (oh - rh) // 2 if region[1] is None else region[3]

    hechos = []
    with tempfile.TemporaryDirectory() as td:
        for idx in frames:
            a = cv2.imread(extrae_frame(entrada, idx, Path(td) / f"src_{idx}.png"))
            b = cv2.imread(extrae_frame(salida, idx, Path(td) / f"out_{idx}.png"))
            if a is None or b is None:
                print(f"  ! no pude extraer el frame {idx}", file=sys.stderr)
                continue
            # baseline: la entrada escalada con Lanczos al tamano de salida
            base = cv2.resize(a, (ow, oh), interpolation=cv2.INTER_LANCZOS4)
            ca, cb = base[y0:y0 + rh, x0:x0 + rw], b[y0:y0 + rh, x0:x0 + rw]
            sep = np.full((rh, 4, 3), 255, np.uint8)
            lienzo = np.hstack([ca, sep, cb])
            esc = max(0.6, rw / 1100)          # etiqueta proporcional al ancho del panel
            gro = max(1, round(esc * 3))
            for txt, x in (("Lanczos (sin modelo)", 12), ("fal / modelo", rw + 16)):
                cv2.putText(lienzo, f"{txt}  f{idx}", (x, int(esc * 42)),
                            cv2.FONT_HERSHEY_SIMPLEX, esc, (0, 0, 0), gro + 3, cv2.LINE_AA)
                cv2.putText(lienzo, f"{txt}  f{idx}", (x, int(esc * 42)),
                            cv2.FONT_HERSHEY_SIMPLEX, esc, (255, 255, 255), gro, cv2.LINE_AA)
            dst = carpeta / f"cmp_{idx:04d}.png"
            cv2.imwrite(str(dst), lienzo)
            hechos.append(str(dst))
    return hechos


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Upscaling de video por fal.ai (SeedVR2)")
    ap.add_argument("video")
    ap.add_argument("--model", default="seedvr", choices=sorted(MODELS))
    ap.add_argument("--factor", type=float, default=2.0, help="factor de escala (si no se usa --target)")
    ap.add_argument("--target", help="720p/1080p/1440p/2160p (lado corto), en vez de --factor")
    ap.add_argument("--noise-scale", type=float, default=0.1, help="seedvr: 0..1")
    ap.add_argument("--quality", default="high", choices=["low", "medium", "high", "maximum"])
    ap.add_argument("--out-format", default="X264 (.mp4)",
                    choices=["X264 (.mp4)", "VP9 (.webm)", "PRORES4444 (.mov)"])
    ap.add_argument("--seed", type=int)
    # topaz / bytedance
    ap.add_argument("--topaz-model", default="Proteus")
    ap.add_argument("--enhancement-tier", default="standard", choices=["fast", "standard", "pro"])
    ap.add_argument("--enhancement-preset", default="general")
    ap.add_argument("--target-fps", type=int)
    # control de gasto / recorte
    ap.add_argument("--desde", type=float, help="segundo inicial del recorte")
    ap.add_argument("--durando", type=float, help="segundos a procesar")
    ap.add_argument("--max-cost", type=float, default=1.5, help="tope en USD (aborta si se pasa)")
    # salida
    ap.add_argument("--out", default=None, help="carpeta de salida (def: out/upscale)")
    ap.add_argument("--compare", nargs="*", type=int, default=None,
                    help="indices de frame para stills comparativos 1:1")
    ap.add_argument("--region", nargs=4, type=int, default=None,
                    metavar=("W", "H", "X", "Y"), help="recorte 1:1 para --compare")
    ap.add_argument("--key-file", default="~/.fal_key")
    ap.add_argument("--dry", action="store_true", help="solo estimar, no llamar la API")
    args = ap.parse_args()

    src = Path(args.video).expanduser()
    if not src.exists():
        sys.exit(f"no encuentro {src}")
    info = probe(src)
    ow, oh, k = tam_salida(info, factor=None if args.target else args.factor, target=args.target)
    coste, detalle = estima_coste(args, info, ow, oh)

    print(f"entrada  {src.name}: {info['w']}x{info['h']} {info['fps']:.2f} fps "
          f"{info['frames']} frames {info['dur']:.2f} s ({info['codec']}/{info['pix_fmt']})")
    if args.durando or args.desde is not None:
        print(f"recorte  desde {args.desde or 0}s por {args.durando or info['dur']}s")
    print(f"salida   {ow}x{oh}  (x{k:.2f})  modelo {MODELS[args.model]}")
    print(f"coste    ~${coste:.3f}  [{detalle}]")

    if coste > args.max_cost and not args.dry:
        sys.exit(f"abortado: ${coste:.2f} supera --max-cost ${args.max_cost:.2f}")
    if args.dry:
        return

    clave = lee_clave(args.key_file)
    if not clave:
        sys.exit(f"falta la clave: exporta FAL_KEY o escribela en {args.key_file}")
    os.environ["FAL_KEY"] = clave
    import fal_client

    out_dir = Path(args.out).expanduser() if args.out else Path(__file__).resolve().parent.parent / "out" / "upscale"
    out_dir.mkdir(parents=True, exist_ok=True)
    etiqueta = f"{src.stem}_{ow}x{oh}"
    if args.durando or args.desde is not None:
        etiqueta += f"_t{args.desde or 0:g}s{args.durando or info['dur']:g}"
    if args.model != "seedvr":
        etiqueta += f"_{args.model}"
    if args.model == "seedvr" and args.noise_scale != 0.1:
        etiqueta += f"_ns{args.noise_scale:g}"
    ext = {"X264 (.mp4)": ".mp4", "VP9 (.webm)": ".webm", "PRORES4444 (.mov)": ".mov"}[args.out_format]
    destino = out_dir / (etiqueta + ext)

    trabajo = Path(tempfile.mkdtemp(prefix="falup_"))
    try:
        # 1. recorte local (si aplica)
        a_subir = src
        if args.desde is not None or args.durando is not None:
            a_subir = Path(recorta(src, trabajo / f"{src.stem}_recorte.mp4",
                                   args.desde, args.durando))
            print(f"recorte  {a_subir} ({probe(a_subir)['dur']:.2f} s)")

        # 2. subir al CDN de fal
        print("subiendo a fal...", end=" ", flush=True)
        url = fal_client.upload_file(Path(a_subir))
        print(url)

        # 3. argumentos del modelo
        if args.model == "seedvr":
            argumentos = {
                "video_url": url,
                "upscale_mode": "target" if args.target else "factor",
                "noise_scale": args.noise_scale,
                "output_format": args.out_format,
                "output_quality": args.quality,
            }
            if args.target:
                argumentos["target_resolution"] = args.target
            else:
                argumentos["upscale_factor"] = args.factor
            if args.seed is not None:
                argumentos["seed"] = args.seed
        elif args.model == "topaz":
            argumentos = {"video_url": url, "model": args.topaz_model,
                          "upscale_factor": min(args.factor, 4.0)}
            if args.target_fps:
                argumentos["target_fps"] = args.target_fps
        else:
            argumentos = {"video_url": url, "enhancement_tier": args.enhancement_tier,
                          "enhancement_preset": args.enhancement_preset}
            if args.target_fps:
                argumentos["target_fps"] = args.target_fps
            if args.target:
                argumentos["target_resolution"] = {"720p": "1080p", "1080p": "1080p",
                                                   "1440p": "2k", "2160p": "4k"}[args.target]
            else:
                argumentos["scale_ratio"] = args.factor

        # 4. encolar y esperar
        print(f"enviando {MODELS[args.model]} ...")
        t0 = time.time()
        handle = fal_client.submit(MODELS[args.model], arguments=argumentos)
        print(f"  request_id {handle.request_id}")
        visto = 0
        while True:
            st = handle.status(with_logs=True)
            if isinstance(st, fal_client.Queued):
                print(f"\r  en cola, posicion {st.position}   ", end="", flush=True)
            elif isinstance(st, fal_client.InProgress):
                logs = getattr(st, "logs", []) or []
                for lg in logs[visto:]:
                    print(f"\n  · {lg.get('message', '')[:160]}", end="")
                visto = len(logs)
                print(f"\r  procesando {time.time() - t0:.0f}s   ", end="", flush=True)
            elif isinstance(st, fal_client.Completed):
                print(f"\r  completado en {time.time() - t0:.0f}s" + " " * 20)
                break
            time.sleep(5 if isinstance(st, fal_client.InProgress) else 3)
        res = handle.get()

        # 5. bajar
        rurl = res["video"]["url"]
        print(f"bajando {rurl}")
        with urllib.request.urlopen(rurl) as r, open(destino, "wb") as f:
            shutil.copyfileobj(r, f)
        res["_request_id"] = handle.request_id
        (out_dir / (etiqueta + ".json")).write_text(json.dumps(res, indent=2))

        sell = probe(destino)
        print(f"\nresultado {destino}")
        print(f"  {sell['w']}x{sell['h']} {sell['fps']:.2f} fps {sell['frames']} frames "
              f"{sell['dur']:.2f} s  {destino.stat().st_size / 1e6:.1f} MB")
        mb_src = src.stat().st_size / 1e6
        print(f"  entrada {mb_src:.1f} MB -> {destino.stat().st_size / 1e6 / mb_src:.2f}x")

        # 6. stills comparativos
        if args.compare:
            frames = args.compare or []
            region = tuple(args.region) if args.region else (None, None, 0, 0)
            cmp_dir = out_dir / f"cmp_{etiqueta}"
            hechos = compara(a_subir, destino, info, sell, frames, cmp_dir, region)
            print(f"  comparaciones 1:1 ({len(hechos)}): {cmp_dir}")
            for h in hechos:
                print(f"    {h}")
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)


if __name__ == "__main__":
    main()
