"""Proceduralni generatory grafiky: Juliova mnozina, L-systemy a spolecny postprocessing (stopy, jas)."""
import math
import os
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

from fractal import INSIDE_DIM, cycle, orbits, paint, rows

# Iterace Juliovy mnoziny bezi v nekolika procesech (numpy pocita v jednom vlakne a vlakna
# se o GIL perou). Vic nez 4 procesy uz nezrychli (zmereno na 8 jadrech).
_WORKERS = min(4, os.cpu_count() or 1)
_POOL = None
VIEW = 1.6        # pri zoomu 1 je videt |Im z| <= 1,6
SUBPIXEL_BITS = 4  # cary L-systemu se kresli s presnosti 1/16 pixelu
SUBPIXEL = 1 << SUBPIXEL_BITS


# ---------------------------------------------------------------- paleta

def palette(colormap):
    """Paleta OpenCV jako pole 256 × 3 (BGR) pro fractal.paint()."""
    return cv2.applyColorMap(np.arange(256, dtype=np.uint8)[:, None], colormap)[:, 0]


# ---------------------------------------------------------------- Juliova mnozina

def julia(w, h, c, zoom, max_iter, color_shift, pal, rotate=0.0, gamma=0.5, bands=1.0):
    """Vykresli Juliovu mnozinu z_{n+1} = z_n^2 + c s hladkym obarvenim, vystup BGR uint8.

    `rotate` otoci rovinu [rad], `gamma` je exponent obarveni (mensi = tenka zarici vlakna),
    `bands` je pocet pruchodu paletou (tam a zpet) pres rozsah iteraci: vic = zretelne vrstevnice.

    Juliova mnozina je stredove soumerna (z a -z maji stejnou posloupnost |z_n|), proto se
    pocita jen horni polovina mrizky a spodni je jeji otoceni o 180°. Iterace i obarveni
    (fractal.color) bezi v procesech.

    Vraci (img, outside): outside je maska uint8 (255 = bod unikl), podle ni se kresli stopy.
    """
    aspect = w / h
    hh = (h + 1) // 2  # horni polovina vcetne pripadneho prostredniho radku
    x = np.linspace(-VIEW * aspect, VIEW * aspect, w, dtype=np.float32) / zoom
    y = np.linspace(-VIEW, VIEW, h, dtype=np.float32)[:hh] / zoom
    start_pool()
    # kazdy proces dostane kazdy k-ty radek, at maji vsechny zhruba stejne bodu uvnitr mnoziny
    k = _WORKERS
    img, inside = np.empty((hh, w, 3), np.uint8), np.empty((hh, w), bool)
    look = [(gamma, bands, color_shift, pal)] * k
    for j, (ij, mj) in enumerate(_POOL.map(rows, [x] * k, [y[j::k] for j in range(k)], [rotate] * k,
                                            [c] * k, [max_iter] * k, look)):
        img[j::k], inside[j::k] = ij, mj
    img = np.vstack([img, img[:h // 2][::-1, ::-1]])
    inside = np.vstack([inside, inside[:h // 2][::-1, ::-1]])
    return img, np.where(inside, 0, 255).astype(np.uint8)


def julia_extent(c, rotate, aspect, max_iter, w=96):
    """Jak daleko od stredu saha mnozina pri zoomu 1 (podil polovicni sirky/vysky obrazu).

    Pocita se z maleho nahledu (w × w/aspect bodu) nezavisle na tom, co je prave videt, takze
    zaramovani reaguje na tvar i pri priblizeni, kdy mnozina presahuje obraz. Do mnoziny se
    pocita vnitrek a body, ktere unikly az po ctvrtine iteraci (husty okraj, dendrity).
    """
    h = max(2, round(w / aspect))
    x = np.linspace(-VIEW * aspect, VIEW * aspect, w, dtype=np.float32)
    y = np.linspace(-VIEW, VIEW, h, dtype=np.float32)
    z = ((x[None, :] + 1j * y[:, None]) * np.exp(1j * rotate)).astype(np.complex64).ravel()
    n = orbits(z, c, max_iter)[0].reshape(h, w)
    ys, xs = np.nonzero((n < 0) | (n > 0.25 * max_iter))
    if not xs.size:
        return 0.0
    return max(np.abs(xs - (w - 1) / 2).max() / (w / 2), np.abs(ys - (h - 1) / 2).max() / (h / 2))


def start_pool():
    """Vytvori procesy pro julia(). Start procesu trva ~0,4 s, proto ho GUI spousti hned na zacatku
    (bez cekani), aby probehl soubezne s bootem zvukoveho serveru a ne az pri prvnim snimku."""
    global _POOL
    if _POOL is None:
        _POOL = ProcessPoolExecutor(_WORKERS)
        for _ in range(_WORKERS):
            _POOL.submit(int)  # procesy vznikaji az s prvnimi ulohami


def stop_pool():
    """Ukonci procesy. Volat pri zavreni okna: wx na macOS konci aplikaci nativne a automaticky
    uklid Pythonu (atexit) by se nestihl, procesy by zustaly viset."""
    global _POOL
    if _POOL is not None:
        _POOL.shutdown(cancel_futures=True)
        _POOL = None


# ---------------------------------------------------------------- L-systemy

def expand(axiom, rules, depth, limit=60000):
    """Prepise axiom `depth`-krat podle pravidel (paralelni prepis L-systemu: Lindenmayer 1968,
    Prusinkiewicz & Lindenmayer 1990, kap. 1); delku retezce omezi `limit` (vykon)."""
    s = axiom
    for _ in range(depth):
        nxt = "".join(rules.get(ch, ch) for ch in s)
        if len(nxt) > limit:
            break
        s = nxt
    return s


def turtle(s, angle_deg, sway_deg=0.0):
    """Zelvi grafika: vrati usecky (N, 4) jako x0, y0, x1, y1.

    F, G kresli krok, f posune, +/- otoci, [ ] ulozi/obnovi stav (zelvi interpretace podle
    Prusinkiewicz & Lindenmayer 1990, kap. 1.3 a 1.6; Abelson & diSessa 1981).
    `sway_deg` pridava k uhlu otoceni vychylku umernou hloubce vetve (efekt vetru).
    """
    x = y = 0.0
    a = math.pi / 2
    stack, segs = [], []
    turn, sway = math.radians(angle_deg), math.radians(sway_deg)
    for ch in s:
        if ch in "FGf":
            nx, ny = x + math.cos(a), y + math.sin(a)
            if ch != "f":
                segs.append((x, y, nx, ny))
            x, y = nx, ny
        elif ch == "+":
            a += turn + sway * len(stack)
        elif ch == "-":
            a -= turn - sway * len(stack)
        elif ch == "[":
            stack.append((x, y, a))
        elif ch == "]" and stack:
            x, y, a = stack.pop()
    return np.asarray(segs, np.float32).reshape(-1, 4)


def wave(segs, amp, phase, waves=3.0):
    """Vlna putujici podel souvisle krivky (vitr u L-systemu bez vetvi).

    Body krivky se posunou kolmo k jejimu smeru o amp · sin(2π·waves·s − phase), kde s = 0..1
    je poloha podel krivky. Sousedni usecky sdileji body, takze krivka zustane spojita.
    `amp` je podil velikosti obrazce.
    """
    if len(segs) < 2 or amp == 0:
        return segs
    p = np.vstack([segs[:1, :2], segs[:, 2:]])  # body P0..PN
    d = np.gradient(p, axis=0)
    normal = np.stack([-d[:, 1], d[:, 0]], 1) / (np.linalg.norm(d, axis=1, keepdims=True) + 1e-9)
    s = np.linspace(0, 1, len(p), dtype=np.float32)
    size = np.ptp(p, axis=0).max()
    p = p + normal * (amp * size * np.sin(2 * np.pi * waves * s - phase))[:, None]
    return np.hstack([p[:-1], p[1:]]).astype(np.float32)


def draw_lsystem(w, h, segs, growth, scale, thickness, color_shift, pal, rotate=0.0, buckets=128):
    """Vykresli usecky prizpusobene platnu; `growth` 0..1 urcuje podil vykreslenych usecek,
    `rotate` otoci obrazec kolem stredu [rad]."""
    img = np.zeros((h, w, 3), np.uint8)
    count = int(len(segs) * np.clip(growth, 0, 1))
    if count == 0:
        return img
    pts = segs.reshape(-1, 2)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    span = np.maximum(hi - lo, 1e-6)
    k = min(w / span[0], h / span[1]) * 0.9 * scale
    xy = (pts - (lo + hi) / 2) * k
    if rotate:
        cs, sn = math.cos(rotate), math.sin(rotate)
        xy = xy @ np.array([[cs, sn], [-sn, cs]], np.float32)
    xy[:, 1] *= -1  # osa y obrazovky miri dolu
    xy += (w / 2, h / 2)
    # souradnice v 1/16 pixelu (shift=4): pri pomalem pulzu, vetru a otaceni se cary posouvaji
    # plynule, zaokrouhleni na cele pixely by je nechalo poskakovat
    lines = (xy.reshape(-1, 2, 2)[:count] * SUBPIXEL).round().astype(np.int32)
    # barva podle poradi usecky (gradient podel vykresu); po skupinach kvuli rychlosti,
    # 128 skupin uz na oko splyne v plynuly prechod; 55 = vynechana nejtmavsi cast palety
    groups = np.array_split(np.arange(count), min(buckets, count))
    shades = paint(cycle(55 + 200 * np.arange(len(groups)) / max(1, len(groups) - 1) + color_shift), pal)
    for g, color in zip(groups, shades):
        cv2.polylines(img, list(lines[g]), False, tuple(int(c) for c in color), thickness, cv2.LINE_AA,
                      SUBPIXEL_BITS)
    return img


# ---------------------------------------------------------------- postprocessing

def brighten(img, alpha, gamma):
    """Jas obrazu: gamma > 1 zesvetli (tmave casti vic nez svetle, nic nepretece do bile
    a odstin se skoro nezmeni), alpha <= 1 obraz ztlumi (0 = cerna). Jedna tabulka LUT pro vsechny pixely
    (mocninna gamma transformace, Gonzalez & Woods 2018)."""
    if alpha == 1 and gamma == 1:
        return img
    # alpha < 0 (dynamika nad 1,67 v tichu) by se v uint8 pretocilo do svetla
    lut = 255 * min(max(alpha, 0.0), 1.0) * (np.arange(256) / 255) ** (1 / gamma)
    return cv2.LUT(img, lut.round().astype(np.uint8))


def feedback(prev, new, trail, rotate_deg, zoom, mask=None):
    """Stopy: predchozi snimek se pootoci, priblizi, ztlumi a slouci s novym (maximum).
    Inspirace: zpetna vazba obrazu ve vizualizeru MilkDrop (R. Geiss, 2001) / projectM.

    `mask` (uint8, 0/255) omezi stopy na povolene misto (u Juliovy mnoziny okoli mnoziny):
    uvnitr tvaru by maximum ze starych snimku zanechavalo „duchy“ predchozich okraju.
    """
    if prev is None or trail <= 0 or prev.shape != new.shape:
        return new
    h, w = new.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), rotate_deg, zoom)
    warped = cv2.convertScaleAbs(cv2.warpAffine(prev, m, (w, h)), alpha=trail)
    if mask is not None:
        warped = cv2.bitwise_and(warped, warped, mask=mask)
    return cv2.max(new, warped)


def draw_meters(img, feats):
    """Male sloupcove ukazatele zvukovych priznaku v levem dolnim rohu."""
    h = img.shape[0]
    for i, (name, v) in enumerate(feats.items()):
        x = 12 + i * 46
        cv2.rectangle(img, (x, h - 20), (x + 30, h - 20 - int(v * 60)), (240, 240, 240), -1)
        cv2.putText(img, name[:4], (x, h - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (200, 200, 200), 1, cv2.LINE_AA)


def _demo():
    pal = palette(cv2.COLORMAP_INFERNO)
    img, outside = julia(160, 100, complex(-0.8, 0.156), 1.0, 60, 0, pal)
    assert img.shape == (100, 160, 3) and img.any() and outside.shape == (100, 160)
    assert 0.55 < julia_extent(0, 0, 81 / 51, 40) < 0.7  # c = 0: jednotkovy kruh v ramu ±1,6
    blob, outside = julia(288, 180, complex(-0.39, 0.59), 1.0, 80, 0, pal)
    assert len(np.unique(blob[80:100, 134:154].reshape(-1, 3), axis=0)) > 5  # vnitrek podle trapu ruzne
    assert 0 < (outside == 0).mean() < 1 and blob[outside == 0].max() <= 255 * INSIDE_DIM + 1  # maska = tlumeny vnitrek
    assert (img == img[::-1, ::-1]).all()  # stredova soumernost
    rot = julia(160, 100, complex(-0.8, 0.156), 1.0, 60, 0, pal, rotate=0.7, gamma=0.3)[0]
    assert (rot == rot[::-1, ::-1]).all() and (rot != img).any()  # otoceni soumernost zachova
    assert julia(161, 101, 0.3j, 1.3, 40, 7, palette(cv2.COLORMAP_JET))[0].shape == (101, 161, 3)  # liche rozmery
    corners = julia(160, 100, complex(-0.8, 0.156), 1.0, 60, 0, pal, rotate=0.8)[0]
    assert corners[[0, 0, -1, -1], [0, -1, 0, -1]].any(axis=1).all()  # rohy nejsou cerne (vnitrek)
    ramp = paint(np.linspace(100, 101, 8, dtype=np.float32), pal)
    assert len(np.unique(ramp, axis=0)) > 2  # mezi dvema barvami palety plynuly prechod
    # Kochova krivka hloubky 1: F-F++F-F -> 4 usecky, konec 3 jednotky nad startem
    segs = turtle(expand("F", {"F": "F-F++F-F"}, 1), 60)
    assert len(segs) == 4 and np.allclose(segs[-1, 2:], (0, 3), atol=1e-5)
    waved = wave(segs, 0.05, 1.0)
    assert np.allclose(waved[:-1, 2:], waved[1:, :2]) and not np.allclose(waved, segs)  # spojita, posunuta
    segs = turtle("F[+F]F", 30)  # vetev zacina na konci kmene a miri o 30° vlevo; po ] se kmen vrati
    assert np.allclose(segs[1], (0, 1, math.cos(math.radians(120)), 1 + math.sin(math.radians(120))), atol=1e-5)
    assert np.allclose(segs[2], (0, 1, 0, 2), atol=1e-5)
    assert turtle("X", 30).shape == (0, 4)  # bez kreslicich znaku zadne usecky
    assert draw_lsystem(200, 200, segs, 1.0, 1.0, 1, 0, pal).any()
    assert not draw_lsystem(200, 200, segs, 0.0, 1.0, 1, 0, pal).any()
    # pod pixel: nepatrna zmena meritka (pulz basy) posune cary plynule, ne skokem o cely pixel
    a, b = (draw_lsystem(200, 200, segs, 1.0, sc, 1, 0, pal).astype(int) for sc in (1.0, 1.002))
    assert 0 < np.abs(a - b).max() < 200, np.abs(a - b).max()
    flat = np.full((4, 4, 3), 200, np.uint8)
    assert brighten(flat, 1.0, 2.0)[0, 0, 0] > 200  # zesvetleni bez preteceni pres 255 (uint8)
    assert brighten(flat, 0.5, 1.0)[0, 0, 0] == 100
    assert not brighten(flat, -0.2, 1.0).any()  # zaporne alpha = cerna, ne pretoceni do svetla
    print("generators.py OK")


if __name__ == "__main__":
    _demo()
