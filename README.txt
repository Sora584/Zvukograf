ZVUKOGRAF – procedurální grafika řízená zvukovým samplem
==========================================================
Autoři: ‹Jméno Příjmení›, ‹Jméno Příjmení›

Aplikace generuje animovanou grafiku (fraktál Juliovy množiny a L-systémy)
v reálném čase podle analýzy zvukového samplu a podle nastavení uživatele.
Zvuk se zároveň přehrává (pyo) přes vlastní trojpásmový ekvalizér, obraz se vykresluje
přes OpenCV/numpy do okna wxPython.

Obsah balíčku
-------------
README.txt                 tento soubor
requirements.txt           použité knihovny (stejné verze jako ve venv ze cvičení)
main.py                    vstupní bod: GUI aplikace / offline render do MP4
src/audio.py               načtení zvuku (pyo), analýza příznaků (numpy FFT), tempo, ekvalizér, přehrávač
src/fractal.py             iterace a obarvení Juliovy množiny (numpy, běží ve 4 procesech)
src/generators.py          generátory: Juliova množina, L-systém (přepis + želví grafika), stopy, jas
src/visualizer.py          mapování zvukových příznaků a parametrů uživatele na scény (Julia, L-systém)
src/gui.py                 okno wxPython (ovládání, myš, vlákno vykreslování)
config/default.json        konfigurace: rozlišení, fps, výchozí parametry, definice L-systémů
config/demo.json           popis demo skladby přímo objekty pyo (tempo, části, nástroje, efekty) – bez zásahu do kódu
config/demo_140bpm.json    ukázková varianta dema (všechny možnosti formátu)
JAK_TO_FUNGUJE.md          podrobný výklad celé aplikace (jak a proč funguje)
DEMO_NAVOD.md              podrobný návod k úpravě demo skladby (recepty, chyby, tahák pyo)
LOGIKA.md                  přesná logika všech částí aplikace (vzorce, konstanty, kroky)
data/demo.wav              vlastní demo sample (24 s, 120 BPM), vytvořený skriptem níže
tools/make_demo_sample.py  syntéza demo samplu v pyo (offline server) podle config/demo.json
docs/zprava.pdf            závěrečná zpráva (záměr, návrh, řešení, návod, parametry)
docs/zprava.html           zdroj zprávy (PDF z něj: Chrome → Tisk → Uložit jako PDF)
docs/screenshot_*.png      snímky běžící aplikace (oba generátory)
docs/nahled_*.mp4          videonáhledy vyrenderované aplikací (bez zvukové stopy)

Spuštění
--------
Python 3.13 + knihovny numpy, opencv-python, pyo, wxPython (viz requirements.txt).

    python -m venv venv
    source venv/bin/activate          (Windows: venv\Scripts\activate)
    pip install -r requirements.txt
    python main.py                    GUI s demo samplem
    python main.py --sample cesta/k/souboru.mp3
    python main.py --render out.mp4 --seconds 20 --mode lsystem --preset "Keř"   (bez GUI)
    python main.py --config jina_konfigurace.json   (jiná konfigurace než config/default.json)

Úprava demo samplu (jen v config/demo.json, podrobný návod v DEMO_NAVOD.md):
    python tools/make_demo_sample.py --check          ověřit konfigurák (nic nevyrenderuje)
    python tools/make_demo_sample.py                  přegenerovat data/demo.wav
    python tools/make_demo_sample.py --config config/demo_140bpm.json   ukázková varianta do output/
    python main.py --sample output/demo_140bpm.wav    pustit variantu v aplikaci

Ovládání (podrobně v docs/zprava.pdf)
------------------------------------
Mezerník  přehrát / pauza          1 / 2   Juliova množina / L-systém
S         uložit PNG do output/    R       spustit / zastavit nahrávání MP4 do output/
H         schovat / zobrazit panel nastavení (také tlačítko ▶/◀ u okraje panelu)
Myš       kolečko nad obrazem = zoom, tažení = otáčení obrazu
Časová stopa pod obrazem ukazuje pozici ve skladbě; kliknutím nebo tažením se přetáčí.
Zvuk na macOS sám přejde na nově zvolený výstup systému (sluchátka, Bluetooth, AirPlay).
Obraz se renderuje ve velikosti volné plochy okna (offline render a výchozí velikost: width/height z konfigurace).
Zaškrtávátko „Podle tempa skladby“ (výchozí zapnuto) nastaví rychlost animace podle odhadnutého tempa
(120 BPM = rychlost 1; tempo se zobrazuje i ve stavovém řádku, rychlé skladby jako psytrance
nebo uptempo se odhadnou správně ~170–200 BPM). Volba „2× tempo“ rychlost podle tempa
zdvojnásobí pro výjimečný omyl odhadu.
Posuvník „Vliv dynamiky skladby“ určuje, jak moc gradace a tiché pasáže mění rychlost,
jas, stopy, tloušťku čar a sílu záblesku při úderu (0 = vypnuto). Energie se měří
vůči typické hlasitosti skladby, takže skladba bez gradací zůstává klidná a naplno se rozjede
jen ta, která opravdu graduje.
Pravý panel: tlačítka „Načíst zvuk…“ (wav, mp3, aif, flac, ogg) a Přehrát; výběr generátoru,
palety a předlohy L-systému; posuvníky citlivost na zvuk, vliv dynamiky, rychlost, zoom, stopy,
iterace, max. hloubka rekurze, vítr; ekvalizér Basy / Středy / Výšky (vyp., −23 až +12 dB, mění zvuk
i obraz) a tlačítko „Rovně“; hlasitost a zpoždění obrazu za zvukem; zaškrtávátko „Ukazatele
zvukových příznaků“ (překryv s hodnotami rms, bass, mid, high, cent, onse, ener);
tlačítka Uložit PNG, Nahrávat a „↺ Výchozí nastavení“ (vrátí parametry na hodnoty z konfigurace).
Hloubku rekurze L-systému řídí energie skladby: posuvník „Max. hloubka rekurze“ je strop,
v gradaci se kreslí plná hloubka, v tichých pasážích až o 4 úrovně méně (přechod se prolne).
Vlastní L-systémy lze přidat do config/default.json (axiom, rules, angle, depth, max_depth).
Obraz s Bluetooth sluchátky předbíhá zvuk (zvuk zní o 0,15–0,25 s později) – vyrovná se to
posuvníkem „Zpoždění obrazu za zvukem“ (např. 200 ms; s kabelem nech 0).
Samokontroly modulů: ve složce src spustit python fractal.py, generators.py, audio.py,
visualizer.py (každý skončí „... OK“).
