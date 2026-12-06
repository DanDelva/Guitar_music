/* GH3Live (Guitar Hero III, Xbox 360) en el navegador: port de gh3live/core/gh3xbox.py,
   que a su vez porta partes de Onyx Music Game Toolkit (mtolly, GPL v3). Ver CREDITOS.md. */
(function (root) {
'use strict';
const GH = root.GH, DIFFS = GH.DIFFS;
const TITLE_ID = 0x415607F7;
const MP3_DELAY_S = 1105 / 48000; // retraso del codificador LAME; GH3 no lo descuenta: se recorta del audio
const enc = s => new TextEncoder().encode(s);
const latin1 = s => Uint8Array.from(String(s), c => c.charCodeAt(0) & 255);

/* ---------- utilidades binarias ---------- */
class Buf {
  constructor(n = 1 << 16) { this.a = new Uint8Array(n); this.n = 0; this.v = new DataView(this.a.buffer); }
  grow(k) { if (this.n + k <= this.a.length) return; let m = this.a.length * 2; while (m < this.n + k) m *= 2; const b = new Uint8Array(m); b.set(this.a.subarray(0, this.n)); this.a = b; this.v = new DataView(b.buffer); }
  u8(x) { this.grow(1); this.a[this.n++] = x & 255; }
  bytes(b) { this.grow(b.length); this.a.set(b, this.n); this.n += b.length; }
  u32(x) { this.grow(4); this.v.setUint32(this.n, x >>> 0); this.n += 4; }
  i32(x) { this.grow(4); this.v.setInt32(this.n, x | 0); this.n += 4; }
  f32(x) { this.grow(4); this.v.setFloat32(this.n, x); this.n += 4; }
  u32le(x) { this.grow(4); this.v.setUint32(this.n, x >>> 0, true); this.n += 4; }
  u16le(x) { this.grow(2); this.v.setUint16(this.n, x, true); this.n += 2; }
  set32(p, x) { this.v.setUint32(p, x >>> 0); }
  zeros(k) { this.grow(k); this.n += k; }
  pad4() { while (this.n % 4) this.u8(0); }
  out() { return this.a.slice(0, this.n); }
}
const concat = parts => { const n = parts.reduce((s, p) => s + p.length, 0), o = new Uint8Array(n); let k = 0; for (const p of parts) { o.set(p, k); k += p.length; } return o; };
const utf16be = s => { const o = new Uint8Array(s.length * 2); for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); o[2 * i] = c >> 8; o[2 * i + 1] = c & 255; } return o; };

/* ---------- claves QB (CRC32 de Neversoft) ---------- */
function K(s) { if (typeof s === 'number') return s >>> 0; const b = latin1(String(s).toLowerCase()); return (GH.crc32(b) ^ 0xFFFFFFFF) >>> 0; }

/* ---------- SHA-1 (síncrono) ---------- */
function sha1(bytes) {
  const l = bytes.length, nb = ((l + 8) >> 6) + 1, w = new Uint32Array(nb * 16);
  for (let i = 0; i < l; i++) w[i >> 2] |= bytes[i] << (24 - (i & 3) * 8);
  w[l >> 2] |= 0x80 << (24 - (l & 3) * 8); w[nb * 16 - 1] = l * 8; w[nb * 16 - 2] = Math.floor(l / 0x20000000);
  let h0 = 0x67452301, h1 = 0xEFCDAB89, h2 = 0x98BADCFE, h3 = 0x10325476, h4 = 0xC3D2E1F0; const x = new Uint32Array(80);
  for (let b = 0; b < nb * 16; b += 16) {
    for (let t = 0; t < 16; t++) x[t] = w[b + t];
    for (let t = 16; t < 80; t++) { const v = x[t - 3] ^ x[t - 8] ^ x[t - 14] ^ x[t - 16]; x[t] = (v << 1) | (v >>> 31); }
    let a = h0, bb = h1, c = h2, d = h3, e = h4;
    for (let t = 0; t < 80; t++) {
      const f = t < 20 ? (bb & c) | (~bb & d) : t < 40 ? bb ^ c ^ d : t < 60 ? (bb & c) | (bb & d) | (c & d) : bb ^ c ^ d;
      const k = t < 20 ? 0x5A827999 : t < 40 ? 0x6ED9EBA1 : t < 60 ? 0x8F1BBCDC : 0xCA62C1D6;
      const tmp = (((a << 5) | (a >>> 27)) + f + e + k + x[t]) >>> 0; e = d; d = c; c = (bb << 30) | (bb >>> 2); bb = a; a = tmp;
    }
    h0 = (h0 + a) >>> 0; h1 = (h1 + bb) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0; h4 = (h4 + e) >>> 0;
  }
  const o = new Uint8Array(20), dv = new DataView(o.buffer); [h0, h1, h2, h3, h4].forEach((h, i) => dv.setUint32(4 * i, h)); return o;
}

/* ---------- QB ---------- */
const ITEM = { integer: 1, float: 2, string: 3, stringw: 4, floats2: 5, floats3: 6, struct: 0x0A, array: 0x0C, qbkey: 0x0D, qbkeystring: 0x1A, qs: 0x1C };
const ITEM_NAME = Object.fromEntries(Object.entries(ITEM).map(([k, v]) => [v, k]));
const QB_HEADER = [0x1C, 0x08, 0x02, 0x04, 0x10, 0x04, 0x08, 0x0C, 0x0C, 0x08, 0x02, 0x04, 0x14, 0x02, 0x04, 0x0C, 0x10, 0x10, 0x0C, 0x00];
function putQB(sections) {
  const w = new Buf();
  const tw = (a, b, c, d) => { w.u8(a); w.u8(b); w.u8(c); w.u8(d); };
  const reserve = () => { const p = w.n; w.u32(0xDEADBEEF); return p; };
  const fill = p => w.set32(p, w.n);
  const floats = fs => { tw(0, 1, 0, 0); fs.forEach(f => w.f32(f)); };
  const strBytes = (kind, v) => kind === 'string' ? concat([v instanceof Uint8Array ? v : latin1(v), [0]]) : utf16be(v + '\0');
  function array(ary) { const p1 = reserve(), p2 = reserve(); fill(p1); sub(ary); return p2; }
  function sub(ary) {
    const kind = ary[0], xs = ary[1] || [];
    if (kind === 'empty' || !xs.length) { tw(0, 1, 0, 0); w.u32(0); w.u32(0); return; }
    tw(0, 1, ITEM[kind], 0); w.u32(xs.length); if (xs.length !== 1) fill(reserve());
    const ptrs = fn => { const ps = xs.map(() => reserve()); xs.forEach((x, i) => { fill(ps[i]); fn(x); }); };
    if (kind === 'qbkey' || kind === 'qbkeystring') xs.forEach(k => w.u32(K(k)));
    else if (kind === 'integer') xs.forEach(n => w.i32(n));
    else if (kind === 'qs') xs.forEach(n => w.u32(n));
    else if (kind === 'float') xs.forEach(f => w.f32(f));
    else if (kind === 'struct') ptrs(struct);
    else if (kind === 'array') ptrs(sub);
    else if (kind === 'floats2' || kind === 'floats3') ptrs(floats);
    else if (kind === 'string' || kind === 'stringw') { ptrs(s => w.bytes(strBytes(kind, s))); w.pad4(); }
    else throw new Error('QB: ' + kind);
  }
  function struct(items) {
    tw(0, 0, 1, 0); let prev = reserve();
    for (const [kind, key, val] of items) {
      fill(prev); tw(0, 0x80 | ITEM[kind], 0, 0); w.u32(K(key));
      if (kind === 'qbkey' || kind === 'qbkeystring') { w.u32(K(val)); prev = reserve(); }
      else if (kind === 'qs') { w.u32(val); prev = reserve(); }
      else if (kind === 'integer') { w.i32(val); prev = reserve(); }
      else if (kind === 'float') { w.f32(val); prev = reserve(); }
      else if (kind === 'string' || kind === 'stringw') { const st = reserve(); prev = reserve(); fill(st); w.bytes(strBytes(kind, val)); w.pad4(); }
      else if (kind === 'floats2' || kind === 'floats3') { const st = reserve(); prev = reserve(); fill(st); floats(val); }
      else if (kind === 'array') prev = array(val);
      else if (kind === 'struct') { const p1 = reserve(); prev = reserve(); fill(p1); struct(val); }
      else throw new Error('QB: ' + kind);
    }
    w.set32(prev, 0);
  }
  w.u32(0); const psize = reserve(); w.bytes(QB_HEADER);
  for (const s of sections) {
    const [kind, key, fid] = s, t = { integer: 1, float: 2, stringw: 4, script: 7, struct: 0x0A, array: 0x0C, qbkey: 0x0D, qbkeystring: 0x1A, qs: 0x1C }[kind];
    tw(0, 0x20, t, 0); w.u32(K(key)); w.u32(K(fid));
    if (kind === 'integer') { w.i32(s[3]); w.u32(0); }
    else if (kind === 'float') { w.f32(s[3]); w.u32(0); }
    else if (kind === 'qbkey' || kind === 'qbkeystring') { w.u32(K(s[3])); w.u32(0); }
    else if (kind === 'qs') { w.u32(s[3]); w.u32(0); }
    else if (kind === 'array') w.set32(array(s[3]), 0);
    else if (kind === 'struct') { const p = reserve(); w.u32(0); fill(p); struct(s[3]); }
    else if (kind === 'stringw') { const p = reserve(); w.u32(0); fill(p); w.bytes(utf16be(s[3] + '\0')); w.pad4(); }
    else if (kind === 'script') { const [ck, ds, data] = s[3], p = reserve(); w.u32(0); fill(p); w.u32(ck); w.u32(ds); w.u32(data.length); w.bytes(data); w.pad4(); }
  }
  w.set32(psize, w.n);
  return w.out();
}
function parseQB(d) {
  const v = new DataView(d.buffer, d.byteOffset, d.byteLength); let maxpos = 0;
  const mark = p => { if (p > maxpos) maxpos = p; };
  const u32 = p => { mark(p + 4); return v.getUint32(p); }, i32 = p => { mark(p + 4); return v.getInt32(p); }, f32 = p => { mark(p + 4); return v.getFloat32(p); };
  const cstr = p => { let e = p; while (d[e]) e++; mark((e + 1 + 3) & ~3); return d.slice(p, e); };
  const wstr = p => { let e = p, s = ''; while (d[e] || d[e + 1]) { s += String.fromCharCode(d[e] << 8 | d[e + 1]); e += 2; } mark((e + 2 + 3) & ~3); return s; };
  const floats = (p, n) => Array.from({ length: n }, (_, i) => f32(p + 4 + 4 * i));
  const itype = p => { mark(p + 4); const b = d[p + 1]; if (b & 0x80) return b & 0x7F; if (b === 1) return d[p + 2]; throw new Error('tipo QB desconocido'); };
  function struct(p) {
    if (d[p] !== 0 || d[p + 1] !== 0 || d[p + 2] !== 1 || d[p + 3] !== 0) throw new Error('struct QB inválido');
    const items = []; let ptr = u32(p + 4), guard = 0;
    while (ptr) {
      if (++guard > 100000) throw new Error('struct QB en bucle');
      const t = itype(ptr), key = u32(ptr + 4), q = ptr + 8, kind = ITEM_NAME[t];
      if (!kind) throw new Error('item QB no soportado');
      let val;
      if (kind === 'qbkey' || kind === 'qbkeystring' || kind === 'qs') val = u32(q);
      else if (kind === 'integer') val = i32(q);
      else if (kind === 'float') val = f32(q);
      else if (kind === 'string') val = cstr(u32(q));
      else if (kind === 'stringw') val = wstr(u32(q));
      else if (kind === 'floats2' || kind === 'floats3') val = floats(u32(q), kind === 'floats2' ? 2 : 3);
      else if (kind === 'array') val = sub(u32(q));
      else if (kind === 'struct') val = struct(u32(q));
      items.push([kind, key, val]); ptr = u32(q + 4);
    }
    return items;
  }
  function sub(p) {
    const t = d[p + 2]; mark(p + 4); const n = u32(p + 4);
    if (t === 0 || n === 0) { u32(p + 8); return ['empty']; }
    const kind = ITEM_NAME[t], q = n !== 1 ? u32(p + 8) : p + 8, idx = Array.from({ length: n }, (_, i) => q + 4 * i);
    if (kind === 'qbkey' || kind === 'qbkeystring' || kind === 'qs') return [kind, idx.map(u32)];
    if (kind === 'integer') return [kind, idx.map(i32)];
    if (kind === 'float') return [kind, idx.map(f32)];
    const ptrs = idx.map(u32);
    if (kind === 'struct') return [kind, ptrs.map(struct)];
    if (kind === 'array') return [kind, ptrs.map(sub)];
    if (kind === 'floats2' || kind === 'floats3') return [kind, ptrs.map(x => floats(x, kind === 'floats2' ? 2 : 3))];
    if (kind === 'string') return [kind, ptrs.map(cstr)];
    if (kind === 'stringw') return [kind, ptrs.map(wstr)];
    throw new Error('array QB no soportado');
  }
  const size = v.getUint32(4), end = Math.min(size, d.length), out = []; let pos = 28;
  while (pos + 12 <= end) {
    const b = d[pos + 1], t = d[pos + 2]; if (b !== 0x20 && b !== 0x04) throw new Error('sección QB inválida');
    const key = u32(pos + 4), fid = u32(pos + 8), q = pos + 12; maxpos = q;
    if (t === 1) { out.push(['integer', key, fid, i32(q)]); u32(q + 4); }
    else if (t === 2) { out.push(['float', key, fid, f32(q)]); u32(q + 4); }
    else if (t === 0x0D || t === 0x1A) { out.push([t === 0x0D ? 'qbkey' : 'qbkeystring', key, fid, u32(q)]); u32(q + 4); }
    else if (t === 0x1C) { out.push(['qs', key, fid, u32(q)]); u32(q + 4); }
    else if (t === 0x0C) { out.push(['array', key, fid, sub(u32(q))]); u32(q + 4); }
    else if (t === 0x0A) out.push(['struct', key, fid, struct(u32(q))]);
    else if (t === 4) out.push(['stringw', key, fid, wstr(u32(q))]);
    else if (t === 7) { const p = u32(q), ck = u32(p), ds = u32(p + 4), cs = u32(p + 8); out.push(['script', key, fid, [ck, ds, d.slice(p + 12, p + 12 + cs)]]); mark(p + 12 + ((cs + 3) & ~3)); }
    else throw new Error('sección QB no soportada');
    pos = (maxpos + 3) & ~3;
  }
  return out;
}

/* ---------- PAK ---------- */
function buildPak(nodes) {
  const padLen = n => 0x10 + Math.ceil(n / 16) * 16, w = new Buf(); let pos = 0x1000;
  nodes.forEach(([ft, fk, fc, data], i) => { w.u32(K(ft)); w.u32((pos - 32 * i) >>> 0); w.u32(data.length); w.u32(0); w.u32(K(fk)); w.u32(K(fc)); w.u32(0); w.u32(0); pos = padLen(pos + data.length); });
  if (w.n > 0x1000) throw new Error('Demasiados archivos en el PAK.');
  w.zeros(0x1000 - w.n);
  for (const [, , , data] of nodes) { w.bytes(data); w.zeros(padLen(data.length) - data.length); }
  const end = new Uint8Array(0xCF0).fill(0xAB); w.bytes(end); return w.out();
}
const lastNode = () => ['.last', 'chunk.last', 'chunk', new Uint8Array([0xAB, 0xAB, 0xAB, 0xAB])];
function splitPak(p) {
  const v = new DataView(p.buffer, p.byteOffset, p.byteLength), out = [], last = K('.last');
  for (let i = 0; 32 * i + 32 <= p.length; i++) { const o = 32 * i, ft = v.getUint32(o); if (ft === last || ft === 0) break; const start = v.getUint32(o + 4) + o, size = v.getUint32(o + 8); out.push([ft, v.getUint32(o + 16), v.getUint32(o + 20), p.slice(start, start + size)]); }
  return out;
}

/* ---------- cifrado y FSB3 ---------- */
const REV = Uint8Array.from({ length: 256 }, (_, i) => { let r = 0; for (let b = 0; b < 8; b++) if (i & (1 << b)) r |= 1 << (7 - b); return r; });
const CIPHER = latin1('5atu6w4zaw');
const gh3Encrypt = d => { const o = new Uint8Array(d.length); for (let i = 0; i < d.length; i++) o[i] = REV[d[i]] ^ CIPHER[i % 10]; return o; };
const gh3Decrypt = d => { const o = new Uint8Array(d.length); for (let i = 0; i < d.length; i++) o[i] = REV[d[i] ^ CIPHER[i % 10]]; return o; };
function buildFSB3(streams) {
  const w = new Buf(); w.bytes(latin1('FSB3')); w.u32le(streams.length); w.u32le(80 * streams.length); w.u32le(streams.reduce((s, x) => s + x.data.length, 0)); w.u32le(0x30001); w.u32le(0);
  for (const s of streams) {
    w.u16le(80); const nm = latin1(s.name).slice(0, 30); w.bytes(nm); w.zeros(30 - nm.length);
    [s.frames, s.data.length, 0, Math.max(0, s.frames - 1), 0x240, s.rate].forEach(x => w.u32le(x));
    [255, 128, 255, s.channels].forEach(x => w.u16le(x)); w.u32(0x803F); w.u32(0x401C46); w.u32le(0); w.u32le(0);
  }
  streams.forEach(s => w.bytes(s.data)); return w.out();
}
function parseFSB3(f) {
  const v = new DataView(f.buffer, f.byteOffset, f.byteLength), n = v.getUint32(4, true), hs = v.getUint32(8, true), out = []; let p = 24;
  for (let i = 0; i < n; i++) { out.push({ frames: v.getUint32(p + 32, true), size: v.getUint32(p + 36, true), rate: v.getUint32(p + 52, true), channels: v.getUint16(p + 62, true) }); p += v.getUint16(p, true); }
  let q = 24 + hs; for (const s of out) { s.data = f.slice(q, q + s.size); q += s.size; } return out;
}

/* ---------- MP3 (lamejs) con cabecera Info ---------- */
async function encodeMp3(L, R, lame, progress) {
  const e = new lame.Mp3Encoder(2, 48000, 128), parts = [], n = L.length, blk = 1152 * 20;
  const toI16 = (src, a, b) => { const o = new Int16Array(b - a); for (let i = a; i < b; i++) { const x = Math.max(-1, Math.min(1, src[i])); o[i - a] = x < 0 ? x * 32768 : x * 32767; } return o; };
  for (let a = 0; a < n; a += blk) {
    const b = Math.min(n, a + blk), out = e.encodeBuffer(toI16(L, a, b), toI16(R, a, b)); if (out.length) parts.push(new Uint8Array(out.buffer, out.byteOffset, out.length).slice());
    if ((a / blk) % 50 === 0) { if (progress) progress(a / n); await new Promise(r => setTimeout(r, 0)); }
  }
  const fl = e.flush(); if (fl.length) parts.push(new Uint8Array(fl.buffer, fl.byteOffset, fl.length).slice());
  const mp3 = concat(parts);
  // contar tramas MPEG y crear una trama «Info» (como el Xing/Info de LAME) al principio
  let frames = 0, i = 0, hdr = null;
  while (i + 4 <= mp3.length) {
    if (mp3[i] !== 0xFF || (mp3[i + 1] & 0xE0) !== 0xE0) { i++; continue; }
    const br = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320][mp3[i + 2] >> 4], sr = [44100, 48000, 32000][(mp3[i + 2] >> 2) & 3], pad = (mp3[i + 2] >> 1) & 1;
    if (!br || !sr) { i++; continue; }
    if (!hdr) hdr = mp3.slice(i, i + 4);
    frames++; i += Math.floor(144 * br * 1000 / sr) + pad;
  }
  const size = 384, info = new Uint8Array(size); info.set(hdr || [0xFF, 0xFB, 0x94, 0x64]); info[2] = 0x94; info[1] = 0xFB;
  const tag = 4 + 32; info.set(latin1('Info'), tag); const dv = new DataView(info.buffer); dv.setUint32(tag + 4, 3); dv.setUint32(tag + 8, frames); dv.setUint32(tag + 12, mp3.length + size);
  return { data: concat([info, mp3]), frames: frames * 1152 };
}

/* ---------- chart -> QB de GH3 ---------- */
function shortName(num, title, artist) { const part = s => String(s || '').toLowerCase().replace(/[^a-z0-9]/g, ''); return ('o' + num + '_' + part(title) + '_' + part(artist)).slice(0, 26).replace(/_+$/, ''); }
function songNumber(title, artist) { return 1000000000 + GH.crc32(enc(`${title}\0${artist}`)) % 1000000000; }
class Timing {
  constructor(chart, audioLen) {
    const tm = chart.tempo, res = tm.res; this.tm = tm; this.res = res; this.iv = tm.timeAt(2 * res) - tm.timeAt(res);
    const meter = tm.timeSigs.at(-1)[1]; let first = Infinity; for (const d of DIFFS) for (const n of chart.notes[d]) first = Math.min(first, n[0]); if (!isFinite(first)) first = 0;
    const need = Math.max(0, 3 - tm.timeAt(first)), k = need > 0 ? meter * Math.ceil(need / (meter * this.iv) - 1e-9) : 0;
    this.preBeats = k; this.pad = k * this.iv; this.endS = this.pad + audioLen; this.meter = meter;
  }
  sec(t) { return this.tm.timeAt(t) + this.pad; }
  ms(t) { return Math.floor(this.sec(t) * 1000); }
  bars() {
    const tm = this.tm, res = this.res, bars = [], sigs = [], ts = tm.timeSigs;
    for (let j = 0; j < this.preBeats; j++) bars.push(Math.floor(j * this.iv * 1000));
    if (this.preBeats) sigs.push([0, this.meter, 4]);
    let done = false;
    for (let i = 0; i < ts.length && !done; i++) {
      const [st, num, ex] = ts[i], endT = i + 1 < ts.length ? ts[i + 1][0] : null, unit = res * 4 / 2 ** ex; sigs.push([this.ms(st), num, 2 ** ex]);
      for (let tk = st; endT === null || tk < endT; tk += num * unit) {
        for (let b = 0; b < num; b++) { const t = tk + b * unit; bars.push(this.ms(t)); if (this.sec(t) >= this.endS) { done = true; break; } }
        if (done || (endT === null && this.sec(tk) > this.endS + 60)) { done = true; break; }
      }
    }
    const out = []; for (const b of bars) if (!out.length || b > out.at(-1)) { out.push(b); if (b >= Math.floor(this.endS * 1000)) break; }
    if (out[0] !== 0) out.unshift(0);
    const sg = []; for (const s of sigs) { if (!sg.length || s[0] > sg.at(-1)[0]) sg.push(s); else sg[sg.length - 1] = s; }
    return [out, sg];
  }
}
function makeMidQB(chart, id, tm) {
  const fk = K(`songs\\${id}.mid.qb`), secs = [], sec = (sfx, ary) => secs.push(['array', K(id + sfx), fk, ary]);
  const triples = rows => rows.length ? ['array', rows.map(r => ['integer', r])] : ['empty'], ints = xs => xs.length ? ['integer', xs] : ['empty'];
  const trim = Math.floor(Math.floor(tm.iv / 2 * 1000) / 2), endMs = Math.floor(tm.endS * 1000);
  const notesOf = d => { const by = new Map(); for (const n of chart.notes[d]) { if (!by.has(n[0])) by.set(n[0], []); by.get(n[0]).push(n); } return [...by.keys()].sort((a, b) => a - b).map(t => { const g = by.get(t), len = Math.max(...g.map(n => n[2])), pos = tm.ms(t); return [pos, len ? tm.ms(t + len) - pos + trim : 1, g.reduce((b, n) => b | (1 << n[1]), 0)]; }); };
  const spans = d => { const ticks = [...new Set(chart.notes[d].map(n => n[0]))]; return (chart.sp[d] || []).map(([t, l]) => [tm.ms(t), tm.ms(t + l) - tm.ms(t), ticks.filter(x => x >= t && x < t + l).length]); };
  const NAMES = { Easy: 'easy', Medium: 'medium', Hard: 'hard', Expert: 'expert' };
  for (const pre of ['', 'rhythm_', 'guitarcoop_', 'rhythmcoop_']) for (const d of DIFFS) {
    const name = pre + NAMES[d]; let notes = [], sp = [];
    if (pre === '') { notes = notesOf(d); sp = spans(d); } else if (pre === 'rhythm_') notes = [[endMs, 1, 1]];
    sec('_song_' + name, ints(notes.flat())); sec('_' + name + '_star', triples(sp)); sec('_' + name + '_starbattlemode', triples(sp));
  }
  ['_faceoffp1', '_faceoffp2', '_bossbattlep1', '_bossbattlep2'].forEach(s => sec(s, ['empty']));
  const [bars, sigs] = tm.bars(); sec('_timesig', triples(sigs)); sec('_fretbars', ints(bars));
  const markers = chart.sections.slice().sort((a, b) => a[0] - b[0]).map(s => [['integer', 'time', tm.ms(s[0])], ['stringw', 'marker', String(s[1] || 'Section').replace(/[^\x20-\x7e]/g, '') || 'Section']]);
  sec('_markers', markers.length ? ['struct', markers] : ['empty']);
  const bg = ['_scripts', '_anim', '_triggers', '_cameras', '_lightshow', '_crowd', '_drums', '_performance'];
  bg.forEach(b => sec(b + '_notes', ['empty'])); bg.forEach(b => sec(b, ['empty']));
  return [fk, secs];
}
const songProps = (id, title, artist, year) => [['qbkey', 'checksum', K(id)], ['string', 'name', latin1(id)], ['stringw', 'title', title], ['stringw', 'artist', artist], ['stringw', 'year', year ? ', ' + year : ''],
  ['qbkeystring', 'artist_text', 'artist_text_by'], ['integer', 'original_artist', 1], ['qbkey', 'version', 'gh3'], ['integer', 'leaderboard', 1], ['integer', 'gem_offset', 0], ['integer', 'input_offset', 0],
  ['qbkey', 'singer', 'none'], ['qbkey', 'keyboard', 'false'], ['integer', 'band_playback_volume', 0], ['integer', 'guitar_playback_volume', 0], ['string', 'countoff', latin1('HiHat01')], ['integer', 'rhythm_track', 0]];
const TIER = { '': 'Downloaded songs', _f: 'Chansons téléchargées', _g: 'Heruntergel. Songs', _i: 'Canzoni scaricate', _s: 'Temas descargados' };
function textPak(dl, songs, lang = '', others = []) {
  const u1 = K(`1o99lm\\${dl}.qb`), u2 = K(`7buqvk${dl}`), ids = songs.map(s => s[0]);
  const qb = putQB([['struct', 'GH3_Download_Songs', u1, [['string', 'prefix', latin1('download')], ['integer', 'num_tiers', 1], ['struct', 'tier1', [['stringw', 'title', TIER[lang] || TIER['']], ['array', 'songs', ['qbkey', ids]], ['qbkey', 0, 'unlockall'], ['qbkey', 'level', 'load_z_artdeco']]]]],
    ['array', 'download_songlist', u1, ['qbkey', ids]], ['struct', 'download_songlist_props', u1, songs.map(([k, items]) => ['struct', k, items])]]);
  return buildPak([...others, ['.qb', u1, u2, qb], lastNode()]);
}
const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const MYSTERY = '/*MYSTERY_B64*/';
const mysteryPak = (dl, script) => buildPak([['.qb', K(`1ni76fm\\${dl}.qb`), K(dl), script || b64(MYSTERY)], lastNode()]);
function datFile(id, fsbLen, n) { const w = new Buf(); w.u32(n); w.u32(fsbLen); ['preview', 'song', 'guitar', 'rhythm'].slice(0, n).forEach((s, i) => { w.u32(K(`${id}_${s}`)); w.u32(i); w.u32(0); w.u32(0); w.u32(0); }); return w.out(); }

/* ---------- STFS LIVE ---------- */
const realBlock = b => b + (b >= 0xAA ? Math.floor(b / 0xAA) + 1 : 0) + (b >= 0x70E4 ? Math.floor(b / 0x70E4) + 1 : 0);
const l0Real = k => k === 0 ? -1 : realBlock(k * 0xAA) - 1;
function thumbPng(size = 64) {
  const cols = [[46, 204, 113], [239, 68, 68], [250, 204, 21], [59, 130, 246], [251, 146, 60]], raw = new Uint8Array(size * (1 + 3 * size));
  for (let y = 0; y < size; y++) { raw[y * (1 + 3 * size)] = 0; for (let x = 0; x < size; x++) { let px = [20, 17, 31]; cols.forEach((c, i) => { const cx = size * (0.14 + 0.18 * i), cy = size * (0.62 - 0.08 * (i % 2)); if ((x - cx) ** 2 + (y - cy) ** 2 <= (size * 0.075) ** 2) px = c; }); if (y > size * 0.2 && y < size * 0.27 && x > size * 0.1 && x < size * 0.9) px = [255, 61, 90]; raw.set(px, y * (1 + 3 * size) + 1 + 3 * x); } }
  const z = new Buf(); z.u8(0x78); z.u8(0x01); for (let p = 0; p < raw.length; p += 65535) { const n = Math.min(65535, raw.length - p); z.u8(p + n >= raw.length ? 1 : 0); z.u8(n & 255); z.u8(n >> 8); z.u8(~n & 255); z.u8((~n >> 8) & 255); z.bytes(raw.subarray(p, p + n)); }
  let a = 1, b = 0; for (const x of raw) { a = (a + x) % 65521; b = (b + a) % 65521; } z.u32(((b << 16) | a) >>> 0);
  const chunk = (t, d) => { const w = new Buf(); w.u32(d.length); const td = concat([latin1(t), d]); w.bytes(td); w.u32(GH.crc32(td)); return w.out(); };
  const ih = new Buf(); ih.u32(size); ih.u32(size); [8, 2, 0, 0, 0].forEach(x => ih.u8(x));
  return concat([new Uint8Array([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]), chunk('IHDR', ih.out()), chunk('IDAT', z.out()), chunk('IEND', new Uint8Array(0))]);
}
function buildStfsLive(files, names, titleName = 'Guitar Hero 3') {
  const thumb = thumbPng(), listBlocks = Math.floor((files.length + 1) / 64) + 1, fb = files.map(([, d]) => d.length ? Math.ceil(d.length / 0x1000) : 0), total = listBlocks + fb.reduce((s, x) => s + x, 0);
  if (total >= 0x70E4) throw new Error('Paquete demasiado grande.');
  const ent = new Uint8Array(listBlocks * 0x1000), ev = new DataView(ent.buffer); let first = listBlocks;
  files.forEach(([name, data], i) => {
    const o = i * 64, nm = latin1(name); if (nm.length > 0x28) throw new Error('Nombre demasiado largo: ' + name);
    ent.set(nm, o); ent[o + 0x28] = nm.length | 0x40; const nb = fb[i], le3 = (p, x) => { ent[p] = x & 255; ent[p + 1] = (x >> 8) & 255; ent[p + 2] = (x >> 16) & 255; };
    le3(o + 0x29, nb); le3(o + 0x2C, nb); le3(o + 0x2F, nb ? first : 0); ev.setInt16(o + 0x32, -1); ev.setUint32(o + 0x34, data.length); ev.setUint32(o + 0x38, 0x20006F2D, true); ev.setUint32(o + 0x3C, 0x20006F2D, true); first += nb;
  });
  const blocks = []; for (let i = 0; i < listBlocks; i++) blocks.push([ent.subarray(i * 0x1000, (i + 1) * 0x1000), i + 1 < listBlocks]);
  files.forEach(([, data], fi) => { for (let i = 0; i < fb[fi]; i++) { const c = new Uint8Array(0x1000); c.set(data.subarray(i * 0x1000, (i + 1) * 0x1000)); blocks.push([c, i + 1 < fb[fi]]); } });
  const useL1 = total >= 0xAA, maxReal = Math.max(realBlock(total - 1), useL1 ? 0xAA : -1), body = new Uint8Array((maxReal + 2) * 0x1000), at = r => (r + 1) * 0x1000;
  blocks.forEach(([d], b) => body.set(d, at(realBlock(b))));
  const nL0 = Math.ceil(total / 0xAA);
  for (let k = 0; k < nL0; k++) { const t = at(l0Real(k)); for (let j = 0; j < 0xAA; j++) { const b = k * 0xAA + j; if (b >= total) break; const [d, hn] = blocks[b], nx = hn ? b + 1 : 0xFFFFFF; body.set(sha1(d), t + j * 0x18); body[t + j * 0x18 + 0x14] = 0x80; body[t + j * 0x18 + 0x15] = nx >> 16; body[t + j * 0x18 + 0x16] = (nx >> 8) & 255; body[t + j * 0x18 + 0x17] = nx & 255; } }
  let top;
  if (useL1) { const t1 = at(0xAA); for (let k = 0; k < nL0; k++) body.set(sha1(body.subarray(at(l0Real(k)), at(l0Real(k)) + 0x1000)), t1 + k * 0x18); new DataView(body.buffer).setInt32(t1 + 0xFF0, Math.min(0xAA * 0xAA, total)); top = body.subarray(t1, t1 + 0x1000); }
  else top = body.subarray(0, 0x1000);
  const h = new Uint8Array(0xB000), hv = new DataView(h.buffer); h.set(latin1('LIVE'));
  let p = 0x22C; const lic = [[-1, 1, 1], [-1, 1, 0]]; lic.forEach(([, bits, fl], i) => { hv.setInt32(p + 16 * i, -1); hv.setInt32(p + 16 * i + 4, -1); hv.setInt32(p + 16 * i + 8, bits); hv.setInt32(p + 16 * i + 12, fl); });
  hv.setUint32(0x340, 0xAD0E); hv.setUint32(0x344, 2); hv.setInt32(0x348, 2); hv.setUint32(0x34C, Math.floor(body.length / 2 ** 32)); hv.setUint32(0x350, body.length >>> 0); hv.setUint32(0x360, TITLE_ID);
  const d = 0x379; h[d] = 0x24; h[d + 2] = 1; hv.setInt16(d + 3, listBlocks, true); h.set(sha1(top), d + 8); hv.setInt32(d + 0x1C, total);
  for (let i = 0; i < 9; i++) h.set(utf16be(String(names[i] || '').slice(0, 0x7F)), 0x411 + i * 0x100);
  h.set(utf16be(titleName), 0x1691); h[0x1711] = 0xC0; hv.setInt32(0x1712, thumb.length); hv.setInt32(0x1716, thumb.length); h.set(thumb, 0x171A); h.set(thumb, 0x171A + 0x4000);
  h.set(sha1(h.subarray(0x344, 0xB000)), 0x32C);
  return concat([h, body]);
}
class StfsReader {
  constructor(d) {
    this.d = d; const v = new DataView(d.buffer, d.byteOffset, d.byteLength); this.v = v;
    const magic = String.fromCharCode(...d.slice(0, 4)); if (!['LIVE', 'CON ', 'PIRS'].includes(magic)) throw new Error('No es un paquete de Xbox 360.');
    const hs = v.getUint32(0x340); this.shift = ((hs + 0xFFF) & 0xF000) >> 12 === 0xB ? 0 : 1; this.titleId = v.getUint32(0x360);
    this.ftCount = v.getInt16(0x37C, true); this.ftBlock = d[0x37E] | d[0x37F] << 8 | d[0x380] << 16; this.total = v.getInt32(0x395);
  }
  real(b) { let r = b; if (b >= 0xAA) r += (Math.floor(b / 0xAA) + 1) << this.shift; if (b >= 0x70E4) r += (Math.floor(b / 0x70E4) + 1) << this.shift; return r; }
  block(b) { const o = 0xC000 + this.real(b) * 0x1000; return this.d.subarray(o, o + 0x1000); }
  hashRec(b) { const s = this.shift; let t = Math.floor(b / 0xAA) * (s ? 0xAC : 0xAB); if (b >= 0xAA) t += (Math.floor(b / 0x70E4) + 1) << s; if (b >= 0x70E4) t += 1 << s; t -= 1 << s; let o = 0xC000 + t * 0x1000 + (b % 0xAA) * 0x18; if (s && this.d[o + 0x14] < 0x80) o += 0x1000; return this.d.subarray(o, o + 0x18); }
  chain(first, n, cons) { const out = []; let b = first; for (let i = 0; i < n; i++) { out.push(b); if (cons) b++; else { const r = this.hashRec(b); b = r[0x15] << 16 | r[0x16] << 8 | r[0x17]; } } return out; }
  files() {
    const raw = concat(this.chain(this.ftBlock, this.ftCount, false).map(b => this.block(b))), out = [];
    for (let i = 0; i + 64 <= raw.length; i += 64) { const e = raw.subarray(i, i + 64); if (!e[0]) break; const fl = e[0x28], le3 = p => e[p] | e[p + 1] << 8 | e[p + 2] << 16, dv = new DataView(e.buffer, e.byteOffset, 64);
      out.push({ name: String.fromCharCode(...e.subarray(0, fl & 0x3F)), dir: !!(fl & 0x80), cons: !!(fl & 0x40), blocks: le3(0x29), first: le3(0x2F), size: dv.getUint32(0x34) }); }
    return out;
  }
  read(e) { return concat(this.chain(e.first, e.blocks, e.cons).map(b => this.block(b))).slice(0, e.size); }
  rootFiles() { const o = {}; for (const e of this.files()) if (!e.dir) o[e.name] = this.read(e); return o; }
  verify() { const eq = (a, b) => a.every((x, i) => x === b[i]); if (!eq(sha1(this.d.subarray(0x344, 0xB000)), this.d.subarray(0x32C, 0x340))) return false; for (let b = 0; b < this.total; b++) if (!eq(sha1(this.block(b)), this.hashRec(b).subarray(0, 20))) return false; return true; }
}

/* ---------- paquete y cache ---------- */
async function buildGh3live(chart, info, audioBuffer, lame, progress) {
  const P = progress || (() => {}), title = info.title || 'Cancion', artist = info.artist || 'Desconocido', num = songNumber(title, artist), id = shortName(num, title, artist), dl = 'dl' + num;
  const tm = new Timing(chart, Math.max(1, audioBuffer.duration - chart.offset)), shift = tm.pad - chart.offset;
  P(0.02, 'Xbox 360: preparando audio a 48 kHz…');
  const render = async (start, len, fades) => {
    const n = Math.ceil(len * 48000), ctx = new OfflineAudioContext(2, Math.max(1, n), 48000), src = ctx.createBufferSource(), g = ctx.createGain();
    src.buffer = audioBuffer; src.connect(g); g.connect(ctx.destination);
    if (start < 0) src.start(-start, 0); else src.start(0, start);
    if (fades) { g.gain.setValueAtTime(0, 0); g.gain.linearRampToValueAtTime(1, fades[0]); g.gain.setValueAtTime(1, Math.max(fades[0], len - fades[1])); g.gain.linearRampToValueAtTime(0, len); }
    const r = await ctx.startRendering(); return [r.getChannelData(0), r.numberOfChannels > 1 ? r.getChannelData(1) : r.getChannelData(0)];
  };
  const songLen = audioBuffer.duration - chart.offset + tm.pad, [L, R] = await render(MP3_DELAY_S - shift, songLen);
  const song = await encodeMp3(L, R, lame, f => P(0.05 + 0.6 * f, 'Xbox 360: codificando MP3…'));
  const ps = Math.max(0, Math.min(info.previewStart ?? audioBuffer.duration / 2 - 15, audioBuffer.duration - 30)), [pl, pr] = await render(ps, Math.min(30, audioBuffer.duration - ps), [2, 5]);
  const prev = await encodeMp3(pl, pr, lame, f => P(0.65 + 0.15 * f, 'Xbox 360: vista previa…'));
  P(0.82, 'Xbox 360: chart en formato GH3…');
  const fsbX = gh3Encrypt(buildFSB3([{ name: 'preview.mp3', data: prev.data, frames: prev.frames, rate: 48000, channels: 2 }, { name: 'song.mp3', data: song.data, frames: song.frames, rate: 48000, channels: 2 }]));
  const [fk, secs] = makeMidQB(chart, id, tm), props = songProps(id, title, artist, info.year);
  const files = [[`${id}.fsb.xen`, fsbX], [`${id}.dat.xen`, datFile(id, fsbX.length, 2)], [`${dl}.pak.xen`, mysteryPak(dl)], [`${dl}_text.pak.xen`, textPak(dl, [[K(id), props]], '')],
    [`${id}_song.pak.xen`, buildPak([['.qb', fk, K(id), putQB(secs)], lastNode()])], ...['_f', '_g', '_i', '_s'].map(l => [`${dl}_text${l}.pak.xen`, textPak(dl, [[K(id), props]], l)])];
  P(0.92, 'Xbox 360: empaquetando (STFS LIVE)…');
  const pkg = buildStfsLive(files, [`${title} by ${artist}`, '', `„${title}“ von ${artist}`, `${title} par ${artist}`, `${title} de ${artist}`, `${title} degli ${artist}`]);
  P(1, 'Paquete GH3Live listo');
  return { pkg, id, dl, pad: tm.pad, name: GH.sanitize(title, 'Cancion') + '_gh3live' };
}
function readPackageSongs(data) {
  const st = new StfsReader(data), langs = {}; let script = null;
  if (st.titleId !== TITLE_ID) throw new Error('No es un paquete de Guitar Hero III.');
  for (const [name, content] of Object.entries(st.rootFiles())) {
    const n = name.toLowerCase(), m = n.match(/^dl.*_text(_[fgis])?\.pak\.xen$/);
    if (m) {
      const lang = m[1] || '', L = langs[lang] = langs[lang] || { songs: [], others: [] };
      for (const node of splitPak(content)) {
        let q = null; if (node[0] === K('.qb')) { try { q = parseQB(node[3]); } catch (e) { q = null; } }
        const props = (q || []).filter(s => s[0] === 'struct' && (s[1] === K('download_songlist_props') || s[1] === K('permanent_songlist_props')));
        if (props.length) props.forEach(s => s[3].forEach(it => { if (it[0] === 'struct') L.songs.push([it[1], it[2]]); })); else L.others.push(node);
      }
    } else if (/^dl.*\.pak\.xen$/.test(n) && !n.includes('_song')) {
      const dln = n.slice(0, -8);
      for (const node of splitPak(content)) if (node[0] === K('.qb') && node[1] === K(`1ni76fm\\${dln}.qb`)) { try { for (const s of parseQB(node[3])) if (s[0] === 'integer' && s[1] === K('dlc_script_version') && (!script || s[3] > script[0])) script = [s[3], node[3]]; } catch (e) { } }
    }
  }
  return { langs, script };
}
function buildCustomCache(packages) {
  const merged = {}; Object.keys(TIER).forEach(l => merged[l] = { songs: new Map(), others: new Map() }); let script = null;
  for (const { name, data } of packages) {
    let r; try { r = readPackageSongs(data); } catch (e) { throw new Error(`«${name}» no es un paquete GH3 válido: ${e.message}`); }
    if (r.script && (!script || r.script[0] > script[0])) script = r.script;
    for (const [lang, v] of Object.entries(r.langs)) { const M = merged[lang]; if (!M) continue; v.songs.forEach(([k, it]) => { if (!M.songs.has(k)) M.songs.set(k, it); }); v.others.forEach(nd => { if (!M.others.has(nd[1])) M.others.set(nd[1], nd); }); }
  }
  if (!merged[''].songs.size) throw new Error('Ninguno de los archivos contiene canciones de GH3.');
  const key = it => { const g = k => (it.find(x => x[0] === 'stringw' && x[1] === K(k)) || [, , ''])[2].toLowerCase(); return [g('title'), g('artist')]; };
  const dl = 'dl2000000000', files = [[`${dl}.pak.xen`, mysteryPak(dl, script && script[1])]];
  for (const lang of ['', '_f', '_g', '_i', '_s']) {
    const src = merged[lang].songs.size ? merged[lang] : merged[''];
    const songs = [...src.songs.entries()].sort((a, b) => { const x = key(a[1]), y = key(b[1]); return x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : x[1] < y[1] ? -1 : x[1] > y[1] ? 1 : 0; });
    files.push([`${dl}_text${lang}.pak.xen`, textPak(dl, songs, lang, [...src.others.values()])]);
  }
  return { pkg: buildStfsLive(files, Array(6).fill('GH3 Customs Database')), count: merged[''].songs.size };
}

GH.X = { K, sha1, putQB, parseQB, buildPak, splitPak, gh3Encrypt, gh3Decrypt, buildFSB3, parseFSB3, encodeMp3, Timing, makeMidQB, songProps, textPak, mysteryPak, datFile, buildStfsLive, StfsReader, buildGh3live, readPackageSongs, buildCustomCache, TITLE_ID, thumbPng };
})(typeof self !== 'undefined' ? self : globalThis);
