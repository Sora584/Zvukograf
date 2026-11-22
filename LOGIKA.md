# Zvukograf: přesná logika aplikace

Referenční popis toho, co přesně dělá každá část kódu: vstupy, výstupy, kroky výpočtu,
vzorce a konstanty s hodnotami. Výklad, *proč* je to tak navržené, a historie ladění jsou
v `JAK_TO_FUNGUJE.md`. Úprava demo skladby je v `DEMO_NAVOD.md`.

Značení: `s` = citlivost na zvuk (posuvník), `d` = vliv dynamiky (posuvník), `dt` = krok
snímku [s], `e(klíč, cíl, τ, …)` = vyhlazení `Smoother` (viz [5.1](#51-smoother)).
`clip(x, a, b)` = omezení do intervalu.

Obsah:

0. [Celkový tok](#0-celkový-tok)
1. [`main.py`: vstupní bod](#1-mainpy-vstupní-bod)
2. [`src/audio.py`: zvuk](#2-srcaudiopy-zvuk)
3. [`src/fractal.py`: výpočet Juliovy množiny](#3-srcfractalpy-výpočet-juliovy-množiny)
4. [`src/generators.py`: kreslení](#4-srcgeneratorspy-kreslení)
5. [`src/visualizer.py`: mapování zvuk → obraz](#5-srcvisualizerpy-mapování-zvuk--obraz)
6. [`src/gui.py`: aplikace](#6-srcguipy-aplikace)
7. [`tools/make_demo_sample.py`: demo skladba](#7-toolsmake_demo_samplepy-demo-skladba)
8. [`config/default.json`](#8-configdefaultjson)
9. [Samotesty](#9-samotesty)

---

## 0. Celkový tok

```
soubor zvuku ──► audio.load_samples ──► mono float32 + sr (+ pyo tabulka pro přehrávání)
                       │
                       ├─► audio.analyze ───────► 7 příznaků × počet snímků (0..1) + band_share
                       └─► audio.estimate_tempo ► BPM (nebo None)

každý snímek:
pozice ve zvuku ─► features_at ─► apply_eq (EQ z posuvníků) ─► Visualizer.render
                                                                 │
                     scéna (JuliaScene / LSystemScene).draw ◄────┤
                     jas + záblesk (brighten) ◄──────────────────┤
                     stopy (feedback s předchozím snímkem) ◄─────┤
                     ukazatele příznaků (draw_meters) ◄──────────┘
                                                                 ▼
                                    GUI: zobrazení / záznam MP4 / PNG   nebo   offline: MP4
```

Analýza běží jednou pro celou skladbu (při načtení). Za běhu se příznaky jen čtou z tabulky
podle pozice přehrávání.

---

## 1. `main.py`: vstupní bod

Na nejvyšší úrovni jsou jen lehké importy (`argparse`, `json`, `os`, `sys`). Pracovní procesy
Juliovy množiny tento soubor při startu načítají znovu (metoda *spawn*) a nepotřebují pyo,
wx ani OpenCV.

| Funkce | Logika |
|---|---|
| `resolve(path)` | relativní cestu vztáhne ke kořeni projektu |
| `load_config(path)` | načte JSON (UTF-8) |
| `main()` | zpracuje argumenty a načte konfiguraci. Neznámá `--preset` skončí chybou se seznamem předloh. S `--render` spustí `render_offline`, jinak `gui.run` |
| `render_offline(cfg, args)` | viz níže |

Argumenty: `--config` (výchozí `config/default.json`), `--sample` (jinak `cfg["sample"]`),
`--render OUT.mp4`, `--seconds` (20), `--mode julia|lsystem`, `--preset`.

**`render_offline`** (bez GUI a bez zvukové stopy):

1. Spustí offline pyo server jen kvůli dekódování souboru, načte vzorky a server vypne.
2. `analyze` pro `cfg["fps"]` a `estimate_tempo`.
3. `Visualizer(cfg)`. `--preset` nastaví `mode = lsystem` a předlohu, potom `--mode` přepíše generátor.
4. Zisky EQ z výchozích parametrů (`eq_gain`).
5. Počet snímků = `int(min(seconds, délka) · fps)`. Pro snímek `i`: `apply_eq(features_at(feats, i/fps))`
   → `vis.render(f, 1/fps)` → zápis do MP4. `budget = None`, tedy vždy plná kvalita.
6. Zavře soubor a ukončí procesy (`stop_pool`).

---

## 2. `src/audio.py`: zvuk

### 2.1 Konstanty

| Jméno | Hodnota | Význam |
|---|---|---|
| `FEATURES` | `rms, bass, mid, high, centroid, onset, energy` | příznaky snímku |
| `SILENT` | všechny 0, `energy` 0,5 | příznaky v pauze |
| `EQ_FREQS` | 250 Hz, 4000 Hz | dělicí frekvence pásem |
| `EQ_OFF_DB` | −24 dB | spodní konec posuvníku EQ = pásmo vypnuté |
| `EQ_KNEE`, `EQ_CEIL` | 0,8; 1,5 | měkké omezení pásem po EQ |

### 2.2 Načtení

**`load_samples(path)`** (vyžaduje nabootovaný pyo server):

1. `pyo.sndinfo` (None → `ValueError`). `pyo.SndTable(path)`.
2. Vzorky všech kanálů přímo z bufferu tabulky → průměr kanálů = mono float32.
3. Nekonečné hodnoty a hodnoty s `|x| > 4` → 0 (vadné vzorky dekodéru MP3).
4. Vrací `(vzorky, sr, tabulka)`.

**`features_at(feats, pos, fps)`**: index `int(pos · fps) mod počet snímků` (skladba se
opakuje dokola) → slovník 7 příznaků jako float.

### 2.3 Analýza: `analyze(samples, sr, fps, n_fft=2048)`

Pomocné funkce:

- `_norm(x)` = `clip(x / (p95(x) + 1e-9), 0, 1)` (normování na 95. percentil skladby).
- `_lowpass(x, τ, fps)`: jednopólový filtr `acc += k·(v − acc)`, `k = 1 − exp(−1/(fps·τ))`.
  S `follow=True` je to obálkový sledovač: při `v > acc` je `acc = v` (náběh okamžitý),
  filtruje se jen pokles.
- `_zero_phase(x, τ, fps)` = `_lowpass` dopředu a pak pozpátku (bez zpoždění).

Kroky:

1. Snímky: `hop = sr/fps`, počet `int(len/hop)`. Okno Hann o `n_fft` vzorcích je **centrované**
   na čas snímku (signál doplněný nulami o `n_fft/2` z obou stran).
2. Po blocích 1024 snímků (kvůli paměti) pro každý snímek z okenovaného signálu:
   - `rms` = `sqrt(mean(rámec²))`;
   - pásma `bass` 20–250 Hz, `mid` 250–4000 Hz, `high` 4000–16000 Hz = průměr `|X|` přes biny pásma;
   - `centroid` = `Σ|X|·f / Σ|X|`;
   - spektrální tok = `Σ max(0, L_t − L_{t−1})`, kde `L = log1p(|X| · 20/n_fft)`.
     Předchozí snímek se přenáší přes hranici bloku;
   - výkon pásem `Σ|X|²` se sčítá přes celou skladbu.
3. **energy**: `loud = 20·log10(_zero_phase(rms, 0,7 s) + 1e-6)`, zdola omezené na `max − 40 dB`.
   `span = max(p95 − p5, 20 dB)`. `energy = clip(0,5 + (loud − median(loud)) / span, 0, 1)`.
4. **rms** = `_lowpass(_norm(rms), 0,05 s, follow)`.
5. **bass/mid/high** = `_lowpass(_norm(pásmo), 0,065 s, follow)`.
6. **centroid** = `_zero_phase(_norm(centroid), 0,1 s)`.
7. **onset**:
   - `flux = _norm(tok)`, `local` = klouzavý průměr přes `max(3, int(0,5·fps))` snímků;
   - úder = `flux > local + 0,12` **a** snímek je maximem v okně ±`max(1, round(0,06·fps))` snímků;
   - síla úderu `j` = `přesah_j / (1,25 · median(přesah posledních ≤ 9 úderů))`, omezená na 0,3–1
     (`přesah = flux − local`);
   - obálka: v úderu = síla, jinak předchozí hodnota · `exp(−1/(fps·0,2))`.
8. **band_share** = výkon pásem / celkový výkon (3 čísla, součet 1).

Výstup: slovník 7 vektorů float32 (jeden prvek na snímek) + `band_share`.

### 2.4 Tempo: `estimate_tempo(samples, sr, lo=60, hi=250, ref=120)`

1. Kratší než 4 s → `None`. Při `sr > 32000` se bere každý druhý vzorek.
2. STFT `n_fft = 1024`, `hop = 512`, `S = log1p|X|`, `rate = sr/hop`.
3. Obálka `env = Σ max(0, ΔS)`, vyhlazená oknem Hann(7), bez průměru.
4. Autokorelace `ac` pro zpoždění odpovídající `lo`–`hi` BPM.
   `score = ac · exp(−½·(log2(bpm/ref)/1,4)²)`, maximum se zpřesní parabolickou interpolací
   → `tempo = 60·rate/lag`.
5. **Oktáva:** `_beat_tempo` (pásmo 20–250 Hz):
   - obálka basového toku;
   - údery = lokální maxima v okně ±70 ms nad 90. percentilem obálky a ≥ 0,3× 90. percentilu síly úderů;
   - rozestupy v rozsahu `60/hi`–`60/lo` s;
   - aspoň 8 rozestupů → `60/median`, jinak `None`.

   Pokud je k dispozici, `tempo ·= 2^round(log2(beat/tempo))`.
6. Dělením/násobením 2 se tempo složí do `[lo, hi)`.

### 2.5 Ekvalizér příznaků

- `eq_gain(db)` = 0 pro `db ≤ −24`, jinak `10^(db/20)`.
- `soft_limit(x)` = `x` pro `x ≤ 0,8`, jinak `0,8 + 0,7·tanh((x − 0,8)/0,7)` (roste, nikdy ≥ 1,5).
- `apply_eq(f, gains, shares)`:
  - `bass/mid/high` = `soft_limit(f · zisk pásma)`;
  - `celkový zisk = sqrt(Σ share_k · g_k²)`;
  - `rms` a `onset` = `min(1, f · celkový zisk)`;
  - `centroid` a `energy` se nemění.

### 2.6 Přehrávač: `Player`

`Player(table, volume, gains)`, `rate = 1/délka` (oběhů tabulky za sekundu).

**`play(offset)`:**

1. Zastaví předchozí řetězec.
2. Nové `SigTo` (0,05 s) pro hlasitost a 3 zisky.
3. `Phasor(freq=rate, phase=(offset·rate) mod 1)` → `Pointer(table)`.
4. Crossover Linkwitz-Riley 4. řádu (`Biquadx`, `stages=2`, Q 0,707):
   - 250 Hz → `low`, `rest`;
   - `rest` v 4 kHz → `mid`, `high`;
   - `low` projde ještě rozdělením v 4 kHz a sečte se (všepropustná kompenzace fáze).
5. Výstup `(low·g0 + mid·g1 + high·g2)·vol` → stereo `.out()`.

Všechny objekty jsou uložené v `chain`, aby je neuklidil garbage collector.

**Další metody:**

| Metoda | Logika |
|---|---|
| `position()` | `phasor.get()/rate`; přesná 0 (první buffer ještě nezpracovaný) → `offset`; nehraje → `None` |
| `stop()` | zastaví a **zahodí** všechny objekty (nutné kvůli restartu serveru) |
| `set_volume(v)` | změna `SigTo` bez lupnutí |
| `set_eq(gains)` | změna `SigTo` bez lupnutí |

**`default_output_id()`**: jen macOS. CoreAudio `AudioObjectGetPropertyData` s vlastností
`dOut` (výchozí výstup), globální rozsah. Vrací ID zařízení, jinde nebo při chybě `None`.
Knihovna se načte jednou (`_coreaudio`, `functools.cache`).

---

## 3. `src/fractal.py`: výpočet Juliovy množiny

Jen numpy, běží v pracovních procesech.

| Konstanta | Hodnota | Význam |
|---|---|---|
| `CHECK_EVERY` | 4 | kontrola „bod už zůstane uvnitř“ každé 4 iterace |
| `INSIDE_DIM` | 0,3 | největší jas vnitřku vůči barvě okraje |

**`attractor(c)`**: pevný bod `z* = (1 − sqrt(1 − 4c))/2`, `ρ = 1 − |2z*|`. Při `ρ ≤ 0` vrací
`None`. Bod s `|z − z*| < ρ` už nikdy neunikne.

**`orbits(z, c, max_iter, early=True)`** → `(n, trap)`:

- iterace `z ← z² + c`, `m = |z|²`, `trap = min(trap, m)` (počáteční 4);
- únik `m > 4`: `n = max(i + 1 − log2(½·ln m), 0)` (hladký počet iterací);
- s `early`: od iterace `first = ½·ln(ρ/0,5)/ln(1 − min(ρ, 0,99))` každé 4 iterace body
  s `|z − z*|² < ρ²` končí jako vnitřek s `trap = min(trap, max(|z*| − |w|, 0)²)`;
- hotové body se z pole vyřazují. Neuniklé body mají `n = −1`.

**`cycle(v)`** = `255 − |(v mod 510) − 255|`: posun palety tam a zpět bez švu.

**`paint(v, pal)`**: lineární interpolace mezi sousedními barvami palety (256 × 3), `v` omezené na 0–255.

**`color(n, trap, max_iter, gamma, bands, shift, pal)`**:

- vnějšek: `paint(cycle(clip(n/max_iter, 0, 1)^gamma · 255·bands + shift))`;
- vnitřek: barva okraje `paint(cycle(255·bands + shift))` × `0,3 · clip(trap^(1/4) · 1,4, 0, 1)^2,2`;
- vrací barvy a masku vnitřku.

**`rows(x, y, rotate, c, max_iter, look)`**: mřížka `(x + i·y)·e^(i·rotate)` (complex64) →
`orbits` → `color` → řádky obrazu a maska.

---

## 4. `src/generators.py`: kreslení

| Konstanta | Hodnota | Význam |
|---|---|---|
| `_WORKERS` | `min(4, počet jader)` | procesy pro Juliovu množinu |
| `VIEW` | 1,6 | při zoomu 1 je vidět `|Im z| ≤ 1,6` |

**Paleta:** `palette(colormap)` → 256 barev BGR z `cv2.applyColorMap`.

**`julia(w, h, c, zoom, max_iter, color_shift, pal, rotate, gamma, bands)`** → `(img, outside)`:

1. `x = linspace(±1,6·w/h)/zoom`, `y = linspace(±1,6)/zoom`. Počítá se jen horní polovina
   `(h+1)//2` řádků.
2. Řádky se rozdělí prokládaně (`j::k`) mezi `k` procesů (`rows`).
3. Spodní polovina = horní polovina otočená o 180° (středová souměrnost Juliovy množiny).
4. `outside` = 255 tam, kde bod unikl, jinak 0.

**`julia_extent(c, rotate, aspect, max_iter, w=96)`**: náhled 96 × 96/aspect při zoomu 1.
Do množiny se počítá vnitřek a body s `n > 0,25·max_iter`. Vrací největší vzdálenost
takového bodu od středu jako podíl poloviční šířky nebo výšky (0 = nic).

**Procesy:** `start_pool()` vytvoří `ProcessPoolExecutor` a hned spustí prázdné úlohy, aby
procesy naběhly. `stop_pool()` je ukončí.

**L-systémy:**

| Funkce | Logika |
|---|---|
| `expand(axiom, rules, depth, limit=60000)` | `depth`× přepíše každý znak podle pravidel. Přepis, který by překročil 60 000 znaků, se nepoužije a skončí se |
| `turtle(s, angle, sway)` | start (0, 0), směr nahoru. `F`/`G` = čára délky 1, `f` = posun, `+` = otočení `+(angle + sway·hloubka zásobníku)`, `−` = `−(angle − sway·hloubka)`, `[`/`]` = uložit/obnovit stav. Výstup: úsečky (N × 4) |
| `wave(segs, amp, phase, waves=3)` | body souvislé křivky posune kolmo o `amp · velikost · sin(2π·3·t − phase)`, `t = 0..1` podél křivky |
| `draw_lsystem(w, h, segs, growth, scale, thickness, shift, pal, rotate)` | viz níže |

`draw_lsystem` vykreslí prvních `len·growth` úseček. Obrazec se vejde do 90 % plátna × `scale`,
střed je ve středu a je otočený o `rotate`. Barva se mění po 128 skupinách úseček:
`cycle(55 + 200·i/(skupin − 1) + shift)`. Čáry jsou antialiasované.

**Postprocessing:**

- `brighten(img, alpha, gamma)`: tabulka `255·min(alpha, 1)·(i/255)^(1/gamma)`.
- `feedback(prev, new, trail, rotate_deg, zoom, mask)`: předchozí snímek se otočí a přiblíží
  kolem středu, vynásobí `trail`, ořízne maskou a sloučí s novým maximem po pixelech.
  Při jiné velikosti nebo nulovém `trail` vrací nový snímek.
- `draw_meters(img, feats)`: sloupce 30 px každých 46 px vlevo dole, výška `v·60 px`.

---

## 5. `src/visualizer.py`: mapování zvuk → obraz

### 5.1 `Smoother`

Slovník hodnot podle klíče. `e(klíč, cíl, τ, dt, attack=0,02)`:

```
τ' = min(τ, attack), když cíl > aktuální (náběh), jinak τ (pokles)
hodnota += (cíl − hodnota) · (1 − exp(−dt/τ'))
```

První volání vrátí přímo cíl. Každá scéna i `Visualizer` mají vlastní `Smoother`.

### 5.2 `JuliaScene`

`c = μ/2 − μ²/4` leží na okraji hlavní kardioidy Mandelbrotovy množiny, `μ = |μ|·e^(iφ)`.

**`radius(bass, s)`**: `u = 0,3 + 0,35·s·(bass − 0,6)`, `u' = 0,5 + 0,5·tanh(2(u − 0,5))`,
`|μ| = interp(u', JULIA_U, JULIA_R)`. `JULIA_R` je 0,9…1,06 v 9 krocích, rozložených podle
vizuální změny.

**`draw(f, dt, speed, lift, p, w, h, turn, pal)`** po krocích:

| # | Veličina | Výpočet |
|---|---|---|
| 1 | high, mid | `e(high, 0,15)`, `e(mid, 0,3)` |
| 2 | posun palety | `shift += dt·speed·(20 + 120·s·high)` |
| 3 | bass | `e(bass, 0,1, attack 0,05)` |
| 4 | twist | `e(mid_twist, mid, 0,6, attack 0,6)` (symetrické vyhlazení) |
| 5 | úhel na kardioidě | `φ = θ + 1,2·tanh(2s·(twist − 0,5))` |
| 6 | blízkost hrotu | `cusp = max(0, cos φ)^8` |
| 7 | oběh θ | `θ += dt·speed·(0,25 + 0,6·s·e(centroid, 0,25))·(1 + 2·cusp)` |
| 8 | μ, c | `μ = min(radius(bass, s), 1 − 0,04·cusp)·e^(iφ)`, `c = μ/2 − μ²/4` |
| 9 | otáčení | `rot += dt·speed·0,5·s·mid·max(0,1; 1 + 1,6·lift)` |
| 10 | detail | `detail = tanh(s·high)` |
| 11 | gamma | `clip(0,7 − 0,35·s·e(rms, 0,2) − 0,2·detail, 0,25, 0,8)` |
| 12 | nádech | `breathe = 1 + 0,4·tanh(1,5·s·(bass − 0,5))` |
| 13 | zarámování | `extent = julia_extent(c, rot + turn, w/h, iterace)`. Při `extent > 0`: `want = clip(0,85/extent, 0,5, 3)`, `fit = exp(e(fit, ln want, 1,5, attack 1,5))` |
| 14 | rozlišení | `q = round(quality/0,05)·0,05`, mřížka `max(16, w·q) × max(16, h·q)` |
| 15 | obraz | `julia(…, zoom·fit·breathe, iterace, shift, pal, rot + turn, gamma, 1,5 + 1,5·detail)`, zvětšení na `w×h` (obraz lineárně, maska nejbližším bodem) |

Vrací `(obraz, maska outside, otáčení stop 0)`.

**`adapt(elapsed, budget)`**: při `budget = None` je `quality = 1`. Jinak
`want = quality·sqrt(budget/elapsed)` a `quality += 0,3·(clip(want, 0,4, 1) − quality)`.

### 5.3 `LSystemScene`

| Veličina | Výpočet |
|---|---|
| úhel větví | `angle_předlohy + 8·s·(e(mid, 0,2) − 0,5)` |
| fáze větru | `wind += dt·1,5·speed` |
| síla větru | `gust = sway·(0,3 + s·e(centroid, 0,25))` |
| růst | `growth = min(1, growth + dt·speed·(0,15 + 0,6·e(rms, 0,1)))` |
| pulz velikosti | `pump = 0,95 + 0,1·s·e(bass, 0,1, attack 0,05)` |
| posun barev | `shift += dt·speed·(20 + 300·s·e(high, 0,15))` |
| plynulá hloubka | `d_h = max(1, depth − 4·min(1, d)·(1 − e(energy, 1,0, attack 1,0)))` |

**Celočíselná hloubka (`_layers`):** hloubka se změní, až když se `d_h` vzdálí od současné
o víc než 0,65 (hystereze). Pak se stará hloubka 0,6 s prolíná do nové s vahami
`min(1, 2(1 − fade))` a `min(1, 2·fade)`.

**Kreslení každé vrstvy:**

1. Řetězec z cache `expand(axiom, rules, min(hloubka, max_depth))`.
2. S větvemi (`[` v řetězci): `turtle(angle, sway = gust·sin(wind))`. Bez větví:
   `wave(turtle(angle), 0,004·gust, 2·wind)`.
3. `draw_lsystem(growth, zoom·pump, tloušťka 1 + (lift > 0,25), shift, rotate = turn)`.
4. Vrstva s vahou < 1 se ztlumí. Vrstvy se slučují maximem.

Vrací `(obraz, None, otáčení stop 1,0·speed·(1 + lift) °)`. `reset()` začne růst od nuly
a nastaví hloubku bez prolnutí. `adapt` nedělá nic.

### 5.4 `Visualizer`

**Stav:** parametry (kopie `defaults`), obě scény, zámek, předchozí snímek, `tempo`, `budget`,
`turn` (otočení myší) a stav záblesku.

| Metoda | Logika |
|---|---|
| `set(**kw)` | pod zámkem. Změna předlohy bez zadané hloubky nastaví výchozí hloubku předlohy. Změna `preset`/`depth`/`mode` → L-systém příští snímek začne růst znovu |
| `resize(w, h)` | nová velikost (min 16), zahodí předchozí snímek |
| `turn_by(rad)` | `turn += rad` |
| `speed()` | `auto_speed` a známé tempo → `tempo/tempo_ref_bpm · (2, je-li tempo_double)`, jinak posuvník `speed` |
| `_palette(name)` | paleta se přepočítá jen při změně jména |

**`render(f, dt)`:**

1. Pod zámkem kopie parametrů, velikosti a `turn`. Případný reset L-systému.
2. `dt = min(dt, 0,1)`.
3. Náboj: `energy = e(energy, 0,4)`, `lift = d·(energy − 0,5)`.
4. `speed = speed()·max(0,1; 1 + 1,2·lift)`.
5. `scene.draw(…)` → obraz, maska, otáčení stop.
6. Jas: `alpha = min(1, 1 + 1,2·lift)`, `gamma = 1 + 0,8·s·záblesk` → `brighten`.
7. Stopy (kalibrované na 1/30 s, `k = 30·dt`):
   - `sound = min(1, 2·e(rms, 0,4))`;
   - útlum `min(0,95; trail·(1 + 0,6·lift))^k`;
   - otočení `otáčení stop·k`;
   - přiblížení `(1 + 0,005·sound·max(0, 1 + 2·lift))^k`;
   - maska scény.
8. Výsledek se uloží jako předchozí snímek. Na kopii se případně nakreslí ukazatele.
9. `scene.adapt(doba snímku, budget)`.

**Záblesk (`_flash`):**

- Za snímek: `since += dt` a `flash ·= exp(−dt/0,12)`.
- Nový úder = `onset > předchozí onset + 0,05` a `since ≥ 0,3 s`. Pak
  `flash = max(flash, onset · max(0, 1 − 0,5·d·(1 − energy)) · min(1, 150/tempo))`
  a `since = 0`.

**Ostatní:**

- `open_writer(path, fps, size)`: MP4 kodekem `avc1`, jinak `mp4v`, jinak `RuntimeError`.
- `COLORMAPS`: 8 palet OpenCV (`twilight` = `TWILIGHT_SHIFTED`). `MODES`: `julia`, `lsystem` s českými popisky.

---

## 6. `src/gui.py`: aplikace

### 6.1 Vlákna a zámky

| Vlákno | Co dělá |
|---|---|
| hlavní (wx) | okno, ovládání, zobrazení snímků, hlídání výstupního zařízení |
| `render` | `_render_loop`: počítá snímky a zapisuje video |
| audio (pyo) | přehrávání. Pozici čte `Phasor` |
| 4 procesy | iterace a obarvení Juliovy množiny |

- `vis.lock`: parametry vizualizace (krátké zápisy z GUI, kopie na začátku snímku).
- `MainFrame.state` (RLock): přehrávač, pozice, příznaky, zisky EQ, záznam.

### 6.2 Start (`MainFrame.__init__`)

1. `Visualizer(cfg)`, `budget = frame_budget/fps`.
2. `start_pool()` (procesy startují souběžně s audio serverem).
3. pyo server na výchozím výstupu. Zapamatuje se `default_output_id()`.
4. Tiché příznaky (1 snímek nul), stejné podíly pásem a zisky 1.
5. Plátno, stavový řádek, panel ovládání, tlačítko schování panelu, časová stopa.
6. Časovač 0,5 s → `follow_output_device`.
7. `wx.CallAfter(load, sample)`: zvuk se načte až po zobrazení okna.
8. Start vlákna `render`.

`run()` vytvoří aplikaci, okno, zavolá `bring_to_front()` (macOS: aktivace aplikace přes
Cocoa, aby okno nebylo za terminálem) a spustí smyčku událostí.

### 6.3 Smyčka snímků (`_render_loop`)

Pro každý snímek:

1. `dt` = čas od minulého snímku.
2. Pod `state`:
   - `pos = position()`;
   - příznaky = `features_at(feats, pos − latency)`, pokud hraje a od spuštění uplynula aspoň
     latence, jinak `SILENT`;
   - pak `apply_eq(f, gains, shares)`.
3. `frame = vis.render(f, dt)`.
4. Záznam: zapíše se tolik snímků, aby jich bylo `int((teď − začátek)·fps) + 1` (při poklesu
   výkonu se snímek opakuje). Při jiné velikosti okna se snímek přeškáluje na velikost záznamu.
5. `latest = (frame, pos, dt)`. Pokud zobrazení už nečeká, `CallAfter(_present)`. Hlavní vlákno
   tak dostane vždy jen poslední snímek.
6. Další termín `next += 1/fps`. Při zpoždění se termín posune na „teď“ (bez dohánění).

**`_present`** (hlavní vlákno):

- zobrazí snímek na plátně (při nesouladu velikosti ho přeškáluje se zachováním poměru stran);
- posune časovou stopu, pokud do ní uživatel nezasáhl posledních 0,3 s;
- nastaví čas;
- stavový řádek: stav, jméno, BPM, pozice, průměrné fps (`fps += 0,05·(1/dt − fps)`),
  kvalita Julie, `● REC`.

### 6.4 Přehrávání a pozice

| Akce | Logika |
|---|---|
| `position()` | hraje-li přehrávač, pozice z `Phasor`. Jinak `pos0` + čas od `t0` (jen když hraje, tedy během odloženého spuštění po přetočení). Vždy `mod délka` |
| `toggle_play()` | pauza: `pos0 = position()`, zastaví přehrávač. Přehrát: `player.play(pos0)`, `t0 = teď` |
| `seek(sec)` | `pos0 = sec`, `t0 = teď`, přehrávač stojí. Hraje-li, spustí se znovu 120 ms po posledním pohybu posuvníku |
| `load(path)` | s kurzorem čekání: `load_samples`, `analyze`, `estimate_tempo`. Chyba → dialog, dosavadní skladba hraje dál. Jinak pauza, výměna příznaků/tempa/délky, nový `Player` s aktuální hlasitostí a EQ, pozice 0, přepočet rychlosti podle tempa, případně znovu přehrát |
| `follow_output_device()` | při změně ID výstupu: zastaví přehrávač, server `stop` → `shutdown` → nastaví výchozí výstup → `boot` → `start`, a pokračuje ze stejné pozice. Při chybě ohlásí ve stavovém řádku a zkusí to znovu za 0,5 s |
| `on_close()` | zastaví časovač a vlákno (čeká ≤ 1 s), procesy, záznam, přehrávač a server |

### 6.5 Ovládání → parametry

| Prvek | Parametr | Rozsah | Poznámka |
|---|---|---|---|
| Generátor [1/2] | `mode` | julia / lsystem | |
| Barevná paleta | `colormap` | 8 palet | |
| Citlivost na zvuk | `sensitivity` | 0–3 | `s` |
| Vliv dynamiky skladby | `dynamics` | 0–2 | `d` |
| Rychlost animace | `speed` | 0–3 | při rychlosti podle tempa jen ukazuje odvozenou hodnotu |
| Podle tempa skladby | `auto_speed` | ano/ne | |
| 2× tempo | `tempo_double` | ano/ne | aktivní jen s rychlostí podle tempa |
| Zoom / měřítko | `zoom` | 0,2–4 | kolečko myši: ×1,1 na krok |
| Stopy (feedback) | `trail` | 0–0,95 | |
| Max. iterací | `iterations` | 20–500 | Julie |
| Předloha | `preset` | z konfigurace | nastaví i výchozí a maximální hloubku |
| Max. hloubka rekurze | `depth` | 1–`max_depth` předlohy | |
| Vítr | `sway` | 0–15 ° | |
| Basy / Středy / Výšky | `eq_bass/mid/high` | −24 (vyp.) až +12 dB | → `Player.set_eq` a `apply_eq` |
| Rovně (0 dB) | | | všechna pásma na 0 dB |
| Hlasitost | `volume` | 0–1 | → `Player.set_volume` |
| Zpoždění obrazu za zvukem | `latency` | 0–400 ms | příznaky se čtou z `pos − latency` |
| Ukazatele zvukových příznaků | `meters` | ano/ne | |
| Uložit PNG [S] | | | `output/zvukograf_RRRRMMDD_HHMMSS.png` |
| Nahrávat [R] | | | `output/zaznam_RRRRMMDD_HHMMSS.mp4`, pevná velikost a fps |
| Výchozí nastavení | | | `defaults` z konfigurace, `turn = 0`, panel se postaví znovu |

**Klávesy:** mezerník = přehrát/pauza, `1`/`2` = generátor, `S` = PNG, `R` = záznam,
`H` = panel. Šipky na posuvníku s fokusem ovládají posuvník.

**Myš:** kolečko = zoom (omezený 0,2–4). Tažení otočí obraz o stejný úhel, o jaký se kurzor
otočil kolem středu plátna (`turn_by`).

---

## 7. `tools/make_demo_sample.py`: demo skladba

Formát konfiguráku a recepty jsou v `DEMO_NAVOD.md`. Tady je jen logika.

| Funkce | Logika |
|---|---|
| `note(n)` | číslo = Hz. Text `[A–G][#b]?oktáva` → `440·2^((půltón − 9)/12 + oktáva − 4)`. Jinak `ConfigError` |
| `hits(pattern)` | znaky `X x o .` → `[(krok, síla)]` se silami 1,5 / 1 / 0,4. Jiný znak → `ConfigError` |
| `build(v, ctx, where, inp)` | převod hodnoty z JSONu, viz níže |
| `build_track(name, t, step, gate)` | sestavení stopy, viz níže |
| `timeline(points, length)` | body `(čas, hodnota)` → `Linseg` s přechodem 20 ms před každou změnou |
| `plan(cfg)` | ověří `bpm > 0`, části (`bars > 0`, existující stopy, `fade` in/out). Vrací `krok = 60/bpm/steps_per_beat`, `takt = 60/bpm·beats_per_bar`, začátky částí a délku |
| `render(cfg, out)` | viz níže |
| `main()` | `--config`, `--out`, `--check`. Chyby konfiguráku → `sys.exit` se srozumitelnou hláškou |

**`build(v, ctx, where, inp)`** převádí hodnotu z JSONu podle typu:

- slovník s `class`: třída z `pyo`, která musí být podtřídou `PyoObjectBase`. Parametry se
  sestaví rekurzivně. S `inp` je vstup první argument. `dry` přičte `inp·dry`;
- seznam číselných seznamů → seznam n-tic (body tabulek);
- jiný seznam → prvek po prvku;
- `@jméno` → signál sekvenceru z `ctx`;
- text tvaru tónu → Hz;
- ostatní beze změny.

Všechny objekty se drží v `ALIVE`, jinak by je uklidil garbage collector a pyo by spadlo.

**`build_track(name, t, step, gate)`**:

1. Kontrola klíčů stopy.
2. Údery: `Seq(time = krok, seq = rozestupy úderů)`, `SDelay` na krok prvního úderu,
   `Iter` přes síly úderů (`@accent`) a přes tóny (`@note`).
3. Zdroj × `@accent`, pak `chain` blok po bloku.
4. Výstup `Mix(…, mul = volume) · gate`.

**`render(cfg, out)`**:

1. Offline server (mono, `sample_rate`), záznam WAV 24 bit.
2. Každá stopa s bránou `timeline` (1 v částech, kde hraje).
3. Součet → `master.chain` → × obálka `fade` (lineárně 0→1 nebo 1→0 přes část) × `master.volume`.
4. `s.start()` vyrenderuje celou skladbu.

`--check` sestaví všechny stopy a master na nespuštěném serveru a spustí `_selftest`.

---

## 8. `config/default.json`

| Klíč | Význam |
|---|---|
| `width`, `height` | výchozí velikost obrazu (GUI ji pak řídí podle okna; offline render ji používá) |
| `fps` | snímková frekvence analýzy, GUI i videa |
| `frame_budget` | podíl snímku, který smí zabrat výpočet (adaptivní kvalita Julie) |
| `sample` | výchozí zvuk |
| `output_dir` | složka pro PNG a MP4 |
| `tempo_ref_bpm` | tempo, při kterém je rychlost podle tempa 1,0 |
| `defaults` | výchozí hodnoty všech parametrů z [6.5](#65-ovládání--parametry) |
| `lsystems` | předlohy: `axiom`, `rules`, `angle` [°], `depth` (výchozí), `max_depth` |

---

## 9. Samotesty

Každý modul má samotest spustitelný přímo (`python src/<modul>.py`). Testy ověřují chování, ne implementaci:

| Modul | Co se ověřuje |
|---|---|
| `fractal.py` | únik a trap na známých bodech, přitahující bod, předčasné ukončení nemění výsledek, `cycle` bez skoku, interpolace palety, tlumený vnitřek |
| `generators.py` | rozměry a souměrnost Julie (i otočené, liché rozměry), `julia_extent` pro c = 0, vnitřek podle trapu, Kochova křivka a větvení želvy, spojitá vlna, růst, jas bez přetečení |
| `audio.py` | údery syntetického signálu při 30 i 60 fps, energie (klid ≈ 0, gradace > 0,8, bez dynamiky ≈ 0,5, bez zpoždění), tempo 100/140/200 BPM, podíly pásem, `apply_eq` a `soft_limit`, rovná odezva EQ, vypnutá basa, přehrávání po restartu serveru |
| `visualizer.py` | zarámování konverguje k 85 %, nezamrzne při zoomu, oddělené vyhlazování scén, hloubka podle energie, hystereze a prolnutí hloubky, refrakterní doba záblesku, adaptivní kvalita |
| `make_demo_sample.py` (`--check`) | tóny, patterny, odmítnutí chybných vstupů, sestavení celé skladby |
