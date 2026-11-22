---
type: "query"
date: "2026-10-20T16:15:11.435645+00:00"
question: "Sedí 9 odvozených vztahů kolem Visualizer?"
contributor: "graphify"
outcome: "useful"
source_nodes: ["Visualizer", "Lift (d * (energy - 0.5))", "Julia parameter c orbiting the Mandelbrot main cardioid"]
---

# Q: Sedí 9 odvozených vztahů kolem Visualizer?

## Answer

Ano. Visualizer.render() opravdu implementuje lift = d*(energy-0,5), rychlost podle tempa (tempo/120, 2x), zvuk meni rychlosti fazi misto fazi, obeh c po kardioide, vypocet Julie v julia_scale a zvetseni, kalibraci stop na 1/30 s s prepoctem dt. MainFrame.__init__ Visualizer vytvari (INFERRED jen kvuli vnoreni do run_gui) a ovladaci panel do nej zapisuje params (shares_data_with sedi). Novejsi mapovani, ktera graf zatim nema: mid otaci rovinu Julie, rms meni kontrast (gamma), high pridava iterace, basa pulzuje L-system, centroid ridi tok gradientu, vitr u predloh bez vetvi kyva uhlem.

## Outcome

- Signal: useful

## Source Nodes

- Visualizer
- Lift (d * (energy - 0.5))
- Julia parameter c orbiting the Mandelbrot main cardioid