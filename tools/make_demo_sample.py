"""Vygeneruje demo sample offline syntezou v pyo podle popisu skladby v JSON.

Zvuk je v konfiguraku zapsany primo objekty pyo: {"class": "SuperSaw", "detune": 0.3, ...}.
Skript sam zadne nastroje ani efekty nezna, dodava jen sekvencer: rytmus (pattern), tony
(notes), casti skladby a zesileni/zeslabeni. Vsechny moznosti formatu: config/demo_140bpm.json.

Spusteni:  python tools/make_demo_sample.py [--config config/demo.json] [--out soubor.wav]
Kontrola:  python tools/make_demo_sample.py --check   (overi konfigurak, nic nevyrenderuje)
"""
import argparse
import json
import os
import re
import sys

import pyo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACCENTS = {"X": 1.5, "x": 1.0, "o": 0.4, ".": 0.0}  # silny, normalni, slaby uder, pauza
TRACK_KEYS = {"pattern", "notes", "source", "chain", "volume"}
# pyo objekt musi v Pythonu zit, dokud ho server pouziva: mezivysledky typu `x * obalka` jinak
# uklidi garbage collector a server spadne (segfault). Proto se vse vytvorene uklada sem.
ALIVE = []


class ConfigError(Exception):
    pass


def keep(obj):
    ALIVE.append(obj)
    return obj


def note(n, where="tón"):
    """'A4' -> 440.0, 'C#3', 'Bb1' ... (anglicke nazvy: ceske H = B); cislo se bere jako Hz."""
    if isinstance(n, (int, float)):
        return float(n)
    m = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d)", str(n))
    if not m:
        raise ConfigError(f"{where}: neznámý tón {n!r} (např. 'A4', 'C#3', 'Bb1' nebo Hz; anglicky, české H = B)")
    semi = "C D EF G A B".index(m.group(1).upper()) + {"#": 1, "b": -1, "": 0}[m.group(2)]
    return 440.0 * 2 ** ((semi - 9) / 12 + int(m.group(3)) - 4)


def hits(pattern):
    """'x..X' -> [(krok, sila), ...]."""
    bad = set(pattern) - ACCENTS.keys()
    if not pattern or bad:
        raise ConfigError(f"pattern {pattern!r}: povolené znaky jsou {' '.join(ACCENTS)}")
    return [(i, ACCENTS[c]) for i, c in enumerate(pattern) if c != "."]


def build(v, ctx, where, inp=None):
    """Hodnota z konfiguraku -> pyo.

    {"class": ...} = objekt pyo (parametry se sestavi stejne, takze jdou vnorovat), seznam se
    sestavi po prvcich, "@trig" / "@note" / "@accent" je signal sekvenceru stopy, nazev tonu
    ("A1") se prevede na Hz. `inp` = vstup efektu v retezci (prvni argument tridy pyo).
    """
    if isinstance(v, dict):
        if "class" not in v:
            raise ConfigError(f"{where}: objekt potřebuje \"class\" (jméno třídy pyo)")
        cls = getattr(pyo, str(v["class"]), None)
        if not (isinstance(cls, type) and issubclass(cls, pyo.PyoObjectBase)):
            raise ConfigError(f"{where}: pyo nemá třídu {v['class']!r}")
        args = {k: build(a, ctx, f"{where}.{k}") for k, a in v.items() if k not in ("class", "dry")}
        try:
            obj = keep(cls(inp, **args) if inp is not None else cls(**args))
        except TypeError as e:
            raise ConfigError(f"{where}: {v['class']}: {e}") from None
        # "dry": k efektu se primicha puvodni signal (efekty jako Delay vraci jen ozvenu)
        return keep(obj + keep(inp * v["dry"])) if "dry" in v and inp is not None else obj
    if isinstance(v, list):
        if v and all(isinstance(a, list) and all(isinstance(b, (int, float)) for b in a) for a in v):
            return [tuple(a) for a in v]  # body tabulek [[x, y], ...]: pyo (C) chce n-tice, se seznamy spadne
        return [build(a, ctx, f"{where}[{i}]") for i, a in enumerate(v)]
    if isinstance(v, str) and v.startswith("@"):
        if v[1:] not in ctx:
            raise ConfigError(f"{where}: {v} tu není (k dispozici: {', '.join('@' + k for k in ctx) or 'nic'}; "
                              "@trig/@accent potřebují pattern, @note potřebuje notes)")
        return ctx[v[1:]]
    if isinstance(v, str) and re.fullmatch(r"[A-G][#b]?-?\d", v):
        return note(v, where)
    return v


def build_track(name, t, step, gate):
    where = f"stopa '{name}'"
    unknown = set(t) - TRACK_KEYS
    if unknown:
        raise ConfigError(f"{where}: neznámé klíče {sorted(unknown)} (povolené: {sorted(TRACK_KEYS)})")
    if "source" not in t:
        raise ConfigError(f"{where}: chybí \"source\"")

    # Sekvencer: Seq vysila udery v rozestupech patternu, SDelay posune prvni uder na jeho krok;
    # Iter na kazdy uder vezme dalsi silu uderu a dalsi ton (dokola).
    ctx = {}
    if "pattern" in t:
        h = hits(t["pattern"])
        if not h:
            raise ConfigError(f"{where}: pattern nemá žádný úder")
        n = len(t["pattern"])
        gaps = [b[0] - a[0] for a, b in zip(h, h[1:])] + [h[0][0] + n - h[-1][0]]
        trig = keep(pyo.Seq(time=step, seq=gaps).play())
        if h[0][0]:
            trig = keep(pyo.SDelay(trig, delay=h[0][0] * step, maxdelay=n * step + 0.01))
        ctx["trig"] = trig
        ctx["accent"] = keep(pyo.Iter(trig, choice=[s for _, s in h], init=h[0][1]))
    if "notes" in t:
        notes = [note(x, where) for x in t["notes"]]
        multi = "trig" in ctx and len(notes) > 1
        ctx["note"] = keep(pyo.Iter(ctx["trig"], choice=notes, init=notes[0])) if multi else notes[0]

    x = build(t["source"], ctx, f"{where}.source")
    if "trig" in ctx:
        x = keep(x * ctx["accent"])
    for i, block in enumerate(t.get("chain", [])):
        x = build(block, ctx, f"{where}.chain[{i}]", inp=x)
    vol = build(t.get("volume", 1.0), ctx, f"{where}.volume")
    return keep(keep(pyo.Mix(x, voices=1, mul=vol)) * gate)


def timeline(points, length):
    """[(cas, hodnota), ...] -> Linseg; prechody 20 ms brani lupancum na hranach casti."""
    out = []
    for time, v in points:
        if out and out[-1][1] != v and time > out[-1][0]:
            out.append((max(time - 0.02, out[-1][0]), out[-1][1]))
        out.append((time, v))
    out.append((length, out[-1][1]))
    return keep(pyo.Linseg(out).play())


def plan(cfg):
    """Overi tempo a casti; vrati (krok patternu [s], takt [s], zacatky casti [s], delka [s])."""
    try:
        bpm = float(cfg["bpm"])
        sections, tracks = cfg["sections"], cfg["tracks"]
    except KeyError as e:
        raise ConfigError(f"v konfiguráku chybí {e}") from None
    if bpm <= 0 or not sections:
        raise ConfigError("bpm musí být > 0 a sections nesmí být prázdné")
    beat = 60 / bpm
    bar = beat * cfg.get("beats_per_bar", 4)
    step = beat / cfg.get("steps_per_beat", 4)
    t0, starts = 0.0, []
    for i, sec in enumerate(sections):
        label = f"část {i} ({sec.get('name', '?')})"
        if sec.get("bars", 0) <= 0:
            raise ConfigError(f"{label}: bars musí být > 0")
        for name in sec.get("play", []):
            if name not in tracks:
                raise ConfigError(f"{label}: stopa {name!r} neexistuje")
        if sec.get("fade") not in (None, "in", "out"):
            raise ConfigError(f"{label}: fade musí být \"in\" nebo \"out\"")
        starts.append(t0)
        t0 += sec["bars"] * bar
    return step, bar, starts, t0


def render(cfg, out_path=None):
    step, bar, starts, length = plan(cfg)
    sections = cfg["sections"]
    out = os.path.join(ROOT, out_path or cfg.get("output", "data/demo.wav"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    s = pyo.Server(audio="offline", nchnls=1, sr=cfg.get("sample_rate", 44100)).boot()
    s.recordOptions(dur=length, filename=out, fileformat=0, sampletype=1)  # WAV, 24 bit

    voices = [build_track(name, t, step, timeline(
        [(st, int(name in sec.get("play", []))) for st, sec in zip(starts, sections)], length))
        for name, t in cfg["tracks"].items()]

    fade = []  # zesileni / zeslabeni celeho mixu behem casti s "fade"
    for st, sec in zip(starts, sections):
        a, b = {"in": (0, 1), "out": (1, 0)}.get(sec.get("fade"), (1, 1))
        fade += [(st, a), (st + sec["bars"] * bar, b)]
    x = keep(pyo.Mix(voices, voices=1))
    m = cfg.get("master", {})
    for i, block in enumerate(m.get("chain", [])):
        x = build(block, {}, f"master.chain[{i}]", inp=x)
    keep(keep(x * keep(pyo.Linseg(fade).play()) * m.get("volume", 1.0)).out())
    s.start()  # offline server vyrenderuje celou skladbu a skonci
    ALIVE.clear()
    return out, length


def _selftest():
    assert round(note("A4"), 6) == 440 and round(note("A1"), 2) == 55.0 and round(note("C4"), 2) == 261.63
    assert note("Bb1") == note("A#1") and note(98) == 98.0
    assert hits("x..X.o") == [(0, 1.0), (3, 1.5), (5, 0.4)]
    for bad in (lambda: note("H2"), lambda: hits("x-x"), lambda: build({"class": "Neexistuje"}, {}, "t"),
                lambda: build("@note", {}, "t")):
        try:
            bad()
        except ConfigError:
            continue
        raise AssertionError("chybný vstup prošel kontrolou")


def main():
    ap = argparse.ArgumentParser(description="Syntéza demo samplu podle konfiguráku")
    ap.add_argument("--config", default="config/demo.json", help="popis skladby (JSON)")
    ap.add_argument("--out", help="výstupní WAV (jinak 'output' z konfiguráku)")
    ap.add_argument("--check", action="store_true", help="jen ověřit konfigurák, nic nevyrenderovat")
    args = ap.parse_args()
    path = args.config if os.path.isabs(args.config) else os.path.join(ROOT, args.config)
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
        if args.check:
            step = plan(cfg)[0]
            server = pyo.Server(audio="offline").boot()  # noqa: F841 (stopy se sestavi, server se nespusti)
            _selftest()
            for name, t in cfg["tracks"].items():
                build_track(name, t, step, 1)
            for i, block in enumerate(cfg.get("master", {}).get("chain", [])):
                build(block, {}, f"master.chain[{i}]", inp=keep(pyo.Sig(0)))
            print(f"{args.config}: v pořádku (stopy: {len(cfg['tracks'])}, části: {len(cfg['sections'])})")
            return
        out, length = render(cfg, args.out)
    except (ConfigError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
        sys.exit(f"Chyba v {args.config}: {e}")
    print(f"Uloženo: {out} ({length:.1f} s)")


if __name__ == "__main__":
    main()
