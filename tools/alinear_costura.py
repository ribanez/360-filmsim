"""Genera la pagina interactiva para ALINEAR la costura de las dos lentes.

Extrae el fotograma de cada lente (frontal y trasera) de los frames elegidos, los embebe como
data-URI y escribe un HTML autocontenido con el cosido implementado en JS. Asi se puede girar /
mover / escalar la trasera alrededor de su eje y ver en vivo si las lineas del techo se continuan,
con modos mezcla / frontal / trasera / diferencia / bordes, control del ancho y la forma de la
interpolacion de la costura y un suavizado para el ruido de esa zona.

Los parametros que queden en el panel "parametros" entran tal cual en lens.py / el guion.

    python tools/alinear_costura.py
    python tools/alinear_costura.py --frames 340 344 356 --salida /tmp/costura.html
"""
import argparse
import base64
import json
import os
import sys

import cv2
import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
import lens as L
import render as R

FRONT = os.environ.get('FRONTAL', '')     # se sobreescriben con --frontal / --trasera / --guion
REAR = os.environ.get('TRASERA', '')
GUION = os.path.join(RAIZ, 'guiones/avion_papel.yaml')
ESC_EMB = 0.75            # las imagenes que se embeben van a 3/4 de resolucion


def data_uri(img, q=72):
    if ESC_EMB != 1.0:
        img = cv2.resize(img, (int(round(img.shape[1] * ESC_EMB)), int(round(img.shape[0] * ESC_EMB))),
                         interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, q])
    if not ok:
        raise SystemExit('no pude codificar el jpeg')
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.tobytes()).decode()


def recorte_lupa(az, el, fv, W, H, band, lentes=None):
    """(x0, y0, lado) del recorte cuadrado donde la banda de costura cae dentro del cuadro.

    Usa las MISMAS correcciones de lente que el guion: si se mueve la trasera (dx/dy/giro/esc), la
    costura se corre en el cuadro y un recorte calculado sin las correcciones queda fuera.
    """
    lf, lr = lentes or (L.LENS_FRONT, L.LENS_REAR)
    w, h = W // 5, H // 5
    d = L._rays(w, h, fv, az, el, 0.0)
    mx_f, my_f, _ = L._mapa_lente(d, lf, False)
    mx_r, my_r, _ = L._mapa_lente(d, lr, True)
    th = np.degrees(np.arccos(np.clip(d[..., 2], -1, 1)))
    vf = (mx_f >= 0) & (mx_f < 1568) & (my_f >= 0) & (my_f < 1504)
    vr = (mx_r >= 0) & (mx_r < 1568) & (my_r >= 0) & (my_r < 1504)
    ys, xs = np.nonzero(vf & vr & (th > band[0] - 8) & (th < band[1] + 8))
    if len(xs) < 40:
        lado = int(W * 0.7)
        return (int((W - lado) / 2), int(H * 0.05), lado)
    esc = W / w
    lado = min(int(min(W, H) * 0.6), 640)          # ventana cuadrada; el usuario la puede arrastrar
    cx, cy = int(esc * (xs.min() + xs.max()) / 2), int(esc * (ys.min() + ys.max()) / 2)
    x0 = max(0, min(W - lado, cx - lado // 2))
    y0 = max(0, min(H - lado, cy - lado // 2))
    return (x0, y0, lado)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--guion', default=GUION, help='guion del que salen ventana y `entrada`')
    ap.add_argument('--frontal', help='clip de la lente frontal (si no, el `entrada` del guion)')
    ap.add_argument('--trasera', help='clip de la lente trasera (si no, el `entrada` del guion)')
    ap.add_argument('--frames', type=int, nargs='+', default=[338, 340, 342, 344, 346, 348])
    ap.add_argument('--salida', default=os.path.join(AQUI, 'alinear_costura.html'))
    ap.add_argument('--q', type=int, default=72, help='calidad jpeg de las imagenes embebidas')
    ap.add_argument('--esc', type=float, default=1.0, help='escala radial inicial de la trasera')
    ap.add_argument('--giro', type=float, default=0.0, help='giro inicial de la trasera (grados)')
    ap.add_argument('--dx', type=float, default=0.0, help='desplazamiento x inicial (px de la lente)')
    ap.add_argument('--dy', type=float, default=0.0, help='desplazamiento y inicial (px de la lente)')
    ap.add_argument('--banda', type=float, default=10.0, help='ancho inicial de la banda (grados)')
    ap.add_argument('--centro', type=float, default=90.0, help='centro inicial de la banda (grados)')
    ap.add_argument('--forma', default='suave',
                    help='perfil inicial del fundido: suave | lineal | suave2 | cos')
    ap.add_argument('--suavizado', type=float, default=0.0, help='suavizado inicial (0..1)')
    ap.add_argument('--nivel', type=float, default=1.13, help='ganancia inicial de la trasera')
    a = ap.parse_args()

    g = R.load_guion(a.guion)
    entrada = g.get('entrada') or {}
    front = a.frontal or FRONT or entrada.get('frontal', '')
    rear = a.trasera or REAR or entrada.get('trasera', '')
    if not front:
        raise SystemExit('falta el clip frontal: --frontal o `entrada.frontal` del guion')
    if not rear:
        raise SystemExit('falta el clip trasero: --trasera o `entrada.trasera` del guion')
    for _n, _r in (('frontal', front), ('trasera', rear)):
        if not os.path.isfile(_r):
            raise SystemExit('no encuentro el clip %s: %r' % (_n, _r))
    keys, f0, f1, W, H = R.plan_del_guion(g)
    plan = {x[0]: x for x in L.plan_frames(keys, f0, f1, sigma=float(g.get('suavizado', 1.6)))}
    lf, lr = dict(L.LENS_FRONT), dict(L.LENS_REAR)
    lf.update(giro=0.0, esc=1.0, dx=0.0, dy=0.0)
    lr.update(giro=a.giro, esc=a.esc, dx=a.dx, dy=a.dy)
    frames = []
    for src in a.frames:
        if src not in plan:
            raise SystemExit('el frame %d no esta en la ventana %d..%d' % (src, f0, f1))
        _, az, el, fv = plan[src]
        ifr = next(L.read_frames(front, src, src))
        ire = next(L.read_frames(rear, src, src))
        x0, y0, lado = recorte_lupa(az, el, fv, W, H, L.BAND, (lf, lr))
        frames.append(dict(src=src, az=round(az, 3), el=round(el, 3), fovh=round(fv, 4),
                           frontal=data_uri(ifr, a.q), trasera=data_uri(ire, a.q),
                           lupa=[int(x0), int(y0), int(lado)]))
        print('  frame %d: az %.1f el %.1f fov_h %.1f -> lupa %dx%d en (%d,%d)' % (
            src, az, el, fv, lado, lado, x0, y0))

    datos = dict(W=W, H=H, lf=dict(L.LENS_FRONT), lr=dict(L.LENS_REAR), banda=list(L.BAND),
                 escEmb=ESC_EMB, rejilla=[432, 540], lupaPx=640, frames=frames,
                 inic=dict(giro=a.giro, esc=a.esc, dx=a.dx, dy=a.dy, banda=a.banda,
                           centro=a.centro, forma=a.forma, dn=100 * a.suavizado,
                           gain=a.nivel))
    html = PLANTILLA.replace('__DATOS__', json.dumps(datos))
    with open(a.salida, 'w') as fh:
        fh.write(html)
    print('%s  (%.1f MB)' % (a.salida, os.path.getsize(a.salida) / 1e6))


PLANTILLA = r'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>alinear la costura de las dos lentes</title>
<style>
 :root{--bg:#14161a;--cg:#1e2126;--bd:#33383f;--fg:#e8e9ea;--mut:#969da6;--ac:#4da3ff}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--fg);font:13px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
 .wrap{display:flex;gap:16px;padding:16px;align-items:flex-start;flex-wrap:wrap}
 .col{display:flex;flex-direction:column;gap:8px}
 canvas{background:#000;border:1px solid var(--bd);border-radius:6px;display:block}
 #gen{cursor:crosshair}
 .ttl{font-size:11px;color:var(--mut);letter-spacing:.04em}
 .panel{background:var(--cg);border:1px solid var(--bd);border-radius:9px;padding:13px;width:262px}
 .panel h3{margin:0 0 9px;font-size:10.5px;letter-spacing:.09em;text-transform:uppercase;color:var(--mut)}
 .row{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:8px 0 2px}
 .row label{color:var(--mut);font-size:12px}
 .v{font-variant-numeric:tabular-nums;font-weight:600;font-size:12px}
 input[type=range]{width:100%;accent-color:var(--ac);margin:0 0 6px}
 .seg{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:4px}
 .seg button{flex:1 1 40%;padding:5px;font-size:11px;background:#24282e;border:1px solid var(--bd);
   color:var(--mut);border-radius:5px;cursor:pointer}
 .seg button.on{background:var(--ac);border-color:var(--ac);color:#08131f;font-weight:700}
 .val{background:#0f1114;border:1px solid var(--bd);border-radius:6px;padding:8px;
   font:10.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre-wrap;
   word-break:break-word;max-height:170px;overflow:auto;user-select:all}
 .hint{color:var(--mut);font-size:10.5px;line-height:1.5;margin-top:6px}
 .b{display:flex;gap:6px;margin-top:9px}
 .b button{flex:1;padding:7px;background:#24282e;border:1px solid var(--bd);color:var(--fg);
   border-radius:5px;cursor:pointer;font-size:12px}
 .b button:hover{border-color:var(--ac)}
</style></head><body>
<div class="wrap">
  <div class="col">
    <div class="ttl" id="ttlgen">cuadro completo (arrastrá para mover la lupa)</div>
    <canvas id="gen"></canvas>
    <div class="ttl" id="ttllup">lupa 1:1 de la costura</div>
    <canvas id="lup"></canvas>
  </div>
  <div class="col">
    <div class="panel">
      <h3>frame</h3>
      <div class="seg" id="frames"></div>
    </div>
    <div class="panel">
      <h3>lente trasera — alinear</h3>
      <div class="row"><label>giro sobre su eje</label><span class="v" id="v_giro">0.00°</span></div>
      <input type="range" id="giro" min="-10" max="10" step="0.02" value="0">
      <div class="row"><label>escala radial</label><span class="v" id="v_esc">1.0000</span></div>
      <input type="range" id="esc" min="0.86" max="1.08" step="0.0005" value="1">
      <div class="row"><label>mover x</label><span class="v" id="v_dx">0.0 px</span></div>
      <input type="range" id="dx" min="-80" max="80" step="0.5" value="0">
      <div class="row"><label>mover y</label><span class="v" id="v_dy">0.0 px</span></div>
      <input type="range" id="dy" min="-80" max="80" step="0.5" value="0">
      <div class="row"><label>nivel trasera</label><span class="v" id="v_gain">1.130</span></div>
      <input type="range" id="gain" min="0.7" max="1.7" step="0.005" value="1.13">
    </div>
    <div class="panel">
      <h3>interpolación de la costura</h3>
      <div class="row"><label>ancho de banda</label><span class="v" id="v_banda">10.0°</span></div>
      <input type="range" id="banda" min="2" max="40" step="0.5" value="10">
      <div class="row"><label>centro de la banda</label><span class="v" id="v_centro">90.0°</span></div>
      <input type="range" id="centro" min="78" max="102" step="0.25" value="90">
      <div class="row"><label>forma del fundido</label><span class="v" id="v_forma">suave</span></div>
      <div class="seg" id="forma">
        <button data-v="lineal">lineal</button><button data-v="suave" class="on">suave</button>
        <button data-v="suave2">muy suave</button><button data-v="cos">coseno</button>
      </div>
      <div class="row"><label>suavizado del ruido</label><span class="v" id="v_dn">0%</span></div>
      <input type="range" id="dn" min="0" max="100" step="1" value="0">
      <div class="hint">el suavizado actúa solo dentro de la banda y pesa por ella: limpia el ruido
        de la costura sin tocar el resto del cuadro.</div>
    </div>
    <div class="panel">
      <h3>vista</h3>
      <div class="seg" id="modo">
        <button data-v="mezcla" class="on">mezcla</button><button data-v="frontal">frontal</button>
        <button data-v="trasera">trasera</button><button data-v="dif">diferencia</button>
        <button data-v="bordes">bordes (R/T)</button>
      </div>
      <div class="row"><label>amplificar</label><span class="v" id="v_amp">4x</span></div>
      <input type="range" id="amp" min="1" max="16" step="1" value="4">
      <div class="row"><label>grilla</label><span class="v" id="v_paso">apagada</span></div>
      <input type="range" id="paso" min="0" max="80" step="2" value="0">
    </div>
    <div class="panel">
      <h3>parámetros</h3>
      <div class="val" id="out">…</div>
      <div class="b"><button id="copiar">copiar</button><button id="reset">reiniciar</button></div>
      <div class="hint">En <b>bordes</b>: rojo = trasera, verde = frontal. Si están alineadas, las
        dos líneas coinciden (amarillo).</div>
    </div>
  </div>
</div>
<script>
const D = __DATOS__;
const WO = D.W, HO = D.H, LF = D.lf, LR = D.lr, EM = D.escEmb;
const GW = D.rejilla[0], GH = D.rejilla[1], LW = D.lupaPx;
const IMW = Math.round(1568 * EM), IMH = Math.round(1504 * EM);

const est = {giro:0, esc:1, dx:0, dy:0, gain:1.13, banda:10, centro:90, forma:'suave',
             dn:0, modo:'mezcla', amp:4, paso:0};
let cur = 0, imgs = [], cache = [], lupa = [0,0,0], sucio = true;

// valores iniciales (los del generador): se aplican a los sliders al arrancar
function aplicarIniciales(){
  const I = D.inic || {};
  ['giro','esc','dx','dy','banda','centro','dn','gain'].forEach(k=>{
    if (I[k] === undefined) return;
    est[k] = I[k];
    const el = document.getElementById(k);
    if (el) el.value = String(I[k]);
  });
  if (I.forma){
    est.forma = I.forma;
    document.querySelectorAll('#forma button').forEach(b=>{
      const on = b.dataset.v === I.forma;
      b.classList.toggle('on', on);
      if (on) $('#v_forma').textContent = b.textContent;
    });
  }
}

const $ = s => document.querySelector(s);
const cGen = $('#gen'), cLup = $('#lup');
cGen.width = GW; cGen.height = GH; cLup.width = LW; cLup.height = LW;
const xGen = cGen.getContext('2d', {willReadFrequently:true});
const xLup = cLup.getContext('2d', {willReadFrequently:true});

const ss = (a,b,x)=>{let t=Math.max(0,Math.min(1,(x-a)/(b-a))); return t*t*(3-2*t);};
const lin=(a,b,x)=>Math.max(0,Math.min(1,(x-a)/(b-a)));
const ss2=(a,b,x)=>{let t=Math.max(0,Math.min(1,(x-a)/(b-a))); return t*t*t*(t*(t*6-15)+10);};
const cosf=(a,b,x)=>0.5-0.5*Math.cos(Math.PI*Math.max(0,Math.min(1,(x-a)/(b-a))));
function fundido(u){ return est.forma==='lineal'?u : est.forma==='suave2'?ss2(0,1,u)
                          : est.forma==='cos'?cosf(0,1,u) : ss(0,1,u); }
function dirFromAzel(az,el){const a=az*Math.PI/180,e=el*Math.PI/180;
  return [Math.cos(e)*Math.sin(a),Math.sin(e),Math.cos(e)*Math.cos(a)];}
function cruz(a,b){return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];}
function norm(a){const n=Math.hypot(a[0],a[1],a[2])||1;return [a[0]/n,a[1]/n,a[2]/n];}

/* Prepara lo que NO depende de los sliders: para cada pixel del recorte, la direccion de mundo,
   la muestra de la frontal (fija) y los datos polares de la trasera (r y phi sin corregir). */
function preparar(F, Wc, Hc, x0, y0, esc){
  const f = dirFromAzel(F.az, F.el);
  let r = cruz([0,1,0], f);
  if (Math.hypot(r[0],r[1],r[2]) < 1e-6) r = [1,0,0]; else r = norm(r);
  const u = cruz(f, r);
  const fx = (WO/2)/Math.tan(F.fovh*Math.PI/360);
  const N = Wc*Hc;
  const thf=new Float32Array(N), mxf=new Float32Array(N), myf=new Float32Array(N),
        phr=new Float32Array(N), rrb=new Float32Array(N);
  const kF = 1/(Math.PI/180*LF.F/2)*LF.R, kR = 1/(Math.PI/180*LR.F/2)*LR.R;
  for (let j=0;j<Hc;j++){
    const yy = (HO/2 - (y0 + (j+0.5)/esc))/fx;
    for (let i=0;i<Wc;i++){
      const xx = ((x0 + (i+0.5)/esc) - WO/2)/fx;
      const d = norm([xx*r[0]+yy*u[0]+f[0], xx*r[1]+yy*u[1]+f[1], xx*r[2]+yy*u[2]+f[2]]);
      const p = j*Wc+i;
      let th = Math.acos(Math.max(-1,Math.min(1,d[2])));
      let ph = Math.atan2(d[1],d[0]);
      thf[p]=th*180/Math.PI;
      mxf[p]=LF.cx + th*kF*Math.cos(ph); myf[p]=LF.cy - th*kF*Math.sin(ph);
      const ar=-d[0], ay=d[1], az=-d[2];
      let t2 = Math.acos(Math.max(-1,Math.min(1,az)));
      phr[p]=Math.atan2(ay,ar); rrb[p]=t2*kR;
    }
  }
  return {thf,mxf,myf,phr,rrb};
}

function muestra(id, W, H, x, y, out){
  if (x<0||y<0||x>W-1.001||y>H-1.001) return false;
  const x0=x|0, y0=y|0, ax=x-x0, ay=y-y0, i0=(y0*W+x0)*4, i1=i0+4, i2=i0+W*4, i3=i2+4;
  for (let c=0;c<3;c++){
    const v = id[i0+c]*(1-ax)*(1-ay)+id[i1+c]*ax*(1-ay)+id[i2+c]*(1-ax)*ay+id[i3+c]*ax*ay;
    out[c]=v;
  }
  return true;
}

function pintar(ctx, P, Wc, Hc, F){
  const im = imgs[cur], idf = im.f.data, idr = im.r.data;
  const N = Wc*Hc;
  const FR=new Float32Array(N), FG=new Float32Array(N), FB=new Float32Array(N);
  const RR=new Float32Array(N), RG=new Float32Array(N), RB=new Float32Array(N);
  const WE=new Float32Array(N);                        // peso frontal efectivo (0..1)
  const VF=new Uint8Array(N), VR=new Uint8Array(N);     // validez real de cada lente
  const tmp=[0,0,0];
  const giro = est.giro*Math.PI/180, g = est.gain;
  const b0 = est.centro - est.banda/2, b1 = est.centro + est.banda/2;
  for (let p=0;p<N;p++){
    const w0 = 1 - fundido(lin(b0,b1,P.thf[p]));
    const mxf=P.mxf[p], myf=P.myf[p];
    const vf = muestra(idf, IMW, IMH, mxf*EM, myf*EM, tmp);
    FR[p]=tmp[0]; FG[p]=tmp[1]; FB[p]=tmp[2]; VF[p]=vf?1:0;
    const ph = P.phr[p]+giro, rr = P.rrb[p]*est.esc;
    const mxr = LR.cx + rr*Math.cos(ph) + est.dx, myr = LR.cy - rr*Math.sin(ph) + est.dy;
    const vr = muestra(idr, IMW, IMH, mxr*EM, myr*EM, tmp);
    RR[p]=tmp[0]*g; RG[p]=tmp[1]*g; RB[p]=tmp[2]*g; VR[p]=vr?1:0;
    let waf = w0*(vf?1:0), war = (1-w0)*(vr?1:0), tot = waf+war;
    if (tot < 1e-4){ if (vf) {waf=1;} else {war=1;} tot=1; }
    WE[p] = waf/tot;
  }
  const o = ctx.createImageData(Wc,Hc), od = o.data;
  const dn = est.dn/100, amp = est.amp;
  if (est.modo==='bordes'){
    const gf=new Float32Array(N), gr=new Float32Array(N);
    const ea=new Float32Array(N), eb=new Float32Array(N);
    for (let p=0;p<N;p++){ gf[p]=(FR[p]*.299+FG[p]*.587+FB[p]*.114);
                           gr[p]=(RR[p]*.299+RG[p]*.587+RB[p]*.114); }
    for (let j=1;j<Hc-1;j++) for (let i=1;i<Wc-1;i++){
      const p=j*Wc+i;
      // solo dibujo donde las DOS lentes tienen datos reales: asi no aparece el circulo de
      // imagen (el borde de validez) como si fuera una linea del techo
      if (!(VF[p]&&VF[p+1]&&VF[p-1]&&VF[p+Wc]&&VF[p-Wc]&&
            VR[p]&&VR[p+1]&&VR[p-1]&&VR[p+Wc]&&VR[p-Wc])) continue;
      const gxa=gf[p+1]-gf[p-1], gya=gf[p+Wc]-gf[p-Wc];
      const gxb=gr[p+1]-gr[p-1], gyb=gr[p+Wc]-gr[p-Wc];
      ea[p]=Math.hypot(gxa,gya); eb[p]=Math.hypot(gxb,gyb);
    }
    // escala automatica: el percentil 99 de los bordes va a 255 (el material es oscuro y con una
    // escala fija la vista queda casi negra). El slider "amplificar" multiplica sobre eso.
    const mm=[];
    for (let p=0;p<N;p+=7){ if (ea[p]>0) mm.push(ea[p]); if (eb[p]>0) mm.push(eb[p]); }
    mm.sort((x,y)=>x-y);
    const p99 = mm.length ? Math.max(0.5, mm[Math.floor(mm.length*0.99)]) : 1;
    const k = 255/p99 * (amp/4);
    for (let p=0;p<N;p++){
      od[p*4]=Math.min(255, eb[p]*k); od[p*4+1]=Math.min(255, ea[p]*k);
      od[p*4+2]=0; od[p*4+3]=255;
    }
    // Marcar DONDE pasa la costura: fuera de la banda se usa una sola lente, asi que un desfase
    // lejos de ahi no se ve en el video. Lo que importa es el desfase JUSTO en la banda.
    const b0 = est.centro - est.banda/2, b1 = est.centro + est.banda/2;
    for (let p=0;p<N;p++){
      const t = P.thf[p];
      if (t >= b0 && t <= b1){
        od[p*4] = od[p*4]*0.5; od[p*4+1] = od[p*4+1]*0.5;
        od[p*4+2] = Math.max(od[p*4+2], 150);
      }
    }
  } else {
    for (let p=0;p<N;p++){
      let r,g_,b;
      if (est.modo==='frontal'){ r=FR[p]; g_=FG[p]; b=FB[p]; }
      else if (est.modo==='trasera'){ r=RR[p]; g_=RG[p]; b=RB[p]; }
      else if (est.modo==='dif'){
        if (!(VF[p]&&VR[p])) { r=g_=b=40; }
        else {
          const v = (Math.abs(FR[p]-RR[p])+Math.abs(FG[p]-RG[p])+Math.abs(FB[p]-RB[p]))/3*amp;
          r=g_=b=Math.min(255,v);
        }
      } else { const w=WE[p]; r=FR[p]*w+RR[p]*(1-w); g_=FG[p]*w+RG[p]*(1-w); b=FB[p]*w+RB[p]*(1-w); }
      od[p*4]=r; od[p*4+1]=g_; od[p*4+2]=b; od[p*4+3]=255;
    }
    if (dn > 0){                                       // suavizado local ponderado por la banda
      const cR=new Float32Array(N), cG=new Float32Array(N), cB=new Float32Array(N);
      for (let j=1;j<Hc-1;j++) for (let i=1;i<Wc-1;i++){
        const p=j*Wc+i; let sr=0,sg=0,sb=0;
        for (let dj=-2;dj<=2;dj++) for (let di=-2;di<=2;di++){
          const q=p+Math.max(-j,Math.min(Hc-1-j,dj))*Wc+Math.max(-i,Math.min(Wc-1-i,di));
          sr+=od[q*4]; sg+=od[q*4+1]; sb+=od[q*4+2];
        }
        cR[p]=sr/25; cG[p]=sg/25; cB[p]=sb/25;
      }
      for (let p=0;p<N;p++){
        const bw = 1-Math.abs(2*WE[p]-1);              // 1 justo en el medio de la costura
        const k = dn*bw;
        if (k>0){ od[p*4]=od[p*4]*(1-k)+cR[p]*k; od[p*4+1]=od[p*4+1]*(1-k)+cG[p]*k;
                  od[p*4+2]=od[p*4+2]*(1-k)+cB[p]*k; }
      }
    }
  }
  if (est.paso>0){                                     // grilla: delata lineas torcidas
    for (let p=0;p<N;p++){
      const i=p%Wc, j=(p/Wc)|0;
      if (i%est.paso===0 || j%est.paso===0){ od[p*4]=255; od[p*4+1]=60; od[p*4+2]=60; }
    }
  }
  ctx.putImageData(o,0,0);
}

function render(){
  const P = cache[cur];
  pintar(xGen, P.gen, GW, GH, D.frames[cur]);
  pintar(xLup, P.lup, LW, LW, D.frames[cur]);
  const F = D.frames[cur];
  $('#out').textContent = JSON.stringify({
    frame: F.src,
    lente_trasera: {giro_deg:+est.giro.toFixed(2), escala:+est.esc.toFixed(4),
                    dx_px:+est.dx.toFixed(2), dy_px:+est.dy.toFixed(2)},
    nivel_trasera: +est.gain.toFixed(3),
    costura: {ancho_deg:+est.banda.toFixed(1), centro_deg:+est.centro.toFixed(2),
              forma: est.forma, suavizado:+est.dn.toFixed(0)}
  }, null, 1);
  sucio = false;
}

function pedir(){
  if (sucio) return;                   // ya hay un render agendado
  sucio = true;
  const f = ()=>{ if (sucio) render(); };
  // setTimeout y no solo requestAnimationFrame: en una pestaña de fondo rAF no dispara
  requestAnimationFrame(f);
  setTimeout(f, 40);
}

function conectar(){
  const pares = [['giro','v_giro',v=>v.toFixed(2)+'°'],['esc','v_esc',v=>v.toFixed(4)],
                 ['dx','v_dx',v=>v.toFixed(1)+' px'],['dy','v_dy',v=>v.toFixed(1)+' px'],
                 ['gain','v_gain',v=>v.toFixed(3)],['banda','v_banda',v=>v.toFixed(1)+'°'],
                 ['centro','v_centro',v=>v.toFixed(2)+'°'],['dn','v_dn',v=>v.toFixed(0)+'%'],
                 ['amp','v_amp',v=>v.toFixed(0)+'x'],
                 ['paso','v_paso',v=>v==0?'apagada':v+' px']];
  pares.forEach(([id,vid,fmt])=>{
    const el = document.getElementById(id);
    el.addEventListener('input', ()=>{ est[id]=parseFloat(el.value);
      document.getElementById(vid).textContent=fmt(est[id]); pedir(); });
    document.getElementById(vid).textContent=fmt(est[id]);
  });
  document.querySelectorAll('#forma button').forEach(b=>b.addEventListener('click',()=>{
    document.querySelectorAll('#forma button').forEach(x=>x.classList.remove('on'));
    b.classList.add('on'); est.forma=b.dataset.v; $('#v_forma').textContent=b.textContent; pedir(); }));
  document.querySelectorAll('#modo button').forEach(b=>b.addEventListener('click',()=>{
    document.querySelectorAll('#modo button').forEach(x=>x.classList.remove('on'));
    b.classList.add('on'); est.modo=b.dataset.v; pedir(); }));
  $('#reset').addEventListener('click',()=>{
    ['giro','esc','dx','dy'].forEach(id=>{ est[id]=(id==='esc')?1:0;
      const el=document.getElementById(id); el.value=est[id]; el.dispatchEvent(new Event('input')); });
    $('#gain').value=1.13; est.gain=1.13; $('#v_gain').textContent='1.130';
    $('#banda').value=10; est.banda=10; $('#v_banda').textContent='10.0°';
    $('#centro').value=90; est.centro=90; $('#v_centro').textContent='90.00°';
    $('#dn').value=0; est.dn=0; $('#v_dn').textContent='0%'; pedir(); });
  $('#copiar').addEventListener('click',()=>{
    const t = $('#out').textContent;
    const r = document.createRange(); r.selectNodeContents($('#out'));
    const s = getSelection(); s.removeAllRanges(); s.addRange(r);
    try { navigator.clipboard.writeText(t); } catch(e){} });
  // arrastrar sobre el cuadro completo para mover la lupa
  let arr=false;
  cGen.addEventListener('mousedown',e=>{ arr=true; moverLupa(e); });
  window.addEventListener('mouseup',()=>arr=false);
  cGen.addEventListener('mousemove',e=>{ if(arr) moverLupa(e); });
  function moverLupa(e){
    const r = cGen.getBoundingClientRect();
    const ex = (e.clientX-r.left)/r.width*WO - lupa[2]/2;
    const ey = (e.clientY-r.top)/r.height*HO - lupa[2]/2;
    const nx = Math.max(0, Math.min(WO-lupa[2], ex)), ny = Math.max(0, Math.min(HO-lupa[2], ey));
    if (Math.abs(nx-lupa[0])<2 && Math.abs(ny-lupa[1])<2) return;
    lupa[0]=nx; lupa[1]=ny;
    cache[cur].lup = preparar(D.frames[cur], LW, LW, nx, ny, LW/lupa[2]);
    $('#ttllup').textContent = 'lupa 1:1 de la costura  ('+Math.round(nx)+','+Math.round(ny)+')';
    render();
  }
}

function arrancar(){
  aplicarIniciales();
  const cont = $('#frames');
  D.frames.forEach((F,k)=>{
    const b = document.createElement('button');
    b.textContent = 'f'+F.src;
    if (k===0) b.classList.add('on');
    b.addEventListener('click',()=>{
      cur=k; lupa = F.lupa.slice();
      cache[cur] = {gen: preparar(F, GW, GH, 0, 0, GW/WO),
                    lup: preparar(F, LW, LW, lupa[0], lupa[1], LW/lupa[2])};
      document.querySelectorAll('#frames button').forEach(x=>x.classList.remove('on'));
      b.classList.add('on');
      $('#ttlgen').textContent = 'cuadro completo '+WO+'x'+HO+'  (arrastrá para mover la lupa)';
      $('#ttllup').textContent = 'lupa 1:1 de la costura  ('+Math.round(lupa[0])+','+Math.round(lupa[1])+')';
      render();
    });
    cont.appendChild(b);
  });
  conectar();
  const carga = D.frames.map((F,k)=>new Promise(res=>{
    const a = new Image(), b = new Image(); let n=0;
    const fin = ()=>{ if(++n<2) return;
      const cf=document.createElement('canvas'), cr=document.createElement('canvas');
      cf.width=a.width; cf.height=a.height; cr.width=b.width; cr.height=b.height;
      cf.getContext('2d').drawImage(a,0,0); cr.getContext('2d').drawImage(b,0,0);
      imgs[k] = {f: cf.getContext('2d').getImageData(0,0,a.width,a.height),
                 r: cr.getContext('2d').getImageData(0,0,b.width,b.height)};
      res(); };
    a.onload=fin; b.onload=fin; a.onerror=res; b.onerror=res;
    a.src=F.frontal; b.src=F.trasera;
  }));
  Promise.all(carga).then(()=>{
    const F = D.frames[0]; lupa = F.lupa.slice();
    cache[0] = {gen: preparar(F, GW, GH, 0, 0, GW/WO),
                lup: preparar(F, LW, LW, lupa[0], lupa[1], LW/lupa[2])};
    $('#ttlgen').textContent = 'cuadro completo '+WO+'x'+HO+'  (arrastrá para mover la lupa)';
    $('#ttllup').textContent = 'lupa 1:1 de la costura  ('+Math.round(lupa[0])+','+Math.round(lupa[1])+')';
    render();
  });
}
arrancar();
</script></body></html>
'''

if __name__ == '__main__':
    main()
