"""Kalibrace tabulky JULIA_R (src/visualizer.py) nezavisle na palete a gamme.

Pro |μ| z intervalu 0,90–1,06 se spocita Juliova mnozina c = μ/2 − μ²/4 pres cely obeh θ
(zaramovana jako v aplikaci na 85 % obrazu) a jeji hladky pocet iteraci n/max_iter (vnitrek = 1).
Mira zmeny obrazu mezi sousednimi |μ| je prumerny absolutni rozdil techto poli. Tabulka pak
rozdeli rozsah tak, aby kazdy krok u dostal stejny dil kumulativni zmeny (3/4 vahy) a stejny
dil |μ| (1/4, at se nepreskoci oblasti, kde se obraz meni jen malo).

    python tools/calibrate_julia.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from fractal import orbits  # noqa: E402
from generators import VIEW, julia_extent  # noqa: E402

W, H, ITERS, ANGLES = 160, 100, 80, 24
R = np.round(np.arange(0.9, 1.0605, 0.002), 4)


def field(c):
    """Hladky pocet iteraci n/max_iter (vnitrek = 1) zaramovane mnoziny."""
    zoom = 0.85 / max(julia_extent(c, 0.0, W / H, ITERS), 1e-3)
    x = np.linspace(-VIEW * W / H, VIEW * W / H, W, dtype=np.float32) / zoom
    y = np.linspace(-VIEW, VIEW, H, dtype=np.float32) / zoom
    n = orbits((x[None, :] + 1j * y[:, None]).astype(np.complex64).ravel(), c, ITERS)[0]
    return np.where(n < 0, 1.0, np.clip(n / ITERS, 0, 1))


def main():
    theta = np.linspace(0, 2 * np.pi, ANGLES, endpoint=False) + 0.1  # mimo hrot kardioidy θ = 0
    change = np.zeros(len(R) - 1)
    for t in theta:
        prev = None
        for i, r in enumerate(R):
            mu = r * np.exp(1j * t)
            f = field(mu / 2 - mu * mu / 4)
            if prev is not None:
                change[i - 1] += np.abs(f - prev).mean() / ANGLES
            prev = f
    cum = np.concatenate([[0], np.cumsum(change)])
    u = 0.75 * cum / cum[-1] + 0.25 * (R - R[0]) / (R[-1] - R[0])
    table = np.interp(np.linspace(0, 1, 9), u, R)
    print("JULIA_R =", tuple(round(float(v), 3) for v in table))


if __name__ == "__main__":
    main()
