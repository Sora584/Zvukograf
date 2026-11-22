---
type: "query"
date: "2026-10-20T16:15:11.313069+00:00"
question: "Proč Zvukograf – jak celá aplikace funguje spojuje Design Concepts se všemi ostatními komunitami?"
contributor: "graphify"
outcome: "useful"
source_nodes: ["Zvukograf – jak celá aplikace funguje"]
---

# Q: Proč Zvukograf – jak celá aplikace funguje spojuje Design Concepts se všemi ostatními komunitami?

## Answer

JAK_TO_FUNGUJE.md je pruvodce celou aplikaci: kazda kapitola popisuje jinou vrstvu (audio.py, generators.py, visualizer.py, main.py, config, demo, testy) a dokumentovy uzel ma references hranu na kod kazde z nich. Vysoka betweenness (0,445) je proto ocekavana vlastnost souhrnneho dokumentu, ne problem architektury. Nizka soudrznost komunity Design Concepts (0,085) ma stejnou pricinu: koncepty z dokumentu se napojuji implements hranami na kod v jinych komunitach, ne na sebe navzajem. Rozdelovat ji neni treba.

## Outcome

- Signal: useful

## Source Nodes

- Zvukograf – jak celá aplikace funguje