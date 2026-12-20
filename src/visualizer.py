"""Mapovani zvukovych priznaku a uzivatelskych parametru na generatory grafiky.

Visualizer dela spolecne veci (naboj z energie, zablesk na uder, stopy, jas, adaptivni kvalita),
sceny JuliaScene a LSystemScene maji vlastni stav a mapovani: jeden priznak = jedna role.
"""
import cmath
import math
import threading
import time

import cv2
import numpy as np

from generators import (brighten, draw_lsystem, draw_meters, expand, feedback, julia, julia_extent, palette,
                        turtle, wave)

COLORMAPS = {n: getattr(cv2, "COLORMAP_" + ("TWILIGHT_SHIFTED" if n == "twilight" else n.upper()))
             for n in ("inferno", "magma", "plasma", "twilight", "ocean", "turbo", "hsv", "jet")}
MODES = {"julia": "Juliova množina", "lsystem": "L-systém"}
# Vzhled je v |μ| nelinearni: 0,90–0,99 skoro stejny blok, nad 1,0 dendrity, spiraly, prach.
# Tabulka prevadi miru zmeny u = 0..1 na |μ|, aby stejny krok u dal zhruba stejnou zmenu obrazu
# (tools/calibrate_julia.py: hladky pocet iteraci pres cele θ, 3/4 vahy zmena obrazu, 1/4 |μ|).
JULIA_R = (0.9, 0.95, 0.99, 1.007, 1.016, 1.025, 1.035, 1.047, 1.06)
JULIA_U = np.linspace(0, 1, len(JULIA_R))


def open_writer(path, fps, size):
    """MP4: H.264 (mensi), jinak MPEG-4 Part 2 (OpenCV umi vsude)."""
    for codec in ("avc1", "mp4v"):
        writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*codec), fps, size)
        if writer.isOpened():
            return writer
    raise RuntimeError(f"Nelze otevřít video pro zápis: {path}")


class Smoother:
    """Jednopolove vyhlazeni nezavisle na fps: vzestup s tau `attack` (~2 snimky, nastup
    nezpozdi), pokles s tau (nabeh/pokles jako u kompresoru, Giannoulis a kol. 2012)."""

    def __init__(self):
        self.value = {}

    def __call__(self, key, target, tau, dt, attack=0.02):
        cur = self.value.get(key, target)
        cur += (target - cur) * (1 - math.exp(-dt / (min(tau, attack) if target > cur else tau)))
        self.value[key] = cur
        return cur


class JuliaScene:
    """Juliova mnozina s c na okraji hlavni kardioidy Mandelbrotovy mnoziny, c = μ/2 − μ²/4.

    Prevadi rodinu z -> μz(1 − z) (Mandelbrot 1980) na z² + c; pro |μ| < 1 je pevny bod
    s multiplikatorem μ pritahujici, c v hlavni kardioide (Milnor 2006). Na okraji je mnozina
    souvisla nebo tesne za hranici, tedy vzdy clenita. Role priznaku:
      bass     -> tvar (|μ|) a nadech (velikost)   centroid -> rychlost promeny tvaru (θ)
      mid      -> typ tvaru (posun θ) a otaceni    rms      -> kontrast (tenka zarici vlakna)
      high     -> jemnost detailu (vrstevnice, tenci vlakna) a tok barev palety
    (onset a energy: Visualizer, zablesk a naboj.)
    """

    SHAPE_CENTER = 0.3    # u pri typicke base: |μ| ≈ 0,998, souvisle clenite dendrity
    SHAPE_SWING = 0.35    # rozkmit u na jednotku odchylky basy (× citlivost), tanh omezi na 0..1
    BASS_TYPICAL = 0.6    # typicka basa (priznak normovany na 95. percentil)
    BASS_ATTACK = 0.05    # nabeh basy pro tvar [s]: nadechuje se, necuka
    BREATHE = 0.4         # nadech: velikost 0,6–1,4× (tanh omezi i pri citlivosti 3)
    THETA_BASE, THETA_CENTROID = 0.25, 0.6  # obeh θ [rad/s] v klidu + s tezistem
    CUSP_GAP, CUSP_RUSH = 0.04, 2.0  # u hrotu kardioidy: |μ| pod hranici, 3× rychlejsi prulet
    SPIN, SPIN_LIFT = 0.5, 1.6       # otaceni [rad/s na jednotku mid]; dynamika 0,2–1,8×
    MID_TWIST = 1.2       # mid posune θ az o ±1,2 rad: jina rodina tvaru
    MID_TYPICAL = 0.5
    MID_TAU = 0.6         # posun sleduje stredy pomalu obema smery (rychly nabeh skubal)
    HIGH_BANDS, GAMMA_HIGH = 1.5, 0.2  # vysky: +1,5 vrstevnice, tenci vlakna
    GAMMA_BASE, GAMMA_RMS = 0.7, 0.35  # hlasitejsi = tenci zarici vlakna
    GAMMA_MIN = 0.25      # gamma jen klesa od GAMMA_BASE, horni mez netreba
    FLOW_BASE, FLOW_HIGH = 20, 120  # tok palety [jednotek/s] v klidu + s vyskami
    BANDS = 1.5           # pruchodu paletou: naznacene vrstevnice, vic uz pruhuje
    FILL = 0.85           # mnozina bez nadechu pri zoomu 1 vyplni 85 % obrazu
    FIT_TAU = 1.5         # zaramovani pomalu [s], obraz nepulzuje
    FIT_RANGE = (0.5, 3.0)
    QUALITY = (0.4, 1.0)  # rozliseni vypoctu vuci obrazu (adaptivni)
    QUALITY_STEP = 0.05   # po krocich: mrizka se nehybe kazdy snimek
    QUALITY_HYST = 0.6    # novy krok az pri odchylce 0,6 kroku (na hranici necuka)

    def __init__(self):
        self.ease = Smoother()
        self.theta = self.rot = self.shift = 0.0
        self.fit = 1.0
        self.quality = self.used = 0.6  # regulovana a skutecne pouzita kvalita

    def radius(self, bass, s):
        """|μ| z odchylky basy od typicke; citlivost meni rozkmit, ne stred."""
        u = self.SHAPE_CENTER + self.SHAPE_SWING * s * (bass - self.BASS_TYPICAL)
        return float(np.interp(0.5 + 0.5 * math.tanh(2 * (u - 0.5)), JULIA_U, JULIA_R))

    def adapt(self, elapsed, budget):
        """Kvalita z doby posledniho snimku (cena ∝ kvalita², merena pri `used`). `used` se meni
        az pri odchylce > QUALITY_HYST kroku, takze rovnovaha mezi kroky necuka."""
        if budget is None:  # plne rozliseni
            self.quality = self.used = self.QUALITY[1]
            return
        want = self.used * math.sqrt(budget / max(elapsed, 1e-4))
        self.quality += 0.3 * (min(max(want, self.QUALITY[0]), self.QUALITY[1]) - self.quality)
        if abs(self.quality - self.used) > self.QUALITY_HYST * self.QUALITY_STEP:
            self.used = round(self.quality / self.QUALITY_STEP) * self.QUALITY_STEP

    def draw(self, f, dt, speed, lift, p, w, h, turn, pal):
        s, e = p["sensitivity"], self.ease
        high = e("high", f["high"], 0.15, dt)
        mid = e("mid", f["mid"], 0.3, dt)
        self.shift += dt * speed * (self.FLOW_BASE + self.FLOW_HIGH * s * high)
        bass = e("bass", f["bass"], 0.1, dt, attack=self.BASS_ATTACK)
        # stredy posunou bod na kardioide (vyhlazene)
        twist = e("mid_twist", f["mid"], self.MID_TAU, dt, attack=self.MID_TAU)
        phi = self.theta + self.MID_TWIST * math.tanh(2 * s * (twist - self.MID_TYPICAL))
        # Hrot kardioidy (θ ≈ 0, c ≈ 1/4) je parabolicky: za nim plochy svetle laloky s pruhy.
        # Tam |μ| pod hranici a rychlejsi prulet.
        cusp = max(0.0, math.cos(phi)) ** 8
        centroid = e("centroid", f["centroid"], 0.25, dt)
        self.theta += dt * speed * (self.THETA_BASE + self.THETA_CENTROID * s * centroid) * (1 + self.CUSP_RUSH * cusp)
        mu = min(self.radius(bass, s), 1 - self.CUSP_GAP * cusp) * cmath.exp(1j * phi)
        c = mu / 2 - mu * mu / 4
        spin = max(0.1, 1 + self.SPIN_LIFT * lift)
        self.rot += dt * speed * self.SPIN * s * mid * spin
        detail = math.tanh(s * high)  # 0..1
        gamma = max(self.GAMMA_BASE - self.GAMMA_RMS * s * e("rms", f["rms"], 0.2, dt)
                    - self.GAMMA_HIGH * detail, self.GAMMA_MIN)
        breathe = 1 + self.BREATHE * math.tanh(1.5 * s * (bass - 0.5))
        rot, iters = self.rot + turn, int(p["iterations"])
        # zaramovani podle velikosti mnoziny (nezavisle na zoomu a nadechu)
        extent = julia_extent(c, rot, w / h, iters)
        if extent > 0:
            want = min(max(self.FILL / extent, self.FIT_RANGE[0]), self.FIT_RANGE[1])
            self.fit = math.exp(e("fit", math.log(want), self.FIT_TAU, dt, attack=self.FIT_TAU))
        qw, qh = max(16, int(w * self.used)), max(16, int(h * self.used))
        img, outside = julia(qw, qh, c, p["zoom"] * self.fit * breathe, iters, self.shift, pal, rot, gamma,
                             self.BANDS + self.HIGH_BANDS * detail)
        if (qw, qh) != (w, h):
            img = cv2.resize(img, (w, h), interpolation=cv2.INTER_LINEAR)
            outside = cv2.resize(outside, (w, h), interpolation=cv2.INTER_NEAREST)
        return img, outside, 0.0


class LSystemScene:
    """L-system kresleny zelvi grafikou. Role priznaku:
      bass     -> velikost (pulz)              mid      -> uhel vetvi
      rms      -> rychlost rustu               high     -> tok barev
      centroid -> vitr (kyvani vetvi / vlna podel krivky)
      energy   -> hloubka rekurze (posuvnik hloubky je maximum)
    (onset a energy: Visualizer, zablesk a naboj; naboj navic zesili cary a toceni stop.)
    """

    ANGLE_MID = 8         # mid: uhel ±4° kolem predlohy (× citlivost)
    PUMP = 0.1            # basa: velikost 0,95–1,05× (v platne), pri citlivosti 3 az 1,25×
    WIND_BASE = 0.3       # vitr v klidu (podil posuvniku), teziste ho zesili
    WIND_SPEED = 1.5      # kyvani [rad/s]
    WAVE = 0.004          # vlna bez vetvi: podil velikosti obrazce na stupen vetru
    GROW_BASE, GROW_RMS = 0.15, 0.6  # rust [podil obrazce/s] v tichu + s hlasitosti (× citlivost)
    FLOW_BASE, FLOW_HIGH = 20, 300   # tok barev [jednotek palety/s]
    TRAIL_SPIN = 1.0      # toceni stop [°/snimek 1/30 s], s nabojem rychleji
    BOLD_LIFT = 0.25      # od tohoto naboje tluste cary
    BOLD_HYST = 0.05      # zpet na tenke az pod BOLD_LIFT − tohle
    DEPTH_SPAN = 4        # ticho ubere az 4 urovne, gradace = maximum
    DEPTH_TAU = 1.0       # hloubka sleduje energii pomalu [s], nepulzuje do rytmu
    DEPTH_HYST = 0.15     # nova hloubka az pri odchylce 0,5 + tohle
    DEPTH_FADE = 0.6      # prolnuti hloubek [s]

    def __init__(self, cfg):
        self.cfg = cfg
        self.ease = Smoother()
        self.growth = self.wind = self.shift = 0.0
        self.bold = False  # tluste cary (hystereze)
        self._cache = {}  # (predloha, hloubka) -> retezec
        self.reset()

    def reset(self):
        self.growth = 0.0  # roste znovu
        self.level = self.old = None  # hloubka hned, bez prolnuti
        self.fade = 1.0

    def _string(self, preset, depth):
        if (preset, depth) not in self._cache:
            ls = self.cfg["lsystems"][preset]
            self._cache[preset, depth] = expand(ls["axiom"], ls["rules"], min(depth, ls["max_depth"]))
        return self._cache[preset, depth]

    def depth(self, f, p, dt):
        """Plynula hloubka: posuvnik je maximum, energie ubira (bezne ~2, ticho DEPTH_SPAN, min. 1);
        pri dynamice 0 maximum."""
        energy = self.ease("energy", f["energy"], self.DEPTH_TAU, dt, attack=self.DEPTH_TAU)
        return max(1.0, p["depth"] - self.DEPTH_SPAN * min(1.0, p["dynamics"]) * (1 - energy))

    def _layers(self, d, dt):
        """Plynula d -> [(hloubka, vaha)] s hysterezi. Po zmene se hloubky prolnou, kazda sviti
        naplno, dokud druha neprekroci polovinu."""
        if self.level is None:
            self.level, self.fade = round(d), 1.0
        elif abs(d - self.level) > 0.5 + self.DEPTH_HYST:
            self.old, self.level, self.fade = self.level, round(d), 0.0
        self.fade = min(1.0, self.fade + dt / self.DEPTH_FADE)
        if self.fade >= 1:
            return [(self.level, 1.0)]
        return [(self.old, min(1.0, 2 * (1 - self.fade))), (self.level, min(1.0, 2 * self.fade))]

    def adapt(self, elapsed, budget):
        # Kvalita se nemeni. Snimek 1400×920 (5 predloh, zelva kazdy snimek kvuli vetru): vychozi
        # hloubka 4–10 ms, max. s tlustymi carami 18–41 ms (Sierpinski 19 683 usecek: zelva 11 ms,
        # kresleni 29 ms), pri prolinani dve vrstvy. Nad 14 ms (60 fps) fps klesne.
        pass

    def draw(self, f, dt, speed, lift, p, w, h, turn, pal):
        s, e = p["sensitivity"], self.ease
        ls = self.cfg["lsystems"][p["preset"]]
        angle = ls["angle"] + self.ANGLE_MID * s * (e("mid", f["mid"], 0.2, dt) - 0.5)
        self.wind += dt * self.WIND_SPEED * speed
        gust = p["sway"] * (self.WIND_BASE + s * e("centroid", f["centroid"], 0.25, dt))
        grow = self.GROW_BASE + self.GROW_RMS * s * e("rms", f["rms"], 0.1, dt)
        self.growth = min(1.0, self.growth + dt * speed * grow)
        pump = 1 - self.PUMP / 2 + self.PUMP * s * e("bass", f["bass"], 0.1, dt, attack=0.05)
        self.shift += dt * speed * (self.FLOW_BASE + self.FLOW_HIGH * s * e("high", f["high"], 0.15, dt))
        self.bold = lift > self.BOLD_LIFT - (self.BOLD_HYST if self.bold else 0.0)
        img = None
        for depth, weight in self._layers(self.depth(f, p, dt), dt):  # maximum vrstev: neztmavne
            string = self._string(p["preset"], depth)
            if "[" in string:
                segs = turtle(string, angle, gust * math.sin(self.wind))
            else:  # bez vetvi (vlocka, drak, Sierpinski): vlna podel krivky
                segs = wave(turtle(string, angle), self.WAVE * gust, 2 * self.wind)
            layer = draw_lsystem(w, h, segs, self.growth, p["zoom"] * pump, 1 + self.bold,
                                 self.shift, pal, rotate=turn)
            if weight < 1:
                layer = cv2.convertScaleAbs(layer, alpha=weight)
            img = layer if img is None else cv2.max(img, layer)
        return img, None, self.TRAIL_SPIN * speed * (1 + lift)


class Visualizer:
    """Spolecny ramec scen. set()/resize()/turn_by() vola GUI, render() vlakno vykreslovani;
    zamek drzi jen zmenu nastaveni a jeho kopii, posuvnik tak neceka na snimek."""

    SPEED_LIFT = 1.2      # naboj: rychlost 0,4–1,6× (dynamika 1)
    DIM_LIFT = 1.2        # naboj: klid ztmavne (0,4× pri dynamice 1, pri 2 cerna), gradace naplno
    TRAIL_LIFT = 0.6      # naboj: delka stop
    TRAIL_DRIFT = 0.005   # stopy odplouvaji ven [priblizeni/snimek 1/30 s]; v tichu stoji, v gradaci 2×
    FLASH_GAMMA = 0.8     # zablesk: gamma az 1 + 0,8 × citlivost (zesvetli tmave, neprepali)
    FLASH_TAU = 0.12      # dohasinani [s]
    REFRACTORY = 0.3      # dalsi zablesk nejdriv za 0,3 s (zadny stroboskop)
    FLASH_TEMPO = 150     # nad timto BPM zablesk slabne umerne tempu

    def __init__(self, cfg):
        self.cfg = cfg
        self.w, self.h = cfg["width"], cfg["height"]
        self.params = dict(cfg["defaults"])
        self.scenes = {"julia": JuliaScene(), "lsystem": LSystemScene(cfg)}
        self.lock = threading.Lock()
        self.ease = Smoother()
        self.prev = None
        self.tempo = None      # tempo skladby [BPM]
        self.budget = None     # rozpocet snimku [s] (None = plna kvalita)
        self.turn = 0.0        # otoceni mysi [rad]
        self.flash, self.since, self.last_onset = 0.0, math.inf, 0.0
        self._pal = (None, None)
        self._regrow = False   # L-system pristi snimek roste znovu

    def resize(self, w, h):
        """Nove rozliseni (podle plochy okna); stopy zacnou znovu."""
        with self.lock:
            if (w, h) != (self.w, self.h):
                self.w, self.h, self.prev = max(16, w), max(16, h), None

    def turn_by(self, rad):
        with self.lock:
            self.turn += rad

    def speed(self):
        """Rychlost z posuvniku, nebo z tempa (120 BPM = 1,0, volitelne 2×)."""
        if self.params["auto_speed"] and self.tempo:
            return self.tempo / self.cfg["tempo_ref_bpm"] * (2 if self.params["tempo_double"] else 1)
        return self.params["speed"]

    def set(self, **kw):
        with self.lock:
            if "preset" in kw and kw["preset"] != self.params["preset"]:
                kw.setdefault("depth", self.cfg["lsystems"][kw["preset"]]["depth"])
            if {"preset", "depth", "mode"} & kw.keys():
                self._regrow = True  # scenu meni jen vlakno vykreslovani
            self.params.update(kw)

    def _palette(self, name):
        if self._pal[0] != name:
            self._pal = (name, palette(COLORMAPS[name]))
        return self._pal[1]

    def _flash(self, onset, energy, d, dt):
        """Zablesk pri skoku obalky uderu nahoru, nejdriv po REFRACTORY."""
        self.since += dt
        self.flash *= math.exp(-dt / self.FLASH_TAU)
        if onset > self.last_onset + 0.05 and self.since >= self.REFRACTORY:
            # klid polovicni, gradace plny (d = 1); rychla hudba slabsi
            tempo = min(1.0, self.FLASH_TEMPO / self.tempo) if self.tempo else 1.0
            self.flash = max(self.flash, onset * max(0.0, 1 - 0.5 * d * (1 - energy)) * tempo)
            self.since = 0.0
        self.last_onset = onset
        return self.flash

    def render(self, f, dt):
        """f = priznaky snimku 0..1, dt = krok [s]."""
        t0 = time.perf_counter()
        with self.lock:
            p, w, h, turn = dict(self.params), self.w, self.h, self.turn
            regrow, self._regrow = self._regrow, False
        if regrow:
            self.scenes["lsystem"].reset()
        s, d = p["sensitivity"], p["dynamics"]
        dt = min(dt, 0.1)  # po zaseknuti (dialog) neskocit
        # naboj z dynamiky skladby: rychlost, jas, delka stop
        energy = self.ease("energy", f["energy"], 0.4, dt)
        lift = d * (energy - 0.5)  # -0,5..0,5 pri d = 1
        speed = self.speed() * max(0.1, 1 + self.SPEED_LIFT * lift)
        scene = self.scenes[p["mode"]]
        img, mask, trail_rot = scene.draw(f, dt, speed, lift, p, w, h, turn, self._palette(p["colormap"]))
        alpha = min(1.0, 1 + self.DIM_LIFT * lift)
        gamma = 1 + self.FLASH_GAMMA * s * self._flash(f["onset"], energy, d, dt)
        img = brighten(img, alpha, gamma)
        # stopy kalibrovane na 1/30 s, prepocet na dt (60 fps = stejne stopy); drift jen pri zvuku
        k = dt * 30
        sound = min(1.0, 2 * self.ease("rms", f["rms"], 0.4, dt))
        img = feedback(self.prev, img, min(0.95, p["trail"] * (1 + self.TRAIL_LIFT * lift)) ** k,
                       rotate_deg=trail_rot * k, zoom=(1 + self.TRAIL_DRIFT * sound * max(0.0, 1 + 2 * lift)) ** k,
                       mask=mask)
        self.prev = img  # po resize() stara velikost, feedback ho vynecha
        out = img.copy()
        if p["meters"]:
            draw_meters(out, f)
        scene.adapt(time.perf_counter() - t0, self.budget)
        return out


def _demo():
    import json
    import os

    from generators import stop_pool

    with open(os.path.join(os.path.dirname(__file__), "..", "config", "default.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg["width"], cfg["height"] = 160, 100
    calm = {"rms": 0.5, "bass": 0.6, "mid": 0.5, "high": 0.5, "centroid": 0.5, "onset": 0.0, "energy": 0.5}
    v = Visualizer(cfg)
    v.set(meters=False)
    js = v.scenes["julia"]
    for _ in range(300):  # 10 s: zaramovani dokonverguje
        v.render(calm, 1 / 30)
    mu = js.radius(js.ease.value["bass"], 1.0) * cmath.exp(1j * js.theta)
    extent = julia_extent(mu / 2 - mu * mu / 4, js.rot, 1.6, 80)
    assert abs(extent * js.fit - JuliaScene.FILL) < 0.08, extent * js.fit
    # pri priblizeni zaramovani nezamrzne
    v.set(zoom=2.0)
    fit0 = js.fit
    for _ in range(90):
        v.render(calm | {"bass": 1.0}, 1 / 30)
    assert abs(js.fit - fit0) > 0.01, (fit0, js.fit)
    # sceny maji oddelene vyhlazovani
    v.set(mode="lsystem")
    v.render(calm | {"bass": 0.0}, 1 / 30)
    ls = v.scenes["lsystem"]
    assert ls.ease.value["bass"] != js.ease.value["bass"]
    # hloubka: gradace = maximum, ticho o 4 mene (min. 1)
    p = dict(v.params, depth=5, dynamics=1.0)
    assert ls.depth(calm | {"energy": 1.0}, p, 60) == 5
    assert ls.depth(calm | {"energy": 0.0}, p, 60) == 1 and ls.depth(calm, p, 60) == 3
    assert ls.depth(calm, dict(p, dynamics=0.0), 60) == 5
    ls.reset()
    assert ls._layers(3.0, 1 / 30) == [(3, 1.0)] and ls._layers(3.6, 1 / 30) == [(3, 1.0)]  # hystereze
    assert [k for k, _ in ls._layers(3.7, 1 / 30)] == [3, 4]  # prolinani
    for _ in range(30):
        layers = ls._layers(3.7, 1 / 30)
    assert layers == [(4, 1.0)]  # po 0,6 s uz jen nova
    assert v.render(calm, 1 / 30).any()
    # zablesk: uder 0,1 s po predchozim ne (refrakterni doba), po 0,5 s ano
    v.flash, v.since, v.last_onset = 0.0, math.inf, 0.0
    v.render(calm | {"onset": 1.0}, 1 / 30)
    first = v.flash
    for _ in range(2):
        v.render(calm | {"onset": 0.5}, 1 / 30)
    v.render(calm | {"onset": 1.0}, 1 / 30)
    assert first > 0.4 and v.flash < first, (first, v.flash)
    for _ in range(12):
        v.render(calm | {"onset": 0.3}, 1 / 30)
    v.render(calm | {"onset": 1.0}, 1 / 30)
    assert v.flash > 0.4 * first
    # adaptivni kvalita: maly rozpocet -> minimum, bez rozpoctu plna
    v.set(mode="julia")
    v.budget = 1e-5
    for _ in range(30):
        v.render(calm, 1 / 30)
    assert abs(js.quality - JuliaScene.QUALITY[0]) < 0.02 and js.used == JuliaScene.QUALITY[0]
    v.budget = None
    v.render(calm, 1 / 30)
    assert js.quality == js.used == JuliaScene.QUALITY[1]
    # rovnovaha mezi kroky (≈ 72 %) necuka mezi 70 a 75 % (model 3 ms + ∝ q², ±3 % sum)
    rng = np.random.default_rng(1)
    for _ in range(300):
        js.adapt((0.003 + 0.0216 * js.used ** 2) * rng.uniform(0.97, 1.03), 0.0142)
    changes, last = 0, js.used
    for _ in range(300):
        js.adapt((0.003 + 0.0216 * js.used ** 2) * rng.uniform(0.97, 1.03), 0.0142)
        changes, last = changes + (js.used != last), js.used
    assert changes <= 5 and 0.65 <= js.used <= 0.8, (changes, js.used)
    # tloustka car na hranici naboje (0,25 ± 0,03) neprepina
    ls.bold, flips = False, 0
    for i in range(60):
        was = ls.bold
        ls.draw(calm, 1 / 30, 1.0, 0.25 + 0.03 * (-1) ** i, dict(v.params, mode="lsystem"), 160, 100, 0.0,
                v._palette("inferno"))
        flips += ls.bold != was
    assert flips <= 1, flips
    stop_pool()
    print("visualizer.py OK")


if __name__ == "__main__":
    _demo()
