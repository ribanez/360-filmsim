"""Geometria de las dos lentes de una camara 360 de doble ojo de pez, y montaje cosido.

Modelo de lente: ojo de pez EQUIDISTANTE.   r = (theta / (F/2)) * R
    theta = angulo entre la direccion y el eje optico de esa lente
    R     = radio del circulo de imagen en px
    F     = fov completo de la lente en grados (degenerado con R: reportar siempre la pareja)

Mundo:  X derecha (lo que se ve a la derecha en la lente frontal), Y arriba, Z adelante.
    lente frontal:  d_local = d_mundo
    lente trasera:  d_local = (-dx, dy, -dz)      (va espejada en x: la camara gira 180 sobre Y)

Calibracion por defecto = GoPro Fusion 1568x1504 (GPFR/GPBK). Recalibrar con calibrate.py si
cambia la camara o el firmware; los valores de R y F son la pareja que importa.
"""
import subprocess

import cv2
import numpy as np

# --------------------------------------------------------------------------------------------
# CORRECCIONES DE MONTAJE MEDIDAS PARA ESTA CAMARA (GoPro Fusion GPFR#### / GPBK####)
#
#   lente.trasera: {giro: 1.32, esc: 0.94, dx: 0, dy: 6}      costura: {nivel: 0.13}
#
# No son los valores por defecto (los defaults son el modelo puro, sin corregir): van en el guion,
# porque son de ESTE montaje. Pero conviene tenerlos a mano, porque re-derivarlos cuesta caro:
#
#   * `esc` es el parametro que manda y es RADIAL: el desfase no es de rotacion ni de centro. Los
#     dx/dy de decenas de px (dx -40, dy 55.5) que se usaron antes movian el centro para compensar
#     un error que era de radio, y dejaban las lineas quebradas. Lo encontro el ojo recorriendo la
#     costura entera a 1:1 (tools/alinear_costura.py) y coincide con el
#     minimo del ajuste por minimos cuadrados del campo de desplazamiento (esc 0.94-0.97).
#   * `giro` = 1.32 y la separacion entre centros opticos (37.5 mm) los declara el propio MP4: caja
#     `fdsc` / pista GPMF, ANGZ = -1.32 y SHF = (16.04, 0.44, 33.85) mm. ANGX = -0.13 y
#     ANGY = 179.994 dicen que el eje de la trasera esta BIEN: no hay inclinacion que corregir.
#   * El residuo que queda es PARALAJE (~base * sin(theta) / distancia) y no se corrige con
#     parametros: cuanto mas cerca el sujeto, mas dobla. Se resuelve alejando el sujeto del anillo
#     de mezcla al planificar la toma, o con flujo optico por fotograma (no implementado).
# --------------------------------------------------------------------------------------------
LENS_FRONT = dict(cx=778.1, cy=746.3, R=782.4, F=190.0, rear=False)
LENS_REAR = dict(cx=788.5, cy=751.5, R=785.7, F=190.0, rear=True)

# Banda de mezcla de la costura, en grados desde el eje frontal (se cruza en 90).
BAND = (85.0, 95.0)


# ----------------------------------------------------------------------------- lectura
def probe(path):
    """(ancho, alto, fps, n_frames) del primer stream de video."""
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream=width,height,r_frame_rate,nb_frames', '-of', 'default=nw=1',
                          path], capture_output=True, text=True, check=True).stdout
    d = dict(l.split('=') for l in out.strip().splitlines())
    num, den = d['r_frame_rate'].split('/')
    return int(d['width']), int(d['height']), float(num) / float(den), int(d['nb_frames'])


def read_frames(path, f0, f1, sel=None):
    """Genera frames BGR en RGB24 (matriz bt709 + rango completo, lo que ffmpeg etiqueta).

    NO leer jpgs con cv2.imread: aplica la matriz 601 de JFIF a material 709 y el color sale
    ~6% menos saturado con el tono corrido. `sel` permite pasar una expresion select propia
    (p.ej. solo unos frames sueltos: 'eq(n\\,10)+eq(n\\,40)').
    """
    w, h, _, _ = probe(path)
    vf = sel if sel else 'select=between(n\\,%d\\,%d)' % (f0, f1)
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', path, '-vf', vf,
                          '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                         stdout=subprocess.PIPE)
    n = w * h * 3
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)[:, :, ::-1].copy()
    finally:
        p.stdout.close()
        p.wait()


# ----------------------------------------------------------------------------- geometria
def dir_from_azel(az, el):
    """Vector unitario mundo: az desde +Z hacia +X, el sobre el horizonte (grados)."""
    a, e = np.radians(az), np.radians(el)
    return np.array([np.cos(e) * np.sin(a), np.sin(e), np.cos(e) * np.cos(a)])


def azel_from_dir(d):
    d = d / np.linalg.norm(d)
    return np.degrees(np.arctan2(d[0], d[2])), np.degrees(np.arcsin(np.clip(d[1], -1, 1)))


def basis(az, el, roll=0.0):
    """(right, up, forward) mundo para una camara virtual que apunta a (az, el) con roll."""
    f = dir_from_azel(az, el)
    r = np.cross(np.array([0.0, 1.0, 0.0]), f)
    n = np.linalg.norm(r)
    r = np.array([1.0, 0.0, 0.0]) if n < 1e-6 else r / n      # apuntando al cenit
    u = np.cross(f, r)
    cr, sr = np.cos(np.radians(roll)), np.sin(np.radians(roll))
    return cr * r + sr * u, -sr * r + cr * u, f


def _rays(W, H, fov_h, az, el, roll):
    right, up, fwd = basis(az, el, roll)
    fx = (W / 2.0) / np.tan(np.radians(fov_h) / 2.0)
    xs = (np.arange(W, dtype=np.float32) - W / 2.0) / fx
    ys = (H / 2.0 - np.arange(H, dtype=np.float32)) / fx
    d = np.empty((H, W, 3), np.float32)
    for i in range(3):
        d[..., i] = xs[None, :] * right[i] + ys[:, None] * up[i] + fwd[i]
    d /= np.sqrt((d * d).sum(-1))[..., None]
    return d


def _mapa_lente(d, lens, flip):
    """(mx, my, th) de una lente para las direcciones de mundo d.

    Ademas de cx/cy/R/F cada lente puede traer las correcciones de montaje respecto de la frontal
    (que es la que define el mundo): `giro` (grados, rotacion sobre su propio eje), `esc` (escala
    radial, corrige un fov/radio mal calibrado) y `dx`/`dy` (desplazamiento del centro). Sin ellas
    el modelo supone que la trasera es la frontal girada EXACTAMENTE 180° sobre Y, y decimas de
    grado de error bastan para que las lineas rectas se corten al cruzar la costura.
    """
    dd = d * np.array([-1.0, 1.0, -1.0], np.float32) if flip else d
    th = np.arccos(np.clip(dd[..., 2], -1.0, 1.0))
    phi = np.arctan2(dd[..., 1], dd[..., 0]) + np.radians(lens.get('giro', 0.0))
    r = th / np.radians(lens['F'] / 2.0) * lens['R'] * lens.get('esc', 1.0)
    mx = (lens['cx'] + r * np.cos(phi) + lens.get('dx', 0.0)).astype(np.float32)
    my = (lens['cy'] - r * np.sin(phi) + lens.get('dy', 0.0)).astype(np.float32)
    return mx, my, th


def maps(W, H, fov_h, az, el, roll, lens):
    """Mapas para una sola lente -> (mx, my, r) para cv2.remap."""
    d = _rays(W, H, fov_h, az, el, roll)
    mx, my, th = _mapa_lente(d, lens, bool(lens.get('rear', False)))
    return mx, my, th / np.radians(lens['F'] / 2.0) * lens['R'] * lens.get('esc', 1.0)


def _ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _fundido(a, b, x, forma='suave'):
    """Perfil del fundido de la costura entre los grados a y b."""
    x = np.clip((x - a) / (b - a), 0.0, 1.0)
    if forma in ('lineal', 'lin'):
        return x
    if forma in ('suave2', 'muy-suave', 'smoother'):
        return x ** 3 * (x * (x * 6.0 - 15.0) + 10.0)
    if forma in ('cos', 'coseno'):
        return 0.5 - 0.5 * np.cos(np.pi * x)
    return x * x * (3.0 - 2.0 * x)                 # smoothstep (por defecto = el de siempre)


def maps_stitch(W, H, fov_h, az, el, roll, front=LENS_FRONT, rear=LENS_REAR, band=BAND,
                forma='suave'):
    """Mapas de las DOS lentes + peso de la frontal, para renderizar la esfera cosida.

    `band` = (a, b) en grados desde el eje frontal: el fundido pasa de la frontal (a) a la trasera
    (b); el cruce esta en 90. `forma` = perfil del fundido (suave/lineal/suave2/cos).
    """
    d = _rays(W, H, fov_h, az, el, roll)
    mx_f, my_f, th_f = _mapa_lente(d, front, bool(front.get('rear', False)))
    mx_r, my_r, th_r = _mapa_lente(d, rear, True)
    w_f = (1.0 - _fundido(band[0], band[1], np.degrees(th_f), forma)).astype(np.float32)
    return mx_f, my_f, mx_r, my_r, w_f, th_r.astype(np.float32)


def rear_gain(th_r, k=0.13):
    """Correccion del desbalance de nivel de la trasera hacia su borde.

    Medido con calibrate.py --seam: en las MISMAS direcciones la trasera sale 13-26% mas oscura.
    El anillo theta_f=90 de una lente y el theta_r=90 de la otra son el mismo conjunto de
    direcciones, asi que la comparacion es directa y el contenido se cancela.

    OJO con `k`: es el DELTA de ganancia, NO el multiplicador. La trasera se multiplica por
    1 + k*[s(65,90,a) + s(90,96,a)], o sea +13% con k=0.13 y +108% con k=1.08. Escribir 1.08 (el
    multiplicador) donde va 0.13 deja la banda de costura +55% mas brillante que su entorno, que
    es una linea visible. `render.py` ya avisa e interpreta k > 0.5 como multiplicador.
    """
    a = np.degrees(th_r)
    return (1.0 + k * _ss(65.0, 90.0, a) + k * _ss(90.0, 96.0, a)).astype(np.float32)


# ----------------------------------------------------------------------------- render
def render(img, mx, my, W, H, ss=2, rmap=None, feather=(750.0, 795.0)):
    """Remap con supersample ss y bajada INTER_AREA. rmap+feather desvanecen el borde de la lente."""
    if ss != 1:
        sh = (mx.shape[1] * ss, mx.shape[0] * ss)
        mx = cv2.resize(mx, sh, interpolation=cv2.INTER_CUBIC)
        my = cv2.resize(my, sh, interpolation=cv2.INTER_CUBIC)
    out = cv2.remap(img, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    if rmap is not None:
        rs = rmap if ss == 1 else cv2.resize(rmap, (rmap.shape[1] * ss, rmap.shape[0] * ss),
                                             interpolation=cv2.INTER_LINEAR)
        a = np.clip((feather[1] - rs) / (feather[1] - feather[0]), 0.0, 1.0)
        out = (out.astype(np.float32) * a[..., None]).astype(np.uint8)
    if ss != 1:
        out = cv2.resize(out, (W, H), interpolation=cv2.INTER_AREA)
    return out


def render_stitch(img_f, img_r, m, W, H, ss=2, gain=0.13, borde=24.0, suavizar=0.0):
    """Renderiza desde la esfera cosida (las dos lentes) con la correccion de nivel.

    El sensor CORTA cada ojo de pez (la Fusion no captura el circulo completo: al frente le
    faltan ~36 px arriba y ~25 abajo, a la trasera ~33 abajo). Por eso, en una franja cerca del
    borde de cada lente, el mapa muestrea FUERA de la imagen y devuelve negro aunque su peso
    todavia sea > 0: al mezclar negro con la otra lente el cuadro se OSCURECE y aparece una
    banda/hoja oscura (se veia en 4:5, donde la ventana llega mas alto, y no en 16:9).
    Solucion: pesar cada lente por su validez real (distancia al borde de la imagen) y
    renormalizar, asi donde una no tiene datos la otra toma el 100%.

    `suavizar` (0..1) limpia el ruido de la costura: se promedia localmente y se mezcla por el
    peso del fundido, asi solo actua en la transicion y no en el resto del cuadro.
    """
    mx_f, my_f, mx_r, my_r, w_f, th_r = m
    hf, wf_ = img_f.shape[:2]
    hr, wr_ = img_r.shape[:2]

    def val(mx, my, sw, sh):
        d = np.minimum(np.minimum(mx, sw - 1.0 - mx), np.minimum(my, sh - 1.0 - my))
        return np.clip((d + 1.0) / borde, 0.0, 1.0).astype(np.float32)

    if ss != 1:
        sh = (mx_f.shape[1] * ss, mx_f.shape[0] * ss)
        rz = lambda x, i=cv2.INTER_LINEAR: cv2.resize(x, sh, interpolation=i)
        mx_f, my_f = rz(mx_f, cv2.INTER_CUBIC), rz(my_f, cv2.INTER_CUBIC)
        mx_r, my_r = rz(mx_r, cv2.INTER_CUBIC), rz(my_r, cv2.INTER_CUBIC)
        w_f, th_r = rz(w_f), rz(th_r)
    vf = val(mx_f, my_f, wf_, hf)
    vr = val(mx_r, my_r, wr_, hr)
    a = cv2.remap(img_f, mx_f, my_f, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    b = cv2.remap(img_r, mx_r, my_r, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    b = np.clip(b.astype(np.float32) * rear_gain(th_r, gain)[..., None], 0, 255)
    # pesos reales: banda de costura * validez de cada lente, y renormalizacion
    waf = w_f * vf
    war = (1.0 - w_f) * vr
    tot = waf + war
    fal = tot < 1e-4                       # sin datos en ninguna: cae en la que si tenga
    waf = np.where(fal & (vf > 0), 1.0, waf)
    war = np.where(fal & (vf <= 0), 1.0, war)
    tot = np.where(tot < 1e-4, 1.0, tot)
    out = (a.astype(np.float32) * waf[..., None] + b * war[..., None]) / tot[..., None]
    if suavizar > 0:                       # continuidad y limpieza del ruido en la transicion
        medio = 1.0 - np.abs(2.0 * (waf / tot) - 1.0)     # 1 justo en el medio de la costura
        k = (suavizar * medio)[..., None]
        # radio proporcional a la fuerza: con el blur 3x3 no se nota nada porque el reencuadre
        # ya sale suave; el ruido de la costura pide un radio de varios pixeles
        sig = (0.8 + 3.2 * suavizar) * ss
        out = out * (1.0 - k) + cv2.GaussianBlur(out, (0, 0), sig) * k
    if ss != 1:
        out = cv2.resize(np.clip(out, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_AREA)
    return np.clip(out, 0, 255).astype(np.uint8)


# ----------------------------------------------------------------------------- plan
def catmull(keys, idx):
    """Spline Catmull-Rom (C1: velocidad continua) sobre la columna idx de (frame, ...)."""
    t = np.array([k[0] for k in keys], float)
    v = np.array([k[idx] for k in keys], float)

    def f(x):
        i = int(np.clip(np.searchsorted(t, x) - 1, 0, len(t) - 2))
        u = (x - t[i]) / (t[i + 1] - t[i])
        p0 = v[i - 1] if i > 0 else 2 * v[i] - v[i + 1]
        p1, p2 = v[i], v[i + 1]
        p3 = v[i + 2] if i + 2 < len(v) else 2 * v[i + 1] - v[i]
        return 0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u ** 2
                      + (-p0 + 3 * p1 - 3 * p2 + p3) * u ** 3)
    return f


def _smooth1d(v, sigma):
    if sigma <= 0:
        return v
    r = max(1, int(3 * sigma))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()
    return np.convolve(np.pad(v, r, mode='edge'), k, mode='same')[r:-r]


def plan_frames(keys, f0, f1, sigma=1.6):
    """(frame, az, el, fov) por frame fuente, interpolado con Catmull-Rom + suavizado.

    Nunca interpolar con smoothstep por tramos: deja la velocidad en cero en cada keyframe y si
    el tramo siguiente es rapido la camara arranca de golpe (se ve como un tiron).
    """
    fa, fe, fv = catmull(keys, 1), catmull(keys, 2), catmull(keys, 3)
    fs = np.arange(f0, f1 + 1, dtype=float)
    az = _smooth1d(np.array([fa(f) for f in fs]), sigma)
    el = _smooth1d(np.array([fe(f) for f in fs]), sigma)
    fov = _smooth1d(np.array([fv(f) for f in fs]), sigma)
    return [(int(f), float(a), float(e), float(np.clip(v, 15.0, 130.0)))
            for f, a, e, v in zip(fs, az, el, fov)]


def plan_velocity(items):
    """Velocidad angular del encuadre en grados por frame fuente (para cazar tirones)."""
    out, prev = [], None
    for f, az, el, fv in items:
        d = dir_from_azel(az, el)
        out.append((f, 0.0 if prev is None else float(np.degrees(np.arccos(np.clip(np.dot(d, prev), -1, 1))))))
        prev = d
    return out
