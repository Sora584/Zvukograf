---
type: "query"
date: "2026-10-21T00:19:56.435144+00:00"
question: "What connects wxPython 4.3.1, Built-in module self-checks, Per-frame STFT to the rest of the system?"
contributor: "graphify"
outcome: "useful"
source_nodes: ["wxPython 4.3.1", "Built-in module self-checks", "Per-frame STFT (Hann 2048, hop sr/fps, blocks of 1024)", "analyze()", "run_gui()"]
---

# Q: What connects wxPython 4.3.1, Built-in module self-checks, Per-frame STFT to the rest of the system?

## Answer

Jsou to uzly jen z dokumentace, kodove hrany jim chybi z technickych duvodu, ne kvuli mezere v navrhu. wxPython se importuje az uvnitr run_gui() (import wx ve funkci), takze AST nevidi importni hranu. Self-checky jsou funkce _demo() v audio.py a generators.py (spousteji se python audio.py / generators.py). Per-frame STFT je telo analyze() (Hann 2048, krok sr/fps, bloky po 1024 snimcich). Vazby: wxPython -> run_gui, self-checks -> _demo, STFT -> analyze.

## Outcome

- Signal: useful

## Source Nodes

- wxPython 4.3.1
- Built-in module self-checks
- Per-frame STFT (Hann 2048, hop sr/fps, blocks of 1024)
- analyze()
- run_gui()