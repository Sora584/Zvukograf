---
type: "query"
date: "2026-10-21T00:19:56.615094+00:00"
question: "Are the 2 inferred relationships involving Visualizer (e.g. with Czech Control Side Panel and __init__()) actually correct?"
contributor: "graphify"
outcome: "useful"
source_nodes: ["Visualizer", "Czech Control Side Panel", "__init__()"]
---

# Q: Are the 2 inferred relationships involving Visualizer (e.g. with Czech Control Side Panel and __init__()) actually correct?

## Answer

Ano, obe. Posuvniky a volby bocniho panelu zapisuji primo do Visualizer.params pres vis.set(...) (sdilena data). MainFrame.__init__() vytvari Visualizer(cfg) jako self.vis a pri zmene velikosti platna vola vis.resize(). Hrany jsou spravne, jen by mohly byt EXTRACTED misto INFERRED.

## Outcome

- Signal: useful

## Source Nodes

- Visualizer
- Czech Control Side Panel
- __init__()