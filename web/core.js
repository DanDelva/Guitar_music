/* GH3Live core: análisis musical, generación de charts, formatos de Guitar Hero y ZIP.
   Sin dependencias; funciona en el navegador (hilo principal o Worker) y en Node. */
(function (root) {
'use strict';
const SR = 22050, RES = 192, DIFFS = ['Easy', 'Medium', 'Hard', 'Expert'];
const DIFF_ES = { Easy: 'Fácil', Medium: 'Medio', Hard: 'Difícil', Expert: 'Experto' };
const ON_HOP = 128, ON_N = 512, HOP = 256, N = 1024, CH_HOP = 1024, CH_N = 4096;
const ONSET_LATENCY = -0.005;  // calibrado con pruebas (ver test.js)

/* ---------- utilidades numéricas ---------- */
const sleep = () => new Promise(r => setTimeout(r, 0));
function median(a) { if (!a.length) return NaN; const s = Float64Array.from(a).sort(); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; }
function percentile(a, p) { const s = Float64Array.from(a).sort(); if (!s.length) return 0; const i = (s.length - 1) * p / 100, lo = Math.floor(i), hi = Math.ceil(i); return s[lo] + (s[hi] - s[lo]) * (i - lo); }
function mean(a, s = 0, e = a.length) { let t = 0; for (let i = s; i < e; i++) t += a[i]; return e > s ? t / (e - s) : 0; }
function std(a) { const m = mean(a); let t = 0; for (const v of a) t += (v - m) ** 2; return Math.sqrt(t / Math.max(1, a.length)); }
function polyfit1(y) { const n = y.length; let sx = 0, sy = 0, sxx = 0, sxy = 0; for (let i = 0; i < n; i++) { sx += i; sy += y[i]; sxx += i * i; sxy += i * y[i]; } const sl = (n * sxy - sx * sy) / (n * sxx - sx * sx); return [sl, (sy - sl * sx) / n]; }
function rank01(x) { const n = x.length; if (n <= 1) return x.map(() => 0.5); const idx = [...x.keys()].sort((a, b) => x[a] - x[b]); const r = new Array(n); let i = 0; while (i < n) { let j = i; while (j + 1 < n && x[idx[j + 1]] === x[idx[i]]) j++; const v = (i + j) / 2 / (n - 1); for (let k = i; k <= j; k++) r[idx[k]] = v; i = j + 1; } return r; }
function parabolic(e, i) { if (i > 0 && i < e.length - 1) { const a = e[i - 1], b = e[i], c = e[i + 1], d = a - 2 * b + c; if (d !== 0) return i + 0.5 * (a - c) / d; } return i; }
function searchsorted(arr, v, right) { let lo = 0, hi = arr.length; while (lo < hi) { const m = (lo + hi) >> 1; if (right ? arr[m] <= v : arr[m] < v) lo = m + 1; else hi = m; } return lo; }
function nearest(sorted, t) { const j = Math.min(Math.max(searchsorted(sorted, t), 1), sorted.length - 1); return Math.abs(sorted[j - 1] - t) < Math.abs(sorted[j] - t) ? sorted[j - 1] : sorted[j]; }

/* FFT complejo radix-2 in situ */
const fftCache = {};
function fftTables(n) { if (fftCache[n]) return fftCache[n]; const rev = new Uint32Array(n), b = Math.log2(n); for (let i = 0; i < n; i++) { let r = 0; for (let k = 0; k < b; k++) r |= ((i >> k) & 1) << (b - 1 - k); rev[i] = r; } const cos = new Float64Array(n / 2), sin = new Float64Array(n / 2); for (let i = 0; i < n / 2; i++) { cos[i] = Math.cos(2 * Math.PI * i / n); sin[i] = -Math.sin(2 * Math.PI * i / n); } return (fftCache[n] = { rev, cos, sin }); }
function fft(re, im) { const n = re.length, { rev, cos, sin } = fftTables(n); for (let i = 0; i < n; i++) { const j = rev[i]; if (j > i) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; } } for (let size = 2; size <= n; size <<= 1) { const half = size >> 1, step = n / size; for (let i = 0; i < n; i += size) for (let j = 0, k = 0; j < half; j++, k += step) { const a = i + j, b = a + half, tr = re[b] * cos[k] - im[b] * sin[k], ti = re[b] * sin[k] + im[b] * cos[k]; re[b] = re[a] - tr; im[b] = im[a] - ti; re[a] += tr; im[a] += ti; } } }
const hannCache = {};
function hann(n) { return hannCache[n] || (hannCache[n] = Float64Array.from({ length: n }, (_, i) => 0.5 - 0.5 * Math.cos(2 * Math.PI * i / n))); }
/* Recorre frames centrados (como librosa center=True) y llama fn(f, mag) */
async function stftEach(y, n, hop, fn, progress, p0, p1) {
  const frames = 1 + Math.floor(y.length / hop), w = hann(n), re = new Float64Array(n), im = new Float64Array(n), mag = new Float64Array(n / 2 + 1);
  for (let f = 0; f < frames; f++) {
    const s = f * hop - n / 2;
    for (let i = 0; i < n; i++) { const k = s + i; re[i] = (k >= 0 && k < y.length ? y[k] : 0) * w[i]; im[i] = 0; }
    fft(re, im);
    for (let k = 0; k <= n / 2; k++) mag[k] = Math.hypot(re[k], im[k]);
    fn(f, mag);
    if ((f & 2047) === 2047) { if (progress) progress(p0 + (p1 - p0) * f / frames); await sleep(); }
  }
  return frames;
}

/* ---------- mapa de tempo (ticks <-> segundos) ---------- */
class TempoMap {
  constructor(tempos, ts, res = RES) {
    const d = new Map(); for (const [t, b] of tempos) d.set(Math.round(t), Math.round(b)); if (!d.has(0)) d.set(0, 120000);
    this.res = res; this.events = [...d.entries()].sort((a, b) => a[0] - b[0]);
    const tsm = new Map(); for (const x of (ts && ts.length ? ts : [[0, 4, 2]])) tsm.set(x[0], [x[1], x[2] ?? 2]); if (!tsm.has(0)) tsm.set(0, [4, 2]);
    this.timeSigs = [...tsm.entries()].sort((a, b) => a[0] - b[0]).map(([t, [n, e]]) => [t, n, e]);
    this.ticks = this.events.map(e => e[0]); this.spt = this.events.map(e => 60000 / (e[1] * res)); this.cum = [0];
    for (let i = 1; i < this.events.length; i++) this.cum.push(this.cum[i - 1] + (this.ticks[i] - this.ticks[i - 1]) * this.spt[i - 1]);
  }
  timeAt(tick) { const i = Math.max(0, searchsorted(this.ticks, tick, true) - 1); return this.cum[i] + (tick - this.ticks[i]) * this.spt[i]; }
  tickAtF(sec) { const i = Math.max(0, searchsorted(this.cum, sec, true) - 1); return this.ticks[i] + (sec - this.cum[i]) / this.spt[i]; }
  tickAt(sec) { return Math.round(this.tickAtF(sec)); }
  bpmAt(tick) { const i = Math.max(0, searchsorted(this.ticks, tick, true) - 1); return this.events[i][1] / 1000; }
  mainBpm() { if (this.events.length === 1) return this.events[0][1] / 1000; const v = new Map(); for (let i = 1; i < this.events.length; i++) { const l = (i + 1 < this.events.length ? this.ticks[i + 1] : this.ticks[i] + this.res * 4) - this.ticks[i]; v.set(this.events[i][1], (v.get(this.events[i][1]) || 0) + l); } let best = 0, bv = -1; for (const [k, l] of v) if (l > bv) { bv = l; best = k; } return best / 1000; }
  toJSON() { return { res: this.res, tempos: this.events, ts: this.timeSigs }; }
  static from(o) { return new TempoMap(o.tempos, o.ts, o.res); }
}
const mbpm = p => Math.min(900000, Math.max(20000, Math.round(60000 / p)));
function buildTempoMap(beats, meter = 4, firstDb = 0, res = RES, tol = 0.03, group = 4) {
  if (beats.length < 3) throw new Error('Se necesitan al menos 3 beats.');
  const [slope, inter] = polyfit1(beats);
  let maxr = 0; beats.forEach((b, i) => { maxr = Math.max(maxr, Math.abs(b - (inter + slope * i))); });
  const constant = slope > 0 && maxr < tol;
  const times = constant ? beats.map((_, i) => inter + slope * i) : beats.slice();
  const d = []; for (let i = 1; i < Math.min(beats.length, 9); i++) d.push(beats[i] - beats[i - 1]);
  const iv0 = constant ? slope : median(d);
  let nPre, g; const t0 = times[0];
  if (t0 <= 0.004) { nPre = 0; g = [0, ...times.slice(1)]; }
  else {
    nPre = Math.floor(t0 / iv0 + 1e-9) + 1;
    if (t0 - (nPre - 1) * iv0 < 0.5 * iv0) nPre -= 1;
    if (nPre >= 1) { const pre = []; for (let k = nPre - 1; k >= 1; k--) pre.push(t0 - iv0 * k); g = [0, ...pre, ...times]; }
    else g = [0, ...times.slice(1)];
  }
  g.push(g[g.length - 1] + (g[g.length - 1] - g[g.length - 2]));
  const K = g.length - 1, tempos = [[0, mbpm(Math.max(g[1], 1e-3))]];
  for (let k = 1; k < K;) { const m = Math.min(group, K - k); tempos.push([k * res, mbpm(constant ? slope : (g[k + m] - g[k]) / m)]); k += m; }
  const clean = []; for (const t of tempos) if (!clean.length || clean[clean.length - 1][1] !== t[1]) clean.push(t);
  const lead = ((firstDb + nPre) % meter + meter) % meter;
  const ts = [[0, lead > 0 ? lead : meter, 2]]; if (lead > 0) ts.push([lead * res, meter, 2]);
  return { tm: new TempoMap(clean, ts, res), nPre, constant };
}

/* ---------- análisis ---------- */
function peakPick(x, preMax, postMax, preAvg, postAvg, delta, wait) {
  const out = []; let last = -Infinity; const n = x.length, cs = new Float64Array(n + 1);
  for (let i = 0; i < n; i++) cs[i + 1] = cs[i] + x[i];
  for (let i = 0; i < n; i++) {
    let ok = true; for (let j = Math.max(0, i - preMax); j <= Math.min(n - 1, i + postMax); j++) if (x[j] > x[i]) { ok = false; break; }
    if (!ok) continue;
    const a = Math.max(0, i - preAvg), b = Math.min(n, i + postAvg + 1);
    if (x[i] < (cs[b] - cs[a]) / (b - a) + delta) continue;
    if (i - last > wait) { out.push(i); last = i; }
  }
  return out;
}
function globalTempo(env, fps) {
  const m = mean(env), n = 1 << Math.ceil(Math.log2(2 * env.length)), re = new Float64Array(n), im = new Float64Array(n);
  for (let i = 0; i < env.length; i++) re[i] = env[i] - m;
  fft(re, im); for (let i = 0; i < n; i++) { re[i] = re[i] * re[i] + im[i] * im[i]; im[i] = 0; }
  fft(re, im); // autocorrelación (real simétrica: la FFT directa sirve como inversa sin escalar)
  const ac = re; let best = -Infinity, bl = 0;
  for (let lag = Math.floor(fps * 60 / 240); lag <= Math.ceil(fps * 60 / 40); lag++) {
    const bpm = 60 * fps / lag, prior = Math.exp(-0.5 * (Math.log2(bpm / 120) / 0.9) ** 2), s = ac[lag] * prior;
    if (s > best) { best = s; bl = lag; }
  }
  return 60 * fps / parabolic(ac, bl);
}
function trackBeats(env, fps, bpm, tight = 100) {
  const p = 60 * fps / bpm, sd = std(env) || 1, n = env.length, w = Math.round(p), win = [];
  for (let t = -w; t <= w; t++) win.push(Math.exp(-0.5 * (t * 32 / p) ** 2));
  const local = new Float64Array(n);
  for (let i = 0; i < n; i++) { let s = 0; for (let t = -w; t <= w; t++) { const k = i + t; if (k >= 0 && k < n) s += win[t + w] * env[k] / sd; } local[i] = s; }
  const cum = new Float64Array(n), back = new Int32Array(n).fill(-1);
  const lo = Math.round(2 * p), hi = Math.round(p / 2);
  for (let i = 0; i < n; i++) {
    let best = -Infinity, bj = -1;
    for (let j = i - lo; j <= i - hi; j++) { if (j < 0) continue; const s = cum[j] - tight * Math.log((i - j) / p) ** 2; if (s > best) { best = s; bj = j; } }
    cum[i] = local[i] + (bj >= 0 ? Math.max(0, best) : 0); back[i] = best > 0 ? bj : -1;
  }
  let end = n - 1, bv = -Infinity; for (let i = Math.max(0, n - lo); i < n; i++) if (cum[i] > bv) { bv = cum[i]; end = i; }
  const beats = []; for (let i = end; i >= 0; i = back[i]) beats.push(i); beats.reverse();
  const med = median(beats.map(b => local[b]));
  let a = 0, b = beats.length; while (a < b && local[beats[a]] < 0.35 * med) a++; while (b > a && local[beats[b - 1]] < 0.35 * med) b--;
  return beats.slice(a, b).map(f => { let j = f, m = env[f]; for (let k = Math.max(0, f - 2); k <= Math.min(n - 1, f + 2); k++) if (env[k] > m) { m = env[k]; j = k; } return parabolic(env, j); });
}
function yinPitch(y, start, sr) {
  const W = 1024, tmin = Math.floor(sr / 1100), tmax = Math.ceil(sr / 70);
  if (start < 0 || start + W + tmax >= y.length) return NaN;
  const d = new Float64Array(tmax + 1);
  for (let t = 1; t <= tmax; t++) { let s = 0; for (let i = 0; i < W; i++) { const v = y[start + i] - y[start + i + t]; s += v * v; } d[t] = s; }
  let run = 0, best = -1; const c = new Float64Array(tmax + 1); c[0] = 1;
  for (let t = 1; t <= tmax; t++) { run += d[t]; c[t] = run > 0 ? d[t] * t / run : 1; }
  for (let t = tmin; t < tmax; t++) if (c[t] < 0.2) { while (t + 1 < tmax && c[t + 1] < c[t]) t++; best = t; break; }
  if (best < 0) return NaN;
  return sr / parabolic(c, best);
}
function estimateMeter(bs) {
  const sc = {};
  for (const m of [4, 3]) { if (bs.length < m * 3) continue; const ph = []; for (let p = 0; p < m; p++) { const v = []; for (let i = p; i < bs.length; i += m) v.push(bs[i]); ph.push(mean(v)); } const mx = Math.max(...ph); sc[m] = [(mx - mean(bs)) / (std(bs) + 1e-9), ph.indexOf(mx)]; }
  let best = [4, sc[4] ? sc[4][1] : 0];
  if (sc[3] && sc[3][0] > 1.35 * Math.max(sc[4] ? sc[4][0] : 0, 0.15)) best = [3, sc[3][1]];
  return best;
}

async function analyze(y, progress) {
  const P = progress || (() => {}), sr = SR, dur = y.length / sr, warnings = [];
  if (dur < 10) throw new Error('La canción es demasiado corta (mínimo 10 s).');
  P(0.02, 'Detectando ataques de notas…');
  // 1) envolvente de ataques (hop 128) en 80–8000 Hz, magnitud comprimida
  const k80 = Math.floor(80 * ON_N / sr), k8k = Math.ceil(8000 * ON_N / sr);
  const nOn = 1 + Math.floor(y.length / ON_HOP), oenv = new Float64Array(nOn); let prev = null;
  await stftEach(y, ON_N, ON_HOP, (f, mag) => {
    const L = new Float64Array(k8k - k80); for (let k = k80; k < k8k; k++) L[k - k80] = Math.log1p(1000 * mag[k]);
    if (prev) { let s = 0; for (let k = 0; k < L.length; k++) { const m = Math.max(prev[k], k > 0 ? prev[k - 1] : 0, k + 1 < L.length ? prev[k + 1] : 0); const d = L[k] - m; if (d > 0) s += d; } oenv[f] = s; }
    prev = L;
  }, P, 0.02, 0.2);
  { const p99 = percentile(oenv, 99) || 1; for (let i = 0; i < nOn; i++) oenv[i] /= p99; }
  // 2) rasgos por frame (hop 256): pulso, banda bombo/caja, rms, centroide, bandas
  P(0.2, 'Midiendo energía y frecuencias…');
  const nF = 1 + Math.floor(y.length / HOP), benv = new Float64Array(nF), kdenv = new Float64Array(nF), rms = new Float64Array(nF), cent = new Float64Array(nF), lowE = new Float64Array(nF), midE = new Float64Array(nF), highE = new Float64Array(nF);
  const k200 = Math.floor(200 * N / sr), k2500 = Math.floor(2500 * N / sr), k3k = Math.floor(3000 * N / sr); let prevB = null;
  await stftEach(y, N, HOP, (f, mag) => {
    let lo = 0, mi = 0, hi = 0, num = 0, den = 0, en = 0; const L = new Float64Array(mag.length);
    for (let k = 0; k < mag.length; k++) { const m = mag[k]; L[k] = Math.log1p(1000 * m); en += m * m; num += k * sr / N * m; den += m; if (k < k200) lo += m; else if (k < k2500) mi += m; else hi += m; }
    rms[f] = Math.sqrt(en) / N * 2; cent[f] = den > 0 ? num / den : 0; lowE[f] = lo; midE[f] = mi; highE[f] = hi;
    if (prevB) { let s = 0, s2 = 0; for (let k = 1; k < L.length; k++) { const d = L[k] - prevB[k]; if (d > 0) { s += d; if (k < k3k) s2 += d; } } benv[f] = s; kdenv[f] = s2; }
    prevB = L;
  }, P, 0.2, 0.42);
  const fps = sr / HOP;
  // 3) tempo y beats
  P(0.42, 'Detectando BPM y beats…');
  await sleep();
  const est = globalTempo(benv, fps);
  let beats = trackBeats(benv, fps, est).map(f => f * HOP / sr);
  if (beats.length < 8) throw new Error('No se detectó un pulso rítmico claro en la canción.');
  const ivs = beats.slice(1).map((b, i) => b - beats[i]);
  let period = median(ivs), bpm = 60 / period;
  const kdAt = t => { const f = Math.round(t * fps); let m = 0; for (let k = Math.max(0, f - 2); k <= Math.min(nF - 1, f + 2); k++) m = Math.max(m, kdenv[k]); return m; };
  if (bpm * 2 <= 210 && beats.length > 16) {  // corrección de octava (pulso detectado a la mitad)
    const mids = beats.slice(1).map((b, i) => (b + beats[i]) / 2);
    const ratio = median(mids.map(kdAt)) / (median(beats.map(kdAt)) || 1);
    if (ratio >= (bpm < 90 ? 0.55 : 0.85)) { beats = [...beats, ...mids].sort((a, b) => a - b); period /= 2; bpm *= 2; }
  }
  while (bpm > 210 && beats.length > 16) { beats = beats.filter((_, i) => i % 2 === 0); period *= 2; bpm /= 2; }
  // 4) onsets
  P(0.5, 'Localizando notas…');
  const w = Math.floor(0.045 * sr / ON_HOP), a = Math.floor(0.14 * sr / ON_HOP);
  const pk = peakPick(oenv, (w >> 1) + 1, (w >> 1) + 1, a, a, 0.07, w);
  if (pk.length < 10) throw new Error('Se detectaron muy pocas notas en el audio; no se puede generar una chart.');
  const onsetTimes = pk.map(i => Math.max(0, parabolic(oenv, i) * ON_HOP / sr - ONSET_LATENCY));
  // fuerza normalizada localmente (~4 s) para que las partes suaves también tengan notas
  const lw = Math.max(3, Math.floor(4 * sr / ON_HOP)), mw = Math.max(1, lw >> 4), mx = new Float64Array(nOn);
  for (let i = 0; i < nOn; i++) { let m = 0; for (let k = Math.max(0, i - mw); k <= Math.min(nOn - 1, i + mw); k++) if (oenv[k] > m) m = oenv[k]; mx[i] = m; }
  const cs = new Float64Array(nOn + 1); for (let i = 0; i < nOn; i++) cs[i + 1] = cs[i] + mx[i];
  const floor = 0.15 * percentile(oenv, 99);
  const strength = pk.map(i => { const lo = Math.max(0, i - (lw >> 1)), hi = Math.min(nOn, i + (lw >> 1) + 1), ref = Math.max(floor, (cs[hi] - cs[lo]) / (hi - lo)); return Math.min(1.5, oenv[i] / ref) / 1.5; });
  // calibrar la rejilla de beats con los ataques precisos
  { const dl = beats.map(b => nearest(onsetTimes, b) - b).filter(v => Math.abs(v) < 0.06); if (dl.length >= Math.max(8, 0.3 * beats.length)) { const sh = median(dl); beats = beats.map(b => b + sh); } }
  // compás y downbeats
  const bstr = beats.map(b => { const f = Math.min(nF - 1, Math.round(b * fps)); return benv[f] + 0.7 * lowE[f] / (percentile(lowE, 95) + 1e-9); });
  const [meter, phase] = estimateMeter(bstr);
  const downbeatIdx = []; for (let i = phase; i < beats.length; i += meter) downbeatIdx.push(i);
  // cambios de tempo
  const tempoChanges = []; let pf = false;
  for (let s = 0; s + 16 < ivs.length; s += 8) { let r = 60 / median(ivs.slice(s, s + 16)) / bpm; while (r >= 1.5) r /= 2; while (r < 0.75) r *= 2; const fl = Math.abs(r - 1) > 0.06; if (fl && !pf) tempoChanges.push([+beats[s].toFixed(2), +(bpm * r).toFixed(1)]); pf = fl; }
  // 5) croma (hop 1024, N 4096)
  P(0.56, 'Analizando armonía (acordes)…');
  const nC = 1 + Math.floor(y.length / CH_HOP), chroma = Array.from({ length: nC }, () => new Float64Array(12));
  const kmin = Math.ceil(60 * CH_N / sr), kmax = Math.floor(2100 * CH_N / sr), pcOf = new Int8Array(kmax + 1);
  for (let k = kmin; k <= kmax; k++) pcOf[k] = ((Math.round(12 * Math.log2(k * sr / CH_N / 440)) + 69) % 12 + 12) % 12;
  await stftEach(y, CH_N, CH_HOP, (f, mag) => { const c = chroma[f]; for (let k = kmin; k <= kmax; k++) c[pcOf[k]] += mag[k] * mag[k]; let m = 0; for (let i = 0; i < 12; i++) m = Math.max(m, c[i]); if (m > 0) for (let i = 0; i < 12; i++) c[i] /= m; }, P, 0.56, 0.72);
  // 6) rasgos por nota
  P(0.72, 'Analizando melodía…');
  const onPitch = [], onCent = [], onLow = [], onChord = [], onSus = [];
  for (let k = 0; k < onsetTimes.length; k++) {
    const t = onsetTimes[k], f = Math.min(nF - 1, Math.round(t * fps)), f2 = Math.min(nF, f + 10), f1 = Math.min(nF - 1, f + 2);
    onPitch.push(yinPitch(y, Math.round((t + 0.025) * sr), sr));
    onCent.push(mean(cent, f1, Math.max(f1 + 1, f2)));
    let lo = 0, tot = 0; for (let i = f1; i < f2; i++) { lo += lowE[i]; tot += lowE[i] + midE[i] + highE[i]; } onLow.push(tot > 0 ? lo / tot : 0);
    const cf = Math.min(nC - 1, Math.round((t + 0.03) * sr / CH_HOP)), c = chroma[cf]; let cnt = 0; for (let i = 0; i < 12; i++) if (c[i] > 0.55) cnt++; onChord.push(cnt);
    let pkv = 0; for (let i = Math.max(0, f - 1); i < Math.min(nF, f + 4); i++) pkv = Math.max(pkv, rms[i]);
    const nxt = k + 1 < onsetTimes.length ? Math.round(onsetTimes[k + 1] * fps) : nF, lim = Math.min(nxt - 1, nF - 1, f + Math.round(4 * fps)); let j = f + 2;
    while (j < lim && rms[j] > 0.55 * pkv) j++; onSus.push((j - f) / fps);
    if ((k & 255) === 255) { P(0.72 + 0.08 * k / onsetTimes.length); await sleep(); }
  }
  const melodyRatio = onPitch.filter(v => !isNaN(v)).length / onPitch.length;
  // 7) compases
  P(0.8, 'Midiendo intensidad por compás…');
  let edges = downbeatIdx.map(i => beats[i]); if (!edges.length) edges = beats.filter((_, i) => i % 4 === 0);
  if (edges[0] > 0.05) edges.unshift(0); if (edges[edges.length - 1] < dur - 0.05) edges.push(dur);
  const nb = edges.length - 1, barRms = [], barDens = [], barCent = [], barMid = [];
  for (let i = 0; i < nb; i++) {
    const fa = Math.floor(edges[i] * fps), fb = Math.max(fa + 1, Math.min(nF, Math.floor(edges[i + 1] * fps)));
    barRms.push(mean(rms, fa, fb)); barCent.push(mean(cent, fa, fb));
    let mm = 0, tt = 0; for (let q = fa; q < fb; q++) { mm += midE[q]; tt += lowE[q] + midE[q] + highE[q]; } barMid.push(tt ? mm / tt : 0);
    barDens.push(onsetTimes.filter(o => o >= edges[i] && o < edges[i + 1]).length / Math.max(1e-3, edges[i + 1] - edges[i]));
  }
  const p95 = percentile(barRms, 95), quiet = barRms.map(r => r < 0.08 * p95);
  const rr = rank01(barRms), rd = rank01(barDens), barInt = barRms.map((_, i) => quiet[i] ? 0 : 0.6 * rr[i] + 0.4 * rd[i]);
  // riffs repetidos (croma + ritmo por compás)
  P(0.85, 'Detectando riffs repetidos…');
  const feat = [];
  for (let i = 0; i < nb; i++) {
    const ca = Math.floor(edges[i] * sr / CH_HOP), cb = Math.max(ca + 1, Math.min(nC, Math.floor(edges[i + 1] * sr / CH_HOP))), ch = new Float64Array(12);
    for (let q = ca; q < cb; q++) for (let z = 0; z < 12; z++) ch[z] += chroma[Math.min(q, nC - 1)][z];
    const rh = new Float64Array(16); for (const o of onsetTimes) if (o >= edges[i] && o < edges[i + 1]) rh[Math.min(15, Math.floor((o - edges[i]) / (edges[i + 1] - edges[i]) * 16))] = 1;
    const n1 = Math.hypot(...ch) || 1, n2 = Math.hypot(...rh) || 1, v = [...ch].map(x => x / n1).concat([...rh].map(x => 0.6 * x / n2)), nn = Math.hypot(...v) || 1;
    feat.push(v.map(x => x / nn));
  }
  const dot = (u, v) => { let s = 0; for (let i = 0; i < u.length; i++) s += u[i] * v[i]; return s; };
  const repeatOf = new Array(nb).fill(-1);
  for (let i = 0; i < nb; i++) { if (quiet[i]) continue; for (let j = 0; j < i; j++) if (!quiet[j] && dot(feat[i], feat[j]) > 0.93) { repeatOf[i] = repeatOf[j] >= 0 ? repeatOf[j] : j; break; } }
  P(0.9, 'Detectando secciones…');
  const sections = findSections(feat, edges, barInt, barCent, dur);
  P(0.95, 'Buscando solos…');
  const solos = findSolos(edges, barDens, barCent, barMid, barInt, onsetTimes, onPitch, sections);
  const totE = lowE.reduce((s, v, i) => s + v + midE[i] + highE[i], 0) || 1;
  P(1, 'Análisis completado');
  return {
    duration: dur, bpm, meter, beats, downbeatIdx, tempoChanges, barEdges: edges, barIntensity: barInt, barDensity: barDens, barRepeatOf: repeatOf,
    onsetTimes, onsetStrength: strength, onsetPitch: onPitch, onsetCentroid: onCent, onsetLow: onLow, onsetChord: onChord, onsetSustain: onSus,
    sections, solos, melodyRatio, tempoEstimate: est,
    spectrum: { low: lowE.reduce((a, b) => a + b, 0) / totE, mid: midE.reduce((a, b) => a + b, 0) / totE, high: highE.reduce((a, b) => a + b, 0) / totE },
    warnings
  };
}
const LABELS = { intro: 'Intro', verse: 'Verso', chorus: 'Coro', bridge: 'Puente', outro: 'Outro' };
function findSections(feat, edges, inten, cent, dur) {
  const nb = feat.length;
  if (nb < 8) return [{ start: 0, end: dur, kind: 'verse', label: 'Verso 1' }];
  const cz = rank01(cent), F = feat.map((f, i) => [...f.slice(0, 12), 0.6 * cz[i], 0.8 * inten[i]]);
  const avg = (a, b) => { const v = new Array(F[0].length).fill(0); for (let i = a; i < b; i++) F[i].forEach((x, k) => v[k] += x); const n = Math.hypot(...v) || 1; return v.map(x => x / n); };
  const nov = new Array(nb).fill(0);
  for (let b = 4; b <= nb - 4; b++) { const u = avg(b - 4, b), v = avg(b, b + 4); let d = 0; for (let k = 0; k < u.length; k++) d += u[k] * v[k]; nov[b] = 1 - d + 0.5 * Math.abs(mean(inten, b, b + 4) - mean(inten, b - 4, b)); }
  const want = Math.max(2, Math.min(9, Math.round(dur / 22) - 1)), cand = [];
  for (let b = 4; b <= nb - 4; b++) if (nov[b] >= nov[b - 1] && nov[b] >= (nov[b + 1] ?? 0)) cand.push(b);
  cand.sort((a, b) => nov[b] - nov[a]);
  const bounds = [];
  for (const c of cand) { if (bounds.length >= want) break; if (bounds.every(x => Math.abs(x - c) >= 4)) bounds.push(c); }
  // también la entrada de la música tras una intro silenciosa
  const segsB = [0, ...bounds.sort((a, b) => a - b), nb], segs = [];
  for (let i = 0; i + 1 < segsB.length; i++) segs.push([segsB[i], segsB[i + 1]]);
  const vecs = segs.map(([a, b]) => avg(a, b).slice(0, 12)), energy = segs.map(([a, b]) => mean(inten, a, b));
  const group = segs.map((_, i) => i);
  for (let i = 0; i < segs.length; i++) for (let j = 0; j < i; j++) { let d = 0; for (let k = 0; k < 12; k++) d += vecs[i][k] * vecs[j][k]; const ni = Math.hypot(...vecs[i]) || 1, nj = Math.hypot(...vecs[j]) || 1; if (d / ni / nj > 0.95) { group[i] = group[j]; break; } }
  const med = median(energy), reps = {}; group.forEach(g => reps[g] = (reps[g] || 0) + 1);
  const repG = Object.keys(reps).filter(g => reps[g] >= 2).map(Number);
  let chorusG = null, bestE = -1;
  for (const g of repG) { const e = mean(energy.filter((_, i) => group[i] === g)); if (e > bestE) { bestE = e; chorusG = g; } }
  const kinds = segs.map(() => null);
  segs.forEach((_, i) => { if (chorusG !== null && group[i] === chorusG && energy[i] >= med * 0.9) kinds[i] = 'chorus'; });
  const sd = segs.map(([a, b]) => edges[b] - edges[a]);
  if (kinds[0] !== 'chorus' && ((sd[0] <= 0.2 * dur && energy[0] <= med) || energy[0] < 0.6 * med)) kinds[0] = 'intro';
  const L = segs.length - 1;
  if (L > 1 && kinds[L] !== 'chorus' && (energy[L] < med || segs[L][1] - segs[L][0] <= 8)) kinds[L] = 'outro';
  const ci = kinds.map((k, i) => k === 'chorus' ? i : -1).filter(i => i >= 0);
  if (ci.length >= 2) for (let i = ci[1]; i < segs.length; i++) if (!kinds[i] && reps[group[i]] === 1) { kinds[i] = 'bridge'; break; }
  const cnt = {};
  return segs.map(([a, b], i) => { const k = kinds[i] || 'verse'; cnt[k] = (cnt[k] || 0) + 1; return { start: edges[a], end: edges[b], kind: k, label: LABELS[k] + (k === 'verse' || k === 'chorus' ? ' ' + cnt[k] : '') }; });
}
function findSolos(edges, dens, cent, mid, inten, ot, op, sections) {
  const nb = edges.length - 1; if (nb < 8) return [];
  const z = x => { const m = mean(x), s = std(x) || 1; return x.map(v => (v - m) / s); };
  const voiced = []; for (let i = 0; i < nb; i++) { let n = 0, v = 0; ot.forEach((t, k) => { if (t >= edges[i] && t < edges[i + 1]) { n++; if (!isNaN(op[k])) v++; } }); voiced.push(n ? v / n : 0); }
  const zd = z(dens), zc = z(cent), zm = z(mid), zv = z(voiced), zi = z(inten), score = zd.map((_, i) => zd[i] + 0.8 * zc[i] + 0.6 * zm[i] + 0.6 * zv[i] + 0.5 * zi[i]);
  const thr = percentile(score, 80), hot = score.map(s => s > thr), excl = sections.filter(s => s.kind === 'intro' || s.kind === 'outro');
  const runs = [];
  for (let i = 0; i < nb;) {
    if (!hot[i]) { i++; continue; }
    let j = i; while (j + 1 < nb && (hot[j + 1] || (j + 2 < nb && hot[j + 2]))) j++;
    const s = edges[i], e = edges[j + 1];
    if (j - i + 1 >= 4 && e - s >= 6 && !excl.some(x => x.start <= s && e <= x.end)) runs.push([s, e, mean(score, i, j + 1)]);
    i = j + 1;
  }
  return runs.sort((a, b) => b[2] - a[2]).slice(0, 3).map(r => [r[0], r[1]]).sort((a, b) => a[0] - b[0]);
}

/* ---------- chart ---------- */
class Chart {
  constructor(tempo) { this.tempo = tempo; this.notes = {}; this.sp = {}; DIFFS.forEach(d => { this.notes[d] = []; this.sp[d] = []; }); this.solos = []; this.sections = []; this.offset = 0; this.meta = {}; }
  audioTime(tick) { return this.tempo.timeAt(tick) + this.offset; }
  tickOfAudio(t) { return this.tempo.tickAt(t - this.offset); }
  endTick() { let e = 0; for (const d of DIFFS) for (const n of this.notes[d]) e = Math.max(e, n[0] + n[2]); return e; }
  sort() { for (const d of DIFFS) this.notes[d].sort((a, b) => a[0] - b[0] || a[1] - b[1]); }
  toJSON() { return { tempo: this.tempo.toJSON(), notes: this.notes, sp: this.sp, solos: this.solos, sections: this.sections, offset: this.offset, meta: this.meta }; }
  static from(o) { const c = new Chart(TempoMap.from(o.tempo)); const j = JSON.parse(JSON.stringify(o)); Object.assign(c, { notes: j.notes, sp: j.sp, solos: j.solos, sections: j.sections, offset: j.offset, meta: j.meta }); return c; }
  clone() { return Chart.from(this.toJSON()); }
}
// nota = [tick, traste, duración]
const CFG = {
  Expert: { floor: 0.08, nf: 5, grids: [24, 32], gap: 0.075, perBeat: 7, maxChord: 3, span2: 3, budget: 0.22, jump: 4, run: 9, sus: 0.45, fast: 0.11 },
  Hard: { floor: 0.15, nf: 5, grids: [48, 64], gap: 0.11, perBeat: 3.2, maxChord: 2, span2: 2, budget: 0.12, jump: 3, run: 7, sus: 0.40, fast: 0.14 },
  Medium: { floor: 0.3, nf: 4, grids: [96, 64], gap: 0.18, perBeat: 1.45, maxChord: 2, span2: 1, budget: 0.06, jump: 2, run: 6, sus: 0.35, fast: 0.20 },
  Easy: { floor: 0.4, nf: 3, grids: [96], gap: 0.28, perBeat: 0.85, maxChord: 1, span2: 0, budget: 0, jump: 1, run: 5, sus: 0.30, fast: 0.30 }
};
const MAX_RATIO = { Hard: 0.82, Medium: 0.8, Easy: 0.75 };
const SECTION_EN = { intro: 'Intro', verse: 'Verse', chorus: 'Chorus', bridge: 'Bridge', outro: 'Outro' };
function snapTicks(tf) {
  const out = new Array(tf.length), byBeat = new Map();
  tf.forEach((t, i) => { const b = Math.floor(t / RES); if (!byBeat.has(b)) byBeat.set(b, []); byBeat.get(b).push(i); });
  const err = (fr, g) => fr.reduce((s, f) => s + (f - Math.round(f / g) * g) ** 2, 0);
  for (const [b, idx] of byBeat) {
    const fr = idx.map(i => tf[i] - b * RES), e16 = err(fr, 48), e12 = err(fr, 64);
    let g = 48, e = e16; if (idx.length >= 2 && e12 < 0.5 * e16) { g = 64; e = e12; }
    if (Math.sqrt(e / idx.length) > 9) for (const g2 of [24, 32]) { const e2 = err(fr, g2); if (e2 < 0.3 * e) { g = g2; e = e2; } }
    idx.forEach((i, k) => out[i] = b * RES + Math.round(fr[k] / g) * g);
  }
  return out;
}
function contour(an, sets) {
  const c = new Array(an.onsetTimes.length).fill(0.5);
  for (const idx of sets) {
    if (!idx.length) continue;
    const cen = rank01(idx.map(i => Math.round(Math.log2(Math.max(an.onsetCentroid[i], 1)) * 12)));
    const valid = idx.map(i => !isNaN(an.onsetPitch[i]));
    if (valid.filter(Boolean).length / idx.length >= 0.6) {
      const midi = idx.map(i => isNaN(an.onsetPitch[i]) ? NaN : Math.round(12 * Math.log2(an.onsetPitch[i] / 440) + 69));
      const fill = median(midi.filter(v => !isNaN(v))), rm = rank01(midi.map(v => isNaN(v) ? fill : v));
      idx.forEach((i, k) => c[i] = 0.75 * rm[k] + 0.25 * cen[k]);
    } else idx.forEach((i, k) => c[i] = cen[k]);
  }
  return c;
}
function generateChart(an, meta = {}, segment = null) {
  const first = an.downbeatIdx.length ? an.downbeatIdx[0] : 0;
  const { tm, nPre, constant } = buildTempoMap(an.beats, an.meter, first);
  const chart = new Chart(tm);
  chart.meta = Object.assign({}, meta, { bpm: +tm.mainBpm().toFixed(3), constant, firstBeat: an.beats[0], meter: an.meter, duration: an.duration });
  const t = an.onsetTimes, n = t.length, sets = an.sections.map(s => [...t.keys()].filter(i => t[i] >= s.start && t[i] < s.end));
  const cov = new Set(sets.flat()); const rest = [...t.keys()].filter(i => !cov.has(i)); if (rest.length) sets.push(rest);
  const cont = contour(an, sets);
  const idx = [...t.keys()].filter(i => t[i] < an.duration - 0.3 && (!segment || (t[i] >= segment[0] && t[i] <= segment[1])));
  if (idx.length < 8) throw new Error('No hay suficientes notas detectadas en el rango seleccionado.');
  const ticks = snapTicks(idx.map(i => tm.tickAtF(t[i])));
  const barStart = an.barEdges.map(e => Math.round(tm.tickAtF(e) / 48) * 48);
  const dbTicks = new Set(an.downbeatIdx.map(i => (i + nPre) * RES));
  const cands = new Map();
  idx.forEach((i, j) => {
    const tk = ticks[j]; if (tk < 0) return;
    const s = an.onsetStrength[i], prio = s + (tk % RES === 0 ? 0.3 : tk % 96 === 0 ? 0.15 : 0) + (dbTicks.has(tk) ? 0.1 : 0);
    const bar = Math.max(0, Math.min(an.barIntensity.length - 1, searchsorted(barStart, tk, true) - 1));
    const c = { tick: tk, time: tm.timeAt(tk), strength: s, prio, contour: cont[i], chord: an.onsetChord[i], low: an.onsetLow[i], sustain: an.onsetSustain[i], bar };
    if (!cands.has(tk) || cands.get(tk).prio < prio) cands.set(tk, c);
  });
  const pool = [...cands.values()].sort((a, b) => a.tick - b.tick);
  const inten = an.barIntensity.slice();
  for (const [s, e] of an.solos) an.barEdges.slice(0, -1).forEach((b, i) => { if (b >= s - 0.01 && b < e) inten[i] = Math.max(inten[i], 0.85); });
  const barBeats = an.barEdges.slice(1).map((e, i) => (e - an.barEdges[i]) / 0.5);
  let parent = pool; const sel = {};
  for (const d of ['Expert', 'Hard', 'Medium', 'Easy']) {
    let s = selectNotes(parent, CFG[d], inten, barBeats, barStart, an.barRepeatOf);
    if (MAX_RATIO[d] && parent.length >= 20) { const lim = Math.floor(parent.length * MAX_RATIO[d]); if (s.length > lim) s = s.slice().sort((a, b) => b.prio - a.prio).slice(0, lim).sort((a, b) => a.tick - b.tick); }
    sel[d] = s; parent = s;
  }
  for (const d of DIFFS) chart.notes[d] = assignFrets(sel[d], CFG[d], an, barStart, tm);
  for (const [s, e] of an.solos) {
    const a = Math.floor(tm.tickAtF(s) / RES) * RES, b = Math.ceil(tm.tickAtF(e) / RES) * RES;
    if (!segment || (s >= segment[0] - 1 && e <= segment[1] + 4)) chart.solos.push([a, b]);
  }
  const cnt = {};
  for (const sec of an.sections) { let en = SECTION_EN[sec.kind]; cnt[en] = (cnt[en] || 0) + 1; if (en === 'Verse' || en === 'Chorus') en += ' ' + cnt[en]; chart.sections.push([Math.max(0, Math.round(tm.tickAtF(sec.start) / RES) * RES), sec.label, en, sec.kind]); }
  for (const d of DIFFS) chart.sp[d] = starPower(chart.notes[d], an, tm, chart.solos);
  chart.sort();
  if (!chart.notes.Expert.length) throw new Error('La generación no produjo notas.');
  return chart;
}
function selectNotes(parent, cfg, inten, barBeats, barStart, repeatOf) {
  const byBar = new Map();
  for (const c of parent) if (cfg.grids.some(g => c.tick % g === 0)) { if (!byBar.has(c.bar)) byBar.set(c.bar, []); byBar.get(c.bar).push(c); }
  const acc = [], pattern = new Map(); let last = -10;
  for (const b of [...byBar.keys()].sort((a, b) => a - b)) {
    const lst = byBar.get(b).sort((a, c) => a.tick - c.tick), it = inten[b] ?? 0.5; if (it <= 0) continue;
    const bs = barStart[b] ?? lst[0].tick, src = repeatOf[b] ?? -1; let chosen = null;
    if (src >= 0 && pattern.has(src) && pattern.get(src).length) { const off = new Map(lst.map(c => [c.tick - bs, c])); if (pattern.get(src).every(o => off.has(o))) chosen = pattern.get(src).map(o => off.get(o)).filter(c => c.time - last >= cfg.gap); }
    if (!chosen) {
      const k = Math.max(1, Math.ceil(cfg.perBeat * (barBeats[b] ?? 4) * (0.45 + 0.9 * it))), top = Math.max(...lst.map(c => c.strength));
      const cand = lst.filter(c => c.strength >= cfg.floor * top).sort((a, c) => c.prio - a.prio || a.tick - c.tick);
      chosen = [];
      for (const c of cand) { if (chosen.length >= k) break; if (c.time - last < cfg.gap) continue; if (chosen.every(x => Math.abs(x.time - c.time) >= cfg.gap)) chosen.push(c); }
      chosen.sort((a, c) => a.tick - c.tick);
    }
    if (chosen.length) { last = chosen[chosen.length - 1].time; acc.push(...chosen); pattern.set(b, chosen.map(c => c.tick - bs)); }
  }
  return acc.sort((a, b) => a.tick - b.tick);
}
function assignFrets(sel, cfg, an, barStart, tm) {
  const nf = cfg.nf, mj = cfg.jump, notes = []; let prev = null, run = 0, alt = [], chords = 0, prevT = -10;
  const byBar = new Map(); for (const c of sel) { if (!byBar.has(c.bar)) byBar.set(c.bar, []); byBar.get(c.bar).push(c); }
  const pats = new Map(); const clamp = f => Math.max(0, Math.min(nf - 1, f));
  for (const b of [...byBar.keys()].sort((a, c) => a - c)) {
    const lst = byBar.get(b), bs = barStart[b] ?? lst[0].tick, offs = lst.map(c => c.tick - bs).join(','), src = an.barRepeatOf[b] ?? -1;
    const shapes = src >= 0 && pats.has(src) && pats.get(src)[0] === offs ? pats.get(src)[1] : null, barShapes = [];
    lst.forEach((c, k) => {
      let frets;
      if (shapes) { frets = shapes[k].slice(); if (frets.length === 1 && frets[0] === prev && run >= cfg.run + 3) frets = [clamp(prev + (prev < (nf - 1) / 2 ? 1 : -1))]; }
      else {
        const target = c.contour * (nf - 1); let f;
        if (prev === null) f = Math.round(target); else if (Math.abs(target - prev) < 0.6) f = prev; else f = Math.max(prev - mj, Math.min(prev + mj, Math.round(target)));
        if (prev !== null && Math.abs(f - prev) >= 3 && c.time - prevT < cfg.fast) f = prev + (f > prev ? 2 : -2);
        f = clamp(f);
        if (prev !== null && f === prev && run >= cfg.run && (Math.abs(target - prev) > 0.25 || run >= cfg.run + 3)) f = clamp(prev + (target > prev || (target === prev && prev < (nf - 1) / 2) ? 1 : -1));
        if (alt.length >= 7 && alt.at(-1) !== alt.at(-2) && [1, 2, 3, 4, 5].every(i => alt.at(-i) === alt.at(-i - 2)) && f === alt.at(-2)) { f = clamp(f + (f < nf - 1 ? 1 : -1)); if (f === alt.at(-1)) f = Math.max(0, f - 2); }
        frets = [f]; let want = 1;
        if (cfg.maxChord >= 2 && c.strength >= 0.6 && (c.chord >= 3 || c.strength >= 0.85) && chords < cfg.budget * (notes.length + 6))
          want = cfg.maxChord >= 3 && c.chord >= 4 && c.strength >= 0.9 ? 3 : 2;
        if (want === 2 && cfg.span2 >= 1) { const sp = cfg.span2 >= 2 && c.chord >= 4 ? 2 : 1; let o = c.low > 0.5 ? f - sp : f + sp; if (o < 0 || o >= nf) o = o < 0 ? f + sp : f - sp; if (o >= 0 && o < nf) frets = [Math.min(f, o), Math.max(f, o)]; }
        else if (want === 3 && nf >= 3) { const st = Math.max(0, Math.min(nf - 3, f - 1)); frets = [st, st + 1, st + 2]; }
        if (frets.length > 1) chords++;
      }
      const root = frets.length === 1 ? frets[0] : frets[frets.length >> 1];
      run = root === prev ? run + 1 : 1; prev = root; alt.push(root); alt = alt.slice(-12); prevT = c.time;
      barShapes.push(frets); for (const f of frets) notes.push([c.tick, f, c]);
    });
    pats.set(b, [offs, barShapes]);
  }
  const ticks = [...new Set(notes.map(n => n[0]))].sort((a, b) => a - b), nxt = new Map(ticks.map((t, i) => [t, ticks[i + 1] ?? null]));
  return notes.map(([tk, f, c]) => {
    let len = 0;
    if (c.sustain >= cfg.sus) { let end = tm.tickAt(c.time + c.sustain); const nt = nxt.get(tk); if (nt !== null) end = Math.min(end, nt - 48); len = Math.floor((end - tk) / 48) * 48; if (len < 96) len = 0; }
    return [tk, f, Math.max(0, len)];
  }).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
}
function starPower(notes, an, tm, solos) {
  if (!notes.length) return [];
  const nb = an.barIntensity.length, order = [...an.barIntensity.keys()].sort((a, b) => an.barIntensity[b] - an.barIntensity[a]);
  const picked = [], maxN = Math.max(1, Math.floor(an.duration / 25)), ticks = notes.map(n => n[0]);
  const span = b => [tm.tickAt(an.barEdges[b]), tm.tickAt(an.barEdges[Math.min(b + 2, nb)])];
  for (const b of order) {
    if (picked.length >= maxN) break;
    if (an.barIntensity[b] < 0.6 || b + 2 > nb || picked.some(q => Math.abs(b - q) < 8)) continue;
    const [a, e] = span(b); if (solos.some(([s, t]) => !(e <= s || a >= t))) continue;
    if (new Set(ticks.filter(t => t >= a && t < e)).size < 4) continue;
    picked.push(b);
  }
  return picked.sort((a, b) => a - b).map(b => { const [a, e] = span(b), ins = ticks.filter(t => t >= a && t < e); return [Math.min(...ins), Math.max(...ins) - Math.min(...ins) + 1]; });
}

/* ---------- sincronización ---------- */
function syncReport(chart, an, diff = 'Expert') {
  const ticks = [...new Set(chart.notes[diff].map(n => n[0]))], ons = an.onsetTimes, d = [], tk = [];
  for (const t of ticks) { const nt = chart.audioTime(t), o = nearest(ons, nt); if (Math.abs(o - nt) <= 0.08) { d.push(o - nt); tk.push(t); } }
  if (d.length < 5) return { n: d.length, medianMs: 0, inSyncPct: 0 };
  const med = median(d);
  return { n: d.length, medianMs: +(med * 1000).toFixed(1), inSyncPct: +(100 * d.filter(v => Math.abs(v) <= 0.035).length / d.length).toFixed(1) };
}
function mergeNotes(list) { const m = new Map(); for (const n of list) { const k = n[0] + ':' + n[1]; if (!m.has(k) || m.get(k)[2] < n[2]) m.set(k, n); } return [...m.values()].sort((a, b) => a[0] - b[0] || a[1] - b[1]); }
function correctTiming(chart, an, diff, tolMs = 60, grid = 48) {
  let moved = 0;
  chart.notes[diff] = mergeNotes(chart.notes[diff].map(n => { const t = chart.audioTime(n[0]), o = nearest(an.onsetTimes, t); if (Math.abs(o - t) > 0.012 && Math.abs(o - t) <= tolMs / 1000) { const tk = Math.round(chart.tickOfAudio(o) / grid) * grid; if (tk !== n[0]) { moved++; return [tk, n[1], n[2]]; } } return n; }));
  return moved;
}
function retime(chart, nt) {
  const old = chart.tempo, conv = tk => nt.tickAt(old.timeAt(tk));
  for (const d of DIFFS) { chart.notes[d] = mergeNotes(chart.notes[d].map(n => { const a = conv(n[0]); return [a, n[1], n[2] ? Math.max(0, conv(n[0] + n[2]) - a) : 0]; })); chart.sp[d] = chart.sp[d].map(([t, l]) => [conv(t), Math.max(1, conv(t + l) - conv(t))]); }
  chart.solos = chart.solos.map(([a, b]) => [conv(a), conv(b)]); chart.sections = chart.sections.map(s => [conv(s[0]), ...s.slice(1)]); chart.tempo = nt;
}
function setConstantBpm(chart, bpm) {
  if (!(bpm >= 20 && bpm <= 400)) throw new Error('El BPM debe estar entre 20 y 400.');
  const dur = chart.meta.duration || chart.tempo.timeAt(chart.endTick()) + 5, p = 60 / bpm;
  let t0 = chart.meta.firstBeat || 0; t0 -= Math.floor(t0 / p) * p;
  const beats = []; for (let t = t0; t < dur + 2 * p; t += p) beats.push(t);
  retime(chart, buildTempoMap(beats, chart.tempo.timeSigs.at(-1)[1], 0).tm); chart.meta.bpm = +bpm.toFixed(3);
}
/* Mueve el offset dentro del mapa de tempo (para exportar con el audio original sin recodificar) */
function bakeOffset(chart) {
  const c = chart.clone(); if (Math.abs(c.offset) < 1e-4) { c.offset = 0; return c; }
  const evs = c.tempo.events.map(e => e.slice()), t1 = evs.length > 1 ? evs[1][0] : c.tempo.res;
  if (evs.length === 1) evs.push([t1, evs[0][1]]);
  const nd = c.tempo.timeAt(t1) + c.offset;   // el primer tramo de tempo absorbe el offset
  if (nd < 0.05) throw new Error('El offset es demasiado negativo para exportar sin recodificar el audio. Usa un offset mayor o regenera la chart.');
  evs[0][1] = Math.round(60000 * t1 / (nd * c.tempo.res));
  c.tempo = new TempoMap(evs, c.tempo.timeSigs, c.tempo.res); c.offset = 0; return c;
}

/* ---------- validación ---------- */
const CHORD_SPAN = { Expert: { 2: 3, 3: 3 }, Hard: { 2: 2 }, Medium: { 2: 1 }, Easy: {} }, MIN_GAP = { Expert: 0.06, Hard: 0.09, Medium: 0.15, Easy: 0.24 }, RUN_LIMIT = { Expert: 16, Hard: 12, Medium: 10, Easy: 8 };
function validateChart(chart, duration) {
  const issues = [], add = (sev, diff, msg, tick = -1) => issues.push({ sev, diff, msg, tick }), counts = {};
  for (const d of DIFFS) {
    const notes = chart.notes[d]; counts[d] = new Set(notes.map(n => n[0])).size;
    if (!notes.length) { add('error', d, 'La dificultad no tiene notas.'); continue; }
    if (new Set(notes.map(n => n[0] + ':' + n[1])).size !== notes.length) add('error', d, 'Hay notas duplicadas.');
    const nf = d === 'Easy' ? 3 : d === 'Medium' ? 4 : 5, by = new Map();
    for (const n of notes) { if (n[0] < 0) add('error', d, 'Nota en tiempo negativo.', n[0]); if (n[1] < 0 || n[1] > 4) add('error', d, 'Traste inválido.', n[0]); else if (n[1] >= nf) add('aviso', d, `Traste ${n[1] + 1} poco habitual en ${DIFF_ES[d]}.`, n[0]); if (!by.has(n[0])) by.set(n[0], []); by.get(n[0]).push(n); }
    const ticks = [...by.keys()].sort((a, b) => a - b), times = ticks.map(t => chart.audioTime(t));
    for (const t of ticks) { const g = by.get(t); if (g.length > 1) { const span = Math.max(...g.map(n => n[1])) - Math.min(...g.map(n => n[1])), al = CHORD_SPAN[d][g.length]; if (g.length > 3 || al === undefined) add('error', d, `Acorde de ${g.length} notas no permitido.`, t); else if (span > al) add('error', d, 'Acorde demasiado abierto.', t); } }
    let bad = 0;
    for (let i = 1; i < ticks.length; i++) {
      const gap = times[i] - times[i - 1]; if (gap < MIN_GAP[d] - 1e-6) bad++;
      const p = by.get(ticks[i - 1]), c = by.get(ticks[i]), j = Math.abs(mean(c.map(n => n[1])) - mean(p.map(n => n[1])));
      if (j >= 3 && gap < 0.09) add('error', d, 'Salto de traste imposible (demasiado rápido).', ticks[i]);
      for (const n of p) if (n[2] && ticks[i - 1] + n[2] >= ticks[i]) add('error', d, 'Un sostenido se solapa con la nota siguiente.', ticks[i - 1]);
    }
    if (bad) add('aviso', d, `${bad} notas más juntas de lo recomendado (${MIN_GAP[d] * 1000} ms).`);
    let run = 1, best = 1; for (let i = 1; i < ticks.length; i++) { run = by.get(ticks[i])[0][1] === by.get(ticks[i - 1])[0][1] ? run + 1 : 1; best = Math.max(best, run); }
    if (best > RUN_LIMIT[d]) add('aviso', d, `Patrón muy repetitivo: ${best} notas seguidas en el mismo traste.`);
    if (duration && times.length && times.at(-1) > duration) add('error', d, 'Hay notas después del final del audio.', ticks.at(-1));
  }
  const o = ['Easy', 'Medium', 'Hard', 'Expert'];
  for (let i = 0; i < 3; i++) { const lo = o[i], hi = o[i + 1]; if (counts[lo] > counts[hi]) add('error', lo, `Tiene más notas que ${DIFF_ES[hi]}.`); else if (counts[hi] >= 20 && counts[lo] > 0.95 * counts[hi]) add('aviso', lo, `Casi igual de densa que ${DIFF_ES[hi]}.`); }
  return { ok: !issues.some(i => i.sev === 'error'), issues, counts };
}

/* ---------- formatos ---------- */
const q = s => String(s ?? '').replace(/"/g, "'").replace(/[\r\n]+/g, ' ').trim();
function writeChart(chart, meta, stream) {
  const L = ['[Song]', '{', `  Name = "${q(meta.title)}"`, `  Artist = "${q(meta.artist)}"`, `  Charter = "${q(meta.charter || 'GH3Live Converter Web')}"`];
  if (meta.album) L.push(`  Album = "${q(meta.album)}"`); if (meta.year) L.push(`  Year = ", ${q(meta.year)}"`);
  L.push('  Offset = 0', `  Resolution = ${chart.tempo.res}`, '  Player2 = bass', '  Difficulty = 0', `  PreviewStart = ${(+meta.previewStart || 0).toFixed(2)}`, '  PreviewEnd = 0', `  Genre = "${q(meta.genre || 'rock')}"`, '  MediaType = "cd"', `  MusicStream = "${stream}"`, '}', '[SyncTrack]', '{');
  const ev = [...chart.tempo.timeSigs.map(([t, n, e]) => [t, 0, e === 2 ? `TS ${n}` : `TS ${n} ${e}`]), ...chart.tempo.events.map(([t, b]) => [t, 1, `B ${b}`])].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  for (const [t, , s] of ev) L.push(`  ${t} = ${s}`);
  L.push('}', '[Events]', '{');
  for (const s of chart.sections.slice().sort((a, b) => a[0] - b[0])) L.push(`  ${s[0]} = E "section ${q(s[2] || s[1])}"`);
  L.push(`  ${chart.endTick() + chart.tempo.res * 4} = E "end"`, '}');
  for (const d of ['Expert', 'Hard', 'Medium', 'Easy']) {
    if (!chart.notes[d].length) continue; L.push(`[${d}Single]`, '{'); const it = [];
    for (const [t, l] of chart.sp[d]) it.push([t, 0, `S 2 ${l}`]);
    for (const [s, e] of chart.solos) { it.push([s, 1, 'E solo']); it.push([e, 3, 'E soloend']); }
    for (const n of chart.notes[d]) it.push([n[0], 2, `N ${n[1]} ${n[2]}`]);
    it.sort((a, b) => a[0] - b[0] || a[1] - b[1]); for (const [t, , s] of it) L.push(`  ${t} = ${s}`); L.push('}');
  }
  return L.join('\r\n') + '\r\n';
}
function parseChart(text) {
  const sec = {}; let cur = null;
  for (const raw of text.replace(/^﻿/, '').split(/\r?\n/)) { const l = raw.trim(); if (!l) continue; if (l[0] === '[' && l.endsWith(']')) { cur = l.slice(1, -1); sec[cur] = []; } else if (l === '{' || l === '}') continue; else if (cur) { const m = l.match(/^(\S+)\s*=\s*(.*)$/); if (!m) throw new Error('Línea inválida: ' + l); sec[cur].push([m[1], m[2]]); } }
  return sec;
}
const MIDI_BASE = { Easy: 60, Medium: 72, Hard: 84, Expert: 96 };
function vlq(n) { const b = [n & 0x7f]; while ((n >>= 7)) b.unshift((n & 0x7f) | 0x80); return b; }
function strBytes(s) { return [...new TextEncoder().encode(s)]; }
function writeMidi(chart, meta) {
  const PPQ = 480, f = PPQ / chart.tempo.res, mt = t => Math.round(t * f), tracks = [];
  const track = (name, evs) => { evs.sort((a, b) => a[0] - b[0] || a[1] - b[1]); const out = [0, 0xff, 0x03, ...vlq(strBytes(name).length), ...strBytes(name)]; let last = 0; for (const [t, , bytes] of evs) { out.push(...vlq(t - last), ...bytes); last = t; } out.push(0, 0xff, 0x2f, 0); tracks.push(out); };
  const meta1 = []; for (const [t, n, e] of chart.tempo.timeSigs) meta1.push([mt(t), 0, [0xff, 0x58, 4, n, e, 24, 8]]);
  for (const [t, b] of chart.tempo.events) { const us = Math.round(60e6 / (b / 1000)); meta1.push([mt(t), 1, [0xff, 0x51, 3, (us >> 16) & 255, (us >> 8) & 255, us & 255]]); }
  track(q(meta.title) || 'song', meta1);
  const g = [], on = (t, p) => g.push([t, 2, [0x90, p, 100]]), off = (t, p) => g.push([t, 0, [0x80, p, 0]]);
  for (const d of DIFFS) for (const n of chart.notes[d]) { const p = MIDI_BASE[d] + n[1], a = mt(n[0]); on(a, p); off(a + Math.max(60, mt(n[2])), p); }
  for (const [t, l] of chart.sp.Expert) { on(mt(t), 116); off(mt(t + l), 116); }
  for (const [s, e] of chart.solos) { on(mt(s), 103); off(mt(e), 103); }
  track('PART GUITAR', g);
  const ev = [], txt = s => [0xff, 0x01, ...vlq(strBytes(s).length), ...strBytes(s)];
  for (const s of chart.sections) ev.push([mt(s[0]), 1, txt(`[section ${s[2] || s[1]}]`)]);
  const end = mt(chart.endTick() + chart.tempo.res * 2); ev.push([end, 1, txt('[music_end]')], [end + PPQ, 1, txt('[end]')]);
  track('EVENTS', ev);
  const out = [...strBytes('MThd'), 0, 0, 0, 6, 0, 1, 0, tracks.length, PPQ >> 8, PPQ & 255];
  for (const t of tracks) out.push(...strBytes('MTrk'), (t.length >>> 24) & 255, (t.length >> 16) & 255, (t.length >> 8) & 255, t.length & 255, ...t);
  return new Uint8Array(out);
}
function readMidiGuitar(bytes) {
  const out = {}; DIFFS.forEach(d => out[d] = []); let p = 14; const u32 = i => (bytes[i] << 24 | bytes[i + 1] << 16 | bytes[i + 2] << 8 | bytes[i + 3]) >>> 0;
  while (p < bytes.length) {
    const len = u32(p + 4), end = p + 8 + len; let i = p + 8, t = 0, run = 0, name = '', notes = [];
    while (i < end) { let d = 0, b; do { b = bytes[i++]; d = (d << 7) | (b & 127); } while (b & 128); t += d; let st = bytes[i]; if (st & 128) i++; else st = run;
      if (st === 0xff) { const ty = bytes[i++]; let l = 0; do { b = bytes[i++]; l = (l << 7) | (b & 127); } while (b & 128); if (ty === 3) name = new TextDecoder().decode(bytes.slice(i, i + l)); i += l; }
      else { run = st; const hi = st & 0xf0; if (hi === 0x90 && bytes[i + 1] > 0) notes.push([t, bytes[i]]); i += hi === 0xc0 || hi === 0xd0 ? 1 : 2; } }
    if (name === 'PART GUITAR') for (const [tt, n] of notes) for (const d of DIFFS) if (n >= MIDI_BASE[d] && n <= MIDI_BASE[d] + 4) out[d].push([tt, n - MIDI_BASE[d]]);
    p = end;
  }
  return out;
}
function writeIni(meta, lengthMs, chart) {
  const nps = (() => { const t = [...new Set(chart.notes.Expert.map(n => n[0]))]; if (t.length < 2) return 0; return t.length / Math.max(1, chart.audioTime(t.at(-1)) - chart.audioTime(t[0])); })();
  return ['[song]', `name = ${q(meta.title)}`, `artist = ${q(meta.artist)}`, `album = ${q(meta.album)}`, `genre = ${q(meta.genre || 'rock')}`, `year = ${q(meta.year)}`, `charter = ${q(meta.charter || 'GH3Live Converter Web')}`,
    `song_length = ${Math.round(lengthMs)}`, `preview_start_time = ${Math.round((+meta.previewStart || 0) * 1000)}`, `diff_guitar = ${Math.min(6, Math.max(0, Math.round((nps - 1.5) / 1.1)))}`, 'diff_band = -1', 'delay = 0', 'loading_phrase = Chart generada con GH3Live Converter Web', ''].join('\r\n');
}
/* ZIP sin compresión (store) con CRC32 */
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
function crc32(b) { let c = 0xffffffff; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
function makeZip(files) {
  const parts = [], cen = []; let off = 0;
  const le = (n, s) => { const a = []; for (let i = 0; i < s; i++) a.push((n >>> (8 * i)) & 255); return a; };
  for (const { name, data } of files) {
    const nb = new TextEncoder().encode(name), crc = crc32(data), sz = data.length;
    const h = new Uint8Array([...le(0x04034b50, 4), 20, 0, 0, 8, 0, 0, 0, 0, 0x21, 0, ...le(crc, 4), ...le(sz, 4), ...le(sz, 4), ...le(nb.length, 2), 0, 0, ...nb]);
    parts.push(h, data);
    cen.push(new Uint8Array([...le(0x02014b50, 4), 20, 0, 20, 0, 0, 8, 0, 0, 0, 0, 0x21, 0, ...le(crc, 4), ...le(sz, 4), ...le(sz, 4), ...le(nb.length, 2), 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, ...le(off, 4), ...nb]));
    off += h.length + sz;
  }
  const cl = cen.reduce((s, c) => s + c.length, 0);
  return [...parts, ...cen, new Uint8Array([...le(0x06054b50, 4), 0, 0, 0, 0, ...le(files.length, 2), ...le(files.length, 2), ...le(cl, 4), ...le(off, 4), 0, 0])];
}
function encodeWav(channels, sr) {
  const n = channels[0].length, nc = channels.length, buf = new ArrayBuffer(44 + n * nc * 2), v = new DataView(buf); let p = 0;
  const s = t => { for (const c of t) v.setUint8(p++, c.charCodeAt(0)); }, u32 = x => { v.setUint32(p, x, true); p += 4; }, u16 = x => { v.setUint16(p, x, true); p += 2; };
  s('RIFF'); u32(36 + n * nc * 2); s('WAVE'); s('fmt '); u32(16); u16(1); u16(nc); u32(sr); u32(sr * nc * 2); u16(nc * 2); u16(16); s('data'); u32(n * nc * 2);
  for (let i = 0; i < n; i++) for (let c = 0; c < nc; c++) { const x = Math.max(-1, Math.min(1, channels[c][i])); v.setInt16(p, x < 0 ? x * 32768 : x * 32767, true); p += 2; }
  return new Uint8Array(buf);
}
function sanitize(name, fb = 'cancion') {
  let s = String(name || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/[^\x20-\x7e]/g, '').replace(/[<>:"/\\|?*]/g, '').replace(/\s+/g, ' ').trim().replace(/^\.+|\.+$/g, '');
  if (!s) s = fb; if (/^(CON|PRN|AUX|NUL|COM\d|LPT\d)$/i.test(s)) s = '_' + s; return s.slice(0, 100).trim();
}
/* Paquete final: comprueba de nuevo los archivos escritos */
function buildPackage(chart, info, audio, an) {
  const meta = { title: sanitize(info.title, 'Cancion'), artist: sanitize(info.artist, 'Desconocido'), album: info.album ? sanitize(info.album, '') : '', genre: info.genre, year: info.year };
  const chorus = an && an.sections.find(s => s.kind === 'chorus'); meta.previewStart = chorus ? chorus.start : (info.duration || 60) * 0.35;
  const rep = validateChart(chart, info.duration);
  if (!rep.ok) { const e = new Error('La chart tiene errores que impedirían jugarla.'); e.report = rep; throw e; }
  const baked = bakeOffset(chart);
  const chartTxt = writeChart(baked, meta, audio.name), mid = writeMidi(baked, meta), ini = writeIni(meta, info.duration * 1000, baked);
  // verificación de integridad leyendo lo escrito
  const parsed = parseChart(chartTxt), problems = [];
  if (!(parsed.Song || []).some(([k]) => k === 'Resolution')) problems.push('notes.chart sin Resolution.');
  if (!(parsed.SyncTrack || []).some(([k, v]) => k === '0' && v.startsWith('B '))) problems.push('notes.chart sin tempo en 0.');
  const mg = readMidiGuitar(mid);
  for (const d of DIFFS) {
    const back = (parsed[d + 'Single'] || []).filter(([, v]) => v.startsWith('N ')).map(([k, v]) => { const p = v.split(' '); return [+k, +p[1], +p[2]]; }).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    if (JSON.stringify(back) !== JSON.stringify(baked.notes[d])) problems.push(`notes.chart: ${d} no coincide con la chart.`);
    if (mg[d].length !== baked.notes[d].length) problems.push(`notes.mid: ${d} no coincide.`);
    const at = d => baked.notes[d].length ? baked.tempo.timeAt(baked.notes[d].at(-1)[0]) : 0;
    if (Math.abs(at(d) - chart.audioTime(chart.notes[d].length ? chart.notes[d].at(-1)[0] : 0)) > 0.002) problems.push(`Offset mal aplicado en ${d}.`);
  }
  if (problems.length) { const e = new Error('El paquete no pasó la verificación: ' + problems.join(' ')); e.report = rep; throw e; }
  const folder = sanitize(`${meta.artist} - ${meta.title}`);
  const enc = s => new TextEncoder().encode(s);
  const files = [{ name: `${folder}/notes.chart`, data: enc(chartTxt) }, { name: `${folder}/notes.mid`, data: mid }, { name: `${folder}/song.ini`, data: enc(ini) }, { name: `${folder}/${audio.name}`, data: audio.data }];
  if (info.cover && info.cover.data) files.push({ name: `${folder}/album.${/png/.test(info.cover.mime) ? 'png' : 'jpg'}`, data: info.cover.data });
  files.push({ name: `${folder}/gh3live_report.json`, data: enc(JSON.stringify({ app: 'GH3Live Converter Web', bpm: chart.meta.bpm, offsetMs: Math.round(chart.offset * 1000), notes: rep.counts, issues: rep.issues, sync: an ? syncReport(chart, an) : null }, null, 2)) });
  return { folder, files, report: rep, zipParts: makeZip(files) };
}

/* ---------- metadatos ID3v2 ---------- */
function readID3(bytes) {
  const out = {}; if (bytes.length < 10 || bytes[0] !== 0x49 || bytes[1] !== 0x44 || bytes[2] !== 0x33) return out;
  const ver = bytes[3], syn = (a, i) => (a[i] & 127) << 21 | (a[i + 1] & 127) << 14 | (a[i + 2] & 127) << 7 | (a[i + 3] & 127), size = syn(bytes, 6) + 10;
  let p = 10; if (bytes[5] & 0x40) p += ver === 4 ? syn(bytes, 10) : (bytes[10] << 24 | bytes[11] << 16 | bytes[12] << 8 | bytes[13]) + 4;
  const dec = (enc, b) => { try { if (enc === 1 || enc === 2) return new TextDecoder(enc === 1 ? 'utf-16' : 'utf-16be').decode(b).replace(/\0/g, ''); return new TextDecoder(enc === 3 ? 'utf-8' : 'latin1').decode(b).replace(/\0/g, ''); } catch (e) { return ''; } };
  const map = { TIT2: 'title', TPE1: 'artist', TALB: 'album', TCON: 'genre', TYER: 'year', TDRC: 'year', TT2: 'title', TP1: 'artist', TAL: 'album', TCO: 'genre', TYE: 'year' };
  while (p + 10 < Math.min(size, bytes.length)) {
    const short = ver === 2, id = String.fromCharCode(...bytes.slice(p, p + (short ? 3 : 4))); if (!/^[A-Z0-9]{3,4}$/.test(id)) break;
    const len = short ? (bytes[p + 3] << 16 | bytes[p + 4] << 8 | bytes[p + 5]) : ver === 4 ? syn(bytes, p + 4) : (bytes[p + 4] << 24 | bytes[p + 5] << 16 | bytes[p + 6] << 8 | bytes[p + 7]);
    const body = bytes.slice(p + (short ? 6 : 10), p + (short ? 6 : 10) + len);
    if (map[id] && body.length) out[map[id]] = dec(body[0], body.slice(1)).trim();
    if ((id === 'APIC' || id === 'PIC') && body.length > 4) { let i = 1, mime; if (short) { mime = 'image/' + String.fromCharCode(...body.slice(1, 4)).toLowerCase(); i = 4; } else { const z = body.indexOf(0, 1); mime = String.fromCharCode(...body.slice(1, z)); i = z + 1; } i++; const enc = body[0]; if (enc === 1 || enc === 2) { while (i + 1 < body.length && !(body[i] === 0 && body[i + 1] === 0)) i += 2; i += 2; } else { while (i < body.length && body[i] !== 0) i++; i++; } out.cover = { mime: /png/i.test(mime) ? 'image/png' : 'image/jpeg', data: body.slice(i) }; }
    p += (short ? 6 : 10) + len;
  }
  if (out.genre) out.genre = out.genre.replace(/^\(\d+\)/, '').trim() || 'rock';
  if (out.year) out.year = out.year.slice(0, 4);
  return out;
}

const GH = { SR, RES, DIFFS, DIFF_ES, CFG, TempoMap, buildTempoMap, analyze, Chart, generateChart, syncReport, correctTiming, mergeNotes, setConstantBpm, bakeOffset, retime, validateChart, writeChart, parseChart, writeMidi, readMidiGuitar, writeIni, makeZip, crc32, encodeWav, sanitize, buildPackage, readID3, median, nearest, searchsorted };
root.GH = GH; if (typeof module !== 'undefined') module.exports = GH;
/* Worker: recibe {y} y devuelve el análisis con progreso */
if (typeof WorkerGlobalScope !== 'undefined' && root instanceof WorkerGlobalScope) {
  root.onmessage = async ev => { try { const an = await analyze(ev.data.y, (f, m) => root.postMessage({ type: 'progress', f, m })); root.postMessage({ type: 'done', an }); } catch (e) { root.postMessage({ type: 'error', msg: e.message || String(e) }); } };
}
})(typeof self !== 'undefined' ? self : globalThis);
