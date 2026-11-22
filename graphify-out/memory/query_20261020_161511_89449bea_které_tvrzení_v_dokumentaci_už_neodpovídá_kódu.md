---
type: "query"
date: "2026-10-20T16:15:11.559319+00:00"
question: "Které tvrzení v dokumentaci už neodpovídá kódu?"
contributor: "graphify"
outcome: "useful"
source_nodes: ["Clock-based playback position", "Adaptive frame scheduling (stable 30 fps)", "Energy feature / song dynamics influence", "Sound-to-image mapping table (§2.4)"]
---

# Q: Které tvrzení v dokumentaci už neodpovídá kódu?

## Answer

JAK_TO_FUNGUJE.md byl aktualizovan podle kodu (pozice z audio vlakna, load_samples vraci tabulku, analyza po blocich, energie 0,7 s tam i zpet, nova mapovani mid/rms/high/bass/centroid, vitr bez vetvi, testy). Zastarala zustava docs/zprava.pdf: uvadi planovani snimku na stabilnich 30 fps (kod: 60 fps, absolutni termin), energii vyhlazenou ~2 s roztazenou mezi 5. a 95. percentil (kod: 0,7 s tam i zpet, median = 0,5, rozsah min. 20 dB), pozici prehravani podle vlastnich hodin se SfPlayer (kod: Phasor+Pointer, pozice z audio vlakna) a mapovaci tabulku bez novych vazeb. README.txt vynechava ukazatel ener.

## Outcome

- Signal: useful

## Source Nodes

- Clock-based playback position
- Adaptive frame scheduling (stable 30 fps)
- Energy feature / song dynamics influence
- Sound-to-image mapping table (§2.4)