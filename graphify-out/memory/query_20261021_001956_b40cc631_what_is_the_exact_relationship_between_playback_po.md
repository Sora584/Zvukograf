---
type: "query"
date: "2026-10-21T00:19:56.253946+00:00"
question: "What is the exact relationship between Playback position read from audio thread (Phasor) and audio_latency config key?"
contributor: "graphify"
outcome: "useful"
source_nodes: ["Playback position read from audio thread (Phasor)", "audio_latency config key (output latency offset)", "Player"]
---

# Q: What is the exact relationship between Playback position read from audio thread (Phasor) and audio_latency config key?

## Answer

Doplnuji se, nejsou v rozporu. Phasor v audio vlakne dava presnou pozici, kterou zvukova karta prave hraje, a tim odstranuje drift systemovych hodin proti hodinam karty (Player.position). audio_latency resi jinou vec: pevne zpozdeni samotneho vystupu (Bluetooth ~0,15-0,25 s), ktere pozice z prehravace nevidi; on_tick bere priznaky z pos - audio_latency (main.py, features_at). AMBIGUOUS hrana vznikla z rozporu v JAK_TO_FUNGUJE.md (sekce 7 a 13 tvrdily, ze se latence nekompenzuje) - opraveno 2026-10-21: latence se vyrovnava rucne klicem audio_latency.

## Outcome

- Signal: useful

## Source Nodes

- Playback position read from audio thread (Phasor)
- audio_latency config key (output latency offset)
- Player