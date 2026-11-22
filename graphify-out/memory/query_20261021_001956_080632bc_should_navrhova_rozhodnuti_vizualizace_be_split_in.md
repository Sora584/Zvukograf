---
type: "query"
date: "2026-10-21T00:19:56.494878+00:00"
question: "Should Navrhova rozhodnuti vizualizace be split into smaller, more focused modules?"
contributor: "graphify"
outcome: "useful"
source_nodes: ["Visualizer", "Julia c orbiting the Mandelbrot main cardioid", "Dynamics influence d"]
---

# Q: Should Navrhova rozhodnuti vizualizace be split into smaller, more focused modules?

## Answer

Komunita sama ma nizkou kohezi (0,07), protoze jde o koncepty z dokumentace, ktere visi na dokumentu, ne na sobe. V kodu ale odpovida jedine metode Visualizer.render (~115 radku, if julia / else lsystem) a tam rozdeleni smysl ma: JuliaScene a LSystemScene se spolecnym rozhranim, Visualizer jen energie, zablesk a stopy. Soucasne by to odstranilo sdileny klic smooth['shape_bass'] s ruznym nabehem (0,05 s vs 0,02 s). Viz Zvukograf_oponentura.md bod 2.2.

## Outcome

- Signal: useful

## Source Nodes

- Visualizer
- Julia c orbiting the Mandelbrot main cardioid
- Dynamics influence d