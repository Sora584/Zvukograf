# Návod: úprava demo samplu přes `config/demo.json`

Demo skladba `data/demo.wav` se syntetizuje v pyo podle konfiguráku `config/demo.json`.
**Celá skladba se mění jen v tomto JSONu, do kódu se nesahá.** Skript
`tools/make_demo_sample.py` žádné nástroje ani efekty nezná. Dodává jen sekvencer
(rytmus, tóny, části skladby, zesílení a zeslabení) a všechno, co zní, je zapsané v JSONu
přímo jako objekty pyo.

Obsah:

1. [Rychlý start](#1-rychlý-start)
2. [Jak je skladba poskládaná](#2-jak-je-skladba-poskládaná)
3. [Hlavička: tempo a čas](#3-hlavička-tempo-a-čas)
4. [Části skladby (`sections`)](#4-části-skladby-sections)
5. [Stopy (`tracks`)](#5-stopy-tracks)
6. [Objekty pyo v JSONu](#6-objekty-pyo-v-jsonu)
7. [Obálky: jak zní jeden úder](#7-obálky-jak-zní-jeden-úder)
8. [Efekty (`chain`)](#8-efekty-chain)
9. [Master](#9-master)
10. [Recepty](#10-recepty)
11. [Chyby a ladění](#11-chyby-a-ladění)
12. [Co konfigurák neumí](#12-co-konfigurák-neumí)
13. [Tahák: užitečné třídy pyo](#13-tahák-užitečné-třídy-pyo)

---

## 1. Rychlý start

```bash
python tools/make_demo_sample.py --check     # 1. ověří konfigurák (nic nevyrenderuje)
python tools/make_demo_sample.py             # 2. config/demo.json -> data/demo.wav
python main.py                               # 3. aplikace hned hraje nové demo
```

Další možnosti:

```bash
python tools/make_demo_sample.py --config config/demo_140bpm.json   # jiný konfigurák
python tools/make_demo_sample.py --out output/pokus.wav             # jiný výstupní soubor
python main.py --sample output/pokus.wav                            # pustit ho v aplikaci
```

Doporučený postup při experimentech: zkopírovat `config/demo.json` například do
`config/pokus.json`, nastavit v něm `"output": "output/pokus.wav"` a zkoušet změny tam.
Původní demo tak zůstane netknuté.

`--check` sestaví všechny stopy, ale nic nepřehraje. Odhalí překlep v názvu třídy či
parametru, chybějící tón nebo neexistující stopu dřív, než se čeká na render.

---

## 2. Jak je skladba poskládaná

```json
{
  "output": "data/demo.wav",
  "sample_rate": 44100,
  "bpm": 120,
  "beats_per_bar": 4,
  "steps_per_beat": 4,
  "sections": [ ... ],
  "tracks":   { ... },
  "master":   { ... }
}
```

Cesta signálu jedné stopy a celého mixu:

```
pattern ──► @trig (údery) ──► @accent (síla úderu)
notes   ──► @note (tón pro aktuální úder)
                │
source (objekt pyo) × síla úderu ──► chain[0] ──► chain[1] ──► … ──► × volume
                                                                        │
                    sections: stopa zní jen v částech, kde je v "play"  ▼
všechny stopy ──► součet ──► master.chain ──► × fade (in/out) ──► × master.volume ──► WAV
```

- **`sections`** určují, *kdy* která stopa hraje, a tím i délku skladby.
- **`tracks`** určují, *co* a *v jakém rytmu* hraje.
- **`master`** zpracuje výsledný mix (typicky kompresor) a nastaví celkovou hlasitost.

Výchozí demo je složené tak, aby předvedlo reakce aplikace:

| Část | Takty (120 BPM) | Hraje | Co to v aplikaci předvede |
|---|---|---|---|
| `intro` | 4 (0–8 s) | kick, bass, pad | údery (záblesky), basy (tvar, nádech) |
| `calm` | 2 (8–12 s) | pad | klidná pasáž: obraz ztmavne a zpomalí |
| `build-up` | 6 (12–24 s) | kick, bass, pad, hihat | gradace a výšky (detail, tok barev) |

Když demo měníš, je dobré zachovat aspoň jednu tichou a jednu plnou část. Jinak nebude
vidět, jak obraz reaguje na dynamiku.

---

## 3. Hlavička: tempo a čas

| Klíč | Povinný | Výchozí | Význam |
|---|---|---|---|
| `output` | ne | `data/demo.wav` | kam uložit WAV (relativně ke kořeni projektu); přepíše ho `--out` |
| `sample_rate` | ne | 44100 | vzorkovací frekvence [Hz] |
| `bpm` | **ano** | – | tempo [dob za minutu] |
| `beats_per_bar` | ne | 4 | dob v taktu |
| `steps_per_beat` | ne | 4 | kroků patternu na dobu (4 = šestnáctinové noty) |

Z toho se počítá:

```
doba  = 60 / bpm                    při 120 BPM = 0,5 s
krok  = doba / steps_per_beat       při 120 BPM a 4 krocích = 0,125 s
takt  = doba × beats_per_bar        při 120 BPM a 4 dobách = 2 s
délka skladby = součet "bars" všech částí × takt
```

Pattern o 16 znacích tedy při výchozím nastavení pokryje přesně jeden takt.

**Tempo a aplikace:** aplikace tempo dema sama odhaduje a podle něj řídí rychlost
animace. Odhad se opírá hlavně o údery v basech, tedy o kopák. Kopák na každou dobu
(`x...x...x...x...`) dá spolehlivý odhad. Když nějaká výrazná stopa opakuje rytmus
s periodou, která do taktu nepasuje (např. každých 6 kroků), může odhad chytit tuto
periodu místo tempa. Po renderu se tempo ověří tak, že ho aplikace ukáže po načtení dema.

---

## 4. Části skladby (`sections`)

```json
"sections": [
  {"name": "intro",    "bars": 4, "play": ["kick", "bass", "pad"]},
  {"name": "calm",     "bars": 2, "play": ["pad"]},
  {"name": "build-up", "bars": 6, "play": ["kick", "bass", "pad", "hihat"], "fade": "out"}
]
```

| Klíč | Povinný | Význam |
|---|---|---|
| `name` | ne | jméno části, jen pro čitelnost a chybové hlášky |
| `bars` | **ano** | délka v taktech (> 0) |
| `play` | ne | seznam stop, které v části hrají; prázdný nebo chybějící = ticho |
| `fade` | ne | `"in"` = celý mix se během části zesílí z nuly, `"out"` = zeslabí do nuly |

- Části jdou za sebou v pořadí seznamu. Přidat část znamená přidat řádek, přeskládat
  skladbu znamená přeskládat řádky.
- Stopa se zapíná a vypíná s krátkým přechodem 20 ms, takže na hranách částí nelupe.
- Patterny všech stop běží od začátku skladby nepřetržitě. Stopa, která se zapne
  ve 3. taktu, tedy nezačíná znovu od začátku patternu, ale hraje tam, kde by zrovna byla.
  Díky tomu stopy drží spolu v rytmu.
- `fade` působí na celý mix, ne na jednotlivou stopu. Plynulý nástup jedné stopy jde
  udělat přes `volume` (viz [recepty](#10-recepty)).

---

## 5. Stopy (`tracks`)

```json
"bass": {
  "pattern": "x...x...x...x...",
  "notes": ["A1", "A1", "F1", "G1"],
  "source": {"class": "SuperSaw", "freq": "@note", "detune": 0.3, "mul": 0.25},
  "chain": [{"class": "MoogLP", "freq": 600, "res": 0.3}],
  "volume": 1.0
}
```

Jméno stopy (`"bass"`) je libovolné, odkazují se na něj části v `play`. Stopa má jen
těchto pět klíčů. Jiný klíč skript odmítne, aby se překlep neztratil.

| Klíč | Povinný | Význam |
|---|---|---|
| `pattern` | ne | rytmus, opakuje se dokola |
| `notes` | ne | tóny, na každý úder další, dokola |
| `source` | **ano** | zdroj zvuku = objekt pyo |
| `chain` | ne | efekty za zdrojem = seznam objektů pyo |
| `volume` | ne | hlasitost stopy (výchozí 1); číslo nebo objekt pyo |

### `pattern`

Každý znak je jeden krok:

| Znak | Význam | Síla úderu |
|---|---|---|
| `X` | silný úder (přízvuk) | 1,5 |
| `x` | normální úder | 1,0 |
| `o` | slabý úder (ghost note) | 0,4 |
| `.` | pauza | – |

- Délka patternu může být libovolná. 16 znaků je jeden takt, 32 znaků dva takty
  a 12 znaků vytvoří posouvající se polyrytmus.
- Pattern musí mít aspoň jeden úder.
- **Síla úderu se na zdroj použije automaticky** (zdroj se jí vynásobí). Hihat
  `o.x.o.x.o.x.o.xX` tak má sám od sebe dynamiku.
- Stopa **bez patternu** hraje nepřetržitě (pad, drone). Nemá pak signály `@trig`
  ani `@accent`.

### `notes`

- Anglické názvy tónů: `C D E F G A B`, posuvky `#` a `b`, oktáva číslem.
  `A4` = 440 Hz, `C4` je střední C. **České H se píše `B`**, české B se píše `Bb`.
- Místo názvu jde napsat i číslo v Hz (`55`).
- Na každý úder patternu se vezme další tón. Tóny se tedy střídají s údery, ne s takty.
  Pattern se 4 údery a 4 tóny dá jeden tón na úder a celý sled se opakuje každý takt.
- Stopa s `notes`, ale bez patternu, hraje stále první tón.

### Signály sekvenceru

Na tyto hodnoty se v objektech pyo stopy odkazuje řetězcem se zavináčem:

| Signál | Co to je | Potřebuje | Typické použití |
|---|---|---|---|
| `"@trig"` | spoušť: impuls na každý úder patternu | `pattern` | `"input"` u `TrigEnv`, `Iter`, `TrigRand` |
| `"@note"` | aktuální tón z `notes` v Hz | `notes` | `"freq"` zdroje, `"carrier"` u `FM` |
| `"@accent"` | síla aktuálního úderu (0,4 / 1 / 1,5) | `pattern` | jiný parametr podle přízvuku, např. jas filtru |

`@accent` se na hlasitost používá automaticky, takže ho stačí použít jen tam, kde má
přízvuk ovlivnit ještě něco jiného.

---

## 6. Objekty pyo v JSONu

Objekt pyo se zapíše jako slovník s klíčem `"class"` (jméno třídy pyo) a parametry:

```json
{"class": "MoogLP", "freq": 600, "res": 0.3}
```

odpovídá v Pythonu `MoogLP(vstup, freq=600, res=0.3)`.

**Hodnota parametru** může být:

| Zápis | Význam |
|---|---|
| `0.3`, `"text"` | obyčejná hodnota |
| `"A3"` | název tónu se převede na Hz (220) |
| `["A3", "C4", "E4"]` | seznam; u frekvence pyo z každé hodnoty udělá jeden hlas (akord) |
| `[[0, 0], [60, 1], [8191, 0]]` | body tabulky (pro `ExpTable`, `CosTable`, `LinTable`) |
| `{"class": ...}` | **další objekt pyo**, tedy parametr, který se v čase mění |
| `"@trig"`, `"@note"`, `"@accent"` | signál sekvenceru stopy |

Objekty jdou vnořovat libovolně hluboko, stejně jako v Pythonu. Kopák z výchozího dema:

```json
"kick": {
  "pattern": "x...x...x...x...",
  "source": {
    "class": "Sine",
    "freq": {"class": "TrigEnv", "input": "@trig", "dur": 0.08, "mul": 110, "add": 45,
             "table": {"class": "ExpTable", "list": [[0, 1], [8191, 0]], "exp": 6}},
    "mul":  {"class": "TrigEnv", "input": "@trig", "dur": 0.4, "mul": 0.7,
             "table": {"class": "CosTable", "list": [[0, 0], [60, 1], [8191, 0]]}}
  },
  "chain": [{"class": "Disto", "drive": 0.4, "slope": 0.8}]
}
```

je přesně tento kód pyo:

```python
pitch = TrigEnv(trig, table=ExpTable([(0, 1), (8191, 0)], exp=6), dur=0.08, mul=110, add=45)
amp   = TrigEnv(trig, table=CosTable([(0, 0), (60, 1), (8191, 0)]), dur=0.4, mul=0.7)
kick  = Disto(Sine(freq=pitch, mul=amp), drive=0.4, slope=0.8)
```

Na každý úder tedy výška sklouzne ze 155 Hz (45 + 110) na 45 Hz a hlasitost rychle
nabíhá a 0,4 s dozvívá. To je klasický syntetický kopák.

**Jak číst dokumentaci pyo** (<http://ajaxsoundstudio.com/pyodoc/>): názvy parametrů
v JSONu jsou přesně jména argumentů konstruktoru třídy. Každý objekt pyo má navíc `mul`
(násobení, typicky hlasitost) a `add` (přičtení). Díky nim jde z oscilátoru udělat
modulátor v libovolném rozsahu: `Sine` s `mul: 1500, add: 1800` kmitá mezi 300 a 3300.

---

## 7. Obálky: jak zní jeden úder

Údery tvaruje `TrigEnv`. Při každém impulsu `@trig` přehraje tabulku za `dur` sekund
a výsledek vynásobí `mul` a přičte `add`:

```json
{"class": "TrigEnv", "input": "@trig", "dur": 0.4, "mul": 0.7, "table": { ...tabulka... }}
```

Tabulka má 8192 bodů (indexy 0–8191). Seznam `list` zadává body `[index, hodnota]`
a mezi nimi se dopočítá křivka. Index 60 z 8191 tedy znamená 0,7 % délky obálky.

| Tabulka | Křivka mezi body | Typické použití |
|---|---|---|
| `LinTable` | přímky | jednoduché ADSR, ručně tvarované obálky |
| `CosTable` | kosinové (měkké) přechody | hladký náběh i dozvuk |
| `ExpTable` | exponenciální (`exp` = strmost) | perkuse, rychlé dozvuky, sweep výšky |

Tvary, které se hodí:

```json
"list": [[0, 1], [8191, 0]]                        okamžitý úder a dozvuk (perkuse)
"list": [[0, 0], [60, 1], [8191, 0]]               velmi krátký náběh (bez lupnutí) a dozvuk
"list": [[0, 0], [200, 1], [4000, 0.6], [8191, 0]] ADSR: náběh, pokles, výdrž, uvolnění
"list": [[0, 0], [8191, 1]]                        nájezd (swell)
```

- `dur` = délka celé obálky [s]. Když je delší než mezera mezi údery, další úder obálku
  začne znovu.
- Na hlasitost (`"mul"` zdroje) se dává tabulka, která končí nulou, jinak tón zůstane znít.
- Na výšku (`"freq"`) obálka udělá sweep: `mul` je rozsah sweepu, `add` je spodní frekvence.

---

## 8. Efekty (`chain`)

```json
"chain": [
  {"class": "ButBP", "freq": 1500, "q": 2},
  {"class": "Freeverb", "size": 0.6, "bal": 0.25}
]
```

- **Pořadí v seznamu je pořadí zapojení.** Zdroj jde do prvního bloku, ten do druhého
  a tak dál.
- Každý efekt dostane výstup předchozího bloku jako první argument (`input`), takže
  `input` se v JSONu nepíše.
- **Mokrý a suchý signál:** reverby a `Chorus` mají `bal` (0 = jen původní signál,
  1 = jen efekt). Efekty bez `bal` (např. `Delay`, `Harmonizer`) vrací jen efekt.
  K nim se připíše `"dry": 1`, který přimíchá původní signál (`"dry": 0.5` ho přimíchá
  napůl hlasitě).
- Parametr efektu jde rozpohybovat objektem pyo. Například filtr, který „dýchá“:

  ```json
  {"class": "MoogLP", "res": 0.2, "freq": {"class": "Sine", "freq": 0.08, "mul": 1500, "add": 1800}}
  ```

- `Delay` má výchozí maximální zpoždění 1 s. Delší zpoždění potřebuje i `"maxdelay"`.

---

## 9. Master

```json
"master": {
  "chain": [{"class": "Compress", "thresh": -12, "ratio": 3}],
  "volume": 0.9
}
```

`chain` funguje stejně jako u stopy, jen zpracovává součet všech stop. Signály
sekvenceru (`@trig`, …) tu nejsou. `volume` je výsledná hlasitost.

Kompresor drží špičky pod kontrolou. Když po přidání stop výsledek zkresluje,
stačí snížit `volume` stop nebo masteru.

---

## 10. Recepty

Všechny ukázky níže jsou ověřené přes `--check` i renderem.

### Změnit tempo

```json
"bpm": 100
```

Změní se rytmus i délka skladby (takty zůstanou stejné). Délky obálek (`dur`) jsou
v sekundách, takže při velké změně tempa je možná budeš chtít upravit.

### Přidat snare na 2 a 4

Nová stopa v `tracks`:

```json
"snare": {
  "pattern": "....x.......x...",
  "source": {
    "class": "Noise",
    "mul": {"class": "TrigEnv", "input": "@trig", "dur": 0.12, "mul": 0.4,
            "table": {"class": "ExpTable", "list": [[0, 1], [8191, 0]], "exp": 5}}
  },
  "chain": [{"class": "ButBP", "freq": 1800, "q": 1.5}]
}
```

Potom ji připsat do `play` částí, kde má hrát, např. `"play": ["kick", "bass", "pad", "hihat", "snare"]`.
Stopa, která není v žádné části, se sestaví, ale není slyšet.

### Melodie o oktávu výš než basa

`Sig` převede `@note` na signál, se kterým jde dál počítat (`mul: 2` = o oktávu výš):

```json
"octave": {
  "pattern": "x...x...x...x...",
  "notes": ["A1", "A1", "F1", "G1"],
  "source": {
    "class": "Sine",
    "freq": {"class": "Sig", "value": "@note", "mul": 2},
    "mul": {"class": "TrigEnv", "input": "@trig", "dur": 0.3, "mul": 0.2,
            "table": {"class": "LinTable", "list": [[0, 0], [200, 1], [4000, 0.6], [8191, 0]]}}
  }
}
```

### Lead s harmonizérem a pomalým nástupem a ústupem hlasitosti

```json
"lead": {
  "pattern": "x.x.x.x.",
  "notes": ["A4", "C5", "E5", "G5"],
  "source": {"class": "SuperSaw", "freq": "@note", "detune": 0.2, "mul": 0.05},
  "chain": [
    {"class": "WGVerb", "feedback": 0.7, "bal": 0.3},
    {"class": "Harmonizer", "transpo": 7, "dry": 1}
  ],
  "volume": {"class": "Sine", "freq": 0.25, "mul": 0.5, "add": 0.5}
}
```

- `Harmonizer` s `transpo: 7` přidá kvintu (7 půltónů) a `"dry": 1` nechá zaznít i původní tón.
- `volume` jako `Sine` s 0,25 Hz: hlasitost se vlní mezi 0 a 1 jednou za 4 s.
- Pattern o 8 krocích se opakuje dvakrát za takt.

### Přidat závěr, který se ztratí do ticha

Na konec `sections`:

```json
{"name": "outro", "bars": 2, "play": ["pad", "snare"], "fade": "out"}
```

### Přízvuky v hihatu

```json
"pattern": "o.x.o.x.o.x.o.xX"
```

Slabé `o` na lichých osminách, normální `x` na sudých a silný `X` na posledním kroku.

### Jiný akord padu

```json
"source": {"class": "SuperSaw", "freq": ["D3", "F3", "A3", "C4"], "detune": 0.5, "mul": 0.06}
```

Víc hlasů je hlasitějších, proto se s přidáním tónu hodí trochu snížit `mul`.

---

## 11. Chyby a ladění

Skript hlásí chyby s cestou k místu v konfiguráku:

| Hláška | Příčina | Oprava |
|---|---|---|
| `stopa 'pad'.chain[0]: pyo nemá třídu 'MoogLp'` | překlep v názvu třídy (záleží na velikosti písmen) | `MoogLP` |
| `stopa 'bass'.chain[0]: MoogLP: … unexpected keyword argument 'frekvence'` | neexistující parametr | jména parametrů z dokumentace pyo (`freq`) |
| `stopa 'pad'.source.freq: @note tu není (…)` | `@note` bez `notes` (nebo `@trig` bez `pattern`) | doplnit `notes` / `pattern` |
| `neznámý tón 'H2'` | české H | `B2` |
| `část 1 (calm): stopa 'kik' neexistuje` | překlep ve jménu stopy v `play` | jméno přesně jako v `tracks` |
| `stopa 'kick': neznámé klíče ['patern']` | překlep v klíči stopy | `pattern` |
| `pattern 'x-x': povolené znaky jsou X x o .` | nepovolený znak | jen `X x o .` |
| `Expecting ',' delimiter: line 12 …` | chyba syntaxe JSON | chybějící čárka, nebo čárka navíc za posledním prvkem |

Tipy:

- **JSON nemá komentáře.** Poznámky jdou do jména části (`"name"`) nebo do vedlejšího souboru.
- **Ticho po renderu:** stopa není v `play` žádné části, obálka končí nulou příliš brzy
  (krátké `dur`), nebo má `volume` / `mul` nulu.
- **Zkreslení:** příliš mnoho hlasů nebo velké `mul`. Pomůže snížit `volume` stop
  nebo `master.volume`.
- **Lupání na začátku úderu:** obálka hlasitosti začíná hned na 1 u tónového zdroje.
  Pomůže krátký náběh `[[0, 0], [60, 1], …]`. U šumu (hihat) to nevadí.
- Vlastní varianty je dobré renderovat přes `--out` do `output/`, ať se omylem
  nepřepíše `data/demo.wav`.

---

## 12. Co konfigurák neumí

Bez zásahu do kódu jde libovolné zapojení **v řadě** (zdroj → efekty) s libovolně
vnořenými objekty pyo a libovolné množství stop a částí. Změnu kódu by vyžadovalo jen:

- **propojení mezi stopami**, např. sidechain (basa ztlumená kopákem) nebo společný
  reverb pro víc stop. Každá stopa je samostatný řetězec;
- **střídání akordů** (`notes` jsou jednotlivé tóny; akord je jen pevný seznam ve `freq`;
  víc tónů naráz jde udělat více stopami);
- **přehrávání nahraných zvuků** (samplů ze souborů);
- **zápis do stereo nebo více kanálů**: výstup je mono, protože tak demo analyzuje aplikace.

---

## 13. Tahák: užitečné třídy pyo

Výchozí hodnoty parametrů jsou v závorce. U každé třídy jde navíc použít `mul` a `add`.

**Zdroje zvuku**

| Třída | Parametry | Zvuk |
|---|---|---|
| `Sine` | `freq` (1000), `phase` | čistý sinus: kopák, sub-basa |
| `SineLoop` | `freq`, `feedback` (0) | sinus se zpětnou vazbou: s `feedback` drsnější |
| `SuperSaw` | `freq` (100), `detune` (0,5), `bal` (0,7) | rozladěné pily: pady, leady, basy |
| `LFO` | `freq` (100), `sharp` (0,5), `type` (0) | pila / čtverec / trojúhelník (`type` 0–7) |
| `RCOsc` | `freq`, `sharp` (0,25) | „analogový“ oscilátor |
| `Blit` | `freq`, `harms` (40) | pásmově omezené impulsy, nosové barvy |
| `FM` | `carrier` (100), `ratio` (0,5), `index` (5) | FM syntéza: zvony, kovové zvuky |
| `Noise` / `PinkNoise` | – | bílý / růžový šum: hihat, snare, clap |

**Obálky a modulace**

| Třída | Parametry | K čemu |
|---|---|---|
| `TrigEnv` | `input` (`"@trig"`), `table`, `dur` (1) | obálka na každý úder |
| `LinTable`, `CosTable`, `ExpTable` | `list`, (`exp` u ExpTable) | tvar obálky |
| `Sig` | `value` | hodnota/signál jako objekt (např. `@note` × 2) |
| `Sine` / `LFO` jako parametr | `freq`, `mul`, `add` | pomalý pohyb parametru (vibrato, tremolo, sweep filtru) |

**Filtry a efekty** (vstup se doplní automaticky)

| Třída | Parametry | Efekt |
|---|---|---|
| `MoogLP` | `freq` (1000), `res` (0) | teplá dolní propust s rezonancí |
| `ButLP` / `ButHP` | `freq` (1000) | dolní / horní propust |
| `ButBP` | `freq`, `q` (1) | pásmová propust (snare, clap, telefon) |
| `Biquad` | `freq`, `q`, `type` (0 LP, 1 HP, 2 BP, 3 BS, 4 AP) | univerzální filtr |
| `Disto` | `drive` (0,75), `slope` (0,5) | zkreslení |
| `Freeverb` | `size` (0,5), `damp` (0,5), `bal` (0,5) | dozvuk místnosti/sálu |
| `WGVerb` | `feedback` (0,5), `cutoff` (5000), `bal` (0,5) | hustý dozvuk |
| `Delay` | `delay` (0,25 s), `feedback` (0), `maxdelay` (1) | ozvěna (s `"dry": 1`) |
| `Chorus` | `depth` (1), `feedback` (0,25), `bal` (0,5) | zahuštění, chorus |
| `Phaser` | `freq`, `spread`, `q`, `feedback`, `num` | phaser |
| `Harmonizer` | `transpo` (−7 půltónů), `feedback` | transpozice (s `"dry": 1`) |
| `Compress` | `thresh` (−20 dB), `ratio` (2), `risetime`, `falltime` | kompresor (hlavně v masteru) |

Úplný seznam tříd: <http://ajaxsoundstudio.com/pyodoc/api/classes/index.html>.
Použít jde kterýkoli generátor, efekt i tabulku pyo.
