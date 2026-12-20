"""Nacteni zvukoveho samplu, jeho analyza (numpy FFT) a prehravani (pyo)."""
import ctypes
import functools
import struct
import sys

import numpy as np
import pyo

FEATURES = ("rms", "bass", "mid", "high", "centroid", "onset", "energy")
# Priznaky v pauze: zadny zvuk, energie neutralni (0,5 = obraz neztmavne ani nezpomali).
# Vizualizace je vyhlazuje, takze po pauze plynule dobehnou do klidne animace.
SILENT = dict.fromkeys(FEATURES, 0.0) | {"energy": 0.5}


def load_samples(path):
    """Dekoduje soubor podporovany pyo (wav, aif, mp3, ...) na mono float32 + vzorkovaci frekvenci
    a vrati i pyo tabulku, ze ktere pak hraje Player (soubor se dekoduje jen jednou).

    Vyzaduje jiz nabootovany pyo Server (i offline).
    """
    info = pyo.sndinfo(path)
    if info is None:
        raise ValueError(f"Soubor nelze načíst jako zvuk: {path}")
    table = pyo.SndTable(path)
    # vzorky primo z pameti tabulky (getTable by je prevadel pres pythonovy seznam, ~0,4 s
    # u 3min skladby); mean udela kopii, takze uprava nize nezasahne do prehravane tabulky
    data = np.stack([np.frombuffer(table.getBuffer(ch), np.float32) for ch in range(len(table))]).mean(axis=0)
    # Dekoder MP3 v pyo obcas na konci souboru vrati nesmyslne vzorky (az 1e19) -> v analyze
    # preteceni a NaN. Mimo rozumny rozsah (bezny clipping je do ~1,6) je nahradime tichem.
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
    """Jednopolovy low-pass s casovou konstantou tau [s] – stejna odezva pri libovolnem fps.
    follow = obalkovy sledovac: na vzestup reaguje okamzite, vyhladi jen pokles (symetricky
    filtr by kazdy nastup zpozdil o ~tau, coz je okem poznat). Diskretizace k = 1 − e^(−1/(fps·tau))
    a rozdeleny nabeh/pokles jako u detektoru urovne kompresoru (Giannoulis a kol. 2012)."""
    k = 1.0 - np.exp(-1.0 / (fps * tau))
    out = np.empty_like(x)
    acc = x[0]
    for i, v in enumerate(x):
        acc = v if follow and v > acc else acc + k * (v - acc)
        out[i] = acc
    return out


def _zero_phase(x, tau, fps):
    """Low-pass tam i zpet (forward-backward, Gustafsson 1996): vyhladi bez zpozdeni (cela skladba
    je znama predem)."""
    return _lowpass(_lowpass(x, tau, fps)[::-1], tau, fps)[::-1]


def analyze(samples, sr, fps, n_fft=2048):
    """Vrati dict s vektory priznaku (FEATURES), jeden prvek na snimek videa (fps).

    rms       – hlasitost
    bass/mid/high – sila pasem 20–250 Hz, 250–4000 Hz, 4–16 kHz (prumerna amplituda |X| v pasmu)
    centroid  – spektralni teziste (jas zvuku)
    onset     – obalka detekovanych nastupu (uderu), skok na silu uderu 0,3–1 a exponencialni pokles
    energy    – pomala dynamika skladby vuci jeji typicke hlasitosti: tiche pasaze ≈ 0,
                bezna hlasitost 0,5, vrcholy (gradace, refren) ≈ 1
    Navic band_share = podil vykonu pasem bass/mid/high v cele skladbe (pro apply_eq).
    Zdroje (plne citace v docs/zprava.pdf, kap. 6): Hannovo okno Harris 1978; rms a centroid
    Tzanetakis & Cook 2002; spektralni tok Bello a kol. 2005; log. komprese log(1 + k·|X|)
    Muller 2015 (kap. 6); vyber vrcholu (lokalni maximum nad klouzavym prumerem + prah) Dixon 2006.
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
    cent = np.empty(count)  # float64 jako (spec * freqs), at se vysledek nezmeni zaokrouhlenim
    band = {k: np.empty(count, np.float32) for k in bands}
    power = dict.fromkeys(bands, 0.0)  # celkovy vykon pasem (podily pro apply_eq)
    # Spektrum po blocich snimku: cela matice oken by u 5min skladby zabrala ~1,6 GB RAM.
    # Kazdy snimek se pocita sam za sebe, takze vysledek je stejny jako najednou; spektralni
    # tok potrebuje predchozi snimek, ten se prenasi pres hranici bloku (prev).
    prev = None
    for a in range(0, count, 1024):
        b = min(a + 1024, count)
        frames = padded[starts[a:b, None] + np.arange(n_fft)] * window
        spec = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)
        rms[a:b] = np.sqrt((frames ** 2).mean(axis=1))
        for k, m in masks.items():
            band[k][a:b] = spec[:, m].mean(axis=1)
        cent[a:b] = (spec * freqs).sum(axis=1) / (spec.sum(axis=1) + 1e-9)
        # Spektralni tok z logaritmovaneho spektra: tissi udery se neztrati vedle hlasitych tonu.
        # Meritko 20/n_fft: plne vybuzeny ton ma |X| ≈ n_fft/4 -> log1p(5). Silnejsi komprese
        # by zvyraznila i slaby zacatek uderu na okraji okna a uder by se detekoval ~30 ms driv.
        logspec = np.log1p(spec * (20 / n_fft))
        flux[a:b] = np.maximum(np.diff(logspec, axis=0, prepend=logspec[:1] if prev is None else prev), 0).sum(axis=1)
        prev = logspec[-1:]
        for k, m in masks.items():
            power[k] += (spec[:, m] ** 2).sum()

    # Energie: pomala hlasitost v dB vuci typicke (medianove) hlasitosti skladby = neutralnich 0,5;
    # gradace jdou nad, klidne pasaze pod. Odchylka se deli rozsahem p5–p95, ale alespon 20 dB,
    # takze skladba s malou dynamikou zustane kolem 0,5 a plne 0..1 dostane jen ta, ktera
    # opravdu graduje. Vyhlazeni tau 0,7 s dopredu i pozpatku (cela skladba je znama predem):
    # zmena se projevi do ~0,3 s bez zpozdeni a energie nekmita do rytmu uderu.
    loud = 20 * np.log10(_zero_phase(rms, 0.7, fps) + 1e-6)
    loud = np.maximum(loud, loud.max() - 40)  # digitalni ticho (zacatek/konec) nepocitat
    lo, hi = np.percentile(loud, (5, 95))
    mid, span = np.median(loud), max(hi - lo, 20.0)
    feats = {
        "rms": _lowpass(_norm(rms), 0.05, fps, follow=True),
        "energy": np.clip(0.5 + (loud - mid) / span, 0, 1).astype(np.float32),
        **{k: _lowpass(_norm(band[k]), 0.065, fps, follow=True) for k in bands},
        "centroid": _zero_phase(_norm(cent), 0.1, fps),  # teziste nema nastupy, meni se plynule
    }

    # Spektralni tok: kladne zmeny spektra mezi snimky, peak-picking nad klouzavym prumerem.
    # Vrchol musi byt maximem v okne ±60 ms, jinak by se pri vyssim fps (prekryv oken FFT)
    # jeden uder detekoval ve dvou sousednich snimcich.
    flux = _norm(flux)
    win = max(3, int(fps * 0.5))
    local = np.convolve(flux, np.ones(win) / win, mode="same")
    r = max(1, round(0.06 * fps))
    near = np.lib.stride_tricks.sliding_window_view(np.pad(flux, r), 2 * r + 1)
    peaks = (flux > local + 0.12) & (near.argmax(axis=1) == r)  # argmax = prvni z pripadnych shod
    # Sila uderu podle toho, jak vycniva nad poslednich ~8 uderu: stale stejne udery smycky
    # daji ~0,8, slabsi (hi-hat mezi kopaky) mene, vyrazny uder po klidnejsi pasazi plnych 1.
    excess = (flux - local)[peaks]
    strength = np.empty_like(excess)
    for j in range(len(excess)):
        strength[j] = excess[j] / (1.25 * np.median(excess[max(0, j - 8):j + 1]) + 1e-9)
    hit = np.zeros(count, np.float32)
    hit[peaks] = np.clip(strength, 0.3, 1.0)
    decay = np.exp(-1.0 / (fps * 0.2))  # obalka uderu klesa s casovou konstantou 0,2 s
    onset = np.zeros(count, np.float32)
    for i in range(count):
        onset[i] = hit[i] if peaks[i] else (onset[i - 1] * decay if i else 0.0)
    feats["onset"] = onset
    total = sum(power.values()) + 1e-12
    feats["band_share"] = np.array([power[k] / total for k in bands], np.float32)
    return feats


def estimate_tempo(samples, sr, lo=60.0, hi=250.0, ref=120.0):
    """Odhad tempa skladby [BPM]: autokorelace obalky nastupu urci periodu, rozestupy basovych
    uderu oktavu.

    Obalka (spektralni tok log. spektra) se pocita zvlast od priznaku snimku, s pevnym krokem
    512 vzorku po podvzorkovani (≈ 23 ms), takze tempo nezavisi na fps. Autokorelace se vazi
    sirokym log-normalnim oknem kolem `ref` BPM a da presnou periodu, ale polovinu od dvojnasobku
    tempa nerozlisi (vaha kolem 120 BPM jako Ellis 2007; parabolicka interpolace vrcholu podle
    J. O. Smith, Spectral Audio Signal Processing).
    Oktavu proto urci median rozestupu silnych uderu v pasmu basy (kopaky): hi-haty a virbly
    v nem nejsou, takze median sedi na dobu (vlastni heuristika; zmereno: demo 120, psytrance 174,
    uptempo 200).
    """
    if len(samples) < 4 * sr:  # z kratkeho one-shot samplu tempo urcit nejde
        return None
    if sr > 32000:  # pro obalku nastupu staci polovicni vzorkovaci frekvence
        samples, sr = samples[::2], sr / 2
    n_fft, hop = 1024, 512
    count = (len(samples) - n_fft) // hop
    if count < 4:
        return None
    frames = samples[(np.arange(count) * hop)[:, None] + np.arange(n_fft)] * np.hanning(n_fft).astype(np.float32)
    spec = np.log1p(np.abs(np.fft.rfft(frames, axis=1)))
    rate = sr / hop  # snimku obalky za sekundu
    env = np.maximum(np.diff(spec, axis=0), 0).sum(axis=1)
    env = np.convolve(env, np.hanning(7), mode="same")  # rozmazani uderu: vrchol AC i mezi celymi zpozdenimi
    env -= env.mean()
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    lags = np.arange(int(rate * 60 / hi), min(int(rate * 60 / lo) + 1, len(ac) - 1))
    if lags.size == 0 or ac[0] <= 0:
        return None
    bpm = 60 * rate / lags
    score = ac[lags] * np.exp(-0.5 * (np.log2(bpm / ref) / 1.4) ** 2)
    i = int(np.argmax(score))
    # parabolicka interpolace vrcholu pro presnost mezi celymi zpozdenimi
    lag = float(lags[i])
    if 0 < i < len(lags) - 1:
        a, b, c = score[i - 1], score[i], score[i + 1]
        if a - 2 * b + c < 0:
            lag += 0.5 * (a - c) / (a - 2 * b + c)
    tempo = 60 * rate / lag
    beat = _beat_tempo(spec, sr, n_fft, rate, lo, hi)
    if beat:  # oktava (×2^k) nejbliz tempu podle rozestupu kopaku
        tempo *= 2.0 ** round(np.log2(beat / tempo))
    while tempo >= hi:
        tempo /= 2
    while tempo < lo:
        tempo *= 2
    return tempo


def _beat_tempo(spec, sr, n_fft, rate, lo, hi, band=(20, 250)):
    """Tempo z medianu rozestupu silnych uderu v pasmu basy, nebo None (malo uderu)."""
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    env = np.maximum(np.diff(spec[:, (freqs >= band[0]) & (freqs < band[1])], axis=0), 0).sum(axis=1)
    r = max(1, int(0.07 * rate))  # uder = maximum v okne ±70 ms, nad 90. percentilem obalky
    near = np.lib.stride_tricks.sliding_window_view(np.pad(env, r), 2 * r + 1).max(axis=1)
    peaks = np.flatnonzero((env == near) & (env > np.percentile(env, 90)))
    if peaks.size:  # a aspon 0,3× typicky silny uder (slabe udery mezi kopaky nepocitat)
        peaks = peaks[env[peaks] >= 0.3 * np.percentile(env[peaks], 90)]
    ioi = np.diff(peaks) / rate
    ioi = ioi[(ioi > 60 / hi) & (ioi < 60 / lo)]
    return 60 / np.median(ioi) if ioi.size >= 8 else None


def default_output_id():
    """ID vychoziho vystupniho zarizeni systemu (macOS CoreAudio), jinde None.

    PortAudio (a tedy pyo) si seznam zarizeni nacte jen pri startu serveru, takze prepnuti
    vystupu (pripojena sluchatka) samo nezaznamena. Aplikace proto tohle ID hlida a pri zmene
    server restartuje. Dotaz trva ~20 µs.
    """
    if sys.platform != "darwin":
        return None  # ponytail: jen macOS; na Windows/Linuxu by slo hlidat pres jejich audio API
    try:
        # adresa vlastnosti: kAudioHardwarePropertyDefaultOutputDevice, globalni rozsah, hlavni prvek
        addr = (ctypes.c_uint32 * 3)(*struct.unpack(">II", b"dOutglob"), 0)
        dev, size = ctypes.c_uint32(), ctypes.c_uint32(4)
        err = _coreaudio().AudioObjectGetPropertyData(1, addr, 0, None, ctypes.byref(size), ctypes.byref(dev))
        return dev.value if err == 0 else None
    except OSError:
        return None


@functools.cache
def _coreaudio():
    return ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")


EQ_FREQS = (250.0, 4000.0)  # deleni pasem crossoveru = pasma analyzy bass | mid | high
EQ_OFF_DB = -24.0           # nejnizsi hodnota posuvniku EQ = pasmo vypnute
EQ_KNEE, EQ_CEIL = 0.8, 1.5  # mekke omezeni pasem po EQ: do 0,8 beze zmeny, pak plynule k 1,5


def eq_gain(db):
    """Zisk pasma z posuvniku [dB] jako nasobek; EQ_OFF_DB a mene = pasmo vypnute."""
    return 0.0 if db <= EQ_OFF_DB else 10 ** (db / 20)


def soft_limit(x):
    """Mekke omezeni: zesileni silneho pasma se jeste projevi (tvrdy orez na 1 by ho zahodil)."""
    if x <= EQ_KNEE:
        return x
    return EQ_KNEE + (EQ_CEIL - EQ_KNEE) * float(np.tanh((x - EQ_KNEE) / (EQ_CEIL - EQ_KNEE)))


def apply_eq(f, gains, shares):
    """Priznaky snimku tak, jak by vysly ze zvuku po EQ (priblizne, bez nove analyzy).

    Pasma bass/mid/high se vynasobi ziskem svych pasem a mekce omezi (soft_limit, az 1,5).
    Hlasitost a sila uderu se vynasobi celkovym ziskem: odmocnina vazeneho prumeru zisku²
    podle podilu vykonu pasem ve skladbe.
    Teziste, energie (relativni k typicke hlasitosti) a ostatni zustanou.
    """
    g = np.asarray(gains, np.float32)
    total = float(np.sqrt((shares * g * g).sum()))
    out = dict(f)
    for k, gk in zip(("bass", "mid", "high"), g):
        out[k] = soft_limit(f[k] * float(gk))
    out["rms"] = min(1.0, f["rms"] * total)
    out["onset"] = min(1.0, f["onset"] * total)
    return out


class Player:
    """Smyckove prehravani tabulky pres pyo s trojpasmovym ekvalizerem.

    Cteci pozici ridi Phasor v audio vlakne, takze position() vraci skutecnou pozici zvuku –
    obraz se nerozejde se zvukem ani po mnoha opakovanich smycky.

    Ekvalizer je crossover Linkwitz-Riley 4. radu (dva Butterworthovy biquady za sebou, Q = 0,707)
    v 250 Hz a 4 kHz: pasma bass | mid | high, kazde se svym ziskem, a soucet. Soucet LR dolni
    a horni propusti je vsepropustny filtr (rovna amplituda), proto basa projde jeste stejnym
    rozdelenim v 4 kHz (LP + HP): vsechna tri pasma tak maji stejny fazovy posun a pri ziscich 0 dB
    je vystup rovny (vysledek _demo: odchylka < 0,5 dB). Zdroje: Linkwitz 1976; Bohn 2005
    (RaneNote 160); koeficienty biquadu: R. Bristow-Johnson, Audio EQ Cookbook.
    """

    Q = 0.707

    def __init__(self, table, volume=0.8, gains=(1.0, 1.0, 1.0)):
        self.table = table
        self.rate = table.getRate()  # obehu tabulky za sekundu pri puvodni vysce = 1 / delka
        self.volume, self.eq = volume, tuple(gains)
        self.vol, self.gains = None, []  # SigTo hrajiciho retezce (plynula zmena bez lupani)
        self.chain = []  # pyo objekty retezce (musi zustat referencovane, jinak prestanou hrat)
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
        # SigTo vznikaji s kazdym play: objekty z doby pred restartem serveru (zmena vystupu)
        # uz server nepocita a davaly by 0, tedy ticho
        self.vol = pyo.SigTo(self.volume, time=0.05)
        self.gains = [pyo.SigTo(g, time=0.05) for g in self.eq]
        self.phasor = pyo.Phasor(freq=self.rate, phase=(offset * self.rate) % 1)
        src = pyo.Pointer(self.table, self.phasor)
        low, rest = self._split(src, EQ_FREQS[0])
        mid, high = self._split(rest, EQ_FREQS[1])
        low = sum(self._split(low, EQ_FREQS[1]))  # vsepropustna kompenzace faze basy
        out = (low * self.gains[0] + mid * self.gains[1] + high * self.gains[2]) * self.vol
        self.chain += [self.vol, *self.gains, src, low, out, out.mix(2).out()]

    def position(self):
        """Pozice zvuku [s], nebo None, kdyz nehraje."""
        phasor = self.phasor  # muze ho mezitim zastavit jine vlakno
        if phasor is None:
            return None
        v = phasor.get()
        # presna 0 = Phasor jeste nezpracoval prvni buffer (~6 ms po play) -> vychozi pozice
        return v / self.rate if v else self.offset

    def stop(self):
        if self.phasor is not None:
            for obj in self.chain:
                obj.stop()
            self.phasor.stop()
            # uvolnit hned, ne az pri dalsim play: objekt pyo uvolneny po restartu serveru by z nej
            # odebral novy objekt se stejnym cislem (hlasitost a zisky EQ by pak davaly 0 = ticho)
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
    """Rychla kontrola analyzy na syntetickem signalu: 2 udery za sekundu."""
    sr = 22050
    t = np.arange(sr * 4) / sr
    sig = 0.05 * np.sin(2 * np.pi * 440 * t)
    for beat in np.arange(0, 4, 0.5):
        i = int(beat * sr)
        sig[i:i + 2000] += np.exp(-np.arange(2000) / 300) * np.sin(2 * np.pi * 60 * t[:2000])
    for fps in (30, 60):  # analyza nesmi zaviset na snimkove frekvenci
        f = analyze(sig.astype(np.float32), sr, fps)
        assert set(f) == set(FEATURES) | {"band_share"}
        assert all(len(f[k]) == 4 * fps for k in FEATURES)
        o = f["onset"]
        hits = np.flatnonzero((o > 0) & (o > np.roll(o, 1)))  # zacatky uderu (obalka vyskoci)
        hits = hits[hits < len(o) - fps // 10]  # konec smycky (useknuty ton) muze vypadat jako uder
        assert 6 <= len(hits) <= 9 and np.diff(hits).min() >= 0.4 * fps, hits  # ~8 uderu, zadne dvojite
        assert 0.7 <= o[hits].min() and o[hits].max() <= 1.0  # stejne udery -> stejna sila ~0,8
        assert f["bass"][hits].mean() > f["bass"].mean()
        print(f"audio.py OK ({fps} fps), onsety [s]:", (hits / fps).round(2))
    fps = 30

    # energie: typicka hlasitost skladby = 0,5, klidna pasaz o ~22 dB niz -> u nuly, gradace vys
    rng = np.random.default_rng(0)
    parts = [(0.15, 6), (0.015, 3), (0.15, 6), (0.6, 3)]  # bezna, klidna, bezna, gradace
    sig = np.concatenate([a * rng.standard_normal(sr * d) for a, d in parts]).astype(np.float32)
    e = analyze(sig, sr, fps)["energy"]
    quiet = e[6 * fps:9 * fps]
    late = np.argmax(quiet < 0.25) / fps  # za jak dlouho po zacatku klidu energie spadne
    assert abs(e[4 * fps] - 0.5) < 0.1 and quiet.min() < 0.1 and e[-fps] > 0.8, (e[4 * fps], quiet.min(), e[-fps])
    assert late < 0.5, late  # energie nesmi za zvukem zaostavat
    flat = analyze((0.15 * rng.standard_normal(sr * 8)).astype(np.float32), sr, fps)["energy"]
    assert abs(flat[fps:] - 0.5).max() < 0.15  # skladba bez dynamiky zustane neutralni

    # tempo: kopaky na 100, 140 a 200 BPM s hi-haty mezi nimi (oktavu nesmi splest)
    for bpm in (100, 140, 200):
        t = np.arange(sr * 12) / sr
        sig = np.zeros_like(t)
        for k, beat in enumerate(np.arange(0, 12, 30 / bpm)):
            i = int(beat * sr)
            if k % 2 == 0:  # kopak na dobu
                sig[i:i + 2000] += np.exp(-np.arange(2000) / 300) * np.sin(2 * np.pi * 60 * t[:2000])
            else:  # hi-hat mezi dobami: vysoke frekvence (derivovany sum), skoro bez basy
                sig[i:i + 300] += 0.3 * np.exp(-np.arange(300) / 50) * np.diff(rng.standard_normal(302), 2)
        est = estimate_tempo(sig.astype(np.float32), sr)
        assert abs(est - bpm) < 1.5, (bpm, est)
        print(f"tempo {bpm} BPM -> odhad {est:.1f}")

    # band_share: podily vykonu pasem, basovy signal ma skoro vsechen vykon v base
    shares = analyze((np.sin(2 * np.pi * 80 * np.arange(sr * 2) / sr)).astype(np.float32), sr, fps)["band_share"]
    assert abs(shares.sum() - 1) < 1e-5 and shares[0] > 0.95
    f = dict.fromkeys(FEATURES, 0.5)
    e = apply_eq(f, (0.0, 1.0, 2.0), np.array([0.5, 0.25, 0.25], np.float32))
    assert e["bass"] == 0 and e["mid"] == 0.5 and 0.95 < e["high"] < 1.0 and abs(e["rms"] - 0.5 * 1.25 ** 0.5) < 1e-6
    # mekke omezeni: vic zesileni = porad vic, ale nikdy nad EQ_CEIL
    assert soft_limit(0.5) == 0.5 and soft_limit(1.0) < soft_limit(2.0) < soft_limit(4.0) < EQ_CEIL
    assert eq_gain(EQ_OFF_DB) == 0 and abs(eq_gain(6) - 1.995) < 0.01
    _demo_eq()


def _demo_eq():
    """Ekvalizer pri 0 dB nemeni spektrum (rovny soucet pasem) a vypnute pasmo opravdu zmizi."""
    import os
    import tempfile
    sr, dur = 44100, 2.0
    server = pyo.Server(sr=sr, nchnls=2, audio="offline").boot()  # stereo jako prehravac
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
    assert np.abs(flat[band]).max() < 0.5, np.abs(flat[band]).max()  # rovny soucet pasem
    assert nobass[(freqs > 40) & (freqs < 80)].mean() < -30  # vypnuta basa zmizi
    assert abs(nobass[(freqs > 1000) & (freqs < 2000)].mean()) < 0.5  # stredy beze zmeny
    # po restartu serveru (prepnuti vystupu v GUI) hraje tentyz prehravac dal, ne ticho
    player = Player(table, 1.0)
    player.rate = 1 / dur
    for _ in range(2):  # hraje na cerstve nabootovanem serveru, restart, hraje znovu
        server.shutdown()
        server.boot()
        path = os.path.join(tempfile.mkdtemp(), "reboot.wav")
        server.recordOptions(dur=0.5, filename=path, fileformat=0, sampletype=3)
        player.play(0)
        server.start()
        levels = [player.vol.get()] + [g.get() for g in player.gains]
        player.stop()
        assert np.abs(np.frombuffer(pyo.SndTable(path).getBuffer(0), np.float32)).max() > 0.05
        assert np.allclose(levels, 1.0), levels  # hlasitost i vsechny zisky EQ ziji
    server.shutdown()
    print("audio.py EQ OK (rovna odezva, vypnuta basa, hraje i po restartu serveru)")


if __name__ == "__main__":
    _demo()
