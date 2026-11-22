# Graph Report - Zvukograf  (2026-11-09)

## Corpus Check
- 6 files · ~65,650 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 353 nodes · 674 edges · 19 communities (12 shown, 7 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 53 edges (avg confidence: 0.89)
- Token cost: 151,072 input · 0 output

## Community Hubs (Navigation)
- Generators and L-system Screenshots
- GUI Main Window
- CLI Entry and Offline Render
- Demo Sample Generator
- Julia Fractal Core and Libraries
- Julia Screenshots and Overlays
- Julia and L-system Scenes
- Guide: Audio Analysis and EQ
- Guide: Julia Set
- Guide: Visual Effects
- Guide: Tools, Tempo and README
- Guide: L-system and Energy
- Player and Playback
- Canvas Mouse Interaction
- Report Structure and Sources
- Guide: Timing and Audio Device
- Guide: Config and CLI
- Report PDF
- README Overview

## God Nodes (most connected - your core abstractions)
1. `MainFrame` - 37 edges
2. `Visualizer` - 20 edges
3. `Zvukograf – jak celá aplikace funguje (průvodce)` - 20 edges
4. `Player` - 15 edges
5. `Visualizer – společný rámec (render, set, resize, turn_by)` - 14 edges
6. `render_offline()` - 13 edges
7. `build_track()` - 13 edges
8. `analyze()` - 12 edges
9. `Zvukograf – závěrečná zpráva (Multimédia)` - 12 edges
10. `LSystemScene` - 11 edges

## Surprising Connections (you probably didn't know these)
- `Feedback Trails (Stopy)` --conceptually_related_to--> `feedback()`  [INFERRED]
  docs/screenshot_julia.png → src/generators.py
- `Audio-Reactive Julia Set Render (inferno palette)` --conceptually_related_to--> `julia()`  [INFERRED]
  docs/screenshot_julia.png → src/generators.py
- `Wind Sway Parameter (Vítr, branch deflection degrees)` --conceptually_related_to--> `turtle()`  [INFERRED]
  docs/screenshot_lsystem.png → src/generators.py
- `Q: Are Visualizer inferred edges (side panel, __init__) correct?` --references--> `MainFrame`  [EXTRACTED]
  graphify-out/memory/query_20261021_001956_33afa003_are_the_2_inferred_relationships_involving_visuali.md → src/gui.py
- `Q: Why does JAK_TO_FUNGUJE.md bridge all communities?` --references--> `Visualizer`  [EXTRACTED]
  graphify-out/memory/query_20261021_001956_d84fa0f5_why_does_jak_to_funguje_md_connect_navrhova_rozhod.md → src/visualizer.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Julia mode frame pipeline: audio features drive fractal, trails, and meters** — src_audio_analyze, src_generators_julia, src_generators_feedback, src_generators_draw_meters, src_visualizer_visualizer [INFERRED 0.75]
- **L-system frame pipeline visible in screenshot** — src_generators_turtle, src_generators_draw_lsystem, src_generators_feedback, docs_screenshot_lsystem_audio_reactive_lsystem_tree [INFERRED 0.85]
- **Tok dat zvuk → snímek** — jak_to_funguje_load_samples, jak_to_funguje_analyze, jak_to_funguje_features_at, jak_to_funguje_apply_eq, jak_to_funguje_visualizer, jak_to_funguje_feedback [EXTRACTED 1.00]
- **Optimalizace výpočtu Juliovy množiny** — jak_to_funguje_symmetry_optimization, jak_to_funguje_process_pool, jak_to_funguje_attractor_early_exit, jak_to_funguje_adaptive_quality [EXTRACTED 1.00]
- **Vykreslení L-systému (přepis, želva, vítr, kreslení)** — jak_to_funguje_expand, jak_to_funguje_turtle, jak_to_funguje_wave, jak_to_funguje_draw_lsystem [INFERRED 0.85]

## Communities (19 total, 7 thin omitted)

### Community 0 - "Generators and L-system Screenshots"
Cohesion: 0.07
Nodes (21): L-system Mode Screenshot, Audio-reactive L-system Bush (Keř preset, inferno palette, feedback trails), Audio Feature Meters Overlay (rms, bass, mid, high, cent, onset), Q: Proč JAK_TO_FUNGUJE spojuje Design Concepts se všemi komunitami?, brighten(), _demo(), draw_lsystem(), draw_meters() (+13 more)

### Community 1 - "GUI Main Window"
Cohesion: 0.07
Nodes (3): default_output_id(), MainFrame, stamp()

### Community 2 - "CLI Entry and Offline Render"
Cohesion: 0.07
Nodes (19): Q: What connects wxPython, module self-checks and per-frame STFT to the system?, Q: Relationship between Phasor playback position and audio_latency config key?, Q: Why does JAK_TO_FUNGUJE.md bridge all communities?, load_config(), main(), render_offline(), resolve(), analyze() (+11 more)

### Community 3 - "Demo Sample Generator"
Cohesion: 0.15
Nodes (18): Q: Vztah Demo sample a make_demo_sample.py (corrected: generates), build_track(), ConfigError, each(), effect(), envelope(), hits(), keep() (+10 more)

### Community 4 - "Julia Fractal Core and Libraries"
Cohesion: 0.15
Nodes (14): Q: Co spojuje numpy, opencv-python a pyo se zbytkem systému?, numpy 2.5.3, opencv-python 5.0.0.93, pyo 1.0.6, wxPython 4.3.1, attractor(), color(), cycle() (+6 more)

### Community 5 - "Julia Screenshots and Overlays"
Cohesion: 0.10
Nodes (11): Screenshot: Julia Set Mode, Audio Feature Meters Overlay (rms, bass, mid, high, cent, onset), Czech Control Side Panel, Feedback Trails (Stopy), Audio-Reactive Julia Set Render (inferno palette), PNG Export and Video Recording, Czech Control Sidebar (wx), Wind Sway Parameter (Vítr, branch deflection degrees) (+3 more)

### Community 6 - "Julia and L-system Scenes"
Cohesion: 0.11
Nodes (4): Q: Should visualization design decisions be split into focused modules?, JuliaScene, LSystemScene, Smoother

### Community 7 - "Guide: Audio Analysis and EQ"
Cohesion: 0.15
Nodes (8): 2.1 Analýza zvuku, 2.2 Ekvalizér – operace nad zvukovým signálem, Zvukové příznaky (rms, bass, mid, high, centroid, onset, energy), Zvukograf – jak celá aplikace funguje (průvodce), numpy, pyo, wxPython, Zvukograf (aplikace)

### Community 8 - "Guide: Julia Set"
Cohesion: 0.18
Nodes (3): Animace Juliových množin s pohyblivým c (inspirace), 2.3 Juliova množina, Přitahující pevný bod z*

### Community 10 - "Guide: Tools, Tempo and README"
Cohesion: 0.20
Nodes (6): Autokorelace, tools/calibrate_julia.py – měření JULIA_R, config/demo.json – formát demo skladby (sections, tracks, chain, lfo), Ovládání (mezerník, 1/2, S, R, H, myš, časová stopa), README – Zvukograf, requirements.txt (numpy, opencv-python, pyo, wxPython)

### Community 14 - "Report Structure and Sources"
Cohesion: 0.28
Nodes (6): The Algorithmic Beauty of Plants (Prusinkiewicz, Lindenmayer, 1990), Obr. 1 – Schéma aplikace (zvuk → analýza → Visualizer → scény → výstup), 2.4 L-systémy (paralelní přepisovací gramatika + želva), Zvukograf – závěrečná zpráva (Multimédia), 3. Popis řešení (moduly src/), Q: Které tvrzení v dokumentaci už neodpovídá kódu? (zprava.pdf zastaralá)

### Community 16 - "Guide: Config and CLI"
Cohesion: 0.29
Nodes (4): config/default.json – konfigurace a definice L-systémů, Definice L-systému (axiom, rules, angle, depth, max_depth), main.py – rozcestník (load_config, resolve, render_offline, main), Spuštění z příkazové řádky (--sample, --render, --config, --mode, --preset)

## Knowledge Gaps
- **13 isolated node(s):** `wxPython 4.3.1`, `Zvukograf (audio-driven procedural graphics app)`, `Q: Vztah Demo sample a make_demo_sample.py (corrected: generates)`, `Q: What connects wxPython, module self-checks and per-frame STFT to the system?`, `Závěrečná zpráva (PDF render, 5 pages)` (+8 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 123 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **7 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `MainFrame` connect `GUI Main Window` to `Generators and L-system Screenshots`, `Player and Playback`, `Julia Screenshots and Overlays`?**
  _High betweenness centrality (0.141) - this node is a cross-community bridge._
- **Are the 2 inferred relationships involving `MainFrame` (e.g. with `Player` and `Visualizer`) actually correct?**
  _`MainFrame` has 2 INFERRED edges - model-reasoned connections that need verification._
- **What connects `wxPython 4.3.1`, `Zvukograf (audio-driven procedural graphics app)`, `Q: Vztah Demo sample a make_demo_sample.py (corrected: generates)` to the rest of the system?**
  _13 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Generators and L-system Screenshots` be split into smaller, more focused modules?**
  _Cohesion score 0.07294117647058823 - nodes in this community are weakly interconnected._
- **Why does `Visualizer` connect `Julia Screenshots and Overlays` to `Generators and L-system Screenshots`, `GUI Main Window`, `CLI Entry and Offline Render`, `Julia and L-system Scenes`?**
  _High betweenness centrality (0.095) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `Visualizer` (e.g. with `Czech Control Side Panel` and `render_offline()`) actually correct?**
  _`Visualizer` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Should `GUI Main Window` be split into smaller, more focused modules?**
  _Cohesion score 0.0726950354609929 - nodes in this community are weakly interconnected._