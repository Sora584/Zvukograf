"""Zvukograf – proceduralni grafika (Juliova mnozina, L-systemy) rizena zvukovym samplem.

Spusteni GUI:        python main.py [--sample soubor.wav] [--config config/default.json]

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


def main():
    ap = argparse.ArgumentParser(description="Zvukograf – procedurální grafika řízená zvukem")
    ap.add_argument("--config", default="config/default.json", help="konfigurační JSON")
    ap.add_argument("--sample", help="zvukový soubor (jinak 'sample' z konfigurace)")
    args = ap.parse_args()
    cfg = load_config(resolve(args.config))
    from gui import run
    run(cfg, args, resolve)


if __name__ == "__main__":
    main()
