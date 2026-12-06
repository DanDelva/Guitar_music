"""Análisis musical: BPM, compás, beats/downbeats, cambios de tempo, intensidad, riffs,
melodía, solos, frecuencias y secciones (intro/verso/coro/puente/outro).

Combina procesamiento de señal (librosa) con detección de beats por red neuronal (madmom,
opcional) y separación por IA (Demucs, opcional). Todo funciona sin GPU ni conexión.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy import signal as sps
from scipy.stats import rankdata

from .errors import AnalysisError

HOP = 256          # salto para rasgos (intensidad, melodía, armonía…)
N_FFT = 1024
ON_HOP = 128       # salto fino para localizar ataques de nota
ON_NFFT = 512
ONSET_LATENCY = 0.007   # retraso sistemático medido del detector (s)


@dataclass
class AnalysisResult:
    duration: float
    sr: int
    bpm: float
    meter: int
    beats: np.ndarray
    downbeat_idx: np.ndarray
    tempo_changes: list
    bar_edges: np.ndarray            # tiempos de inicio de compás + final
    bar_intensity: np.ndarray        # 0..1
    bar_density: np.ndarray          # onsets/s
    bar_repeat_of: np.ndarray        # índice de un compás anterior casi idéntico (riff) o -1
    onset_times: np.ndarray
    onset_strength: np.ndarray       # 0..1 normalizada localmente
    onset_pitch: np.ndarray          # Hz o NaN
    onset_centroid: np.ndarray       # Hz
    onset_low: np.ndarray            # proporción de energía grave
    onset_chord: np.ndarray          # nº de clases de altura fuertes (>=3 ≈ acorde)
    onset_sustain: np.ndarray        # s que se mantiene el sonido
    sections: list                   # [{start, end, kind, label}]
    solos: list                      # [(inicio, fin)]
    spectrum: dict
    melody_ratio: float
    beat_method: str = "librosa"
    stems_used: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def n_onsets(self):
        return len(self.onset_times)

    def riff_bars(self):
        return [int(i) for i in np.where(self.bar_repeat_of >= 0)[0]]

    def to_dict(self):
        out = {}
        for k, v in self.__dict__.items():
            if isinstance(v, np.ndarray):
                out[k] = [None if (isinstance(x, float) and np.isnan(x)) else x for x in v.tolist()]
            else:
                out[k] = v
        return out

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        arr = ["beats", "downbeat_idx", "bar_edges", "bar_intensity", "bar_density", "bar_repeat_of",
               "onset_times", "onset_strength", "onset_pitch", "onset_centroid", "onset_low", "onset_chord",
               "onset_sustain"]
        for k in arr:
            d[k] = np.array([np.nan if x is None else x for x in d[k]], dtype=float)
        d["downbeat_idx"] = d["downbeat_idx"].astype(int)
        d["bar_repeat_of"] = d["bar_repeat_of"].astype(int)
        d["solos"] = [tuple(s) for s in d["solos"]]
        d["tempo_changes"] = [tuple(s) for s in d["tempo_changes"]]
        return cls(**d)

    def summary(self):
        kinds = ", ".join(s["label"] for s in self.sections) or "—"
        return {
            "BPM": f"{self.bpm:.1f}",
            "Compás": f"{self.meter}/4",
            "Beats": str(len(self.beats)),
            "Onsets (eventos)": str(self.n_onsets),
            "Secciones": kinds,
            "Solos detectados": str(len(self.solos)),
            "Riffs repetidos (compases)": str(len(self.riff_bars())),
            "Cambios de tempo": str(len(self.tempo_changes)),
            "Melodía con altura definida": f"{self.melody_ratio * 100:.0f}%",
            "Detección de beats": self.beat_method,
            "Stems IA usados": ", ".join(self.stems_used) or "no (análisis del audio original)",
        }


# ---------------------------------------------------------------------------
def _bandpass(y, sr, lo, hi, order=4):
    sos = sps.butter(order, [lo, min(hi, sr / 2 - 100)], btype="band", fs=sr, output="sos")
    return sps.sosfiltfilt(sos, y).astype(np.float32)


CHUNK_SEC = 30.0


def _hpss_chunked(librosa, y, sr, chk):
    """HPSS por bloques con solapamiento: misma salida, una fracción de la memoria."""
    n = len(y)
    step = int(CHUNK_SEC * sr)
    if n <= step * 1.5:
        return librosa.effects.hpss(y)
    pad = int(1.5 * sr)
    h = np.empty_like(y)
    p = np.empty_like(y)
    for a in range(0, n, step):
        b = min(n, a + step)
        s, e = max(0, a - pad), min(n, b + pad)
        hh, pp = librosa.effects.hpss(y[s:e])
        h[a:b], p[a:b] = hh[a - s:b - s], pp[a - s:b - s]
        chk()
    return h, p


def _frames_chunked(fn, y, sr, hop, chk, pad_frames=32):
    """Aplica una función de librosa basada en frames (center=True) por bloques y concatena."""
    n = len(y)
    total = 1 + n // hop
    step_f = int(CHUNK_SEC * sr) // hop
    if total <= step_f * 1.5:
        return fn(y)
    outs = []
    pad = pad_frames * hop
    for g0 in range(0, total, step_f):
        g1 = min(total, g0 + step_f)
        s = max(0, g0 * hop - pad)
        e = min(n, g1 * hop + pad)
        out = fn(y[s:e])
        j0 = g0 - s // hop
        outs.append(out[..., j0:j0 + (g1 - g0)])
        chk()
    return np.concatenate(outs, axis=-1)


def _global_tempo(oenv, sr, hop):
    """BPM global por autocorrelación de la envolvente (FFT) con preferencia suave por ~120 BPM."""
    x = oenv - oenv.mean()
    n = 1 << int(np.ceil(np.log2(2 * len(x))))
    f = np.fft.rfft(x, n)
    ac = np.fft.irfft(f * np.conj(f), n)[: len(x)]
    fps = sr / hop
    lags = np.arange(int(fps * 60 / 240), int(fps * 60 / 40) + 1)
    bpms = 60.0 * fps / lags
    prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 1.0) ** 2)
    score = ac[lags] * prior
    i = int(np.argmax(score))
    lag = _parabolic(ac, int(lags[i]))
    return 60.0 * fps / lag


def _parabolic(env, i):
    if 0 < i < len(env) - 1:
        a, b, c = env[i - 1], env[i], env[i + 1]
        den = a - 2 * b + c
        if den != 0:
            return i + 0.5 * (a - c) / den
    return float(i)


def _madmom_beats(y, sr):
    """Beats y downbeats con la red neuronal de madmom (si está instalada)."""
    from madmom.audio.signal import Signal
    from madmom.features.downbeats import DBNDownBeatTrackingProcessor, RNNDownBeatProcessor
    sig = Signal(y.astype(np.float32), sample_rate=sr, num_channels=1)
    act = RNNDownBeatProcessor()(sig)
    res = DBNDownBeatTrackingProcessor(beats_per_bar=[3, 4], fps=100)(act)
    beats = res[:, 0]
    pos = res[:, 1].astype(int)
    meter = int(pos.max()) if len(pos) else 4
    down = np.where(pos == 1)[0]
    return beats, down, meter


def _rank01(x):
    x = np.asarray(x, dtype=float)
    if len(x) <= 1:
        return np.full(len(x), 0.5)
    return (rankdata(x, method="average") - 1) / (len(x) - 1)


def _estimate_meter(beat_strength):
    """Elige 3/4 o 4/4 y la fase del primer downbeat según la acentuación periódica de los beats."""
    best = (4, 0, -1.0)
    scores = {}
    for m in (4, 3):
        if len(beat_strength) < m * 3:
            continue
        ph = [np.mean(beat_strength[p::m]) for p in range(m)]
        sc = (max(ph) - np.mean(beat_strength)) / (np.std(beat_strength) + 1e-9)
        scores[m] = (sc, int(np.argmax(ph)))
    if 4 in scores:
        best = (4, scores[4][1], scores[4][0])
    if 3 in scores and scores[3][0] > 1.35 * max(scores.get(4, (0,))[0], 0.15):
        best = (3, scores[3][1], scores[3][0])
    return best[0], best[1]


def analyze(y, sr, stems=None, progress=None, cancel=None):
    import librosa

    p = progress or (lambda f, m="": None)
    chk = cancel.check if cancel else (lambda: None)
    y = np.asarray(y, dtype=np.float32)
    duration = len(y) / sr
    if duration < 10:
        raise AnalysisError("La canción es demasiado corta para analizarla (mínimo 10 s).")
    warnings = []
    stems = stems or {}
    stems_used = sorted(stems.keys())

    p(0.02, "Separando componentes armónico y percusivo…")
    y_h, y_p = _hpss_chunked(librosa, y, sr, chk)
    chk()

    # Señal para detectar notas de guitarra y señal para el pulso
    if "guitar" in stems:
        sig_on = stems["guitar"]
    elif "other" in stems:
        sig_on = stems["other"]
    else:
        sig_on = _bandpass(y, sr, 90, 6000)
    if "drums" in stems:
        sig_beat = stems["drums"] + 0.5 * stems.get("bass", 0)
    else:
        sig_beat = y_p

    p(0.15, "Detectando ataques de notas (onsets)…")
    oenv = librosa.onset.onset_strength(y=sig_on, sr=sr, hop_length=ON_HOP, n_fft=ON_NFFT, fmin=80, fmax=8000,
                                        n_mels=64)
    oenv = oenv / (np.percentile(oenv, 99) + 1e-9)
    chk()

    p(0.25, "Detectando BPM y beats…")
    beat_method = "librosa (programación dinámica)"
    meter, phase = 4, 0
    beats = None
    down_from_nn = None
    try:
        b, down, m = _madmom_beats(y, sr)
        if len(b) > 8:
            beats, down_from_nn, meter = b, down, m
            beat_method = "madmom (red neuronal RNN+DBN)"
    except Exception:
        pass
    oenv_b = _frames_chunked(lambda seg: librosa.onset.onset_strength(y=seg, sr=sr, hop_length=HOP),
                             np.asarray(sig_beat, dtype=np.float32), sr, HOP, chk)
    if beats is None:
        est = _global_tempo(oenv_b, sr, HOP)
        _, bf = librosa.beat.beat_track(onset_envelope=oenv_b, sr=sr, hop_length=HOP, tightness=100,
                                         bpm=est, units="frames")
        bf = np.asarray(bf, dtype=int)
        if len(bf) < 8:
            raise AnalysisError("No se detectó un pulso rítmico claro en la canción.")
        # refinamiento sub-frame sobre la envolvente
        refined = []
        for f in bf:
            lo, hi = max(0, f - 2), min(len(oenv_b), f + 3)
            j = lo + int(np.argmax(oenv_b[lo:hi]))
            refined.append(_parabolic(oenv_b, j))
        beats = np.asarray(librosa.frames_to_time(np.array(refined), sr=sr, hop_length=HOP))
        beats = np.unique(np.round(beats, 4))
    beats = np.asarray(beats, dtype=float)
    period = float(np.median(np.diff(beats)))
    bpm = 60.0 / period
    # corrección de octava de tempo a un rango jugable (60–200 BPM)
    while bpm > 200 and len(beats) > 16:
        beats = beats[::2]
        period = float(np.median(np.diff(beats)))
        bpm = 60.0 / period
        down_from_nn = None
    while bpm < 60:
        mids = (beats[:-1] + beats[1:]) / 2
        beats = np.sort(np.concatenate([beats, mids]))
        period = float(np.median(np.diff(beats)))
        bpm = 60.0 / period
        down_from_nn = None
    chk()

    # Compás y downbeats
    bframes = librosa.time_to_frames(beats, sr=sr, hop_length=HOP)
    bframes = np.clip(bframes, 0, len(oenv_b) - 1)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)

    def _bands(seg):
        S = np.abs(librosa.stft(seg, n_fft=N_FFT, hop_length=HOP))
        cen = librosa.feature.spectral_centroid(S=S, sr=sr)[0]
        return np.vstack([S[freqs < 200].sum(axis=0), S[(freqs >= 200) & (freqs < 2500)].sum(axis=0),
                          S[freqs >= 2500].sum(axis=0), cen])

    low_e, mid_e, high_e, centroid = _frames_chunked(_bands, y, sr, HOP, chk)
    tot_e = low_e + mid_e + high_e + 1e-9
    if down_from_nn is not None and len(down_from_nn):
        downbeat_idx = down_from_nn
    else:
        bstr = oenv_b[bframes] + 0.7 * (low_e[bframes] / (np.percentile(low_e, 95) + 1e-9))
        meter, phase = _estimate_meter(bstr)
        downbeat_idx = np.arange(phase, len(beats), meter)
    downbeat_idx = np.asarray(downbeat_idx, dtype=int)

    # Cambios de tempo (ventanas de 16 beats)
    tempo_changes = []
    ivs = np.diff(beats)
    prev_flag = False
    for s in range(0, max(0, len(ivs) - 16), 8):
        local = 60.0 / np.median(ivs[s:s + 16])
        r = local / bpm
        while r >= 1.5:
            r /= 2
        while r < 0.75:
            r *= 2
        flag = abs(r - 1) > 0.06
        if flag and not prev_flag:
            tempo_changes.append((round(float(beats[s]), 2), round(float(bpm * r), 1)))
        prev_flag = flag

    p(0.38, "Localizando notas…")
    w = int(0.045 * sr / ON_HOP)
    a = int(0.14 * sr / ON_HOP)
    opk = librosa.util.peak_pick(oenv, pre_max=w // 2 + 1, post_max=w // 2 + 1, pre_avg=a, post_avg=a,
                                 delta=0.07, wait=w)
    opk = np.asarray(opk, dtype=int)
    if len(opk) < 10:
        raise AnalysisError("Se detectaron muy pocas notas en el audio; no se puede generar una chart.")
    pk_f = np.array([_parabolic(oenv, i) for i in opk])
    onset_times = np.maximum(0.0, librosa.frames_to_time(pk_f, sr=sr, hop_length=ON_HOP) - ONSET_LATENCY)
    # normalización local (ventana ~4 s) para que las partes suaves también tengan notas
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    win = max(3, int(4.0 * sr / ON_HOP))
    local_ref = uniform_filter1d(maximum_filter1d(oenv, size=max(3, win // 8)), size=win, mode="nearest")
    local_ref = np.maximum(local_ref, 0.15 * np.percentile(oenv, 99))
    strength = np.clip(oenv[opk] / (local_ref[opk] + 1e-9), 0, 1.5) / 1.5
    peaks = np.asarray(librosa.time_to_frames(onset_times, sr=sr, hop_length=HOP), dtype=int)
    # Corrección de octava: si las notas fuertes van mucho más rápido que el pulso (semicorcheas
    # constantes), el tempo real es el doble (p. ej. 150 BPM detectado como 75).
    # Criterio: la percusión en los contratiempos es casi tan fuerte como en los beats (bombo/caja
    # alternando a la mitad de cada beat) => el pulso real es el doble.
    if len(beats) > 16 and down_from_nn is None and bpm * 2 <= 210:
        mids_t = (beats[:-1] + beats[1:]) / 2
        body = _bandpass(np.asarray(sig_beat, dtype=np.float32), sr, 40, 3000)     # bombo + caja, sin platos
        oenv_kd = _frames_chunked(lambda seg: librosa.onset.onset_strength(y=seg, sr=sr, hop_length=HOP,
                                                                          fmax=3000), body, sr, HOP, chk)
        del body
        fb = np.clip(librosa.time_to_frames(beats, sr=sr, hop_length=HOP), 0, len(oenv_kd) - 1)
        fm = np.clip(librosa.time_to_frames(mids_t, sr=sr, hop_length=HOP), 0, len(oenv_kd) - 1)

        def local_max(fr):
            return np.array([oenv_kd[max(0, f - 2):f + 3].max() for f in fr])

        on_s, mid_s = np.median(local_max(fb)), np.median(local_max(fm))
        if mid_s >= 0.6 * on_s:
            mids = (beats[:-1] + beats[1:]) / 2
            first_db = int(downbeat_idx[0]) * 2 if len(downbeat_idx) else 0
            beats = np.sort(np.concatenate([beats, mids]))
            period /= 2
            bpm *= 2
            downbeat_idx = np.arange(first_db, len(beats), meter)
            tempo_changes = [(t, round(b * 2, 1)) for t, b in tempo_changes]
    # Calibrar la rejilla de beats con los ataques precisos (el detector de pulso tiene retraso)
    j = np.clip(np.searchsorted(onset_times, beats), 1, len(onset_times) - 1)
    near = np.where(np.abs(onset_times[j - 1] - beats) < np.abs(onset_times[j] - beats),
                    onset_times[j - 1], onset_times[j])
    dlt = near - beats
    okm = np.abs(dlt) < 0.06
    if okm.sum() >= max(8, 0.3 * len(beats)):
        beats = beats + float(np.median(dlt[okm]))
    chk()

    p(0.48, "Analizando melodía y frecuencias…")
    rms = librosa.feature.rms(y=y, frame_length=N_FFT, hop_length=HOP)[0]
    rms_h = librosa.feature.rms(y=y_h, frame_length=N_FFT, hop_length=HOP)[0]
    y_mel = _bandpass(sig_on if "guitar" in stems else y_h, sr, 70, 1300)
    f0 = _frames_chunked(lambda seg: librosa.yin(seg, fmin=70, fmax=1200, sr=sr, frame_length=2048,
                                                 hop_length=HOP), y_mel, sr, HOP, chk)
    del y_mel
    chk()
    p(0.6, "Analizando armonía (acordes)…")
    chroma = _frames_chunked(lambda seg: librosa.feature.chroma_stft(y=seg, sr=sr, n_fft=2048, hop_length=HOP),
                             y_h, sr, HOP, chk)
    n_fr = min(len(rms), len(f0), chroma.shape[1], len(centroid), len(tot_e))

    onset_pitch, onset_cent, onset_low, onset_chord, onset_sus = [], [], [], [], []
    for k, fr in enumerate(peaks):
        a, b = min(fr + 2, n_fr - 1), min(fr + 10, n_fr)
        seg_rms = rms[a:b]
        pk = rms[max(0, fr - 1):min(fr + 4, n_fr)].max() if fr < n_fr else 0
        harm = np.mean(rms_h[a:b]) / (np.mean(rms[a:b]) + 1e-9) if b > a else 0
        if b > a and harm > 0.35:
            vals = f0[a:b][seg_rms > 0.3 * (pk + 1e-9)]
            onset_pitch.append(float(np.median(vals)) if len(vals) else np.nan)
        else:
            onset_pitch.append(np.nan)
        onset_cent.append(float(np.mean(centroid[a:b])) if b > a else float(centroid[min(fr, n_fr - 1)]))
        onset_low.append(float(np.mean(low_e[a:b] / tot_e[a:b])) if b > a else 0.0)
        cm = chroma[:, a:min(fr + 8, n_fr)].mean(axis=1) if b > a else chroma[:, min(fr, n_fr - 1)]
        onset_chord.append(int(np.sum(cm > 0.55 * (cm.max() + 1e-9))))
        nxt = peaks[k + 1] if k + 1 < len(peaks) else n_fr
        j = fr
        limit = min(nxt - 1, n_fr - 1, fr + int(4.0 * sr / HOP))
        while j < limit and rms[j] > 0.55 * pk:
            j += 1
        onset_sus.append((j - fr) * HOP / sr)
    onset_pitch = np.array(onset_pitch)
    melody_ratio = float(np.mean(~np.isnan(onset_pitch)))

    p(0.7, "Midiendo intensidad por compás…")
    db = beats[downbeat_idx] if len(downbeat_idx) else beats[::4]
    edges = list(db)
    if edges[0] > 0.05:
        edges = [0.0] + edges
    if edges[-1] < duration - 0.05:
        edges.append(duration)
    bar_edges = np.array(edges)
    nb = len(bar_edges) - 1
    frame_t = librosa.frames_to_time(np.arange(n_fr), sr=sr, hop_length=HOP)
    bar_rms, bar_dens, bar_cent, bar_mid = [], [], [], []
    for i in range(nb):
        s, e = bar_edges[i], bar_edges[i + 1]
        m = (frame_t >= s) & (frame_t < e)
        bar_rms.append(rms[:n_fr][m].mean() if m.any() else 0)
        bar_cent.append(centroid[:n_fr][m].mean() if m.any() else 0)
        bar_mid.append((mid_e[:n_fr][m] / tot_e[:n_fr][m]).mean() if m.any() else 0)
        cnt = np.sum((onset_times >= s) & (onset_times < e))
        bar_dens.append(cnt / max(e - s, 1e-3))
    bar_rms, bar_dens = np.array(bar_rms), np.array(bar_dens)
    bar_cent, bar_mid = np.array(bar_cent), np.array(bar_mid)
    quiet = bar_rms < 0.08 * (np.percentile(bar_rms, 95) + 1e-9)
    bar_int = 0.6 * _rank01(bar_rms) + 0.4 * _rank01(bar_dens)
    bar_int[quiet] = 0.0
    chk()

    p(0.78, "Detectando riffs repetidos…")
    cfr = librosa.time_to_frames(bar_edges, sr=sr, hop_length=HOP)
    bar_chroma = np.zeros((nb, 12))
    bar_rhythm = np.zeros((nb, 16))
    for i in range(nb):
        a, b = cfr[i], max(cfr[i + 1], cfr[i] + 1)
        bar_chroma[i] = chroma[:, a:min(b, chroma.shape[1])].mean(axis=1) if a < chroma.shape[1] else 0
        s, e = bar_edges[i], bar_edges[i + 1]
        on = onset_times[(onset_times >= s) & (onset_times < e)]
        if len(on):
            pos = np.clip(((on - s) / max(e - s, 1e-3) * 16).astype(int), 0, 15)
            bar_rhythm[i, pos] = 1
    feat = np.hstack([bar_chroma / (np.linalg.norm(bar_chroma, axis=1, keepdims=True) + 1e-9),
                      0.6 * bar_rhythm / (np.linalg.norm(bar_rhythm, axis=1, keepdims=True) + 1e-9)])
    feat /= np.linalg.norm(feat, axis=1, keepdims=True) + 1e-9
    sim = feat @ feat.T
    repeat_of = np.full(nb, -1, dtype=int)
    for i in range(nb):
        if quiet[i]:
            continue
        cands = np.where(sim[i, :i] > 0.93)[0]
        cands = [c for c in cands if not quiet[c]]
        if cands:
            repeat_of[i] = int(cands[0]) if repeat_of[cands[0]] < 0 else int(repeat_of[cands[0]])

    p(0.85, "Detectando secciones (intro, verso, coro…)…")
    sections = _sections(librosa, y, sr, chroma, bar_edges, bar_int, duration, n_fr)
    chk()

    p(0.93, "Buscando solos de guitarra…")
    solos = _solos(bar_edges, bar_dens, bar_cent, bar_mid, bar_int, onset_times, onset_pitch, sections, stems, sr)

    spectrum = {
        "graves (<200 Hz)": float(low_e.sum() / tot_e.sum()),
        "medios (200–2500 Hz)": float(mid_e.sum() / tot_e.sum()),
        "agudos (>2500 Hz)": float(high_e.sum() / tot_e.sum()),
        "centroide medio (Hz)": float(np.mean(centroid)),
    }
    if not stems:
        warnings.append("Análisis sin separación de instrumentos: la guitarra se estima a partir de la mezcla.")
    p(1.0, "Análisis completado")
    return AnalysisResult(
        duration=duration, sr=sr, bpm=float(bpm), meter=int(meter), beats=beats, downbeat_idx=downbeat_idx,
        tempo_changes=tempo_changes, bar_edges=bar_edges, bar_intensity=bar_int, bar_density=bar_dens,
        bar_repeat_of=repeat_of, onset_times=np.asarray(onset_times, float), onset_strength=strength,
        onset_pitch=onset_pitch, onset_centroid=np.array(onset_cent), onset_low=np.array(onset_low),
        onset_chord=np.array(onset_chord, dtype=float), onset_sustain=np.array(onset_sus),
        sections=sections, solos=solos, spectrum=spectrum, melody_ratio=melody_ratio,
        beat_method=beat_method, stems_used=stems_used, warnings=warnings)


LABELS = {"intro": "Intro", "verse": "Verso", "chorus": "Coro", "bridge": "Puente", "outro": "Outro"}


def _sections(librosa, y, sr, chroma, bar_edges, bar_int, duration, n_fr):
    nb = len(bar_edges) - 1
    if nb < 8:
        return [{"start": 0.0, "end": duration, "kind": "verse", "label": "Verso 1"}]
    mfcc = _frames_chunked(lambda seg: librosa.feature.mfcc(y=seg, sr=sr, n_mfcc=13, hop_length=HOP), y, sr, HOP,
                           lambda: None)
    fr = librosa.time_to_frames(bar_edges, sr=sr, hop_length=HOP)
    n = min(chroma.shape[1], mfcc.shape[1])
    F = np.zeros((25, nb))
    for i in range(nb):
        a = min(fr[i], n - 1)
        b = min(max(fr[i + 1], a + 1), n)
        F[:12, i] = chroma[:, a:b].mean(axis=1)
        F[12:24, i] = mfcc[1:13, a:b].mean(axis=1)
        F[24, i] = bar_int[i] * 3
    F = (F - F.mean(axis=1, keepdims=True)) / (F.std(axis=1, keepdims=True) + 1e-9)
    k = int(np.clip(round(duration / 22), 3, 10))
    k = min(k, max(2, nb // 4))
    bounds = list(librosa.segment.agglomerative(F, k))
    if 0 not in bounds:
        bounds = [0] + bounds
    bounds = sorted(set(int(b) for b in bounds)) + [nb]
    segs = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        if segs and (b - a) < 4:
            segs[-1][1] = b
        else:
            segs.append([a, b])
    if len(segs) > 1 and segs[0][1] - segs[0][0] < 2:
        segs[1][0] = segs[0][0]
        segs.pop(0)
    vecs = np.array([F[:24, a:b].mean(axis=1) for a, b in segs])
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
    energy = np.array([bar_int[a:b].mean() for a, b in segs])
    group = list(range(len(segs)))
    for i in range(len(segs)):
        for j in range(i):
            if float(vecs[i] @ vecs[j]) > 0.8:
                group[i] = group[j]
                break
    kinds = [None] * len(segs)
    med = np.median(energy)
    reps = {g: group.count(g) for g in set(group)}
    rep_groups = [g for g in reps if reps[g] >= 2]
    chorus_g = None
    if rep_groups:
        chorus_g = max(rep_groups, key=lambda g: np.mean([energy[i] for i in range(len(segs)) if group[i] == g]))
    for i in range(len(segs)):
        if chorus_g is not None and group[i] == chorus_g and energy[i] >= med * 0.9:
            kinds[i] = "chorus"
    seg_dur = [bar_edges[b] - bar_edges[a] for a, b in segs]
    if kinds[0] != "chorus" and ((seg_dur[0] <= 0.2 * duration and energy[0] <= med) or energy[0] < 0.6 * med):
        kinds[0] = "intro"
    if len(segs) > 2 and kinds[-1] != "chorus" and (energy[-1] < med or segs[-1][1] - segs[-1][0] <= 8):
        kinds[-1] = "outro"
    chorus_idx = [i for i, kk in enumerate(kinds) if kk == "chorus"]
    if len(chorus_idx) >= 2:
        for i in range(chorus_idx[0] + 1, len(segs)):
            if kinds[i] is None and reps[group[i]] == 1 and i > chorus_idx[1] - 1:
                kinds[i] = "bridge"
                break
    out, counters = [], {}
    for (a, b), kk in zip(segs, kinds):
        kk = kk or "verse"
        counters[kk] = counters.get(kk, 0) + 1
        lab = LABELS[kk] + (f" {counters[kk]}" if kk in ("verse", "chorus") else "")
        out.append({"start": float(bar_edges[a]), "end": float(bar_edges[b]), "kind": kk, "label": lab})
    return out


def _solos(bar_edges, dens, cent, mid, inten, onset_times, onset_pitch, sections, stems, sr):
    nb = len(bar_edges) - 1
    if nb < 8:
        return []

    def z(x):
        return (x - np.mean(x)) / (np.std(x) + 1e-9)

    voiced = np.zeros(nb)
    for i in range(nb):
        m = (onset_times >= bar_edges[i]) & (onset_times < bar_edges[i + 1])
        voiced[i] = np.mean(~np.isnan(onset_pitch[m])) if m.any() else 0
    score = z(dens) + 0.8 * z(cent) + 0.6 * z(mid) + 0.6 * z(voiced) + 0.5 * z(inten)
    if "vocals" in stems:
        import librosa
        v = librosa.feature.rms(y=stems["vocals"], hop_length=HOP)[0]
        vt = librosa.frames_to_time(np.arange(len(v)), sr=sr, hop_length=HOP)
        vb = np.array([v[(vt >= bar_edges[i]) & (vt < bar_edges[i + 1])].mean() if np.any(
            (vt >= bar_edges[i]) & (vt < bar_edges[i + 1])) else 0 for i in range(nb)])
        score -= 1.5 * z(vb)            # un solo suele no tener voz
    thr = np.percentile(score, 80)
    hot = score > thr
    excl = [(s["start"], s["end"]) for s in sections if s["kind"] in ("intro", "outro")]
    runs, i = [], 0
    while i < nb:
        if hot[i]:
            j = i
            while j + 1 < nb and (hot[j + 1] or (j + 2 < nb and hot[j + 2])):
                j += 1
            s, e = bar_edges[i], bar_edges[j + 1]
            if j - i + 1 >= 4 and e - s >= 6 and not any(a <= s and e <= b for a, b in excl):
                runs.append((float(s), float(e), float(score[i:j + 1].mean())))
            i = j + 1
        else:
            i += 1
    runs.sort(key=lambda r: -r[2])
    return sorted([(s, e) for s, e, _ in runs[:3]])
