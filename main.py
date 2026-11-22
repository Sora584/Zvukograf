"""Zvukograf – proceduralni grafika (Juliova mnozina, L-systemy) rizena zvukovym samplem.

Spusteni GUI:        python main.py [--sample soubor.wav] [--config config/default.json]
Offline render MP4:  python main.py --render output/nahled.mp4 [--seconds 20] [--mode lsystem] [--preset Keř]

Na nejvyssi urovni jsou jen lehke importy: procesy pro vypocet Juliovy mnoziny (spawn) tento
soubor pri startu nacitaji znovu a nepotrebuji pyo, wx ani OpenCV.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))


def load_config(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def resolve(path):
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def render_offline(cfg, args):
    """Bez GUI vyrenderuje video ze zvuku (bez zvukove stopy) v plne kvalite."""
    import pyo

    from audio import analyze, apply_eq, eq_gain, estimate_tempo, features_at, load_samples
    from generators import stop_pool
    from visualizer import Visualizer, open_writer

    server = pyo.Server(audio="offline").boot()  # jen kvuli dekodovani souboru pres SndTable
    samples, sr, _ = load_samples(resolve(args.sample or cfg["sample"]))
    server.shutdown()
    fps = cfg["fps"]
    feats = analyze(samples, sr, fps)
    vis = Visualizer(cfg)
    vis.tempo = estimate_tempo(samples, sr)
    if args.preset:  # predloha L-systemu sama zvoli L-system
        vis.set(mode="lsystem", preset=args.preset)
    if args.mode:
        vis.set(mode=args.mode)
    gains = [eq_gain(vis.params[k]) for k in ("eq_bass", "eq_mid", "eq_high")]
    out = resolve(args.render)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    writer = open_writer(out, fps, (vis.w, vis.h))
    frames = int(min(args.seconds, len(samples) / sr) * fps)
    for i in range(frames):
        f = apply_eq(features_at(feats, i / fps, fps), gains, feats["band_share"])
        writer.write(vis.render(f, 1 / fps))
    writer.release()
    stop_pool()
    print(f"Uloženo {frames} snímků do {out}")


def main():
    ap = argparse.ArgumentParser(description="Zvukograf – procedurální grafika řízená zvukem")
    ap.add_argument("--config", default="config/default.json", help="konfigurační JSON")
    ap.add_argument("--sample", help="zvukový soubor (jinak 'sample' z konfigurace)")
    ap.add_argument("--render", metavar="OUT.mp4", help="bez GUI vyrenderovat video do souboru")
    ap.add_argument("--seconds", type=float, default=20, help="délka offline renderu [s]")
    ap.add_argument("--mode", choices=("julia", "lsystem"), help="generátor pro offline render")
    ap.add_argument("--preset", help="předloha L-systému pro offline render")
    args = ap.parse_args()
    cfg = load_config(resolve(args.config))
    if args.preset and args.preset not in cfg["lsystems"]:
        ap.error(f"neznámá předloha {args.preset!r} (k dispozici: {', '.join(cfg['lsystems'])})")
    if args.render:
        render_offline(cfg, args)
    else:
        from gui import run
        run(cfg, args, resolve)


if __name__ == "__main__":
    main()
