"""Iterace Juliovy mnoziny z -> z² + c a jeji obarveni (jen numpy).

Jen numpy: pracovni procesy (generators.julia) tak nestartuji s OpenCV, pyo ani wx.
Procesy i obarvuji, hlavni proces jen sklada hotove radky.
"""
import numpy as np

CHECK_EVERY = 4   # po kolika iteracich hledat body, ktere jiste zustanou uvnitr
INSIDE_DIM = 0.3  # max. jas vnitrku vuci barve okraje (0 = cerny)


def attractor(c):
    """Pritahujici pevny bod z* = z*² + c a polomer kruhu kolem nej, z nehoz nic neunikne.

    w = z − z*: f(z) − z* = w·(w + 2z*), pro |w| < 1 − |2z*| se |w| zmensuje, bod zustane uvnitr.
    Pri |2z*| ≥ 1 (u c = μ/2 − μ²/4 je z* = μ/2, tedy |μ| ≥ 1) vraci None.
    Pevny bod a multiplikator 2z*: Milnor 2006; odhad kruhu vlastni.
    """
    z = (1 - np.sqrt(1 - 4 * complex(c))) / 2
    rho = 1 - abs(2 * z)
    return (z, rho) if rho > 0 else None


def orbits(z, c, max_iter, early=True):
    """Hladky pocet iteraci (-1 = vnitrek) a min |z|² drahy pro body z.

    Doba uniku |z| > 2 (Peitgen & Saupe 1988), hladky pocet n + 1 − log2(ln|z|) (Vepstas 1997),
    min |z| = orbit trap v bode 0 (Carlson 1999). `early` konci body v kruhu z attractor().
    """
    idx = np.arange(z.size)
    n = np.full(z.size, -1.0, np.float32)
    trap = np.full(z.size, 4.0, np.float32)
    t = trap.copy()  # trap zivych bodu (zkracuje se se z)
    att = attractor(c) if early else None
    # Draha se k z* blizi geometricky s kvocientem 1 − ρ: z ~0,5 do kruhu za log(ρ/0,5)/log(1 − ρ)
    # iteraci; kontrolovat se zacne v polovine (driv jen zdrzuje, hlavne u |μ| ≈ 0,99).
    first = 0.5 * np.log(att[1] / 0.5) / np.log(1 - min(att[1], 0.99)) if att else max_iter
    for i in range(max_iter):
        z *= z
        z += c
        m = z.real * z.real + z.imag * z.imag
        np.minimum(t, m, out=t)
        esc = m > 4.0
        if esc.any():
            # i + 1 − log2(ln|z|); vzdalene body (rohy) by daly zaporne = vnitrek, proto mez 0
            n[idx[esc]] = np.maximum(i + 1 - np.log2(0.5 * np.log(m[esc]) + 1e-9), 0)
        drop = esc
        if i >= first and i % CHECK_EVERY == CHECK_EVERY - 1:
            # draha se stahuje k z*: budouci |z| ≥ |z*| − |w|
            dr, di = z.real - att[0].real, z.imag - att[0].imag
            w2 = dr * dr + di * di
            stay = w2 < att[1] ** 2
            if stay.any():
                t[stay] = np.minimum(t[stay], np.maximum(abs(att[0]) - np.sqrt(w2[stay]), 0) ** 2)
                trap[idx[stay]] = t[stay]
                drop = esc | stay
        if drop.any():
            keep = ~drop
            z, idx, t = z[keep], idx[keep], t[keep]
            if not idx.size:
                break
    trap[idx] = t
    return n, trap


def cycle(v):
    """Posun palety tam a zpet (0..255..0): modulo 256 by u necyklickych palet OpenCV dal
    ostry sev svetla -> cerna jezdici obrazem."""
    v = np.asarray(v, np.float32) % 510
    return 255 - np.abs(v - 255)


def paint(v, pal):
    """v (float 0..255) -> barvy z palety pal (256 × 3 uint8), linearne mezi sousednimi barvami
    (prevod na uint8 by dal schody v prechodech)."""
    v = np.clip(np.asarray(v, np.float32), 0, 255)
    i = np.minimum(v.astype(np.int32), 254)
    lo = pal[i].astype(np.float32)
    return (lo + (pal[i + 1] - lo) * (v - i)[..., None] + 0.5).astype(np.uint8)


def color(n, trap, max_iter, gamma, bands, shift, pal):
    """Hladky pocet iteraci -> (barvy (N, 3), maska vnitrku).

    `gamma` exponent (mensi = tenka zarici vlakna), `bands` pruchodu paletou, `shift` posun.
    Vnitrek = barva okraje ztmavena podle orbit trap (max INSIDE_DIM).
    """
    # hladke n muze presahnout max_iter -> orez (jinak pretece na zacatek palety)
    img = paint(cycle(np.clip(n / max_iter, 0, 1) ** gamma * (255 * bands) + shift), pal)
    inside = n < 0
    edge = paint(cycle(255 * bands + shift), pal).astype(np.float32)  # barva pri n = max
    # √√trap = √min|z|; mocnina 2,2: tmave stredy bunek, svetlejsi okraje (hloubka)
    shade = INSIDE_DIM * np.clip(np.sqrt(np.sqrt(trap[inside])) * 1.4, 0, 1) ** 2.2
    img[inside] = (edge * shade[:, None]).astype(np.uint8)
    return img, inside


def rows(x, y, rotate, c, max_iter, look):
    """Prace procesu: mrizka y × x otocena o rotate -> obarvene radky a maska vnitrku.
    `look` = (gamma, bands, shift, pal) pro color()."""
    # otoceni kolem stredu zachova soumernost z / -z (polovina obrazu plati dal)
    z = ((x[None, :] + 1j * y[:, None]) * np.exp(1j * rotate)).astype(np.complex64).ravel()
    img, inside = color(*orbits(z, c, max_iter), max_iter, *look)
    return img.reshape(len(y), len(x), 3), inside.reshape(len(y), len(x))


def _demo():
    n, trap = orbits(np.array([0, 0.9j, 3], np.complex64), 0, 1)  # c = 0: z1 = z0², |z1|² = 0,6561
    assert n[0] == n[1] == -1 and n[2] >= 0 and trap[0] == 0 and abs(trap[1] - 0.6561) < 1e-5
    mu = 0.95 * np.exp(0.7j)
    c = mu / 2 - mu * mu / 4
    z0, rho = attractor(c)
    assert abs(z0 - mu / 2) < 1e-6 and abs(rho - 0.05) < 1e-6
    assert attractor(complex(-0.8, 0.156)) is None  # mimo kardioidu
    # early nemeni vnitrek ani pocty iteraci
    g = np.linspace(-1.6, 1.6, 200, dtype=np.float32)
    grid = (g[None, :] + 1j * g[:, None]).astype(np.complex64).ravel()
    fast, tf = orbits(grid.copy(), c, 300)
    slow, ts = orbits(grid.copy(), c, 300, early=False)
    assert ((fast < 0) == (slow < 0)).all() and np.array_equal(fast, slow)
    assert np.abs(np.sqrt(tf) - np.sqrt(ts)).max() < 0.05  # trap skoro stejny
    assert list(cycle([0, 255, 300, 510])) == [0, 255, 210, 0]  # paleta bez skoku
    pal = np.stack([np.arange(256)] * 3, 1).astype(np.uint8)  # seda: barva = index
    assert (paint([[10.0, 10.5, 300.0]], pal)[0, :, 0] == [10, 11, 255]).all()  # interpolace, orez
    img, inside = color(fast, tf, 300, 0.5, 1.5, 0.0, pal)
    assert img.shape == (fast.size, 3) and (inside == (fast < 0)).all()
    assert img[inside].max() <= 255 * INSIDE_DIM + 1  # tlumeny vnitrek
    print("fractal.py OK")


if __name__ == "__main__":
    _demo()
