"""Iterace Juliovy mnoziny z -> z² + c a jeji obarveni (jen numpy).

Modul je zamerne bez dalsich zavislosti: pouzivaji ho pracovni procesy (generators.julia),
a ty si tak pri startu nactou jen numpy, ne OpenCV, pyo ani wx. Procesy pocitaji i obarveni,
takze hlavni proces jen sklada hotove radky obrazu.
"""
import numpy as np

CHECK_EVERY = 4   # jak casto [iterace] se hledaji body, ktere uz jiste zustanou uvnitr
INSIDE_DIM = 0.3  # nejvetsi jas vnitrku mnoziny vuci barve okraje (0 = cerny vnitrek)


def attractor(c):
    """Pritahujici pevny bod z* = z*² + c a polomer kruhu kolem nej, ze ktereho uz zadny bod neunikne.

    Pro w = z − z* plati f(z) − z* = w·(w + 2z*), takze pro |w| < 1 − |2z*| se |w| kazdou
    iteraci zmensi: bod v tom kruhu zustane navzdy uvnitr mnoziny. Kdyz |2z*| ≥ 1, pevny bod
    nepritahuje a vraci se None (u c = μ/2 − μ²/4 je z* = μ/2, tedy |μ| < 1).
    Pevny bod a jeho multiplikator f'(z*) = 2z*: Milnor 2006; odhad kruhu je vlastni (elementarni).
    """
    z = (1 - np.sqrt(1 - 4 * complex(c))) / 2
    rho = 1 - abs(2 * z)
    return (z, rho) if rho > 0 else None


def orbits(z, c, max_iter, early=True):
    """Iteruje body z: vrati hladky pocet iteraci (-1 = bod neunikl, vnitrek) a min |z|² drahy.

    Algoritmus doby uniku (|z| > 2, Peitgen & Saupe 1988), hladky pocet n + 1 − log2(ln|z|)
    (Vepstas 1997), nejmensi |z| drahy = orbit trap s pasti v bode 0 (Carlson 1999).

    `early` ukonci vypocet bodu, ktere vstoupily do kruhu kolem pritahujiciho bodu (viz attractor).
    """
    idx = np.arange(z.size)
    n = np.full(z.size, -1.0, np.float32)
    trap = np.full(z.size, 4.0, np.float32)
    t = trap.copy()  # trap jeste zivych bodu (zkracuje se spolu se z)
    att = attractor(c) if early else None
    # Draha se k z* blizi zhruba geometricky s kvocientem |2z*| = 1 − ρ: ze vzdalenosti ~0,5 se
    # do kruhu dostane asi za log(ρ/0,5)/log(1 − ρ) iteraci. Driv kontrolovat nema smysl (u |μ| ≈ 0,99
    # by se jen zdrzovalo), proto se zacne az v polovine tohoto odhadu.
    first = 0.5 * np.log(att[1] / 0.5) / np.log(1 - min(att[1], 0.99)) if att else max_iter
    for i in range(max_iter):
        z *= z
        z += c
        m = z.real * z.real + z.imag * z.imag
        np.minimum(t, m, out=t)
        esc = m > 4.0
        if esc.any():
            # hladky pocet iteraci: i + 1 − log2(log|z|); body daleko od stredu (rohy obrazu)
            # utecou hned a vysel by zaporny = vnitrek, proto spodni mez 0
            n[idx[esc]] = np.maximum(i + 1 - np.log2(0.5 * np.log(m[esc]) + 1e-9), 0)
        drop = esc
        if i >= first and i % CHECK_EVERY == CHECK_EVERY - 1:
            # draha se k z* stahuje, takze nejmensi budouci |z| je aspon |z*| − |w|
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
    """Posun palety „tam a zpet“ (0..255..0): palety OpenCV nejsou cyklicke a prosty posun
    modulo 256 by vytvoril ostry sev svetla -> cerna, ktery by jezdil obrazem."""
    v = np.asarray(v, np.float32) % 510
    return 255 - np.abs(v - 255)


def paint(v, pal):
    """Obarvi pole v (float, 0..255) paletou pal (256 × 3, uint8) -> pole (..., 3) uint8.

    Mezi sousednimi barvami palety se linearne interpoluje: primy prevod na uint8 by dal jen
    256 urovni a v plynulych prechodech schody.
    """
    v = np.clip(np.asarray(v, np.float32), 0, 255)
    i = np.minimum(v.astype(np.int32), 254)
    lo = pal[i].astype(np.float32)
    return (lo + (pal[i + 1] - lo) * (v - i)[..., None] + 0.5).astype(np.uint8)


def color(n, trap, max_iter, gamma, bands, shift, pal):
    """Obarveni bodu: hladky pocet iteraci -> paleta, vraci (barvy (N, 3), maska vnitrku).

    `gamma` je exponent (mensi = tenka zarici vlakna), `bands` pocet pruchodu paletou (tam
    a zpet) pres rozsah iteraci, `shift` posun palety. Vnitrek ma barvu okraje mnoziny
    ztmavenou podle „orbit trap“ (nejmensi |z| na draze bodu, nejvys na INSIDE_DIM jasu):
    jeden odstin s plynulym stinovanim.
    """
    # hladke n muze presahnout pocet iteraci -> orez, jinak by barva pretekla do zacatku palety
    img = paint(cycle(np.clip(n / max_iter, 0, 1) ** gamma * (255 * bands) + shift), pal)
    inside = n < 0
    edge = paint(cycle(255 * bands + shift), pal).astype(np.float32)  # barva okraje (n = max)
    # trap je min |z|², sqrt(sqrt) = odmocnina z min |z|; mocnina 2,2 dela tmave stredy bunek
    # a svetlejsi jejich okraje (dojem hloubky)
    shade = INSIDE_DIM * np.clip(np.sqrt(np.sqrt(trap[inside])) * 1.4, 0, 1) ** 2.2
    img[inside] = (edge * shade[:, None]).astype(np.uint8)
    return img, inside


def rows(x, y, rotate, c, max_iter, look):
    """Prace jednoho procesu: radky mrizky y × x (otocene o rotate) -> obarvene radky
    (len(y), len(x), 3) a maska vnitrku. `look` = (gamma, bands, shift, pal) pro color()."""
    # otoceni kolem stredu zachova soumernost z / -z, takze vypocet poloviny obrazu plati dal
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
    assert attractor(complex(-0.8, 0.156)) is None  # mimo kardioidu: bez pritahujiciho bodu
    # predcasne ukonceni nemeni, ktere body jsou uvnitr, ani pocet iteraci unikajicich bodu
    g = np.linspace(-1.6, 1.6, 200, dtype=np.float32)
    grid = (g[None, :] + 1j * g[:, None]).astype(np.complex64).ravel()
    fast, tf = orbits(grid.copy(), c, 300)
    slow, ts = orbits(grid.copy(), c, 300, early=False)
    assert ((fast < 0) == (slow < 0)).all() and np.array_equal(fast, slow)
    assert np.abs(np.sqrt(tf) - np.sqrt(ts)).max() < 0.05  # trap (stinovani vnitrku) skoro stejny
    assert list(cycle([0, 255, 300, 510])) == [0, 255, 210, 0]  # paleta bez skoku
    pal = np.stack([np.arange(256)] * 3, 1).astype(np.uint8)  # seda paleta: barva = index
    assert (paint([[10.0, 10.5, 300.0]], pal)[0, :, 0] == [10, 11, 255]).all()  # interpolace, orez
    img, inside = color(fast, tf, 300, 0.5, 1.5, 0.0, pal)
    assert img.shape == (fast.size, 3) and (inside == (fast < 0)).all()
    assert img[inside].max() <= 255 * INSIDE_DIM + 1  # tlumeny vnitrek
    print("fractal.py OK")


if __name__ == "__main__":
    _demo()
