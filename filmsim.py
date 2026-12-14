"""Color: correccion de balance del material y emulacion de recetas de film simulation (Fuji).

Las recetas de Fuji se publican como ajustes de camara (film sim, DR, Highlight/Shadow, Color,
WB shift, Grain, Clarity, Color Chrome), no como LUTs: lo que se emula es la respuesta que
producen. Ver el mapeo ajuste -> operacion en RECIPES.

Uso normal: `grade(img, GRADES['filmsim'])`  (la receta cuban SIN grano, que es el default de
produccion). El grano se activa con `GRADES['filmsim-grano']` o pasando grain a la receta.
"""
import cv2
import numpy as np

# Ganancias de balance de blancos medidas en el material Fusion (orden BGR; R queda de
# referencia). Se aplican al 85-90% para no dejar la escena clinica: el cast calido es de la
# camara (su propio THM sale igual), no del pipeline.
WB_BASE = np.array([1.176, 1.075, 1.0], np.float32)

GRADES = {
    'none': None,
    'neutro': dict(wb=0.90, levels=(6, 236), contrast=1.08, gamma=1.05, sat=1.10, knee=0.80),
    'calido': dict(wb=0.45, levels=(8, 232), contrast=1.06, gamma=1.03, sat=1.06),
    'brillo': dict(wb=0.90, levels=(6, 228), contrast=1.10, gamma=1.14, sat=1.12),
    'vibrante': dict(wb=1.00, levels=(4, 240), contrast=1.18, gamma=1.05, sat=1.28),
    # grado neutro de referencia (sin receta): abre el medio tono y protege las luces
    'final': dict(wb=0.90, levels=(6, 236), contrast=1.12, gamma=1.10, sat=1.18, knee=0.80),
    # base plana para que la receta ponga la curva y el color
    'filmsim': dict(wb=0.90, levels=(6, 236), contrast=1.04, gamma=1.06, sat=1.0, recipe='cuban_nograin'),
    'filmsim-grano': dict(wb=0.90, levels=(6, 236), contrast=1.04, gamma=1.06, sat=1.0, recipe='cuban'),
    'filmsim-street': dict(wb=0.90, levels=(6, 236), contrast=1.04, gamma=1.06, sat=1.0, recipe='street_nograin'),
}

# Classic Cuban Neg (Osan Bilgi, X100VI). Parametros reales de la receta:
#   Classic Negative · DR400 · Grain Strong/Large · Color Chrome Strong + FX Blue Strong
#   WB Auto R+4 B-5 · Highlight -2 · Shadow +1 · Color +4 · Sharpness 0 · NR -4 · Clarity -4
# 'street' = Cuban Street Neg del mismo autor (Color -2, Shadow +1.5), para escenas con gente.
RECIPES = {
    'cuban': dict(
        warm=np.array([0.925, 1.00, 1.055], np.float32),      # WB R+4 / B-5 (BGR)
        curve=[(0.00, 0.055), (0.06, 0.085), (0.25, 0.258), (0.50, 0.528),
               (0.75, 0.788), (0.92, 0.925), (1.00, 0.968)],   # negros lechosos + rodilla
        sat=1.16,                                              # Color +4
        hue_gain=[(0, 1.12), (40, 1.02), (70, 0.86), (140, 1.06), (200, 1.10), (359, 1.12)],
        split=dict(shadow=np.array([0.90, 1.15, 1.40], np.float32),   # base calida en sombras
                   high=np.array([0.82, 1.02, 1.30], np.float32),     # luces doradas
                   amt=0.055),
        clarity=-0.10,                                         # Clarity -4
        grain=dict(amp=6.5, size=0.5),                         # Grano fino (size = sigma)
    ),
    'street': dict(
        warm=np.array([0.945, 1.00, 1.040], np.float32),
        curve=[(0.00, 0.045), (0.06, 0.072), (0.25, 0.235), (0.50, 0.505),
               (0.75, 0.780), (0.92, 0.922), (1.00, 0.966)],
        sat=0.98,
        hue_gain=[(0, 1.06), (40, 1.00), (70, 0.90), (140, 1.02), (200, 1.08), (359, 1.06)],
        split=dict(shadow=np.array([0.94, 1.12, 1.30], np.float32),
                   high=np.array([0.86, 1.02, 1.24], np.float32),
                   amt=0.050),
        clarity=-0.08,
        grain=dict(amp=4.0, size=0.5),
    ),
}
for _k in list(RECIPES):
    RECIPES[_k + '_nograin'] = dict(RECIPES[_k])
    RECIPES[_k + '_nograin']['grain'] = None


def _lut(points, n=1024):
    x = np.array([p[0] for p in points], np.float32)
    y = np.array([p[1] for p in points], np.float32)
    return np.interp(np.linspace(0, 1, n), x, y).astype(np.float32)


def _hue_lut(gains):
    x = np.array([g[0] for g in gains], np.float32)
    y = np.array([g[1] for g in gains], np.float32)
    return np.interp(np.linspace(0, 359, 360), x, y).astype(np.float32)


def apply_recipe(img, r, seed=0):
    """Emula la respuesta de la camara con esa receta sobre un frame ya balanceado.

    seed debe ser el numero de frame fuente: si no, el grano queda congelado como una textura
    fija sobre todo el video.
    """
    x = img.astype(np.float32) / 255.0
    x *= r['warm']
    lut = _lut(r['curve'])
    x = np.interp(x, np.linspace(0, 1, 1024), lut).astype(np.float32)
    hsv = cv2.cvtColor((np.clip(x, 0, 1) * 255).astype(np.uint8), cv2.COLOR_BGR2HSV)
    h = hsv[..., 0].astype(np.int32)
    s = hsv[..., 1].astype(np.float32) / 255.0
    s = np.clip(s * r['sat'] * _hue_lut(r['hue_gain'])[h], 0, 1)
    hsv[..., 1] = (s * 255).astype(np.uint8)
    x = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR).astype(np.float32) / 255.0
    y = x.mean(2, keepdims=True)
    sh = np.clip(1.0 - 2.0 * y, 0, 1)
    hi = np.clip(2.0 * y - 1.0, 0, 1)
    x = x * (1.0 + r['split']['amt'] * (sh * (r['split']['shadow'] - 1.0)
                                        + hi * (r['split']['high'] - 1.0)))
    if r.get('clarity'):
        x = x + r['clarity'] * (x - cv2.GaussianBlur(x, (0, 0), 6.0))
    x = np.clip(x, 0, 1)
    g = r.get('grain')
    if g:
        rng = np.random.default_rng(1000 + seed)
        n = rng.normal(0.0, 1.0, x.shape[:2]).astype(np.float32)
        n = cv2.GaussianBlur(n, (0, 0), g['size'])
        n *= (g['amp'] / 255.0) / max(n.std(), 1e-6)
        w = (4.0 * y[..., 0] * (1.0 - y[..., 0]))[..., None]
        x = np.clip(x + n[..., None] * w, 0, 1)
    return (x * 255.0).astype(np.uint8)


def grade(img, p, seed=0):
    """Aplica el grado p (una entrada de GRADES). p=None devuelve la imagen intacta."""
    if p is None:
        return img
    x = img.astype(np.float32)
    x *= WB_BASE ** p['wb']                              # balance de blancos
    lo, hi = p['levels']
    x = (x - lo) * (255.0 / (hi - lo))                   # niveles
    x = np.clip(x, 0, 255) / 255.0
    c = p['contrast']                                    # curva S que respeta 0 y 1
    d = np.abs(2.0 * x - 1.0)
    x = 0.5 + np.sign(x - 0.5) * 0.5 * (d ** (1.0 / c))
    x = np.clip(x, 0, 1) ** (1.0 / p['gamma'])           # gamma > 1 = mas brillo
    if p.get('knee'):                                    # rodilla suave: evita quemar luces
        kn = p['knee']
        x = np.where(x <= kn, x, kn + (1.0 - kn) * np.tanh((x - kn) / (1.0 - kn)))
    g = x.mean(axis=2, keepdims=True)                    # saturacion
    x = g + (x - g) * p['sat']
    out = np.clip(x * 255.0, 0, 255).astype(np.uint8)
    if p.get('recipe'):
        out = apply_recipe(out, RECIPES[p['recipe']], seed)
    return out


def stats(img, tag=''):
    """Resumen rapido para decidir un grado: brillo, percentiles, saturacion y clipping."""
    g = img.astype(np.float32).mean(2)
    ok = g > 5
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return dict(tag=tag, brillo=float(g[ok].mean()), p50=float(np.percentile(g[ok], 50)),
                p95=float(np.percentile(g[ok], 95)), sat=float(hsv[..., 1][ok].mean()),
                clip=float(100 * (g[ok] >= 255).mean()))
