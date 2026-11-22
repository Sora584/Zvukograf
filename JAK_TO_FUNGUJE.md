# Zvukograf – jak celá aplikace funguje

Podrobný průvodce celou aplikací: co dělá, z čeho se skládá, jak teče data od zvukového
souboru až k obrazu na obrazovce a co přesně dělá každá funkce, každý posuvník a každá klávesa.
Stručná referenční specifikace (vzorce a konstanty funkce po funkci, bez výkladu) je
v [`LOGIKA.md`](LOGIKA.md), úprava demo skladby v [`DEMO_NAVOD.md`](DEMO_NAVOD.md).

---

## Obsah

1. [Co aplikace dělá (v kostce)](#1-co-aplikace-dělá-v-kostce)
2. [Soubory a jejich role](#2-soubory-a-jejich-role)
3. [Celkový tok dat](#3-celkový-tok-dat)
4. [Spuštění a dva režimy běhu](#4-spuštění-a-dva-režimy-běhu)
5. [Konfigurace – `config/default.json`](#5-konfigurace--configdefaultjson)
6. [Analýza zvuku – `src/audio.py`](#6-analýza-zvuku--srcaudiopy)
7. [Generátory grafiky – `src/generators.py` a `src/fractal.py`](#7-generátory-grafiky--srcgeneratorspy-a-srcfractalpy)
8. [Mapování zvuku na obraz – `src/visualizer.py`](#8-mapování-zvuku-na-obraz--srcvisualizerpy)
9. [Aplikace a GUI – `main.py` a `src/gui.py`](#9-aplikace-a-gui--mainpy-a-srcguipy)
10. [Ovládání – všechny prvky a klávesy](#10-ovládání--všechny-prvky-a-klávesy)
11. [Demo sample – `tools/make_demo_sample.py`](#11-demo-sample--toolsmake_demo_samplepy)
12. [Testy (samokontroly)](#12-testy-samokontroly)
13. [Omezení a známé kompromisy](#13-omezení-a-známé-kompromisy)
14. [Slovníček pojmů](#14-slovníček-pojmů)

---

## 1. Co aplikace dělá (v kostce)

Zvukograf přehrává zvukový soubor a **v reálném čase k němu kreslí animovanou procedurální
grafiku**. Obraz se negeneruje náhodně – každý snímek je výsledkem:

- **vlastností zvuku v daném okamžiku** (hlasitost, basy, středy, výšky, „jas“ zvuku, údery,
  celková dynamika skladby, tempo) a
- **nastavení uživatele** (generátor, paleta, citlivost, rychlost, zoom, stopy, ekvalizér, …).

K dispozici jsou dva generátory:

| Generátor | Co kreslí |
|---|---|
| **Juliova množina** | Fraktál v komplexní rovině, jehož tvar „dýchá“ s basou, mění se podle jasu zvuku, středy (melodie) mění typ tvaru a otáčí ho, hlasitost zostřuje a výšky zjemňují detail a posouvají barvy. |
| **L-systém** | Rostliny, keře, Kochova vločka, dračí křivka, Sierpińského trojúhelník – „rostou“, kývají se ve „větru“, pulzují s basou. |

Nad oběma generátory je společný **efekt stop (feedback)** – předchozí snímky se pomalu
otáčejí, přibližují a vyhasínají, takže pohyb za sebou nechává světelné stopy. Každý úder
obraz krátce **zableskne**.

Se zvukem aplikace i **pracuje**: přehrávaná skladba prochází **trojpásmovým ekvalizérem**
(crossover basy | středy | výšky, stejná pásma jako analýza). Ztlumené pásmo zmizí ze zvuku
i z obrazu – bez basů přestane Juliova množina „dýchat“.

Do obrazu se dá zasahovat myší (**kolečko = zoom, tažení = otáčení**).

Hlavní myšlenka návrhu: **zvuk se analyzuje celý předem** (jednou při načtení), takže během
přehrávání se pro každý snímek jen sáhne do připravené tabulky. Díky tomu je vykreslování
rychlé a obraz je přesně synchronizovaný se zvukem.

---

## 2. Soubory a jejich role

```
Zvukograf/
├── main.py                    vstupní bod: rozcestník GUI / offline render do MP4
├── src/
│   ├── audio.py               načtení zvuku, analýza příznaků (FFT), tempo, ekvalizér, přehrávač
│   ├── fractal.py             iterace Juliovy množiny (jen numpy, běží v pracovních procesech)
│   ├── generators.py          Juliova množina, L-systém, paleta, stopy, jas, ukazatele příznaků
│   ├── visualizer.py          „mozek“: scény JuliaScene/LSystemScene a společný rámec Visualizer
│   └── gui.py                 okno wxPython: obraz, panel, přehrávání, vlákno vykreslování
├── config/default.json        rozlišení, fps, výchozí hodnoty, definice L-systémů
├── config/demo.json           popis demo skladby (kap. 11) + demo_140bpm.json jako ukázka
├── DEMO_NAVOD.md              podrobný návod k úpravě demo skladby
├── data/demo.wav              demo skladba (24 s, 120 BPM)
├── tools/make_demo_sample.py  syntéza demo skladby podle config/demo.json
├── output/                    sem se ukládají PNG snímky a MP4 záznamy
├── docs/                      zpráva, screenshoty, videonáhledy
├── requirements.txt           knihovny: numpy, opencv-python, pyo, wxPython
└── README.txt                 stručný návod
```

Rozdělení odpovědností (kdo co „vlastní“):

| Vrstva | Soubor | Ví o zvuku? | Ví o GUI? |
|---|---|---|---|
| Analýza, ekvalizér a přehrávání zvuku | `audio.py` | ano | ne |
| Výpočet fraktálu (čistá matematika) | `fractal.py` | ne | ne |
| Čisté kreslení obrázků | `generators.py` | ne | ne |
| Mapování zvuk → obraz | `visualizer.py` | jen čísla 0..1 | ne |
| Okno, ovládání, čas, ukládání | `gui.py` | řídí přehrávání | ano |
| Příkazová řádka, offline render | `main.py` | – | ne |

Díky tomu `visualizer.py` používá **jak GUI, tak offline render** – oba volají stejné
`Visualizer.render()`, takže video z offline renderu vypadá stejně jako živá aplikace.

`main.py` má na nejvyšší úrovni jen lehké importy (argparse, json, os, sys); pyo, wx a OpenCV
se načítají až uvnitř funkcí. Pracovní procesy pro Juliovu množinu se na macOS spouštějí
metodou *spawn* a hlavní skript při startu načítají znovu – takhle si načtou jen numpy
a `fractal.py` (paměť 4 procesů klesla z ~377 MB na ~180 MB).

### Použité knihovny

| Knihovna | K čemu |
|---|---|
| **numpy** | Veškerá matematika: FFT, výpočet fraktálu nad celou mřížkou pixelů najednou, filtry. |
| **opencv-python (cv2)** | Barevné palety (`applyColorMap` + interpolace `remap`), kreslení čar, rotace/zoom snímků, jas (`LUT`), zápis MP4, ukládání PNG. |
| **pyo** | Dekódování audio souborů (wav, mp3, aif, flac, ogg), ekvalizér (filtry `Biquadx`) a přehrávání zvuku. |
| **wxPython** | Okno aplikace, posuvníky, tlačítka, časová stopa, myš, klávesové zkratky. |

---

## 3. Celkový tok dat

```
  zvukový soubor (wav/mp3/…)
          │
          ▼  audio.load_samples()          pyo dekóduje → mono float32 + vzorkovací frekvence + pyo tabulka
  pole vzorků (samples, sr), tabulka (table)
          │
          ├──► audio.analyze()             FFT po snímcích → 7 příznaků, každý = 1 hodnota na snímek
          │        feats = {rms, bass, mid, high, centroid, onset, energy}   (vše 0..1)
          │        + band_share = podíl výkonu basů/středů/výšek ve skladbě
          │
          ├──► audio.estimate_tempo()      autokorelace + rozestupy kopáků → tempo v BPM (nebo None)
          │
          └──► audio.Player(table)         Phasor + Pointer → ekvalizér (crossover 250 Hz / 4 kHz) → výstup

  ─────────── vlákno vykreslování, každý snímek (60× za sekundu) ───────────

  aktuální pozice ve skladbě (z audio vlákna – Phasor přehrávače) − zpoždění obrazu
          │
          ▼  features_at(feats, pos, fps)  vybere řádek tabulky → dict 7 čísel
          ▼  apply_eq(f, zisky, band_share) příznaky tak, jak by vyšly po ekvalizéru
          │
          ▼  Visualizer.render(f, dt)
          │     ├─ energie → „náboj“ (lift), rychlost
          │     ├─ scéna: JuliaScene.draw(...)  nebo  LSystemScene.draw(...)
          │     │      (vyhlazení příznaků, fáze, generators.julia / turtle + draw_lsystem)
          │     ├─ jas: tiché pasáže tmavší, záblesk při úderu (gamma LUT)
          │     ├─ generators.feedback(...)   stopy (u Julie jen mimo množinu)
          │     ├─ generators.draw_meters(...)  (volitelně)
          │     └─ adaptivní kvalita podle doby snímku
          ▼
  snímek BGR (numpy) ──► hlavní vlákno: Canvas (okno)      ──► případně MP4 writer
```

---

## 4. Spuštění a dva režimy běhu

### Instalace

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Režim 1 – GUI (interaktivní)

```bash
python main.py                              # s demo samplem z konfigurace
python main.py --sample cesta/k/pisni.mp3   # s vlastním zvukem
python main.py --config jina.json           # s jinou konfigurací
```

### Režim 2 – offline render do MP4 (bez okna)

```bash
python main.py --render output/nahled.mp4 --seconds 20 --mode lsystem --preset "Keř"
```

### Parametry příkazové řádky (`main()` v `main.py`)

| Parametr | Výchozí | Význam |
|---|---|---|
| `--config` | `config/default.json` | Konfigurační JSON. |
| `--sample` | `sample` z konfigurace | Zvukový soubor. |
| `--render OUT.mp4` | – | Pokud je zadán, spustí se offline render místo GUI. |
| `--seconds` | 20 | Délka offline renderu (max. délka skladby). |
| `--mode` | z konfigurace | `julia` nebo `lsystem` (jen offline render). |
| `--preset` | z konfigurace | Předloha L-systému; pokud je zadána bez `--mode`, automaticky se zvolí `lsystem`. |

Relativní cesty se vždy berou vůči složce projektu (funkce `resolve()`), takže aplikaci jde
spustit z libovolného adresáře.

---

## 5. Konfigurace – `config/default.json`

| Klíč | Hodnota | Význam |
|---|---|---|
| `width`, `height` | 960 × 600 | Rozlišení offline renderu a výchozí velikost. V GUI se obraz renderuje ve skutečné velikosti plochy okna. |
| `fps` | 60 | Cílová snímková frekvence (GUI i video). Analýza zvuku se počítá právě pro tuto frekvenci. |
| `frame_budget` | 0.85 | Podíl snímku (1/fps), který smí trvat výpočet obrazu; podle něj se řídí adaptivní kvalita Juliovy množiny. Zbytek zůstane na zobrazení v okně. |
| `sample` | `data/demo.wav` | Výchozí zvuk. |
| `output_dir` | `output` | Kam se ukládají PNG a MP4. |
| `tempo_ref_bpm` | 120 | Tempo, které odpovídá rychlosti animace 1.0. |
| `defaults` | … | Výchozí hodnoty všech parametrů (viz kap. 10), včetně ekvalizéru (`eq_bass`, `eq_mid`, `eq_high` v dB), a zpoždění obrazu (`latency` v s). Na ně vrací tlačítko „↺ Výchozí nastavení“. |
| `lsystems` | … | Definice L-systémů. |

### Definice L-systému

```json
"Rostlina": {
  "axiom": "X",
  "rules": {"X": "F+[[X]-X]-F[-FX]+X", "F": "FF"},
  "angle": 25, "depth": 5, "max_depth": 6
}
```

| Pole | Význam |
|---|---|
| `axiom` | Počáteční řetězec. |
| `rules` | Přepisovací pravidla: každý znak se v každé iteraci nahradí pravou stranou. Znaky bez pravidla zůstanou. |
| `angle` | Úhel otočení želvy pro `+` a `-` (ve stupních). |
| `depth` | Výchozí počet přepisovacích iterací. |
| `max_depth` | Maximum na posuvníku „Max. hloubka rekurze“ (vyšší by bylo pomalé). |

**Vlastní L-systém** přidáte prostě dalším záznamem do `lsystems` – objeví se v nabídce „Předloha“.

Předpřipravené předlohy: **Rostlina, Keř, Kochova vločka, Dračí křivka, Sierpińského trojúhelník**.

---

## 6. Analýza zvuku – `src/audio.py`

### `load_samples(path)`

1. `pyo.sndinfo` ověří, že soubor je zvuk (jinak `ValueError`).
2. `pyo.SndTable` soubor dekóduje do paměti (proto musí běžet pyo Server – v offline renderu
   se kvůli tomu nabootuje „offline“ server jen na dekódování).
3. Vzorky se převezmou **přímo z paměti tabulky** (`getBuffer`, bez kopírování) a vícekanálový
   zvuk se zprůměruje na **mono**. Dřív se braly přes `getTable` jako pythonový seznam, což
   u 3min skladby stálo ~0,4 s navíc. Průměr vytvoří kopii, takže úprava v kroku 4 nezasáhne
   do tabulky, ze které se přehrává.
4. **Ochrana proti chybě dekodéru MP3**: pyo občas na konci MP3 vrátí nesmyslné hodnoty
   (až 10¹⁹). Vše nekonečné nebo s |hodnotou| > 4 se nahradí tichem, jinak by analýza vrátila NaN.

Vrací `(samples: float32[], sr: float, table: pyo.SndTable)`. Tabulku pak dostane `Player`,
takže se soubor dekóduje jen jednou (offline render ji zahodí).

### `analyze(samples, sr, fps, n_fft=2048)` – srdce analýzy

Rozdělí zvuk na **okna po 2048 vzorcích, jedno okno na každý snímek videa** (krok = `sr/fps`
vzorků, okno je vycentrované na čas snímku). Na každé okno aplikuje Hannovo okno a spočítá
**FFT** (spektrum). Z toho vznikne 7 příznaků – každý je pole s jednou hodnotou 0..1 pro
každý snímek – a navíc `band_share`, podíl výkonu pásem basy/středy/výšky v celé skladbě
(potřebuje ho `apply_eq`).

Spektrum se počítá **po blocích 1024 snímků**: celá matice oken by u 5min skladby zabrala
~1 GB RAM, po blocích je to ~100 MB. Každý snímek se počítá sám za sebe, takže výsledek je
bitově stejný jako najednou; spektrální tok potřebuje předchozí snímek, ten se přenáší přes
hranici bloku. Vše, co pracuje s celou skladbou (percentily, vyhlazení, energie, síla úderů),
se počítá až z hotových vektorů.

| Příznak | Jak se počítá | Vyhlazení (τ) | Co vyjadřuje |
|---|---|---|---|
| `rms` | odmocnina průměru druhých mocnin vzorků | náběh hned, pokles 0,05 s | okamžitá hlasitost |
| `bass` | průměrná amplituda spektra 20–250 Hz | náběh hned, pokles 0,065 s | basy, kopák |
| `mid` | 250–4000 Hz | náběh hned, pokles 0,065 s | středy (zpěv, melodie) |
| `high` | 4–16 kHz | náběh hned, pokles 0,065 s | výšky (hi-hat, sykavky) |
| `centroid` | spektrální těžiště = vážený průměr frekvencí | 0,1 s tam i zpět | „jas“ zvuku |
| `onset` | detekce úderů ze spektrálního toku logaritmovaného spektra | obálka 0,2 s | údery / nástupy |
| `energy` | pomalá hlasitost v dB vůči typické hlasitosti skladby | 0,7 s tam i zpět | gradace vs. klidné pasáže |

#### Normalizace – `_norm(x)`

Hodnoty se dělí **95. percentilem** a ořežou na 0..1. Percentil místo maxima znamená, že
jedna extrémní špička nezmáčkne zbytek skladby k nule.

#### Vyhlazení – `_smooth(x, tau, fps)`

Jednopólový dolnopropustný filtr: `acc += k · (v − acc)`, kde `k = 1 − e^(−1/(fps·τ))`.
Protože `k` závisí na fps, je odezva **stejná při 30 i 60 fps** (τ je v sekundách, ne ve snímcích).

`_follow(x, release, fps)` je obálkový sledovač: když hodnota roste, převezme ji **hned**,
a jen pokles vyhladí stejně jako `_smooth`. Obyčejný low-pass by každý nástup (kopák, slabika)
zpozdil zhruba o τ. Používá se pro `rms`, `bass`, `mid` a `high`. Těžiště žádné nástupy nemá,
proto se vyhlazuje tam i zpět jako energie (bez zpoždění).

Pásma a hlasitost zůstávají na **lineární amplitudě**: na jejich rozdělení (typická basa ≈ 0,6)
je naladěné mapování Juliovy množiny.

#### Energie (dynamika skladby)

1. RMS se vyhladí **dopředu i pozpátku** (τ = 0,7 s v každém směru) a převede na decibely.
   Celá skladba je známá předem, takže filtr může „vidět“ i budoucnost: křivka je hladká, ale
   časově vycentrovaná. Dřívější vyhlazení jen dopředu s τ = 2 s zaostávalo za zvukem ~1,5 s
   (gradace se v obraze projevila pozdě a doznívala ještě po jejím konci). Teď se změna projeví
   do ~0,3 s, klidná pasáž klesne až k 0 a energie méně kmitá do rytmu úderů.
2. Úplné digitální ticho (začátek/konec) se ignoruje – hodnoty pod `max − 40 dB` se zvednou.
3. **Medián** hlasitosti skladby = neutrálních **0,5**.
4. Odchylka od mediánu se dělí rozsahem mezi 5. a 95. percentilem, **ale nejméně 20 dB**.

Důsledek: skladba bez gradací zůstane kolem 0,5 (obraz se „nerozjede“), zatímco skladba
s tichým úvodem a hlasitým refrénem dostane plný rozsah 0..1.

#### Detekce úderů (onset)

1. **Spektrální tok** z **logaritmovaného spektra** `log(1 + 20/n_fft · |X|)`: součet kladných
   změn mezi sousedními snímky (zvuk „přibyl“). Logaritmus je u detekce nástupů standard –
   tišší údery se neztratí vedle hlasitých tónů a sjednocuje se tím s odhadem tempa.
   Měřítko 20/n_fft (plně vybuzený tón ≈ log(1 + 5)) drží kompresi mírnou: plný
   logaritmus `log(1 + |X|)` zvýraznil i slabý začátek kopáku na okraji okna a úder se
   detekoval o ~30 ms dřív, než zazněl.
2. **Peak-picking**: snímek je úder, pokud
   - tok je o víc než 0,12 nad klouzavým průměrem (okno 0,5 s), a
   - je to maximum v okolí ±60 ms (aby se jeden úder při 60 fps nezapočítal dvakrát).
3. **Síla úderu**: jak moc úder vyčnívá oproti mediánu posledních ~8 úderů.
   Stále stejné údery smyčky ≈ 0,8, slabší (hi-hat) méně, výrazný úder po tiché pasáži = 1.
   Výsledek se ořeže na 0,3..1.
4. **Obálka**: v okamžiku úderu skočí na sílu úderu, pak exponenciálně klesá (τ = 0,2 s).

### `estimate_tempo(samples, sr, lo=60, hi=250, ref=120)`

Odhad tempa v BPM:

1. Krátké sample (< 4 s) → `None` (tempo nejde určit).
2. Nad 32 kHz se zvuk podvzorkuje na polovinu (pro údery to stačí, je to 2× rychlejší).
3. Spočítá se jemná obálka nástupů (krok 512 vzorků ≈ 11 ms) – logaritmické spektrum,
   kladné změny, rozmazání Hannovým oknem.
4. **Autokorelace** obálky: pro každé zpoždění se změří, jak moc se obálka podobá sama sobě
   posunuté o to zpoždění. Pravidelné údery dají vrchol na zpoždění = perioda úderu.
5. Zpoždění se omezí na tempa 60–250 BPM a **zváží širokým log-normálním oknem kolem 120 BPM**
   (σ = 1,4 oktávy). Úzké okno táhlo výběr k vedlejším vrcholům blízko 120 (např. 117 místo 172).
6. **Parabolická interpolace** vrcholu zpřesní výsledek mezi celými zpožděními.
7. **Oktáva podle kopáků** (`_beat_tempo`): autokorelace dá přesnou periodu, ale polovinu od
   dvojnásobku tempa nerozliší. V pásmu basy 20–250 Hz se najdou silné údery (maximum v okně
   ±70 ms, nad 90. percentilem obálky a aspoň 0,3× typický silný úder) a z mediánu jejich
   rozestupů vyjde hrubé tempo. Výsledek autokorelace se vynásobí 2^k tak, aby mu byl co
   nejblíž. Hi-haty a virbly v basovém pásmu nejsou, takže medián sedí na dobu.

Dřív se výsledek vždy skládal do oktávy 75–150 BPM a každá rychlá skladba dostala poloviční
rychlost animace (oprava ručním „2× tempo“). Teď (změřeno na 9 skladbách): demo 120, psytrance
JE TO FAJN 174, uptempo Breaking News 200, ostatní 146–199 BPM – všechny správně.
Zaškrtávátko „2× tempo“ zůstává pro výjimečné omyly.

### `default_output_id()` (jen macOS)

Přes `ctypes` se zeptá CoreAudio na ID **aktuálního výchozího výstupního zařízení**.
Důvod: PortAudio (na kterém stojí pyo) načte seznam zařízení jen při startu, takže si samo
nevšimne připojení sluchátek. Aplikace tohle ID hlídá a při změně restartuje zvukový server
(viz `follow_output_device` v kap. 9). Na jiných systémech vrací `None` = funkce vypnutá.

### Ekvalizér – vlastní operace nad zvukovým signálem

Přehrávaná skladba prochází **trojpásmovým crossoverem**. Pásma jsou přesně pásma analýzy
(`EQ_FREQS` = 250 Hz a 4 kHz), takže posuvník „Basy“ ovlivní právě to, co obraz čte jako `bass`.

```
               ┌─ LR-LP 250 Hz ─┬─ LR-LP 4 kHz ─┐
               │                └─ LR-HP 4 kHz ─┴─(+)── × zisk basů ──┐
  Pointer ─────┤                                                       ├─(+)── × hlasitost ── výstup
               └─ LR-HP 250 Hz ─┬─ LR-LP 4 kHz ──────── × zisk středů ─┤
                                └─ LR-HP 4 kHz ──────── × zisk výšek ──┘
```

- **Linkwitz-Riley 4. řádu** = dva Butterworthovy biquady za sebou (`pyo.Biquadx`, `stages=2`,
  Q = 0,707). Součet LR dolní a horní propusti má rovnou amplitudovou odezvu (je to
  všepropustný filtr), proto se pásma po sečtení nepřekrývají ani nechybí.
- Basa projde **ještě stejným dělením ve 4 kHz** (LP + HP): tím dostane stejný fázový posun jako
  středy a výšky a celý součet je při 0 dB rovný (změřeno v self-testu: odchylka < 0,5 dB
  od 40 Hz do 16 kHz, vypnutá basa < −30 dB).
- Zisky jsou objekty `pyo.SigTo` (plynulá změna za 50 ms), takže posuvník za běhu nelupe.
  Hlasitost i zisky vznikají s každým `play()` a `stop()` je hned uvolní (hodnoty si `Player`
  pamatuje jako čísla). Po restartu serveru (přepnutí výstupu na sluchátka) staré objekty pyo
  už nehrají, a kdyby se uvolnily až po restartu, odebraly by ze serveru nové objekty se stejným
  číslem – hlasitost by dávala 0 a bylo by ticho (ověřuje self-test `audio.py`).
- `eq_gain(db)`: posuvník −24 … +12 dB, nejnižší hodnota = pásmo **vypnuté** (zisk 0).

#### `apply_eq(f, gains, shares)` – ekvalizér v obraze

Příznaky se spočítaly z původní stopy, ale obraz má odpovídat tomu, co je slyšet. Proto se
každý snímek přepočítají přibližně, bez nové analýzy:

- `bass`, `mid`, `high` × zisk svého pásma s **měkkým omezením** (`soft_limit`: do 0,8 beze změny,
  nad tím plynule k 1,5). Tvrdý ořez na 1 by zesílení silného pásma zahodil – +6 i +12 dB by
  vypadaly stejně; takhle je vyšší zisk vždy vidět,
- `rms` a `onset` × celkový zisk `√(Σ podíl_pásma · zisk²)` (podíly výkonu pásem `band_share`
  z analýzy),
- těžiště a energie zůstanou (energie je relativní k typické hlasitosti skladby).

### `class Player`

Přehrává tabulku z `load_samples` (`Player(table, volume, gains)`). Čtecí pozici řídí `pyo.Phasor`
(pila 0→1, jeden oběh = délka skladby) a `pyo.Pointer` podle ní čte vzorky z tabulky; za ním
je ekvalizér.

| Metoda | Co dělá |
|---|---|
| `play(offset)` | Postaví řetězec Phasor → Pointer → crossover → výstup a spustí přehrávání od `offset` sekund, **ve smyčce**, stereo (`mix(2)`). |
| `position()` | Skutečná pozice zvuku v sekundách, přečtená z Phasoru v audio vlákně; `None`, když nehraje. Než Phasor zpracuje první buffer (~6 ms po `play`), vrací výchozí `offset`. |
| `stop()` | Zastaví a zahodí řetězec. |
| `set_volume(v)` | Změní hlasitost (i za běhu, plynule). |
| `set_eq(gains)` | Změní zisky pásem (i za běhu, plynule). |

**Proč pozice z audio vlákna:** dřív si pozici počítala aplikace podle `time.perf_counter()`.
Systémové hodiny a hodiny zvukové karty se ale mírně liší, takže po mnoha opakováních smyčky
se obraz a zvuk mohly rozejít. Teď obraz vždy ukazuje přesně to místo, které zvuková karta
právě hraje. Zpoždění samotného výstupu (např. Bluetooth sluchátek) tím vyřešené není, to vyrovnává
posuvník „Zpoždění obrazu za zvukem“.

### `features_at(feats, pos, fps)` a `SILENT`

`features_at` vybere příznaky pro čas `pos` (index `pos · fps`, modulo délka – kvůli smyčce).
`SILENT` jsou příznaky pro pauzu: vše 0, jen `energy = 0,5` (obraz neztmavne ani nezpomalí).

---

## 7. Generátory grafiky – `src/generators.py` a `src/fractal.py`

Tyto funkce o zvuku nic nevědí – dostanou čísla a vrátí obrázek (numpy pole BGR, uint8).

### Paleta – `palette(colormap)`, `fractal.paint(v, pal)` a `fractal.cycle(v)`

`palette` vytvoří z palety OpenCV pole 256 × 3 barev (BGR). `paint` obarví pole hodnot `v`
(float 0..255) **s lineární interpolací mezi sousedními barvami palety** (čisté numpy, aby ji
mohly volat i pracovní procesy bez OpenCV). Přímý převod na uint8 by dal jen 256 úrovní
a v plynulých přechodech (pozadí kolem množiny) by byly vidět schody. Interpolace je jako
tabulka s neomezeným počtem barev.

`cycle(v)` posouvá paletu **tam a zpět** (0 → 255 → 0). Palety OpenCV nejsou cyklické,
takže dřívější posun modulo 256 dělal ostrý šev „světlá → černá“, který jezdil obrazem jako
tmavé a khaki kruhy. Stejně se posouvá i gradient L-systému.

### `julia(w, h, c, zoom, max_iter, color_shift, pal, rotate=0, gamma=0,5, bands=1)`

Vykreslí **Juliovu množinu** pro rovnici `z ← z² + c`:

1. Vytvoří mřížku komplexních čísel `z` pokrývající oblast ±1,6 (upravenou poměrem stran
   a dělenou `zoom`) a otočí ji o úhel `rotate` (násobení `e^(i·rotate)`).
2. Opakuje `z = z² + c` až `max_iter`-krát **pro všechny pixely najednou** (numpy vektorizace,
   `fractal.orbits`).
3. Body, které „uniknou“ (|z| > 2), se vyřadí a zapamatuje se, ve které iteraci unikly.
   Používá se **hladký počet iterací** `i + 1 − log₂(log|z|)`, takže barvy přecházejí plynule
   bez viditelných pruhů. Je oříznutý zdola na 0: body v rozích obrazu utečou hned a vyšla by
   jim záporná hodnota, tedy „vnitřek“. Kvůli tomu měl otočený obraz černé rohy.
4. Body, které nikdy neuniknou (vnitřek množiny), nejsou černé. Mají **barvu okraje množiny**
   (paleta v bodě n = max), ztmavenou podle **orbit trap**, tedy nejmenší vzdálenosti |z| od počátku,
   kam se bod během iterací dostal: `jas = INSIDE_DIM · min(1, 1,4·√min|z|)^2,2`, `INSIDE_DIM` = 0,3.
   Uvnitř jsou tak tmavé „buňky“ se světlejšími okraji, které se mění s `c`, takže se hýbou s hudbou.
   Dřív byl vnitřek černý a velká množina působila prázdně. Pak trap cykloval přes celou paletu
   a soustředné barevné kruhy splývaly s okrajem. Jeden odstín se stínováním nechává vyniknout okraj.
5. Hodnota se převede na barvu: `paint(cycle((n/max_iter)^gamma · 255 · bands + color_shift))`.
   `gamma` (výchozí 0,5 = odmocnina) určuje kontrast: menší hodnota = tenká zářící vlákna.
   `bands` říká, kolikrát paleta projede rozsah iterací tam a zpět. Vizualizace používá 1,5.
   Při 1 mělo skoro celé pozadí n = 0–3 (z 80 iterací) a splynulo do jednoho přechodu.
   Při 4 byly vrstevnice dobře vidět, ale okolí bylo přepruhované, proto kompromis 1,5.

Kroky 2–5 (`fractal.rows` → `orbits` a `color`) běží **v pracovních procesech**, každý na každém
k-tém řádku horní poloviny obrazu. Hlavní proces jen složí hotové barevné řádky a dolní polovinu
otočí. Dřív se obarvovalo v hlavním procesu: v plném rozlišení 1400×920 to bylo ~12 ms jen v jednom
vlákně a snímek trval 53 ms, teď 26 ms. Procesy navíc posílají jen 4 bajty na pixel (barva +
maska) místo 8 (n a trap jako float32).

Vrací `(img, outside)`: `outside` je maska (255 = bod unikl, 0 = vnitřek). Podle ní se kreslí
stopy jen mimo množinu (viz `feedback`).

**Optimalizace 1 – souměrnost:** Juliova množina je středově souměrná (z a −z mají stejný osud),
proto se počítá **jen horní polovina** obrazu a dolní je její otočení o 180°. Poloviční práce.
Otočení mřížky kolem středu souměrnost zachová, takže trik platí i s `rotate`.

**Optimalizace 2 – procesy:** iterace běží ve **4 procesech** (`ProcessPoolExecutor`, funkce
`fractal.rows`). Každý dostane každý 4. řádek, takže všechny mají zhruba stejně bodů uvnitř
množiny (ty jsou nejdražší). numpy počítá v jednom vlákně; vlákna místo procesů výpočet
zpomalila (malé numpy operace se perou o GIL) a víc než 4 procesy už nepomůžou.
`start_pool()` procesy vytvoří (GUI hned při startu, souběžně s bootem zvuku), `stop_pool()`
je ukončí při zavření okna.

**Optimalizace 3 – předčasné ukončení vnitřních bodů (`fractal.attractor`):** pro c na
kardioidě, c = μ/2 − μ²/4 s |μ| < 1, má zobrazení **přitahující pevný bod** z* = μ/2
(obecně z* = (1 − √(1 − 4c))/2) s derivací 2z* = μ. Pro w = z − z* platí

```
f(z) − z* = z² − z*² = w · (w + 2z*)   ⇒   |f(z) − z*| ≤ |w| · (|w| + |μ|)
```

takže pro |w| < 1 − |μ| se vzdálenost od z* každou iterací zmenší: bod, který vstoupí do kruhu
o poloměru ρ = 1 − |μ| kolem z*, **jistě zůstane uvnitř** a dál se nepočítá. Orbit trap se
dopočítá dolním odhadem (|z*| − |w|)², rozdíl od plného výpočtu je < 0,01. Kontrola se dělá
každou 4. iteraci a začne až v polovině odhadu `log(ρ/0,5)/log(1 − ρ)` (dřív se do kruhu
skoro žádný bod nedostane, kontrola by jen zdržovala). Změřeno na mřížce 760×250:

| \|μ\| | 80 iterací | 200 iterací | 500 iterací |
|---|---|---|---|
| 0,90 | 9 → 4 ms | 17 → 4 ms | 37 → 4 ms |
| 0,95 | 9 → 7 ms | 17 → 7 ms | 36 → 7 ms |
| 0,98 | 10 → 10 ms | 17 → 15 ms | 34 → 15 ms |
| 0,99 | 10 → 10 ms | 17 → 17 ms | 34 → 29 ms |
| ≥ 1 | beze změny (pevný bod nepřitahuje) | | |

Výsledek (počty iterací i vnitřek) je **bitově stejný** jako bez zkratky (self-test).

### `julia_extent(c, rotate, aspect, max_iter, w=96)`

Jak daleko od středu sahá množina při zoomu 1, jako podíl poloviční šířky nebo výšky obrazu.
Počítá se z **malého náhledu** 96×(96/aspect) bodů (~1 ms) nezávisle na tom, co je právě vidět.
Do množiny se počítá vnitřek a body, které unikly až po čtvrtině iterací (hustý okraj, dendrity).
Podle toho vizualizace množinu zarámuje (kap. 8).

### `expand(axiom, rules, depth, limit=60000)`

Přepíše řetězec `depth`-krát podle pravidel. Příklad (Kochova křivka, pravidlo `F → F-F++F-F`):

```
hloubka 0: F
hloubka 1: F-F++F-F
hloubka 2: F-F++F-F-F-F++F-F++F-F++F-F-F-F++F-F
```

Pokud by řetězec přesáhl 60 000 znaků, přepisování se zastaví (ochrana výkonu).

### `turtle(s, angle_deg, sway_deg=0)` – želví grafika

Projde řetězec znak po znaku a „želva“ kreslí:

| Znak | Akce |
|---|---|
| `F`, `G` | krok dopředu a nakresli čáru |
| `f` | krok dopředu bez kreslení |
| `+` | otoč doleva o úhel |
| `-` | otoč doprava o úhel |
| `[` | ulož pozici a směr na zásobník (začátek větve) |
| `]` | vrať se na uloženou pozici (konec větve) |
| ostatní (`X`, `Y`) | nic – slouží jen pro přepisování |

Želva začíná v (0, 0) a míří nahoru. Vrací pole úseček `(x0, y0, x1, y1)`. Hloubka zanoření
(kolik `[` je otevřených) se počítá za běhu jako délka zásobníku a slouží jen pro vítr.

**Efekt větru (`sway_deg`)**: k úhlu otočení se přičte výchylka **úměrná hloubce větve** –
kmen se skoro nehýbe, koncové větvičky se kývají nejvíc. Jako skutečný strom ve větru.
U předloh bez větví (bez `[ ]`) je hloubka vždy 0, takže vítr tady nepůsobí – pro ně ho
řeší funkce `wave` (vlna podél křivky, níže).

### `wave(segs, amp, phase, waves=3)` – vítr u křivek bez větví

U předloh bez `[ ]` (vločka, dračí křivka, Sierpiński) je hloubka větve vždy 0, takže vítr
z `turtle` nepůsobí. Místo kývání úhlem celé křivky (dřívější obezlička, která celou křivku
zkroutila) se body křivky posunou **kolmo k jejímu směru** o `amp · sin(2π · waves · s − phase)`,
kde s = 0..1 je poloha podél křivky. Vznikne vlna, která po křivce putuje. Sousední úsečky
sdílejí body, takže křivka zůstane spojitá a tvar vločky se nerozpadne.

### `draw_lsystem(w, h, segs, growth, scale, thickness, color_shift, pal, rotate=0, buckets=128)`

1. Vykreslí jen prvních `growth × počet` úseček → **efekt růstu** (growth jde 0 → 1).
2. Spočítá ohraničující obdélník celého tvaru a přeškáluje ho tak, aby vyplnil 90 % plátna
   (krát `scale`), vycentruje ho, otočí o `rotate` (tažení myší) a otočí osu y (na obrazovce míří dolů).
3. Barva se mění **podél pořadí kreslení** (gradient od kořene ke konci). Kvůli rychlosti se
   úsečky rozdělí do 128 skupin (dřív 24, gradient byl schodovitý) a každá skupina se nakreslí
   jedním voláním `cv2.polylines`. Nejtmavší část palety (prvních 55 hodnot) se vynechá, aby čáry
   nebyly neviditelné na černém pozadí. Kreslení trvá 0,4–5 ms.

### `brighten(img, alpha, gamma)` – jas a záblesk

Jedna tabulka `cv2.LUT` pro všechny pixely: `255 · alpha · (x/255)^(1/gamma)`.
`alpha ≤ 1` obraz ztlumí (tiché pasáže), `gamma > 1` ho zesvětlí (záblesk). Gamma zvedne hlavně
tmavé části a světlé nikdy nepřeteče do bílé, takže se nemění odstín. Dřívější násobení jasu
1,5× v uint8 přepalovalo světlé barvy do bílé.

### `feedback(prev, new, trail, rotate_deg, zoom, mask=None)` – stopy

Předchozí snímek se **pootočí** o `rotate_deg`, **přiblíží** o `zoom`, **ztlumí** násobením
`trail` a sloučí s novým snímkem operací **maximum** (svítivější pixel vyhraje). Výsledek:
staré tvary se pomalu točí, rozpínají a vyhasínají. `mask` omezí stopy na povolené místo:
Juliova množina předá masku `outside`, takže stopy jsou jen **v okolí množiny**. Uvnitř tvaru
(vnitřek není černý) by maximum ze starých snímků nechávalo „duchy“ předchozích okrajů, které
s nádechem basy obraz rozmazávaly. Pokud předchozí snímek neexistuje nebo má jinou velikost
(změna okna), vrátí se jen nový snímek.

### `draw_meters(img, feats)`

Do levého dolního rohu nakreslí malé sloupcové ukazatele všech příznaků (rms, bass, mid,
high, cent, onse, ener) – užitečné k pochopení, na co obraz právě reaguje (po ekvalizéru).

---

## 8. Mapování zvuku na obraz – `src/visualizer.py`

Tady se rozhoduje, **jak zvuk ovlivní obraz**. Kód je rozdělený na tři třídy:

| Třída | Co vlastní |
|---|---|
| `Visualizer` | Společný rámec: parametry uživatele, energie → „náboj“, rychlost, záblesk na úder, jas, stopy, ukazatele, otočení myší, adaptivní kvalita. GUI volá `set()`, `resize()`, `turn_by()` z hlavního vlákna, `render()` běží ve vlákně vykreslování. Zámek (`threading.Lock`) drží jen tyto krátké změny a **kopii nastavení na začátku snímku**, takže posuvník nečeká na dokončení snímku (změřeno: `set()` během snímku čeká < 0,2 ms, dřív až celý snímek). Stav scén mění jen vlákno vykreslování; nový růst L-systému si `set()` jen objedná (`_regrow`). |
| `JuliaScene` | Stav a mapování Juliovy množiny: fáze θ, rotace roviny, posun palety, zarámování `fit`, kvalita. |
| `LSystemScene` | Stav a mapování L-systému: růst, fáze větru, posun barev, hloubka rekurze a její prolínání, cache rozvinutých řetězců (podle předlohy a hloubky). |

Každá scéna má vlastní vyhlazování (`Smoother`), takže se stejně pojmenované příznaky
s různými časovými konstantami nemíchají (dřív sdílela basa pro tvar jeden klíč s náběhem
0,05 s v Julii a 0,02 s v L-systému). Ladicí čísla jsou **pojmenované konstanty na začátku
každé třídy**, každá s jednořádkovým zdůvodněním (např. `BREATHE = 0.4  # nadech basy:
velikost 0,6–1,4×`).

Obě scény mají metodu `draw(f, dt, speed, lift, params, w, h, turn, pal)`, která vrací
`(obraz, maska stop, rotace stop)`, a `adapt(doba, rozpočet)` pro kvalitu.

### Pomocné třídy a metody

| Metoda | Co dělá |
|---|---|
| `Smoother(key, target, tau, dt, attack=0.02)` | Plynulé dotažení hodnoty k cíli, nezávislé na fps. Na **vzestup reaguje rychle** (τ = 0,02 s, cca 2 snímky), takže obraz nástup nezpozdí; uvedené τ platí pro pokles, který plynule dobíhá. |
| `Visualizer.resize(w, h)` | Změní rozlišení výstupu (GUI to volá při změně velikosti okna). Smaže stopy. Minimum 16 px. |
| `Visualizer.speed()` | Rychlost animace: buď z posuvníku, nebo **tempo / 120** (× 2 při „2× tempo“). |
| `Visualizer.set(**kw)` | Změní parametry. Při změně předlohy nastaví její výchozí hloubku; při změně předlohy, hloubky nebo generátoru začne L-systém znovu „růst“. |
| `Visualizer.turn_by(rad)` | Pootočí obraz (tažení myší); platí pro obě scény. |

### `Visualizer.render(f, dt)` – krok za krokem

Vstup: `f` = slovník příznaků pro aktuální snímek (už po ekvalizéru), `dt` = čas od posledního
snímku. Zkratky: `s` = citlivost na zvuk, `d` = vliv dynamiky.

**0. Ochrana:** `dt` se omezí na 0,1 s – když se aplikace zasekne (otevřený dialog), animace
pak neposkočí o velký kus.

**1. Energie a „lift“ (náboj)**

```
energy = vyhlazená energie (pokles τ = 0,4 s)
lift   = d · (energy − 0,5)          → −0,5 … +0,5 při d = 1
```

`lift` je klíčová veličina: záporná v tichých pasážích, kladná v gradacích, nulová při `d = 0`.

**2. Rychlost**

```
speed = speed() · max(0,1;  1 + 1,2 · lift)
```

V gradaci se animace zrychlí, v tiché pasáži zpomalí (ale nikdy pod 10 %).

**3. Scéna** – `JuliaScene.draw` nebo `LSystemScene.draw` (viz níže).

> **Proč se mění rychlosti fází, a ne fáze přímo?** Kdyby zvuk nastavoval přímo úhel nebo
> barvu, obraz by při každém skoku ve spektru „cukl“. Když zvuk mění jen *rychlost*, pohyb
> je vždy spojitý – i při změně posuvníku rychlosti.

**4. Záblesk na úder (`_flash`)**

Nový úder = obálka `onset` vyskočí nahoru. Zapálí záblesk o síle

```
síla = onset · max(0; 1 − 0,5 · d · (1 − energy)) · min(1; 150 / tempo)
```

– v klidné pasáži poloviční, v gradaci plný, u skladeb nad 150 BPM úměrně slabší. Nový záblesk
se zapálí **nejdřív 0,3 s po předchozím** (refrakterní doba) a dohasíná s τ = 0,12 s. Dřív každý
onset (i hi-hat) násobil jas, u psytrance (174 BPM) to působilo jako stroboskop.

**5. Jas**

```
alpha = min(1;  1 + 1,2 · lift)                 tiché pasáže ztmavnou (až 0,4×)
gamma = 1 + 0,8 · s · záblesk                    záblesk zesvětlí přes gammu (brighten)
```

**6. Stopy (feedback)**

Parametry jsou kalibrované na snímek 1/30 s a přepočítají se na skutečné `dt` (exponent
`k = dt · 30`), takže **stopy jsou stejně dlouhé při 30 i 60 fps**:

| Parametr | Vzorec |
|---|---|
| útlum | `min(0,95;  trail · (1 + 0,6 · lift)) ^ k` |
| rotace | scéna: L-systém `1 · speed · (1 + lift) · k` stupňů; Juliova množina 0 (rotaci má rovina) |
| přiblížení (drift ven) | `(1 + 0,005 · zvuk · max(0; 1 + 2·lift)) ^ k`, `zvuk = min(1; 2·rms)` (vyhlazené, τ = 0,4 s) – v pauze a v tichu 0, v klidné pasáži 0, při běžné energii 0,005, v gradaci 0,01 |
| maska | Juliova množina: jen mimo množinu (`outside`); L-systém: všude (pozadí je černé) |

Dřív se stopy přibližovaly o pevných 1,005 za snímek, takže obraz trvale „driftoval“ ven, i když
se nic nedělo. Pak drift závisel jen na energii, a ta je v pauze neutrálních 0,5, takže stopy
driftovaly i v pauze; proto ještě násobek `zvuk`.

**7. Ukazatele** – pokud je zapnuto, na *kopii* snímku se nakreslí sloupce příznaků (do stop
se nedostanou).

**8. Adaptivní kvalita** – scéna dostane dobu snímku a rozpočet (`frame_budget / fps`,
v GUI 0,85 · 16,7 ms = 14,2 ms). Viz Juliova množina níže; L-systém kvalitu nemění.

### Juliova množina – `JuliaScene`

Parametr `c` neobíhá náhodně, ale **po okraji hlavní kardioidy Mandelbrotovy množiny**:

```
c = μ/2 − μ²/4,    μ = r · e^(iθ)
```

Tam je Juliova množina souvislá nebo těsně za hranicí, a proto **vždy členitá a zajímavá**
(na obyčejné kružnici byla většinu času rozpadlá na řídký „prach“).

**Každý příznak má v množině jednu vlastní roli**, aby se navzájem nepřetahovaly. Dřív úder
hýbal tvarem, úhlem θ, zoomem, paletou i stopami najednou, energie zoomem a tvarem a basa
i rotací stop. Všechno se míchalo a obraz byl neklidný (průměrná změna mezi snímky klesla
o polovinu, z 6,7 na 3,4 při citlivosti 0,69).

| Příznak | Veličina | Vzorec | Efekt |
|---|---|---|---|
| `bass` | `r` = \|μ\| a velikost | `u = 0,3 + 0,35·s·(bass − 0,6)`, pak `r = JULIA_R(0,5 + 0,5·tanh(2·(u − 0,5)))` (metoda `radius`); zoom `× (1 + 0,4·tanh(1,5·s·(bass − 0,5)))` | **Tvar** „dýchá“: 0,9 = hladký blok, 1,0 = dendrity, nad 1,02 spirály a zářící prach. Kopák množinu „nadechne“ (zvětší), v dropu zůstane větší (0,6–1,4×). |
| `centroid` | `θ` (úhel) | `θ += dt · speed · (0,25 + 0,6·s·centroid) · (1 + 2·hrot)` | Rychlost proměny tvaru: „jasnější“ zvuk = rychlejší oběh. |
| `mid` | **typ tvaru** (posun θ) a otočení roviny | `φ = θ + 1,2·tanh(2·s·(mid − 0,5))` (mid vyhlazený 0,6 s nahoru i dolů, aby tvar necukal); `rot += dt · speed · 0,5 · s · mid · spin`, `spin = max(0,1; 1 + 1,6·lift)` | Středy posunou bod na kardioidě až o ±1,2 rad: jiná „rodina“ tvarů (kompaktní dendrit ↔ spirálové laloky). Zároveň množinu otáčejí; dynamika určuje, jak rychle (klid 0,2×, gradace 1,8×). K rotaci se přičte otočení myší. |
| `rms` | kontrast (`gamma`) | `0,7 − 0,35·s·rms − 0,2·detail`, ořez 0,25–0,8 | Hlasitě = tenká zářící vlákna, potichu = měkčí přechody. |
| `high` | **jemnost detailu** a posun palety | `detail = tanh(s·high)`; vrstevnice `bands = 1,5 + 1,5·detail`, gamma `− 0,2·detail`; `shift += dt · speed · (20 + 120·s·high)` | Výšky přidají vrstevnice a ztenčí vlákna (jemná struktura) a zrychlí tok barev. |
| `onset` | – | (Visualizer, bod 4) | Úder = krátký záblesk. Nic jiného. |
| `energy` | – | (Visualizer, body 1, 2, 5, 6 a `spin`) | Celkový „náboj“ obrazu. |

**Hrot kardioidy** (θ ≈ 0, c ≈ 1/4) je parabolický bod. Těsně za ním se množina rozpadne na
ploché světlé laloky s ostrými pruhy. Proto `hrot = max(0; cos θ)^8`, `r ≤ 1 − 0,04·hrot`
a oběh tam jede třikrát rychleji.

**Zarámování:** množina má podle tvaru různou velikost a často zabírala jen ~60 % obrazu, takže
jemné větvení bylo málo vidět. Každý snímek se z malého náhledu v pevném měřítku změří, kam
množina sahá (`julia_extent`, ~1 ms), a měřítko `fit = 0,85 / extent` (v mezích 0,5–3) se k tomu
pomalu dotahuje (τ = 1,5 s). Bez nádechu a při zoomu 1 tak množina sahá do 85 % obrazu. Nádech
basy se uplatní navrch, nejsilnější kopáky okraj krátce oříznou, a posuvník/kolečko zoomu násobí dál.
Dřív se velikost měřila z výsledného obrazu předchozího snímku: při přiblížení (zoom > 1) přesahovala
množina obraz, měření vracelo 1 a zarámování **zamrzlo**. Náhled v pevném měřítku na zobrazení
nezávisí, takže žádná zpětná smyčka nevzniká.

Kolem |μ| ≈ 1 mění `r` hlavně tenkost dendritů, velikost množiny skoro ne. Proto kopáky ani
drop (např. psytrance, kde basa skočí z kmitání 0,3–0,9 na trvalých ~0,9) dřív nebyly poznat
a basa teď mění i měřítko. Je to pořád jedna role, „nádech“ tvaru. Ostatní příznaky zoom nemění.
Počet iterací je jen z posuvníku.

**Proč tabulka `JULIA_R`:** vzhled množiny je v `r` silně nelineární: mezi 0,90 a 0,99 se skoro
nemění, nad 1,0 se rozpadá na dendrity, spirály a nakonec prach. Dřív byl vzorec lineární v `r`
(`0,93 + 0,09·s·bass + …`) a citlivost posouvala hlavně průměr. Při s = 0,7 tvar stál v hladkém
bloku a až silná basa ho přehodila přes práh rovnou do prachu, při s ≥ 1 byl většinu času
v prachu. Teď je `u` „míra změny“ 0..1:
- tabulka ji převede na `r` tak, aby stejný krok `u` dal zhruba stejnou změnu obrazu,
- střed 0,3 (|μ| ≈ 0,998, souvislé členité dendrity těsně pod hranicí) se nemění, citlivost určuje jen rozkmit kolem něj,
- basa pro tvar nabíhá o něco pomaleji (0,05 s), aby se tvar „nadechoval“ a necukal,
- basa se bere jako odchylka od typické hodnoty (0,6), zjištěno na 9 skladbách,
- `tanh` měkce omezí `u` na 0..1, takže žádný tvrdý strop,
- pokles basy pro tvar dobíhá rychleji (τ = 0,1 s), aby tvar stíhal basovou linku.

Tabulka byla změřena jednorázově, nezávisle na paletě a gammě: pro |μ| 0,90–1,06
(krok 0,002) a 24 úhlů θ spočítá zarámovanou množinu, její hladký počet iterací n/max_iter
(vnitřek = 1) a průměrnou změnu tohoto pole mezi sousedními |μ|. Tabulka rozdělí rozsah tak,
aby každý krok `u` dostal stejný díl kumulativní změny (3/4 váhy) a stejný díl |μ| (1/4).
Výsledek `(0,9; 0,95; 0,99; 1,007; 1,016; 1,025; 1,035; 1,047; 1,06)`. Dřívější tabulka byla
změřená průměrným jasem jedné palety a jedné gammy a nad 1,0 byla zhuštěná (1,001–1,019):
dolní polovina vyšla stejně, horní teď silnou basou dojde dál, do spirál a zářícího prachu.

**Adaptivní kvalita:** fraktál se počítá v rozlišení `quality` × velikost obrazu a zvětší se.
Po každém snímku se kvalita upraví podle jeho doby `t` a rozpočtu `B`: cíl `q · √(B/t)` (cena roste
s q²), krok 30 % k cíli, meze 0,4–1,0, použitá hodnota se zaokrouhlí na 0,05 (mřížka bodů se tak
nehýbe každý snímek). V klidu a při nízkém počtu iterací se počítá v plném rozlišení, při zátěži
méně – fps se drží. Offline render má vždy plnou kvalitu. Dřív se počítalo vždy v 60 % a obraz
se zvětšoval (rozmazané jemné větvení) a 60 fps se stejně nedrželo (21 ms na snímek). Změřeno
(80 iterací, 60 fps): výchozí okno (plátno 985×764) **kvalita 74–92 %**, plátno 1400×920 **~68 %**
(300 iterací ~51 %). Dokud se obarvovalo v hlavním procesu, bylo to na 1400×920 jen 40–45 %.

### L-systém – `LSystemScene`

Stejná filozofie jako u Juliovy množiny: **jeden příznak = jedna role**. Dřív dělal úder čtyři věci
(skok palety, pulz měřítka, tloušťku čar, vystřelení stop) a basa dvě (pulz velikosti, rotaci stop).
Průměrná změna mezi snímky klesla z 3,3 na 1,9 (JE TO FAJN, Rostlina).

| Příznak | Veličina | Vzorec | Efekt |
|---|---|---|---|
| `bass` | velikost | `zoom · (0,95 + 0,1·s·bass)` | Tvar pulzuje s basou (0,95–1,05×). |
| `mid` | úhel větví | `angle + 8 · s · (mid − 0,5)` | Středy „rozevírají“ / „svírají“ větve až o ±4°. |
| `rms` | růst | `growth += dt · speed · (0,15 + 0,6 · rms)` | Tvar se postupně dokreslí, hlasitěji = rychleji. |
| `high` | tok barev | `shift += dt · speed · (20 + 300·s·high)` | Výšky rozproudí barevný gradient. |
| `centroid` | vítr | `nápor = sway · (0,3 + s·centroid)`; větve: výkyv `nápor · sin(fáze)`, fáze `+= dt·1,5·speed`; bez větví: vlna `wave(0,004 · nápor)` | „Jasnější“ zvuk = silnější vítr. |
| `onset` | – | (Visualizer) | Jen záblesk. |
| `energy` | náboj | rychlost, jas, stopy (Visualizer); čáry 2 px při `lift > 0,25`; rotace stop `1·speed·(1 + lift)` | Gradace = rychlejší, jasnější, silnější čáry, rychleji se točící stopy. |
| `energy` | hloubka rekurze | `hloubka = max(1; max − 4 · min(1; d) · (1 − energy))`, energie vyhlazená τ = 1 s | Posuvník „Max. hloubka rekurze“ je strop: gradace = plná hloubka, běžná hlasitost ~ o 2 úrovně méně, ticho o 4. Při vlivu dynamiky 0 vždy maximum. |

**Hloubka a prolínání:** plynulá hloubka se zaokrouhlí s **hysterezí** (nová úroveň až při odchylce
0,5 + 0,15), takže na hranici necuká. Po změně se stará hloubka během 0,6 s **prolne** do nové
(`_layers`): kreslí se obě, každá svítí naplno, dokud ta druhá nepřesáhne polovinu, a sloučí se
maximem, takže přechod neztmavne. Jinak se kreslí jen jedna hloubka – prolínání podle zlomku hloubky
by trvale ukazovalo dvě rostliny přes sebe (sousední hloubky mají jiné proporce). Obě vrstvy stojí
3–7,5 ms. Změna předlohy nebo posuvníku nastaví hloubku hned, bez prolínání, a tvar znovu vyroste.

### Shrnutí: který zvukový příznak co ovládá

| Příznak | Juliova množina | L-systém | Společné |
|---|---|---|---|
| `bass` | tvar (\|μ\|) a nádech velikosti | pulz velikosti | – |
| `mid` | typ tvaru (posun θ) + otáčení roviny | úhel větví | – |
| `high` | jemnost detailu + tok barev palety | tok barev gradientu | – |
| `centroid` | rychlost proměny tvaru (θ) | vítr | – |
| `rms` | kontrast (záře vláken) | rychlost růstu | – |
| `onset` | – | – | záblesk (s refrakterní dobou) |
| `energy` | rychlost otáčení | hloubka rekurze, tloušťka čar, točení stop | rychlost, jas, délka a drift stop, síla záblesku |
| tempo | – | – | rychlost (pokud „Podle tempa skladby“), síla záblesku nad 150 BPM |
| ekvalizér | přes příznaky bass/mid/high, rms, onset | totéž | ovlivní zvuk i obraz |

---

## 9. Aplikace a GUI – `main.py` a `src/gui.py`

### `main.py` – rozcestník

| Funkce | Co dělá |
|---|---|
| `load_config(path)` | Načte JSON konfigurace. |
| `resolve(path)` | Relativní cestu převede na cestu vůči složce projektu. |
| `render_offline(cfg, args)` | Offline render (viz níže). |
| `main()` | Zpracuje parametry; s `--render` spustí offline render, jinak `gui.run()`. |

### Offline render – `render_offline(cfg, args)`

1. Nabootuje pyo v režimu „offline“ (bez zvukové karty) jen kvůli dekódování souboru.
2. Analyzuje zvuk, odhadne tempo, nastaví generátor/předlohu z parametrů.
3. Pro každý snímek vezme příznaky, uplatní ekvalizér z konfigurace (`apply_eq`) a zavolá
   `vis.render()` s **pevným `dt = 1/fps`** a v plné kvalitě → výsledek je deterministický
   a nezávislý na výkonu počítače.
4. Zapíše snímky do MP4 (`open_writer`: kodek H.264 `avc1`, jinak MPEG-4 `mp4v`).
   **Video nemá zvukovou stopu** (OpenCV umí jen obraz).

### GUI – rozložení okna

```
┌────────────────────────────────────────────┬──┬──────────────────────┐
│                                            │  │ [Načíst zvuk…][▶]    │
│                                            │  │ Generátor, paleta    │
│              Canvas (obraz)                │▶ │ posuvníky …          │
│      kolečko = zoom, tažení = otáčení      │  │ — Ekvalizér —        │
│                                            │  │ — Výstup —           │
├────────────────────────────────────────────┤  │ [PNG][● Nahrávat]    │
│ ═══════○═══════════ časová stopa  0:12/0:24│  │ [↺ Výchozí]          │
└────────────────────────────────────────────┴──┴──────────────────────┘
 stavový řádek: ▶ demo.wav  120 BPM   12.3 / 24.0 s   60 fps  kvalita 70%  ● REC
```

Panel nastavení je posuvný (`wx.ScrolledWindow`), aby se vešel i na menší obrazovku.

### Vlákna

| Vlákno | Co dělá |
|---|---|
| **hlavní (wx)** | Okno, ovládání, myš, klávesy, zobrazení hotového snímku, hlídání zvukového výstupu (`wx.Timer` 0,5 s). |
| **vykreslování** (`_render_loop`) | Pozice → příznaky → ekvalizér → `vis.render()` → nahrávání; hotový snímek předá hlavnímu vláknu. |
| **audio (pyo)** | Přehrávání, ekvalizér, pozice Phasoru. |
| **4 procesy** | Iterace Juliovy množiny. |

Dřív se snímek počítal přímo v časovači hlavního vlákna: 21–40 ms snímku blokovalo smyčku wx
a posuvníky i okno reagovaly trhaně. Teď se počítá ve vlastním vlákně. Výpočet Juliovy množiny
čeká na procesy a pustí GIL, takže hlavní vlákno má čas na ovládání.

Sdílený stav přehrávání (přehrávač, pozice, příznaky, zisky EQ, video) hlídá
`MainFrame.state` (`threading.RLock`), parametry vizualizace hlídá zámek ve `Visualizer`.
Vlákno vykreslování předá snímek přes `wx.CallAfter(_present)`; nový `CallAfter` se pošle, až
když hlavní vlákno předchozí snímek zobrazilo, takže se snímky ve frontě nehromadí.

**Přesné časování:** další snímek se naplánuje na absolutní čas „předchozí termín + 1/fps“,
ne „teď + 1/fps“. Doba renderu se tak nesčítá a průměrně běží přesně 60 fps. Při zpoždění
se termín posune na teď (žádné dohánění dávkou snímků).

**Nahrávání**: video má pevné fps, proto se zapíše tolik snímků, kolik odpovídá uplynulému
reálnému času. Když počítač nestíhá, snímek se zopakuje – **záznam tak nezrychlí a sedí se
zvukem**. Velikost videa je pevná od začátku nahrávání (při změně okna se snímek přeškáluje).

### `Canvas`

Panel, který zobrazuje poslední snímek. Při změně velikosti panelu zavolá `vis.resize()`,
takže **obraz se renderuje přesně ve velikosti plochy** (žádné rozmazané zvětšování). Při kreslení
převede BGR → RGB a vycentruje obrázek; přeškáluje ho jen tehdy, když velikost nesedí (tedy jen
těsně po změně okna, dřív se zbytečně kopíroval každý snímek).

**Myš:**
- **kolečko** = zoom (krok ×1,1, meze 0,2–4, posuvník „Zoom“ se srovná). Zoom je vždy ke středu:
  posun středu by rozbil výpočet jen poloviny obrazu (středová souměrnost).
- **tažení levým tlačítkem** = otáčení: obraz se otočí o stejný úhel, o jaký se kurzor otočil
  kolem středu plátna (`Visualizer.turn_by`). U Juliovy množiny se přičte k rotaci roviny,
  L-systém se otočí kolem středu.

### `MainFrame.__init__` – start aplikace

1. Vytvoří `Visualizer` s rozpočtem snímku, začne spouštět procesy pro Juliovu množinu
   (`start_pool`, bez čekání, takže start proběhne souběžně s bootem serveru) a spustí
   pyo Server na výchozím výstupním zařízení.
2. Než se načte zvuk, používá tiché příznaky – **když výchozí sample chybí, aplikace běží dál**.
3. Sestaví plátno, panel nastavení, tlačítko ▶/◀, časovou stopu, stavový řádek.
4. Spustí hlídání výstupu a vlákno vykreslování. Výchozí zvuk
   se načte přes `wx.CallAfter` až po zobrazení okna, protože dekódování a analýza chvíli trvají.

Po `Show()` zavolá `bring_to_front()`. Python spuštěný z terminálu není pro macOS běžná aplikace
z Finderu, a tak okno zůstávalo za terminálem. Funkce proto přes Cocoa (ctypes, `objc_msgSend`) zavolá
`[NSApp activateIgnoringOtherApps:YES]`. Jinde než na macOS nedělá nic.

### Měření času a pozice

| Proměnná | Význam |
|---|---|
| `pos0` | pozice ve skladbě při posledním play/pauze/přetočení |
| `t0` | čas (`perf_counter`) posledního spuštění |
| `position()` | Při přehrávání **`player.position()` z audio vlákna**. Podle hodin (`pos0 + (teď − t0)`) jen v pauze (pak `pos0`) a během odloženého spuštění po přetáčení, kdy přehrávač stojí. Vždy modulo délka skladby (smyčka). |
| `latency` | Posuvník „Zpoždění obrazu za zvukem“: příznaky se berou o tolik dřív, takže obraz sedí na to, co je slyšet (Bluetooth sluchátka ~150–250 ms, kabel 0). Prvních `latency` sekund po spuštění je ve sluchátkách ještě ticho, proto se tehdy použijí tiché příznaky (dřív by pozice − latence < 0 ukázala konec skladby). |

### Akce

| Metoda | Co dělá |
|---|---|
| `load(path)` | Načte a analyzuje zvuk (s kurzorem „čekejte“) a odhadne tempo; teprve po úspěchu pozastaví, vytvoří nový `Player` z tabulky (s aktuálním EQ) a začne od 0. Chybný soubor zobrazí chybovou hlášku a **nic nerozbije – ani nezastaví právě hrající skladbu**. Pokud předtím hrálo, hraje dál. |
| `on_open()` | Dialog pro výběr souboru (wav, mp3, aif, aiff, flac, ogg). |
| `toggle_play()` / `pause()` | Přehrát / pauza; pauza si zapamatuje pozici. |
| `seek(sec)` | Přetočení. Obraz skočí hned, **zvuk se spustí až 120 ms po posledním pohybu** posuvníku, aby se přehrávač nerestartoval při každém pixelu tažení. |
| `set_mode(mode)` | Přepne generátor. |
| `set_preset(name)` | Přepne L-systém, nastaví max. hloubku posuvníku a výchozí hloubku předlohy. |
| `set_auto_speed(on)` | Rychlost podle tempa: posuvník rychlosti se zašedí a jen ukazuje odvozenou hodnotu („1.45 (174 BPM)“). Když tempo nejde zjistit, napíše „(tempo nezjištěno)“ a nechá ruční rychlost. |
| `set_tempo_double(on)` | Zdvojnásobí rychlost podle tempa. Aktivní jen se zapnutým „Podle tempa skladby“. |
| `zoom_by(k)` | Zoom kolečkem myši, srovná posuvník. |
| `update_eq()` / `flat_eq()` | Zisky EQ z posuvníků → přehrávač a příznaky pro obraz; „Rovně“ vrátí všechna pásma na 0 dB. |
| `save_png()` | Uloží aktuální snímek do `output/zvukograf_<čas>.png`. Před prvním vykresleným snímkem nedělá nic. |
| `toggle_record()` | Začne/ukončí nahrávání do `output/zaznam_<čas>.mp4` (bez zvuku). |
| `toggle_panel()` | Schová/zobrazí panel nastavení; obraz se roztáhne. |
| `reset_settings()` | Vrátí všechny parametry na `defaults` z konfigurace (i EQ a otočení myší) a postaví panel znovu (přes `CallAfter`, protože se ničí i tlačítko, na které se právě kliklo). |
| `follow_output_device()` | Při změně výstupu (sluchátka, Bluetooth, AirPlay) zastaví a vypne pyo server, nastaví nové zařízení, znovu ho spustí a **pokračuje ve stejném místě skladby**. Když zařízení ještě není připravené, zkusí to znovu za 0,5 s. |
| `on_close()` | Uklidí: zastaví vlákno vykreslování, ukončí procesy Juliovy množiny (`stop_pool`; wx na macOS končí nativně a automatický úklid Pythonu by je nechal viset), uzavře rozpracované video, zastaví zvuk a server. |

---

## 10. Ovládání – všechny prvky a klávesy

### Klávesové zkratky a myš

| Vstup | Akce |
|---|---|
| **Mezerník** | přehrát / pauza |
| **1** | Juliova množina |
| **2** | L-systém |
| **S** | uložit PNG |
| **R** | spustit / zastavit nahrávání MP4 |
| **H** | schovat / zobrazit panel |
| šipky | když je vybraný posuvník, ovládají posuvník (zkratky se nespustí) |
| **kolečko myši** nad obrazem | zoom (×1,1 za krok) |
| **tažení myší** v obraze | otáčení obrazu kolem středu |

### Panel nastavení

| Prvek | Rozsah | Výchozí | Co dělá |
|---|---|---|---|
| **Načíst zvuk…** | – | – | Otevře jiný zvukový soubor. |
| **▶ Přehrát / ⏸ Pauza** | – | – | Přehrávání. |
| **Generátor [1/2]** | Juliova množina / L-systém | Juliova | Který generátor kreslí. |
| **Barevná paleta** | inferno, magma, plasma, twilight, ocean, turbo, hsv, jet | inferno | Paleta OpenCV pro obarvení. |
| **Citlivost na zvuk** | 0 – 3 | 1 | Násobí **všechny** reakce na zvuk (`s`). 0 = obraz zvuk ignoruje. |
| **Vliv dynamiky skladby** | 0 – 2 | 1 | Jak moc gradace/tiché pasáže mění rychlost, jas, stopy, tloušťku čar a sílu záblesku (`d`). 0 = vypnuto. |
| **Rychlost animace** | 0 – 3 | 1 | Základní rychlost všech pohybů. |
| **Podle tempa skladby** | ano/ne | ano | Rychlost = tempo / 120 BPM. |
| **2× tempo** | ano/ne | ne | Zdvojnásobí rychlost podle tempa (pro výjimečný omyl odhadu). |
| **Zoom / měřítko [kolečko]** | 0,2 – 4 | 1 | Přiblížení fraktálu / velikost L-systému; ovládá ho i kolečko myši. |
| **Stopy (feedback)** | 0 – 0,95 | 0,6 | Délka stop. 0 = žádné stopy. |
| **Max. iterací** | 20 – 500 | 80 | Detail Juliovy množiny (víc = detailnější, pomalejší; adaptivní kvalita drží fps). |
| **Předloha** | 5 L-systémů | Rostlina | Který L-systém. |
| **Max. hloubka rekurze** | 1 – max_depth | dle předlohy | Nejvyšší počet přepisů (víc = složitější tvar); energie skladby hloubku ubírá až o 4 úrovně (viz kap. 8). |
| **Vítr (výkyv větví °)** | 0 – 15 | 3 | Síla větru; u předloh bez větví výška vlny podél křivky. |
| **Basy / Středy / Výšky** | vyp., −23 … +12 dB | 0 dB | Ekvalizér přehrávané skladby (crossover 250 Hz / 4 kHz); působí i na obraz. |
| **Rovně (0 dB)** | – | – | Všechna pásma ekvalizéru na 0 dB. |
| **Hlasitost** | 0 – 1 | 0,8 | Hlasitost přehrávání. |
| **Zpoždění obrazu za zvukem** | 0 – 400 ms | 0 | Vyrovná latenci výstupu (Bluetooth sluchátka ~150–250 ms). |
| **Ukazatele zvukových příznaků** | ano/ne | ano | Sloupce příznaků v rohu. |
| **Uložit PNG [S]** | – | – | Snímek do `output/`. |
| **● Nahrávat [R]** | – | – | Video do `output/`. |
| **↺ Výchozí nastavení** | – | – | Vše zpět na hodnoty z konfigurace. |
| **▶ / ◀** (úzké tlačítko) | – | – | Schová/zobrazí panel. |
| **Časová stopa** | – | – | Ukazuje pozici; kliknutím/tažením se přetáčí. |

Posuvníky pracují s celými čísly, proto mají vnitřně „měřítko“ (např. citlivost 0–300 / 100).

---

## 11. Demo sample – `tools/make_demo_sample.py`

Demo skladba `data/demo.wav` není stažená, ale **syntetizovaná v pyo** (offline server,
WAV 24 bit). Celá skladba je popsaná v **`config/demo.json`** a zvuk je v něm zapsaný
**přímo objekty pyo** – stejné třídy a parametry, jaké by se psaly v Pythonu
(`Sine`, `SuperSaw`, `TrigEnv`, `MoogLP`, `Disto`, …). Skript žádné nástroje ani efekty
nezná, dodává jen **sekvencer**: rytmus, tóny, části skladby a zesílení/zeslabení.
**Demo se upravuje jen v JSONu, do kódu se nesahá.** Podrobný návod s recepty,
obálkami, chybovými hláškami a tahákem tříd pyo je v **[`DEMO_NAVOD.md`](DEMO_NAVOD.md)**;
tato kapitola je stručný přehled.

```bash
python tools/make_demo_sample.py --check     # ověří konfigurák, nic nevyrenderuje
python tools/make_demo_sample.py             # config/demo.json -> data/demo.wav
python tools/make_demo_sample.py --config config/demo_140bpm.json   # jiná varianta
python tools/make_demo_sample.py --out output/test.wav              # jiný výstup
python main.py --sample output/demo_140bpm.wav                      # pustit v aplikaci
```

Výchozí `config/demo.json` je navržený tak, aby předvedl všechny reakce aplikace:

| Část | Takty (120 BPM) | Co hraje | Co to předvede |
|---|---|---|---|
| `intro` | 4 (0–8 s) | kick + bass + pad | údery, basy |
| `calm` | 2 (8–12 s) | jen pad | **klidná pasáž** → obraz ztmavne a zpomalí |
| `build-up` | 6 (12–24 s) | vše + hihat | **gradace** + výšky |

`config/demo_140bpm.json` je ukázka dalších možností (nájezd a doznění, přízvuky, clap
s dozvukem `Freeverb`, FM zvon s ozvěnou `Delay`, `Chorus` s tremolem); vyrenderuje se do `output/`.

### Formát `config/demo.json`

```
{
  "output": "data/demo.wav",       kam uložit (relativně ke kořeni projektu)
  "bpm": 120,                      tempo
  "beats_per_bar": 4,              dob v taktu (nepovinné, 4)
  "steps_per_beat": 4,             kroků patternu na dobu (nepovinné, 4 = šestnáctiny)
  "sections": [ ... ],             části skladby za sebou
  "tracks": { "jméno": { ... } },  stopy (nástroje)
  "master": {"chain": [{"class": "Compress", "thresh": -12, "ratio": 3}], "volume": 0.9}
}
```

**Část** (`sections`): `{"name": "calm", "bars": 2, "play": ["pad"], "fade": "in"}` –
délka v taktech, které stopy hrají, volitelně `"fade": "in" | "out"` (zesílení / zeslabení
celého mixu během části). Délka skladby = součet taktů.

**Stopa** (`tracks`) má jen pět klíčů:

| Klíč | Význam |
|---|---|
| `pattern` | rytmus jednoho taktu (dokola): `X` silný úder, `x` normální, `o` slabý, `.` pauza |
| `notes` | tóny, na každý úder další (dokola): `["A1", "A1", "F1", "G1"]` |
| `source` | zdroj zvuku = objekt pyo |
| `chain` | efekty = seznam objektů pyo, **pořadí v seznamu = pořadí zapojení** |
| `volume` | hlasitost stopy (číslo nebo objekt pyo) |

**Objekt pyo** se píše jako `{"class": "<třída pyo>", <parametry>}`. Parametr může být
číslo, text, seznam nebo **další objekt pyo** – vnořují se stejně jako v Pythonu:

```json
"source": {
  "class": "Sine",
  "freq": {"class": "TrigEnv", "input": "@trig", "dur": 0.08, "mul": 110, "add": 45,
           "table": {"class": "ExpTable", "list": [[0, 1], [8191, 0]], "exp": 6}},
  "mul":  {"class": "TrigEnv", "input": "@trig", "dur": 0.4, "mul": 0.7,
           "table": {"class": "CosTable", "list": [[0, 0], [60, 1], [8191, 0]]}}
},
"chain": [{"class": "Disto", "drive": 0.4, "slope": 0.8}]
```

je přesně tento kód pyo (stopa `kick` z dema):

```python
pitch = TrigEnv(trig, table=ExpTable([(0, 1), (8191, 0)], exp=6), dur=0.08, mul=110, add=45)
amp = TrigEnv(trig, table=CosTable([(0, 0), (60, 1), (8191, 0)]), dur=0.4, mul=0.7)
kick = Disto(Sine(freq=pitch, mul=amp), drive=0.4, slope=0.8)
```

Pravidla:

- **Efekt v `chain`** dostane jako první argument výstup předchozího bloku (u `Disto`,
  `MoogLP`, `Freeverb`, … je to `input`).
- **Signály sekvenceru:** `"@trig"` = údery patternu (pro `TrigEnv`, `Iter`, …),
  `"@note"` = aktuální tón z `notes` v Hz, `"@accent"` = síla úderu. Síla úderu se
  na zdroj použije automaticky.
- **Tóny** jde psát i v parametrech: `"freq": ["A3", "C4", "E4"]` (akord) – anglicky,
  `A4` = 440 Hz, české H = `B`.
- **Pohyb parametru** = objekt jako hodnota, např. „dýchající“ filtr
  `"freq": {"class": "Sine", "freq": 0.08, "mul": 1500, "add": 1800}`, tremolo
  `"mul": {"class": "Sine", "freq": 5, "mul": 0.2, "add": 0.8}`.
- **`"dry": 1`** u efektu přimíchá původní signál – pro efekty, které vracejí jen „mokrý“
  signál (např. `Delay` vrací jen ozvěnu).
- Jména tříd a parametrů jsou ta z dokumentace pyo; použít jde kterýkoli generátor,
  efekt i tabulku (`FM`, `LFO`, `Chorus`, `Harmonizer`, `Phaser`, `HarmTable`, …).

### Kde je hranice

Libovolné zapojení **v řadě** (zdroj → efekty) a libovolné vnoření objektů jde bez kódu.
Kód by bylo potřeba měnit jen pro zapojení, kde se jedna stopa odkazuje na jinou
(např. sidechain), nebo pro přehrávání nahraných zvuků.

**Chyby v konfiguráku** skript hlásí srozumitelně a s cestou k místu chyby, např.
`stopa 'pad'.chain[0]: pyo nemá třídu 'MoogLp'`,
`stopa 'bass'.chain[0]: MoogLP: … unexpected keyword argument 'frekvence'`,
`stopa 'pad'.source.freq: @note tu není (… @note potřebuje notes)`.

Technické poznámky: pyo objekt musí v Pythonu „žít“, dokud ho server používá – jinak ho
uklidí garbage collector a server spadne; skript proto všechny vytvořené objekty drží
v seznamu `ALIVE`. Body tabulek z JSONu (`[[x, y], …]`) převádí na n-tice, protože jádro
pyo v C se seznamy seznamů spadne.

---

## 12. Testy (samokontroly)

Každý modul v `src/` má vestavěnou samokontrolu (spouští se ze složky `src`):

```bash
python fractal.py      # iterace, pevný bod, předčasné ukončení, paleta a obarvení
python generators.py   # fraktál, paleta, L-systém, vlna, jas
python audio.py        # analýza, údery, energie, tempo, ekvalizér
python visualizer.py   # zarámování, scény, záblesk, adaptivní kvalita
```

Demo sample (z kořene projektu): `python tools/make_demo_sample.py --check` – převod tónů,
pattern, odmítnutí chybných hodnot a sestavení všech stop z konfiguráku.

**`fractal.py`** ověřuje: vnitřek a orbit trap pro c = 0, pevný bod z* = μ/2 a poloměr 1 − |μ|,
že mimo kardioidu pevný bod nepřitahuje, a že předčasné ukončení dá **bitově stejné** počty
iterací i vnitřek jako plný výpočet a trap skoro stejný (< 0,05). Dál že `paint` interpoluje
mezi barvami a ořízne rozsah, `cycle` je bez skoku a `color` vrací masku vnitřku a tlumený vnitřek.

**`generators.py`** ověřuje:
- Juliova množina má správný rozměr (i lichý) a je středově souměrná, i když je otočená
  (`rotate`) a má jiný kontrast (`gamma`); rohy otočeného obrazu nejsou černé,
- vnitřek má stínování (víc barev), maska stop pokrývá právě tlumený vnitřek,
- `julia_extent` odpovídá velikosti množiny (jednotkový kruh pro c = 0),
- paleta interpoluje mezi sousedními barvami (žádné schody),
- Kochova křivka hloubky 1 má 4 úsečky a končí na správném místě; vlna `wave` ji posune a nechá spojitou,
- větev v `turtle` začíná na konci kmene a po `]` se kmen vrátí, řetězec bez `F` nedá žádné úsečky,
- `draw_lsystem` s růstem 1 něco nakreslí, s růstem 0 nic,
- `brighten` zesvětlí bez přetečení a ztlumí přesně.

**`audio.py`** ověřuje na syntetických signálech:
- analýza vrací všech 7 příznaků se správnou délkou při 30 i 60 fps,
- 8 úderů za 4 s se detekuje jako ~8 úderů, žádný dvakrát, se stejnou silou ~0,8,
- basy jsou v okamžiku úderu vyšší než průměr,
- energie: běžná pasáž ≈ 0,5, tichá ≈ 0, gradace > 0,8, skladba bez dynamiky zůstane ≈ 0,5,
- energie nezaostává za zvukem: po začátku klidné pasáže klesne pod 0,25 do 0,5 s,
- tempo kopáků s hi-haty mezi nimi na **100, 140 a 200 BPM** se odhadne s chybou < 1,5 BPM
  (oktáva se nesplete),
- `band_share` a `apply_eq` počítají podíly a zisky správně,
- **ekvalizér** (pyo offline server, bílý šum): při 0 dB rovná odezva (< 0,5 dB od 40 Hz do 16 kHz),
  vypnutá basa < −30 dB a středy beze změny,
- přehrávač hraje i **po restartu serveru** (jako při přepnutí na sluchátka): hlasitost i všechny
  zisky EQ žijí a výstup není tichý.

**`visualizer.py`** ověřuje:
- zarámování dokonverguje: množina sahá do 85 % obrazu (± 0,08),
- při zoomu 2 zarámování **nezamrzne** – změna tvaru ho dál mění,
- scény mají oddělené vyhlazování,
- hloubka L-systému: gradace = maximum, ticho o 4 méně (nejméně 1), vliv dynamiky 0 = maximum;
  hystereze (3,6 hloubku 3 nezmění, 3,7 ano), prolínání staré a nové hloubky skončí po 0,6 s,
- záblesk: druhý úder 0,1 s po prvním se nezapálí (refrakterní doba), po 0,5 s ano,
- adaptivní kvalita: s malým rozpočtem klesne na minimum, bez rozpočtu je plná.

---

## 13. Omezení a známé kompromisy

- **Nahraná a offline videa nemají zvuk** – OpenCV zapisuje jen obraz. Zvuk lze doplnit
  např. `ffmpeg -i video.mp4 -i zvuk.wav -c:v copy -shortest vystup.mp4`.
- **Automatické přepnutí zvukového výstupu funguje jen na macOS** (CoreAudio). Na Linuxu
  a Windows se funkce slušně vypne (aplikace hraje na výstup zvolený při startu); ani
  `bring_to_front` tam nic nedělá. Aplikace byla testovaná jen na macOS.
- **Analýza celé skladby proběhne při načtení** (kurzor „čekejte“). U 3min MP3 trvá
  dekódování ~0,2 s a analýza 5min skladby ~0,2 s; úplně první MP3 po spuštění aplikace se ale
  načítá ~3 s, protože se startuje dekodér uvnitř pyo. Výhodou je přesná synchronizace,
  nekauzální vyhlazení bez zpoždění a deterministický offline render. Živý vstup (mikrofon)
  proto aplikace nepodporuje – pyo slouží k dekódování, ekvalizéru a přehrávání.
- **Zpoždění zvukového výstupu** (Bluetooth sluchátka ~150–250 ms) aplikace sama nezjistí
  (pyo ani PortAudio ho spolehlivě nehlásí). Vyrovná se posuvníkem „Zpoždění obrazu za zvukem“.
- **Ekvalizér v obraze je přibližný**: příznaky se škálují zisky pásem, neanalyzují se znovu
  (přechody crossoveru a změna těžiště se zanedbají). Výhodou je okamžitá reakce bez čekání.
- **Odhad tempa** u skladeb bez výrazných kopáků vezme oktávu z autokorelace bez korekce;
  pro omyl je „2× tempo“. U krátkých samplů (< 4 s) se tempo neurčí.
- **Tabulka `JULIA_R`** je změřená na hladkém počtu iterací při 80 iteracích; při velmi
  vysokém počtu iterací je okraj jemnější a „stejný krok = stejná změna“ platí přibližně.
- **L-systém** je omezen na 60 000 znaků a `max_depth`, aby nekleslo fps.
- **Juliova množina** se při zátěži počítá v nižším rozlišení (adaptivní kvalita 40–100 %)
  a zvětšuje se; zoom je jen ke středu (kvůli výpočtu poloviny obrazu).
- Přehrávání je vždy **ve smyčce**.

---

## 14. Slovníček pojmů

| Pojem | Vysvětlení |
|---|---|
| **Sample / vzorek** | Jedno číslo popisující výchylku zvukové vlny v čase; 44 100 vzorků = 1 s při 44,1 kHz. |
| **FFT** | Rychlá Fourierova transformace – rozloží kousek zvuku na frekvence (kolik je basů, výšek…). |
| **Spektrum** | Výsledek FFT – síla zvuku na jednotlivých frekvencích. |
| **Hannovo okno** | Zaoblení okrajů úseku zvuku před FFT, aby spektrum nebylo zkreslené. |
| **RMS** | Efektivní hodnota – míra hlasitosti. |
| **Spektrální těžiště** | „Průměrná frekvence“ zvuku – vysoké = jasný/ostrý zvuk, nízké = tmavý. |
| **Spektrální tok** | Jak moc se spektrum změnilo oproti předchozímu snímku – prudký nárůst = úder. |
| **Onset** | Nástup tónu nebo úder. |
| **Autokorelace** | Porovnání signálu se sebou samým posunutým v čase; odhalí periodicitu (tempo). |
| **BPM** | Údery za minutu (tempo). |
| **Percentil** | Hodnota, pod kterou leží dané procento dat (95. percentil = jen 5 % hodnot je vyšších). |
| **Low-pass / vyhlazení** | Filtr, který potlačí rychlé změny; τ (tau) = jak rychle hodnota dožene cíl. |
| **Juliova množina** | Fraktál: body z, pro které posloupnost z ← z² + c neuteče do nekonečna. |
| **Mandelbrotova množina / kardioida** | Mapa všech c; na okraji její hlavní „srdcovité“ části jsou Juliovy množiny nejzajímavější. |
| **L-systém** | Lindenmayerův systém – opakované přepisování řetězce podle pravidel; výsledek se kreslí želvou. |
| **Želví grafika** | Kreslení příkazy „jdi dopředu, otoč se“ – jako želva s fixou. |
| **Feedback** | Zpětná vazba: předchozí snímek se upraví a přimíchá do nového → stopy. |
| **Paleta (colormap)** | Převod čísla 0–255 na barvu. |
| **fps** | Snímky za sekundu. |
| **BGR** | Pořadí barevných kanálů v OpenCV (modrá, zelená, červená). |
| **Ekvalizér / crossover** | Rozdělení zvuku na frekvenční pásma (basy, středy, výšky), každé s vlastním ziskem, a jejich součet. |
| **Linkwitz-Riley filtr** | Dvojice dolní a horní propusti, jejichž součet má rovnou amplitudovou odezvu – pásma se po sečtení nepřekrývají ani nechybí. |
| **Biquad** | Číslicový filtr 2. řádu (dvě póly, dvě nuly); řazením dvou za sebou vznikne filtr 4. řádu. |
| **Pevný bod (přitahující)** | Bod z*, který zobrazení nemění (z* = z*² + c); když |2z*| < 1, okolní body se k němu stahují – jsou uvnitř množiny. |
| **Adaptivní kvalita** | Rozlišení výpočtu se řídí dobou snímku, aby se udržela snímková frekvence. |
| **Refrakterní doba** | Minimální čas mezi dvěma záblesky – rychlá hudba tak nepůsobí jako stroboskop. |
