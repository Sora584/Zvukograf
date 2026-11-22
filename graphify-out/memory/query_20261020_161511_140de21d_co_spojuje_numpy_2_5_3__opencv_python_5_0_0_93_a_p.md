---
type: "query"
date: "2026-10-20T16:15:11.496555+00:00"
question: "Co spojuje numpy 2.5.3, opencv-python 5.0.0.93 a pyo 1.0.6 se zbytkem systému?"
contributor: "graphify"
outcome: "useful"
source_nodes: ["numpy 2.5.3", "opencv-python 5.0.0.93", "pyo 1.0.6", "wxPython 4.3.1"]
---

# Q: Co spojuje numpy 2.5.3, opencv-python 5.0.0.93 a pyo 1.0.6 se zbytkem systému?

## Answer

Uzly z requirements.txt (numpy 2.5.3, opencv-python 5.0.0.93, wxPython 4.3.1) jsou izolovane jen proto, ze extrakce je nepropojila s importnimi uzly numpy, cv2, pyo, wx (ty maji stupen 4-7). Jde o tutez knihovnu: numpy = FFT analyza a vypocet fraktalu (audio.py, generators.py); opencv = palety, kresleni car, warpAffine stop, MP4 a PNG (generators.py, visualizer.py, main.py); pyo = dekodovani SndTable a prehravani Phasor+Pointer (audio.py, main.py); wxPython = okno a ovladani (main.py run_gui). Mezera je v grafu, ne v kodu.

## Outcome

- Signal: useful

## Source Nodes

- numpy 2.5.3
- opencv-python 5.0.0.93
- pyo 1.0.6
- wxPython 4.3.1