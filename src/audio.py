"""Nacteni zvukoveho samplu, jeho analyza (numpy FFT) a prehravani (pyo)."""
import ctypes
import functools
import struct
import sys

import numpy as np
import pyo

FEATURES = ("rms", "bass", "mid", "high", "centroid", "onset", "energy")
# Priznaky v pauze: ticho, energie neutralni 0,5 (obraz neztmavne ani nezpomali).
SILENT = dict.fromkeys(FEATURES, 0.0) | {"energy": 0.5}


def load_samples(path):
    """Soubor (wav, aif, mp3, ...) -> (mono float32, sr, pyo tabulka pro Player). Dekoduje se jen
    jednou. Potrebuje nabootovany pyo Server (i offline)."""
    info = pyo.sndinfo(path)
    if info is None:
        raise ValueError(f"Soubor nelze načíst jako zvuk: {path}")
    table = pyo.SndTable(path)
    # primo z pameti tabulky (getTable jde pres list, ~0,4 s); mean je kopie, tabulka zustane cista
    data = np.stack([np.frombuffer(table.getBuffer(ch), np.float32) for ch in range(len(table))]).mean(axis=0)
    # MP3 dekoder pyo vraci na konci obcas nesmysly (az 1e19 -> NaN): nad 4 ticho (clipping ~1,6)
    data[~np.isfinite(data) | (np.abs(data) > 4.0)] = 0.0
    return data, float(info[2]), table


def features_at(feats, pos, fps):
    """Priznaky snimku v case pos [s] (skladba se opakuje dokola)."""
    i = int(pos * fps) % len(feats["rms"])
    return {k: float(feats[k][i]) for k in FEATURES}


def _norm(x):
    """Normalizace do 0..1 podle 95. percentilu (odolne vuci spickam)."""
    top = np.percentile(x, 95) + 1e-9
    return np.clip(x / top, 0.0, 1.0).astype(np.float32)


def _lowpass(x, tau, fps, follow=False):
    """Jednopolovy low-pass, k = 1 − e^(−1/(fps·tau)): stejna odezva pri libovolnem fps.
    follow: vzestup hned, vyhladi jen pokles (jinak by kazdy nastup zpozdil o ~tau), jako detektor
    urovne kompresoru (Giannoulis a kol. 2012)."""
    k = 1.0 - np.exp(-1.0 / (fps * tau))
    out = np.empty_like(x)
    acc = x[0]
    for i, v in enumerate(x):
        acc = v if follow and v > acc else acc + k * (v - acc)
        out[i] = acc
    return out


def _zero_phase(x, tau, fps):
    """Low-pass tam i zpet (Gustafsson 1996): bez zpozdeni, skladba je znama predem."""
    return _lowpass(_lowpass(x, tau, fps)[::-1], tau, fps)[::-1]


def analyze(samples, sr, fps, n_fft=2048):
    """Priznaky (FEATURES), jeden prvek na snimek:

    rms – hlasitost; bass/mid/high – prumerna |X| v 20–250 Hz, 250–4000 Hz, 4–16 kHz;
    centroid – spektralni teziste; onset – obalka uderu (skok na silu 0,3–1, exp. pokles);
    energy – dynamika vuci typicke hlasitosti (klid ≈ 0, bezne 0,5, gradace ≈ 1).
    band_share – podil vykonu pasem v cele skladbe (pro apply_eq).
    Zdroje (docs/zprava.pdf, kap. 6): Hann – Harris 1978; rms, centroid – Tzanetakis & Cook 2002;
    tok – Bello a kol. 2005; log(1 + k·|X|) – Muller 2015; vrcholy nad klouzavym prumerem – Dixon 2006.
    """
    hop = sr / fps
    count = max(1, int(len(samples) / hop))
    starts = (np.arange(count) * hop).astype(np.int64)
    padded = np.pad(samples, (n_fft // 2, n_fft // 2))  # okno centrovane na cas snimku
    window = np.hanning(n_fft).astype(np.float32)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    bands = {"bass": (20, 250), "mid": (250, 4000), "high": (4000, 16000)}
    masks = {k: (freqs >= lo) & (freqs < hi) for k, (lo, hi) in bands.items()}
    rms, flux = np.empty(count, np.float32), np.empty(count, np.float32)
    cent = np.empty(count)  # float64 jako spec * freqs (bez zaokrouhleni)
    band = {k: np.empty(count, np.float32) for k in bands}
    power = dict.fromkeys(bands, 0.0)  # vykon pasem pro band_share
    # Po blocich (vsechna okna 5min skladby = ~1,6 GB); vysledek stejny, prev nese snimek pro tok.
    prev = None
    for a in range(0, count, 1024):
        b = min(a + 1024, count)
        frames = padded[starts[a:b, None] + np.arange(n_fft)] * window
        spec = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)
        rms[a:b] = np.sqrt((frames ** 2).mean(axis=1))
        for k, m in masks.items():
            band[k][a:b] = spec[:, m].mean(axis=1)
        cent[a:b] = (spec * freqs).sum(axis=1) / (spec.sum(axis=1) + 1e-9)
        # Tok z log. spektra (tiche udery se neztrati). 20/n_fft: plny ton -> log1p(5); silnejsi
        # komprese by zachytila nabeh uderu na okraji okna a uder by prisel ~30 ms driv.
        logspec = np.log1p(spec * (20 / n_fft))
        flux[a:b] = np.maximum(np.diff(logspec, axis=0, prepend=logspec[:1] if prev is None else prev), 0).sum(axis=1)
        prev = logspec[-1:]
        for k, m in masks.items():
            power[k] += (spec[:, m] ** 2).sum()

    # Energie: hlasitost v dB vuci medianu (= 0,5), deleno rozsahem p5–p95, min. 20 dB (plochou
    # skladbu nenatahne na 0..1). tau 0,7 s tam i zpet: reaguje do ~0,3 s a nekmita s udery.
    loud = 20 * np.log10(_zero_phase(rms, 0.7, fps) + 1e-6)
    loud = np.maximum(loud, loud.max() - 40)  # bez digitalniho ticha na krajich
    lo, hi = np.percentile(loud, (5, 95))
    mid, span = np.median(loud), max(hi - lo, 20.0)
    feats = {
        "rms": _lowpass(_norm(rms), 0.05, fps, follow=True),
        "energy": np.clip(0.5 + (loud - mid) / span, 0, 1).astype(np.float32),
        **{k: _lowpass(_norm(band[k]), 0.065, fps, follow=True) for k in bands},
        "centroid": _zero_phase(_norm(cent), 0.1, fps),  # bez nastupu, staci symetricky
    }

    # Uder = maximum toku v okne ±60 ms (jinak dvojity uder pri prekryvu oken) nad klouzavym prumerem.
    flux = _norm(flux)
    win = max(3, int(fps * 0.5))
    local = np.convolve(flux, np.ones(win) / win, mode="same")
    r = max(1, round(0.06 * fps))
    near = np.lib.stride_tricks.sliding_window_view(np.pad(flux, r), 2 * r + 1)
    peaks = (flux > local + 0.12) & (near.argmax(axis=1) == r)  # argmax: pri shode jen prvni
    # Sila = vycnivani nad median ~8 poslednich: stejne udery ~0,8, hi-hat min, uder po klidu 1.
    excess = (flux - local)[peaks]
    strength = np.empty_like(excess)
    for j in range(len(excess)):
        strength[j] = excess[j] / (1.25 * np.median(excess[max(0, j - 8):j + 1]) + 1e-9)
    hit = np.zeros(count, np.float32)
    hit[peaks] = np.clip(strength, 0.3, 1.0)
    decay = np.exp(-1.0 / (fps * 0.2))  # pokles obalky, tau 0,2 s
    onset = np.zeros(count, np.float32)
    for i in range(count):
        onset[i] = hit[i] if peaks[i] else (onset[i - 1] * decay if i else 0.0)
    feats["onset"] = onset
    total = sum(power.values()) + 1e-12
    feats["band_share"] = np.array([power[k] / total for k in bands], np.float32)
    return feats


def estimate_tempo(samples, sr, lo=60.0, hi=250.0, ref=120.0):
    """Tempo [BPM]: perioda z autokorelace obalky nastupu, oktava z rozestupu kopaku.

    Obalka (tok log. spektra) ma vlastni krok 512 vzorku po podvzorkovani (≈ 23 ms), nezavisle
    na fps. Autokorelace s log-normalni vahou kolem `ref` (Ellis 2007) a parabolickou interpolaci
    (J. O. Smith, SASP) da presnou periodu, ale nerozlisi polovinu a dvojnasobek. Oktavu urci
    median rozestupu silnych uderu v pasmu basy, kde nejsou hi-haty (vlastni heuristika;
    zmereno: demo 120, psytrance 174, uptempo 200).
    """
    if len(samples) < 4 * sr:  # kratky one-shot sample
        return None
    if sr > 32000:  # obalce staci polovicni sr
        samples, sr = samples[::2], sr / 2
    n_fft, hop = 1024, 512
    count = (len(samples) - n_fft) // hop
    if count < 4:
        return None
    frames = samples[(np.arange(count) * hop)[:, None] + np.arange(n_fft)] * np.hanning(n_fft).astype(np.float32)
    spec = np.log1p(np.abs(np.fft.rfft(frames, axis=1)))
    rate = sr / hop  # snimku obalky / s
    env = np.maximum(np.diff(spec, axis=0), 0).sum(axis=1)
    env = np.convolve(env, np.hanning(7), mode="same")  # rozmazat udery: vrchol AC i mezi celymi lagy
    env -= env.mean()
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    lags = np.arange(int(rate * 60 / hi), min(int(rate * 60 / lo) + 1, len(ac) - 1))
    if lags.size == 0 or ac[0] <= 0:
        return None
    bpm = 60 * rate / lags
    score = ac[lags] * np.exp(-0.5 * (np.log2(bpm / ref) / 1.4) ** 2)
    i = int(np.argmax(score))
    # parabolicka interpolace vrcholu
    lag = float(lags[i])
    if 0 < i < len(lags) - 1:
        a, b, c = score[i - 1], score[i], score[i + 1]
        if a - 2 * b + c < 0:
            lag += 0.5 * (a - c) / (a - 2 * b + c)
    tempo = 60 * rate / lag
    beat = _beat_tempo(spec, sr, n_fft, rate, lo, hi)
    if beat:  # oktava ×2^k nejbliz tempu kopaku
        tempo *= 2.0 ** round(np.log2(beat / tempo))
    while tempo >= hi:
        tempo /= 2
    while tempo < lo:
        tempo *= 2
    return tempo


def _beat_tempo(spec, sr, n_fft, rate, lo, hi, band=(20, 250)):
    """Tempo z medianu rozestupu silnych basovych uderu, None pri malo uderech."""
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    env = np.maximum(np.diff(spec[:, (freqs >= band[0]) & (freqs < band[1])], axis=0), 0).sum(axis=1)
    r = max(1, int(0.07 * rate))  # uder = maximum v ±70 ms nad 90. percentilem
    near = np.lib.stride_tricks.sliding_window_view(np.pad(env, r), 2 * r + 1).max(axis=1)
    peaks = np.flatnonzero((env == near) & (env > np.percentile(env, 90)))
    if peaks.size:  # a aspon 0,3× typickeho silneho uderu (bez slabych mezi kopaky)
        peaks = peaks[env[peaks] >= 0.3 * np.percentile(env[peaks], 90)]
    ioi = np.diff(peaks) / rate
    ioi = ioi[(ioi > 60 / hi) & (ioi < 60 / lo)]
    return 60 / np.median(ioi) if ioi.size >= 8 else None


def default_output_id():
    """ID vychoziho vystupu (macOS CoreAudio), jinde None. PortAudio zna zarizeni jen ze startu
    serveru, proto GUI ID hlida a pri zmene (sluchatka) server restartuje. Dotaz ~20 µs."""
    if sys.platform != "darwin":
        return None  # ponytail: jen macOS; na Windows/Linuxu by slo hlidat pres jejich audio API
    try:
        # kAudioHardwarePropertyDefaultOutputDevice, globalni rozsah, hlavni prvek
        addr = (ctypes.c_uint32 * 3)(*struct.unpack(">II", b"dOutglob"), 0)
        dev, size = ctypes.c_uint32(), ctypes.c_uint32(4)
        err = _coreaudio().AudioObjectGetPropertyData(1, addr, 0, None, ctypes.byref(size), ctypes.byref(dev))
        return dev.value if err == 0 else None
    except OSError:
        return None


@functools.cache
def _coreaudio():
    return ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")


EQ_FREQS = (250.0, 4000.0)  # deleni crossoveru = pasma analyzy
EQ_OFF_DB = -24.0           # dolni konec posuvniku = pasmo vypnute
EQ_KNEE, EQ_CEIL = 0.8, 1.5  # mekke omezeni: do 0,8 beze zmeny, pak plynule k 1,5


def eq_gain(db):
    """dB -> nasobek; EQ_OFF_DB a mene = 0."""
    return 0.0 if db <= EQ_OFF_DB else 10 ** (db / 20)


def soft_limit(x):
    """Mekke omezeni: zesileni silneho pasma je porad videt (orez na 1 by ho zahodil)."""
    if x <= EQ_KNEE:
        return x
    return EQ_KNEE + (EQ_CEIL - EQ_KNEE) * float(np.tanh((x - EQ_KNEE) / (EQ_CEIL - EQ_KNEE)))


def apply_eq(f, gains, shares):
    """Priznaky po EQ, priblizne bez nove analyzy: pasma × svuj zisk (soft_limit), rms a onset
    × celkovy zisk √(Σ podil·zisk²). Teziste a energie (relativni) zustanou."""
    g = np.asarray(gains, np.float32)
    total = float(np.sqrt((shares * g * g).sum()))
    out = dict(f)
    for k, gk in zip(("bass", "mid", "high"), g):
        out[k] = soft_limit(f[k] * float(gk))
    out["rms"] = min(1.0, f["rms"] * total)
    out["onset"] = min(1.0, f["onset"] * total)
    return out


class Player:
    """Smyckove prehravani pres pyo s trojpasmovym EQ.

    Pozici ridi Phasor v audio vlakne: position() je skutecna pozice zvuku i po mnoha smyckach.
    EQ: crossover Linkwitz-Riley 4. radu (2 Butterworthovy biquady, Q = 0,707) v 250 Hz a 4 kHz,
    kazde pasmo se svym ziskem. LP + HP v LR = vsepropust, proto basa projde i delenim v 4 kHz:
    pasma maji stejnou fazi a pri 0 dB je vystup rovny (_demo: < 0,5 dB). Zdroje: Linkwitz 1976;
    Bohn 2005; biquad – Bristow-Johnson, Audio EQ Cookbook.
    """

    Q = 0.707

    def __init__(self, table, volume=0.8, gains=(1.0, 1.0, 1.0)):
        self.table = table
        self.rate = table.getRate()  # obehu tabulky / s = 1 / delka
        self.volume, self.eq = volume, tuple(gains)
        self.vol, self.gains = None, []  # SigTo: zmena bez lupani
        self.chain = []  # objekty retezce; bez reference by prestaly hrat
        self.phasor = None
        self.offset = 0.0

    def _split(self, sig, freq):
        lp = pyo.Biquadx(sig, freq=freq, q=self.Q, type=0, stages=2)
        hp = pyo.Biquadx(sig, freq=freq, q=self.Q, type=1, stages=2)
        self.chain += [lp, hp]
        return lp, hp

    def play(self, offset):
        self.stop()
        self.offset = offset
        # SigTo znovu pri kazdem play: stare z doby pred restartem serveru by davaly 0 (ticho)
        self.vol = pyo.SigTo(self.volume, time=0.05)
        self.gains = [pyo.SigTo(g, time=0.05) for g in self.eq]
        self.phasor = pyo.Phasor(freq=self.rate, phase=(offset * self.rate) % 1)
        src = pyo.Pointer(self.table, self.phasor)
        low, rest = self._split(src, EQ_FREQS[0])
        mid, high = self._split(rest, EQ_FREQS[1])
        low = sum(self._split(low, EQ_FREQS[1]))  # vsepropust: faze basy jako u ostatnich
        out = (low * self.gains[0] + mid * self.gains[1] + high * self.gains[2]) * self.vol
        self.chain += [self.vol, *self.gains, src, low, out, out.mix(2).out()]

    def position(self):
        """Pozice zvuku [s], nebo None, kdyz nehraje."""
        phasor = self.phasor  # jine vlakno ho muze zastavit
        if phasor is None:
            return None
        v = phasor.get()
        # presna 0 = jeste neprobehl prvni buffer (~6 ms po play)
        return v / self.rate if v else self.offset

    def stop(self):
        if self.phasor is not None:
            for obj in self.chain:
                obj.stop()
            self.phasor.stop()
            # uvolnit hned: pyo objekt uvolneny az po restartu serveru by odebral novy se stejnym
            # cislem (hlasitost a EQ by daly 0 = ticho)
            self.chain, self.phasor, self.vol, self.gains = [], None, None, []

    def set_volume(self, v):
        self.volume = v
        if self.vol is not None:
            self.vol.value = v

    def set_eq(self, gains):
        self.eq = tuple(gains)
        for sig, g in zip(self.gains, gains):
            sig.value = g


def _demo():
    """Kontrola analyzy na syntetickych signalech."""
    sr = 22050
    t = np.arange(sr * 4) / sr
    sig = 0.05 * np.sin(2 * np.pi * 440 * t)
    for beat in np.arange(0, 4, 0.5):
        i = int(beat * sr)
        sig[i:i + 2000] += np.exp(-np.arange(2000) / 300) * np.sin(2 * np.pi * 60 * t[:2000])
    for fps in (30, 60):  # nesmi zaviset na fps
        f = analyze(sig.astype(np.float32), sr, fps)
        assert set(f) == set(FEATURES) | {"band_share"}
        assert all(len(f[k]) == 4 * fps for k in FEATURES)
        o = f["onset"]
        hits = np.flatnonzero((o > 0) & (o > np.roll(o, 1)))  # obalka vyskoci
        hits = hits[hits < len(o) - fps // 10]  # useknuty konec smycky neni uder
        assert 6 <= len(hits) <= 9 and np.diff(hits).min() >= 0.4 * fps, hits  # ~8, zadne dvojite
        assert 0.7 <= o[hits].min() and o[hits].max() <= 1.0  # stejne udery, sila ~0,8
        assert f["bass"][hits].mean() > f["bass"].mean()
        print(f"audio.py OK ({fps} fps), onsety [s]:", (hits / fps).round(2))
    fps = 30

    # energie: bezne 0,5, klid o ~22 dB niz u nuly, gradace vys
    rng = np.random.default_rng(0)
    parts = [(0.15, 6), (0.015, 3), (0.15, 6), (0.6, 3)]  # bezna, klidna, bezna, gradace
    sig = np.concatenate([a * rng.standard_normal(sr * d) for a, d in parts]).astype(np.float32)
    e = analyze(sig, sr, fps)["energy"]
    quiet = e[6 * fps:9 * fps]
    late = np.argmax(quiet < 0.25) / fps  # zpozdeni poklesu po zacatku klidu
    assert abs(e[4 * fps] - 0.5) < 0.1 and quiet.min() < 0.1 and e[-fps] > 0.8, (e[4 * fps], quiet.min(), e[-fps])
    assert late < 0.5, late
    flat = analyze((0.15 * rng.standard_normal(sr * 8)).astype(np.float32), sr, fps)["energy"]
    assert abs(flat[fps:] - 0.5).max() < 0.15  # bez dynamiky neutralni

    # tempo: kopaky 100/140/200 BPM s hi-haty mezi nimi (oktava!)
    for bpm in (100, 140, 200):
        t = np.arange(sr * 12) / sr
        sig = np.zeros_like(t)
        for k, beat in enumerate(np.arange(0, 12, 30 / bpm)):
            i = int(beat * sr)
            if k % 2 == 0:  # kopak
                sig[i:i + 2000] += np.exp(-np.arange(2000) / 300) * np.sin(2 * np.pi * 60 * t[:2000])
            else:  # hi-hat: derivovany sum, skoro bez basy
                sig[i:i + 300] += 0.3 * np.exp(-np.arange(300) / 50) * np.diff(rng.standard_normal(302), 2)
        est = estimate_tempo(sig.astype(np.float32), sr)
        assert abs(est - bpm) < 1.5, (bpm, est)
        print(f"tempo {bpm} BPM -> odhad {est:.1f}")

    # band_share: basovy signal ma skoro vse v base
    shares = analyze((np.sin(2 * np.pi * 80 * np.arange(sr * 2) / sr)).astype(np.float32), sr, fps)["band_share"]
    assert abs(shares.sum() - 1) < 1e-5 and shares[0] > 0.95
    f = dict.fromkeys(FEATURES, 0.5)
    e = apply_eq(f, (0.0, 1.0, 2.0), np.array([0.5, 0.25, 0.25], np.float32))
    assert e["bass"] == 0 and e["mid"] == 0.5 and 0.95 < e["high"] < 1.0 and abs(e["rms"] - 0.5 * 1.25 ** 0.5) < 1e-6
    # soft_limit roste, ale nikdy nad EQ_CEIL
    assert soft_limit(0.5) == 0.5 and soft_limit(1.0) < soft_limit(2.0) < soft_limit(4.0) < EQ_CEIL
    assert eq_gain(EQ_OFF_DB) == 0 and abs(eq_gain(6) - 1.995) < 0.01
    _demo_eq()


def _demo_eq():
    """EQ pri 0 dB nemeni spektrum, vypnute pasmo zmizi, prehravac hraje i po restartu serveru."""
    import os
    import tempfile
    sr, dur = 44100, 2.0
    server = pyo.Server(sr=sr, nchnls=2, audio="offline").boot()
    noise = np.random.default_rng(1).standard_normal(int(sr * dur)).astype(np.float32) * 0.1
    table = pyo.DataTable(len(noise), init=noise.tolist())
    spectra = []
    for gains in ((1, 1, 1), (0, 1, 1)):
        path = os.path.join(tempfile.mkdtemp(), "eq.wav")
        server.recordOptions(dur=dur, filename=path, fileformat=0, sampletype=3)
        player = Player(table, 1.0, gains)
        player.rate = 1 / dur
        player.play(0)
        server.start()
        player.stop()
        out = pyo.SndTable(path)
        y = np.frombuffer(out.getBuffer(0), np.float32)[sr // 4:]
        x = noise[sr // 4:sr // 4 + len(y)]
        spec = lambda s: np.abs(np.fft.rfft(s.reshape(-1, 4096) * np.hanning(4096), axis=1)).mean(0)
        n = len(y) // 4096 * 4096
        spectra.append(20 * np.log10(spec(y[:n]) / spec(x[:n]) + 1e-12))
    freqs = np.fft.rfftfreq(4096, 1 / sr)
    flat, nobass = spectra
    band = (freqs > 40) & (freqs < 16000)
    assert np.abs(flat[band]).max() < 0.5, np.abs(flat[band]).max()
    assert nobass[(freqs > 40) & (freqs < 80)].mean() < -30
    assert abs(nobass[(freqs > 1000) & (freqs < 2000)].mean()) < 0.5
    # restart serveru (zmena vystupu v GUI): tentyz prehravac hraje dal
    player = Player(table, 1.0)
    player.rate = 1 / dur
    for _ in range(2):
        server.shutdown()
        server.boot()
        path = os.path.join(tempfile.mkdtemp(), "reboot.wav")
        server.recordOptions(dur=0.5, filename=path, fileformat=0, sampletype=3)
        player.play(0)
        server.start()
        levels = [player.vol.get()] + [g.get() for g in player.gains]
        player.stop()
        assert np.abs(np.frombuffer(pyo.SndTable(path).getBuffer(0), np.float32)).max() > 0.05
        assert np.allclose(levels, 1.0), levels  # hlasitost i zisky EQ ziji
    server.shutdown()
    print("audio.py EQ OK (rovna odezva, vypnuta basa, hraje i po restartu serveru)")


if __name__ == "__main__":
    _demo()
