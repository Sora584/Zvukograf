"""Mapovani zvukovych priznaku a uzivatelskych parametru na generatory grafiky.

Visualizer dela to, co je spolecne pro obe sceny (naboj podle energie, zablesk na uder,
stopy, jas, adaptivni kvalita); kazda scena (JuliaScene, LSystemScene) ma vlastni stav
a vlastni mapovani: jeden zvukovy priznak = jedna role v obraze.
Pouziva ho GUI (gui.py).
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
# Vzhled Juliovy mnoziny je v |μ| silne nelinearni: 0,90–0,99 se skoro nemeni (hladky blok),
# nad 1,0 se mnozina rozpada na dendrity, spiraly a nakonec prach. Tabulka prevadi „miru zmeny“
# u = 0..1 na |μ| tak, aby stejny krok u dal zhruba stejnou zmenu obrazu (zmereno jednorazove
# skriptem tools/calibrate_julia.py na hladkem poctu iteraci pres cely obeh θ: 3/4 vahy podle
# zmeny obrazu, 1/4 linearne v |μ|).
JULIA_R = (0.9, 0.95, 0.99, 1.007, 1.016, 1.025, 1.035, 1.047, 1.06)
JULIA_U = np.linspace(0, 1, len(JULIA_R))


def open_writer(path, fps, size):
    """Video MP4 prednostne v H.264 (mensi soubory), jinak MPEG-4 Part 2, ktery OpenCV umi vsude."""
    for codec in ("avc1", "mp4v"):
        writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*codec), fps, size)
        if writer.isOpened():
            return writer
    raise RuntimeError(f"Nelze otevřít video pro zápis: {path}")


class Smoother:
    """Plynule dotazeni hodnot k cili (jednopolovy filtr s casovou konstantou tau [s]),
    nezavisle na snimkove frekvenci. Na vzestup reaguje rychle (tau `attack`, ~2 snimky),
    aby obraz nastup nezpozdil; tau plati pro pokles, ten dobiha plynule (nabeh/pokles jako
    u kompresoru, Giannoulis a kol. 2012)."""

    def __init__(self):
        self.value = {}

    def __call__(self, key, target, tau, dt, attack=0.02):
        cur = self.value.get(key, target)
        cur += (target - cur) * (1 - math.exp(-dt / (min(tau, attack) if target > cur else tau)))
        self.value[key] = cur
        return cur


class JuliaScene:
    """Juliova mnozina s c na okraji hlavni kardioidy Mandelbrotovy mnoziny, c = μ/2 − μ²/4.

    Tento tvar c prevadi Mandelbrotovu rodinu z -> μz(1 − z) (Mandelbrot 1980) na z² + c; pro |μ| < 1
    ma f pritahujici pevny bod s multiplikatorem μ, tj. c lezi v hlavni kardioide (Milnor 2006).

    Tam je mnozina souvisla nebo tesne za hranici, a proto vzdy clenita. Role priznaku:
      bass     -> tvar (|μ|) a nadech (velikost)   centroid -> rychlost promeny tvaru (θ)
      mid      -> typ tvaru (posun θ) a otaceni    rms      -> kontrast (tenka zarici vlakna)
      high     -> jemnost detailu (vrstevnice, tenci vlakna) a tok barev palety
    (onset a energy zpracovava Visualizer: zablesk a celkovy naboj.)
    """

    SHAPE_CENTER = 0.3    # mira zmeny tvaru u pri typicke base: |μ| ≈ 0,998, souvisle clenite dendrity
    SHAPE_SWING = 0.35    # rozkmit u na jednotku odchylky basy (× citlivost); tanh ho mekce omezi na 0..1
    BASS_TYPICAL = 0.6    # typicka basa skladby (priznak je normovany na 95. percentil)
    BASS_ATTACK = 0.05    # nabeh basy pro tvar [s]: tvar se nadechuje, necuka s kazdym vzorkem
    BREATHE = 0.4         # nadech basy: velikost 0,6–1,4× (tanh ji omezi i pri citlivosti 3)
    THETA_BASE, THETA_CENTROID = 0.25, 0.6  # rychlost obehu θ [rad/s] v klidu a navic s jasem zvuku
    CUSP_GAP, CUSP_RUSH = 0.04, 2.0  # u hrotu kardioidy: |μ| pod hranici a 3× rychlejsi prulet
    SPIN, SPIN_LIFT = 0.5, 1.6       # otaceni roviny [rad/s na jednotku mid]; dynamika 0,2–1,8×
    MID_TWIST = 1.2       # mid posune θ az o ±1,2 rad od typickych stredu: jina rodina tvaru
    MID_TYPICAL = 0.5
    MID_TAU = 0.6         # posun tvaru sleduje stredy pomalu nahoru i dolu (rychly nabeh tvarem skubal)
    HIGH_BANDS, GAMMA_HIGH = 1.5, 0.2  # vysky: az o 1,5 vrstevnice vic a tenci zarici vlakna
    GAMMA_BASE, GAMMA_RMS = 0.7, 0.35  # gamma obarveni: hlasitejsi = tenci zarici vlakna
    GAMMA_MIN = 0.25      # gamma se jen snizuje od GAMMA_BASE, horni mez netreba
    FLOW_BASE, FLOW_HIGH = 20, 120  # tok palety [jednotek palety/s] v klidu a navic s vyskami
    BANDS = 1.5           # pruchodu paletou pres rozsah iteraci: naznacene vrstevnice, vic uz pruhuje
    FILL = 0.85           # zaramovani: mnozina bez nadechu a pri zoomu 1 saha do 85 % obrazu
    FIT_TAU = 1.5         # zaramovani se prizpusobuje tvaru pomalu [s], at obraz nepulzuje
    FIT_RANGE = (0.5, 3.0)
    QUALITY = (0.4, 1.0)  # rozliseni vypoctu vuci obrazu (adaptivni podle rozpoctu snimku)
    QUALITY_STEP = 0.05   # pouzita kvalita se meni po krocich: mrizka bodu se nehybe kazdy snimek
    QUALITY_HYST = 0.6    # novy krok az pri odchylce 0,6 kroku (jinak by kvalita na hranici kroku cukala)

    def __init__(self):
        self.ease = Smoother()
        self.theta = self.rot = self.shift = 0.0
        self.fit = 1.0
        self.quality = self.used = 0.6  # regulovana kvalita a ta, ve ktere se opravdu pocita

    def radius(self, bass, s):
        """|μ| z basy: odchylka od typicke basy skladby, citlivost meni rozkmit, ne stred."""
        u = self.SHAPE_CENTER + self.SHAPE_SWING * s * (bass - self.BASS_TYPICAL)
        return float(np.interp(0.5 + 0.5 * math.tanh(2 * (u - 0.5)), JULIA_U, JULIA_R))

    def adapt(self, elapsed, budget):
        """Kvalita podle doby posledniho snimku: cena vypoctu roste s kvalita².

        Doba se namerila pri pouzite kvalite (used), proto se cil pocita z ni. Pouzita kvalita
        se zmeni az pri odchylce vic nez QUALITY_HYST kroku (hystereze): kdyz rovnovaha padne
        mezi dva kroky, nepreskakuje mezi nimi kazdy snimek."""
        if budget is None:  # bez rozpoctu: vzdy plne rozliseni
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
        # Stredy posunou bod na kardioide (vyhlazene, takze tvar plynule prejde, necuka).
        twist = e("mid_twist", f["mid"], self.MID_TAU, dt, attack=self.MID_TAU)
        phi = self.theta + self.MID_TWIST * math.tanh(2 * s * (twist - self.MID_TYPICAL))
        # Hrot kardioidy (θ ≈ 0, c ≈ 1/4) je parabolicky bod: tesne za nim se mnozina rozpadne
        # na ploche svetle laloky s ostrymi pruhy. Tam se |μ| drzi pod hranici a oblast se proleti rychleji.
        cusp = max(0.0, math.cos(phi)) ** 8
        centroid = e("centroid", f["centroid"], 0.25, dt)
        self.theta += dt * speed * (self.THETA_BASE + self.THETA_CENTROID * s * centroid) * (1 + self.CUSP_RUSH * cusp)
        mu = min(self.radius(bass, s), 1 - self.CUSP_GAP * cusp) * cmath.exp(1j * phi)
        c = mu / 2 - mu * mu / 4
        spin = max(0.1, 1 + self.SPIN_LIFT * lift)
        self.rot += dt * speed * self.SPIN * s * mid * spin
        detail = math.tanh(s * high)  # 0..1: vysky zjemni strukturu
        gamma = max(self.GAMMA_BASE - self.GAMMA_RMS * s * e("rms", f["rms"], 0.2, dt)
                    - self.GAMMA_HIGH * detail, self.GAMMA_MIN)
        breathe = 1 + self.BREATHE * math.tanh(1.5 * s * (bass - 0.5))
        rot, iters = self.rot + turn, int(p["iterations"])
        # zaramovani podle velikosti mnoziny v pevnem meritku (nezavisle na zoomu a nadechu)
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
    (onset a energy zpracovava Visualizer: zablesk a naboj; naboj navic zesili cary a toceni stop.)
    """

    ANGLE_MID = 8         # mid meni uhel vetvi o ±4° kolem uhlu predlohy (× citlivost)
    PUMP = 0.1            # basa: velikost 0,95–1,05× pri citlivosti 1 (obrazec zustane v platne), pri 3 az 1,25×
    WIND_BASE = 0.3       # vitr v klidu (podil posuvniku); jasnejsi zvuk ho zesili
    WIND_SPEED = 1.5      # kyvani vetru [rad/s]
    WAVE = 0.004          # vlna podel krivky bez vetvi: podil velikosti obrazce na stupen vetru
    GROW_BASE, GROW_RMS = 0.15, 0.6  # rust [podil obrazce/s] v tichu a navic s hlasitosti (× citlivost)
    FLOW_BASE, FLOW_HIGH = 20, 300   # tok barev gradientu [jednotek palety/s]
    TRAIL_SPIN = 1.0      # stopy se pomalu toci [°/snimek 1/30 s], s nabojem rychleji
    BOLD_LIFT = 0.25      # od tohoto naboje se cary kresli tlusteji
    BOLD_HYST = 0.05      # zpet na tenke az pod BOLD_LIFT − tohle (tloustka na hranici necuka)
    DEPTH_SPAN = 4        # energie ubira hloubku az o 4 urovne pod maximum (ticho), gradace = maximum
    DEPTH_TAU = 1.0       # hloubka sleduje energii pomalu [s], obrazec nepulzuje do rytmu
    DEPTH_HYST = 0.15     # nova hloubka az pri odchylce pul urovne + tohle (necuka na hranici)
    DEPTH_FADE = 0.6      # prolnuti stare hloubky do nove [s]

    def __init__(self, cfg):
        self.cfg = cfg
        self.ease = Smoother()
        self.growth = self.wind = self.shift = 0.0
        self.bold = False  # tluste cary (s hysterezi podle naboje)
        self._cache = {}  # (predloha, hloubka) -> rozvinuty retezec
        self.reset()

    def reset(self):
        self.growth = 0.0  # novy tvar zacne znovu „rust“
        self.level = self.old = None  # hloubka se nastavi hned, bez prolnuti
        self.fade = 1.0

    def _string(self, preset, depth):
        if (preset, depth) not in self._cache:
            ls = self.cfg["lsystems"][preset]
            self._cache[preset, depth] = expand(ls["axiom"], ls["rules"], min(depth, ls["max_depth"]))
        return self._cache[preset, depth]

    def depth(self, f, p, dt):
        """Plynula hloubka rekurze: maximum z posuvniku, energie ubira (typicka hlasitost o ~2 urovne,
        ticho o DEPTH_SPAN, nejmene 1); pri vlivu dynamiky 0 vzdy maximum."""
        energy = self.ease("energy", f["energy"], self.DEPTH_TAU, dt, attack=self.DEPTH_TAU)
        return max(1.0, p["depth"] - self.DEPTH_SPAN * min(1.0, p["dynamics"]) * (1 - energy))

    def _layers(self, d, dt):
        """Celociselna hloubka z plynule d (s hysterezi) -> [(hloubka, vaha)]. Po zmene se stara
        hloubka prolne do nove: kazda vrstva sviti naplno, dokud ta druha nepresahne polovinu."""
        if self.level is None:
            self.level, self.fade = round(d), 1.0
        elif abs(d - self.level) > 0.5 + self.DEPTH_HYST:
            self.old, self.level, self.fade = self.level, round(d), 0.0
        self.fade = min(1.0, self.fade + dt / self.DEPTH_FADE)
        if self.fade >= 1:
            return [(self.level, 1.0)]
        return [(self.old, min(1.0, 2 * (1 - self.fade))), (self.level, min(1.0, 2 * self.fade))]

    def adapt(self, elapsed, budget):
        # Kvalita se nemeni. Cely snimek na platne 1400×920 (zmereno pro vsech 5 predloh, zelva se
        # pocita kazdy snimek kvuli vetru): ve vychozi hloubce 4–10 ms, v max. hloubce s tlustymi
        # carami 18–41 ms (nejvic Sierpinski, 19 683 usecek: zelva 11 ms, kresleni 29 ms). Behem
        # prolinani hloubek se kresli dve vrstvy. Nad rozpoctem snimku (14 ms pri 60 fps) fps klesne.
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
        for depth, weight in self._layers(self.depth(f, p, dt), dt):  # vrstvy slouci maximum: neztmavne
            string = self._string(p["preset"], depth)
            if "[" in string:
                segs = turtle(string, angle, gust * math.sin(self.wind))
            else:  # bez vetvi (vlocka, draci krivka, Sierpinski): vlna putujici podel krivky
                segs = wave(turtle(string, angle), self.WAVE * gust, 2 * self.wind)
            layer = draw_lsystem(w, h, segs, self.growth, p["zoom"] * pump, 1 + self.bold,
                                 self.shift, pal, rotate=turn)
            if weight < 1:
                layer = cv2.convertScaleAbs(layer, alpha=weight)
            img = layer if img is None else cv2.max(img, layer)
        return img, None, self.TRAIL_SPIN * speed * (1 + lift)


class Visualizer:
    """Spolecny ramec scen. GUI vola set()/resize()/turn_by() z hlavniho vlakna, render() bezi
    ve vlakne vykreslovani. Zamek drzi jen kratke zmeny nastaveni a jejich kopii na zacatku
    snimku, takze posuvnik v GUI neceka na dokonceni snimku."""

    SPEED_LIFT = 1.2      # naboj: rychlost animace 0,4–1,6× (pri dynamice 1)
    DIM_LIFT = 1.2        # naboj: tiche pasaze ztmavnou (jas az 0,4× pri dynamice 1, pri 2 az cerna), gradace naplno
    TRAIL_LIFT = 0.6      # naboj: delka stop
    TRAIL_DRIFT = 0.005   # stopy odplouvaji ven (priblizeni za snimek 1/30 s); v tichu stoji, v gradaci 2×
    FLASH_GAMMA = 0.8     # zablesk: gamma az 1 + 0,8 × citlivost (zesvetli hlavne tmave casti, nic neprepali)
    FLASH_TAU = 0.12      # zablesk dohasina [s]
    REFRACTORY = 0.3      # novy zablesk nejdriv 0,3 s po predchozim (u rychle hudby zadny stroboskop)
    FLASH_TEMPO = 150     # nad timto tempem [BPM] zablesk slabne umerne tempu

    def __init__(self, cfg):
        self.cfg = cfg
        self.w, self.h = cfg["width"], cfg["height"]
        self.params = dict(cfg["defaults"])
        self.scenes = {"julia": JuliaScene(), "lsystem": LSystemScene(cfg)}
        self.lock = threading.Lock()
        self.ease = Smoother()
        self.prev = None
        self.tempo = None      # odhadnute tempo nactene skladby [BPM]
        self.budget = None     # rozpocet na snimek [s] pro adaptivni kvalitu (None = plna kvalita)
        self.turn = 0.0        # otoceni obrazu mysi [rad]
        self.flash, self.since, self.last_onset = 0.0, math.inf, 0.0
        self._pal = (None, None)
        self._regrow = False   # L-system ma pri pristim snimku zacit znovu rust

    def resize(self, w, h):
        """Zmena rozliseni vystupu (GUI: podle volne plochy okna). Stopy se zacnou kreslit znovu."""
        with self.lock:
            if (w, h) != (self.w, self.h):
                self.w, self.h, self.prev = max(16, w), max(16, h), None

    def turn_by(self, rad):
        with self.lock:
            self.turn += rad

    def speed(self):
        """Rychlost animace: z posuvniku, nebo podle tempa skladby (120 BPM = 1.0, volitelne 2×)."""
        if self.params["auto_speed"] and self.tempo:
            return self.tempo / self.cfg["tempo_ref_bpm"] * (2 if self.params["tempo_double"] else 1)
        return self.params["speed"]

    def set(self, **kw):
        with self.lock:
            if "preset" in kw and kw["preset"] != self.params["preset"]:
                kw.setdefault("depth", self.cfg["lsystems"][kw["preset"]]["depth"])
            if {"preset", "depth", "mode"} & kw.keys():
                self._regrow = True  # stav sceny meni jen vlakno vykreslovani
            self.params.update(kw)

    def _palette(self, name):
        if self._pal[0] != name:
            self._pal = (name, palette(COLORMAPS[name]))
        return self._pal[1]

    def _flash(self, onset, energy, d, dt):
        """Zablesk na uder: novy uder (skok obalky nahoru) zablesk zapali, nejdriv po REFRACTORY."""
        self.since += dt
        self.flash *= math.exp(-dt / self.FLASH_TAU)
        if onset > self.last_onset + 0.05 and self.since >= self.REFRACTORY:
            # v klidne pasazi polovicni, v gradaci plny (pri d = 1); u rychle hudby slabsi
            tempo = min(1.0, self.FLASH_TEMPO / self.tempo) if self.tempo else 1.0
            self.flash = max(self.flash, onset * max(0.0, 1 - 0.5 * d * (1 - energy)) * tempo)
            self.since = 0.0
        self.last_onset = onset
        return self.flash

    def render(self, f, dt):
        """f = dict priznaku 0..1 pro aktualni snimek, dt = krok [s]."""
        t0 = time.perf_counter()
        with self.lock:
            p, w, h, turn = dict(self.params), self.w, self.h, self.turn
            regrow, self._regrow = self._regrow, False
        if regrow:
            self.scenes["lsystem"].reset()
        s, d = p["sensitivity"], p["dynamics"]
        dt = min(dt, 0.1)  # po zaseknuti (napr. otevreny dialog) nepreskocit o velky kus
        # Naboj podle dynamiky skladby (gradace vs. klidna pasaz): rychlost, jas a delka stop.
        energy = self.ease("energy", f["energy"], 0.4, dt)
        lift = d * (energy - 0.5)  # -0.5..0.5 pri d = 1
        speed = self.speed() * max(0.1, 1 + self.SPEED_LIFT * lift)
        scene = self.scenes[p["mode"]]
        img, mask, trail_rot = scene.draw(f, dt, speed, lift, p, w, h, turn, self._palette(p["colormap"]))
        alpha = min(1.0, 1 + self.DIM_LIFT * lift)
        gamma = 1 + self.FLASH_GAMMA * s * self._flash(f["onset"], energy, d, dt)
        img = brighten(img, alpha, gamma)
        # Utlum, pootoceni a priblizeni stop jsou kalibrovane na snimek 1/30 s a prepocitaji se
        # na skutecne dt (pri 60 fps stejne dlouhe stopy jako pri 30). Drift ven jen pri zvuku:
        # v pauze a v tichu stopy stoji.
        k = dt * 30
        sound = min(1.0, 2 * self.ease("rms", f["rms"], 0.4, dt))
        img = feedback(self.prev, img, min(0.95, p["trail"] * (1 + self.TRAIL_LIFT * lift)) ** k,
                       rotate_deg=trail_rot * k, zoom=(1 + self.TRAIL_DRIFT * sound * max(0.0, 1 + 2 * lift)) ** k,
                       mask=mask)
        self.prev = img  # po resize() muze mit starou velikost, feedback ho pak vynecha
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
    for _ in range(300):  # 10 s pri 30 fps: zaramovani dokonverguje
        v.render(calm, 1 / 30)
    mu = js.radius(js.ease.value["bass"], 1.0) * cmath.exp(1j * js.theta)
    extent = julia_extent(mu / 2 - mu * mu / 4, js.rot, 1.6, 80)
    assert abs(extent * js.fit - JuliaScene.FILL) < 0.08, extent * js.fit
    # pri priblizeni zaramovani nezamrzne: zmena tvaru (silna basa) fit dal meni
    v.set(zoom=2.0)
    fit0 = js.fit
    for _ in range(90):
        v.render(calm | {"bass": 1.0}, 1 / 30)
    assert abs(js.fit - fit0) > 0.01, (fit0, js.fit)
    # sceny maji oddelene vyhlazovani (stejny klic, jine hodnoty)
    v.set(mode="lsystem")
    v.render(calm | {"bass": 0.0}, 1 / 30)
    ls = v.scenes["lsystem"]
    assert ls.ease.value["bass"] != js.ease.value["bass"]
    # hloubka rekurze podle energie: gradace = maximum z posuvniku, ticho o 4 mene (nejmene 1)
    p = dict(v.params, depth=5, dynamics=1.0)
    assert ls.depth(calm | {"energy": 1.0}, p, 60) == 5
    assert ls.depth(calm | {"energy": 0.0}, p, 60) == 1 and ls.depth(calm, p, 60) == 3
    assert ls.depth(calm, dict(p, dynamics=0.0), 60) == 5
    ls.reset()
    assert ls._layers(3.0, 1 / 30) == [(3, 1.0)] and ls._layers(3.6, 1 / 30) == [(3, 1.0)]  # hystereze
    assert [k for k, _ in ls._layers(3.7, 1 / 30)] == [3, 4]  # prolinani stare a nove hloubky
    for _ in range(30):
        layers = ls._layers(3.7, 1 / 30)
    assert layers == [(4, 1.0)]  # po 0,6 s uz jen nova
    assert v.render(calm, 1 / 30).any()
    # zablesk: druhy uder 0,1 s po prvnim se nezapali (refrakterni doba), po 0,5 s ano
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
    # adaptivni kvalita: maly rozpocet -> nejnizsi kvalita, bez rozpoctu plna
    v.set(mode="julia")
    v.budget = 1e-5
    for _ in range(30):
        v.render(calm, 1 / 30)
    assert abs(js.quality - JuliaScene.QUALITY[0]) < 0.02 and js.used == JuliaScene.QUALITY[0]
    v.budget = None
    v.render(calm, 1 / 30)
    assert js.quality == js.used == JuliaScene.QUALITY[1]
    # rovnovaha mezi dvema kroky (≈ 72 %): pouzita kvalita necuka mezi 70 a 75 % (model doby snimku
    # 3 ms pevne + cena ∝ q², ±3 % sum); bez hystereze se menila skoro kazdy snimek
    rng = np.random.default_rng(1)
    for _ in range(300):
        js.adapt((0.003 + 0.0216 * js.used ** 2) * rng.uniform(0.97, 1.03), 0.0142)
    changes, last = 0, js.used
    for _ in range(300):
        js.adapt((0.003 + 0.0216 * js.used ** 2) * rng.uniform(0.97, 1.03), 0.0142)
        changes, last = changes + (js.used != last), js.used
    assert changes <= 5 and 0.65 <= js.used <= 0.8, (changes, js.used)
    # tloustka car L-systemu: na hranici naboje (0,25 ± 0,03) neprepina tam a zpet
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
