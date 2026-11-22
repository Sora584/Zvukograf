---
type: "query"
date: "2026-10-20T16:15:11.251165+00:00"
question: "Jaký přesně je vztah mezi Demo sample (24 s, 120 BPM…) a make_demo_sample.py?"
contributor: "graphify"
outcome: "corrected"
correction: "make_demo_sample.py generates data/demo.wav (EXTRACTED), ne AMBIGUOUS references"
source_nodes: ["make_demo_sample.py", "Demo sample (24 s, 120 BPM, kick/hi-hat/bass/SuperSaw pad)", "Demo sample data/demo.wav (24 s, 120 BPM, synthesized)"]
---

# Q: Jaký přesně je vztah mezi Demo sample (24 s, 120 BPM…) a make_demo_sample.py?

## Answer

make_demo_sample.py demo sample PRIMO GENERUJE: offline pyo server syntetizuje 24 s / 120 BPM (kopak, hi-hat, basa SuperSaw, pad Am, kompresor) a zapise data/demo.wav (WAV 24 bit). Struktura 0-8 s beat, 8-12 s jen pad (klidna pasaz), 12-24 s vse + hi-hat. Hrana AMBIGUOUS references ze zpravy (zprava.pdf) je nedostatecna; spravne je make_demo_sample.py --generates--> Demo sample, EXTRACTED (docstring skriptu i JAK_TO_FUNGUJE kap. 11 to rikaji explicitne).

## Outcome

- Signal: corrected
- Correction: make_demo_sample.py generates data/demo.wav (EXTRACTED), ne AMBIGUOUS references

## Source Nodes

- make_demo_sample.py
- Demo sample (24 s, 120 BPM, kick/hi-hat/bass/SuperSaw pad)
- Demo sample data/demo.wav (24 s, 120 BPM, synthesized)