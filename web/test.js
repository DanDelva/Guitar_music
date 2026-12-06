// Pruebas del motor en Node con canciones sintetizadas (tiempos de nota conocidos).
const GH = require('./core.js');
const assert = (c, m) => { if (!c) { console.error('FALLO:', m); process.exitCode = 1; } else console.log('ok  ', m); };
function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296 * 2 - 1; }; }
function hp(x, sr, fc) { const a = Math.exp(-2 * Math.PI * fc / sr); let py = 0, px = 0; return x.map(v => { const y = a * (py + v - px); px = v; py = y; return y; }); }
function synth({ bpm = 120, bars = 20, lead = 0.37, sr = GH.SR } = {}) {
  const beat = 60 / bpm, dur = lead + bars * 4 * beat + 2, y = new Float32Array(Math.ceil(dur * sr)), onsets = [];
  const put = (sig, t, g) => { const i = Math.round(t * sr); for (let k = 0; k < sig.length && i + k < y.length; k++) y[i + k] += g * sig[k]; };
  const guitar = (f, d) => { const n = Math.round(d * sr), s = new Float32Array(n), rel = Math.round(0.06 * sr); for (let i = 0; i < n; i++) { const t = i / sr; let v = 0; for (let h = 1; h < 7; h++) v += 0.6 / h * Math.sin(2 * Math.PI * f * h * t); let e = Math.exp(-t * 3) * Math.min(1, t / 0.004); if (i > n - rel) e *= ((n - i) / rel) ** 2; s[i] = v * e; } return s; };
  const kick = Float32Array.from({ length: Math.round(0.25 * sr) }, (_, i) => { const t = i / sr; return Math.sin(2 * Math.PI * (50 + 80 * Math.exp(-t * 30)) * t) * Math.exp(-t * 18); });
  const r1 = rng(1), r2 = rng(2);
  const snare = Float32Array.from({ length: Math.round(0.2 * sr) }, (_, i) => r1() * Math.exp(-i / sr * 25));
  const hat = Float32Array.from(hp(Array.from({ length: Math.round(0.05 * sr) }, (_, i) => r2() * Math.exp(-i / sr * 80)), sr, 6000));
  const riff = [82.4, 82.4, 98, 110, 82.4, 123.5, 110, 98], solo = [329.6, 392, 440, 493.9, 587.3, 523.3, 493.9, 440, 392, 440, 493.9, 587.3, 659.3, 587.3, 523.3, 493.9];
  for (let b = 0; b < bars; b++) {
    const t0 = lead + b * 4 * beat;
    for (let k = 0; k < 4; k++) { const tb = t0 + k * beat; put(k % 2 === 0 ? kick : snare, tb, k % 2 === 0 ? 0.9 : 0.5); put(hat, tb, 0.3); put(hat, tb + beat / 2, 0.2); }
    if (b >= 12 && b < 16) solo.forEach((f, k) => { const t = t0 + k * beat / 4; put(guitar(f, 0.3), t, 0.5); onsets.push(t); });
    else riff.forEach((f, k) => { const t = t0 + k * beat / 2; put(guitar(f, 0.45), t, 0.55); onsets.push(t); });
  }
  let m = 0; for (const v of y) m = Math.max(m, Math.abs(v)); for (let i = 0; i < y.length; i++) y[i] /= m * 1.1;
  return { y, onsets, bpm, beat, lead, dur };
}
const closest = (arr, t) => Math.min(...arr.map(o => Math.abs(o - t)));
(async () => {
  const s = synth();
  let t = Date.now(); const an = await GH.analyze(s.y); console.log('análisis', Date.now() - t, 'ms', 'bpm', an.bpm.toFixed(2), 'meter', an.meter, 'onsets', an.onsetTimes.length, '/', s.onsets.length);
  const errs = s.onsets.map(o => { const n = GH.nearest(an.onsetTimes, o); return n - o; });
  console.log('error mediano de ataques (ms)', (GH.median(errs) * 1000).toFixed(1));
  assert(Math.abs(an.bpm - 120) < 2, 'BPM 120');
  assert(errs.filter(e => Math.abs(e) < 0.03).length / errs.length > 0.9, '>90% de las notas reales detectadas a ±30 ms');
  console.log('secciones', an.sections.map(x => x.label + '@' + x.start.toFixed(1)).join(', '), 'solos', JSON.stringify(an.solos.map(x => x.map(v => +v.toFixed(1)))), 'riffs', an.barRepeatOf.filter(x => x >= 0).length);
  const soloStart = s.lead + 12 * 4 * s.beat;
  assert(an.solos.some(([a]) => Math.abs(a - soloStart) < 2 * s.beat), 'solo detectado');
  assert(an.barRepeatOf.filter(x => x >= 0).length >= 8, 'riffs repetidos detectados');
  const ch = GH.generateChart(an, { title: 'Prueba', artist: 'Tests' });
  const cnt = {};
  for (const d of GH.DIFFS) {
    const times = ch.notes[d].map(n => ch.audioTime(n[0])), prec = times.filter(x => closest(s.onsets, x) < 0.02).length / times.length;
    const rec = s.onsets.filter(o => Math.min(...times.map(x => Math.abs(x - o))) < 0.03).length / s.onsets.length;
    cnt[d] = new Set(ch.notes[d].map(n => n[0])).size;
    console.log(d.padEnd(7), 'notas', ch.notes[d].length, 'precisión', prec.toFixed(3), 'recall', rec.toFixed(3));
    assert(prec > 0.95, `${d}: notas sincronizadas`);
  }
  assert(cnt.Easy < cnt.Medium && cnt.Medium < cnt.Hard && cnt.Hard < cnt.Expert, 'dificultades escaladas');
  assert(Math.max(...ch.notes.Easy.map(n => n[1])) <= 2 && Math.max(...ch.notes.Medium.map(n => n[1])) <= 3, 'trastes por dificultad');
  const v = GH.validateChart(ch, an.duration); assert(v.ok, 'chart válida ' + v.issues.map(i => i.msg).join('; '));
  assert(JSON.stringify(GH.generateChart(an, {}).notes) === JSON.stringify(ch.notes), 'determinista');
  const sr0 = GH.syncReport(ch, an); console.log('sync', sr0); assert(Math.abs(sr0.medianMs) < 10, 'desfase < 10 ms');
  // offset + horneado en el mapa de tempo
  const c2 = ch.clone(); c2.offset = 0.04; const b2 = GH.bakeOffset(c2);
  assert(c2.notes.Expert.every(n => Math.abs(b2.tempo.timeAt(n[0]) - c2.audioTime(n[0])) < 0.002), 'offset horneado sin desincronizar');
  // cambio de BPM sin mover notas
  const c3 = ch.clone(), before = c3.notes.Hard.map(n => c3.audioTime(n[0])); GH.setConstantBpm(c3, an.bpm * 2);
  const after = c3.notes.Hard.map(n => c3.audioTime(n[0])); assert(Math.max(...before.map((b, i) => Math.abs(b - after[i]))) < 0.004, 'BPM x2 conserva tiempos');
  // paquete
  const audio = { name: 'song.mp3', data: new Uint8Array([1, 2, 3]) };
  const pkg = GH.buildPackage(ch, { title: 'Canción Ñandú', artist: 'AC/DC', duration: an.duration }, audio, an);
  assert(pkg.folder === 'ACDC - Cancion Nandu', 'nombre de carpeta seguro: ' + pkg.folder);
  const zip = Buffer.concat(pkg.zipParts.map(p => Buffer.from(p))); require('fs').writeFileSync(require('os').tmpdir() + '/gh3_web_test.zip', zip);
  const chartTxt = new TextDecoder().decode(pkg.files[0].data); require('fs').writeFileSync(require('os').tmpdir() + '/gh3_web_notes.chart', chartTxt);
  require('fs').writeFileSync(require('os').tmpdir() + '/gh3_web_notes.mid', Buffer.from(pkg.files[1].data));
  console.log(pkg.files.map(f => f.name).join('\n'));
  // ID3
  const tag = Buffer.from('ID3\x03\x00\x00\x00\x00\x00\x1fTIT2\x00\x00\x00\x06\x00\x00\x00Hola!TPE1\x00\x00\x00\x05\x00\x00\x00Yo :', 'latin1');
  const id = GH.readID3(new Uint8Array(tag)); assert(id.title === 'Hola!' && id.artist === 'Yo :', 'ID3 ' + JSON.stringify(id));
  // varios tempos
  for (const bpm of [78, 95, 128, 150, 172, 190]) {
    const q = synth({ bpm, bars: 24, lead: 0.81 }), a = await GH.analyze(q.y), c = GH.generateChart(a, {});
    const times = c.notes.Expert.map(n => c.audioTime(n[0]));
    const prec = times.filter(x => closest(q.onsets, x) < 0.02).length / times.length, rec = q.onsets.filter(o => Math.min(...times.map(x => Math.abs(x - o))) < 0.03).length / q.onsets.length;
    console.log(String(bpm).padStart(3), '->', a.bpm.toFixed(1), 'prec', prec.toFixed(2), 'rec', rec.toFixed(2), 'válida', GH.validateChart(c, a.duration).ok);
  }
})();
