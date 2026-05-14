# 🎸 Raga Accompanist

**Real-time algorithmic guitar accompaniment for Indian classical vocals.**

Listens to a vocalist through the microphone, detects pitch in real time, and plays beat-aligned guitar chords + drum clicks via MIDI — all locked to a user-chosen raga and tala.

---

## ✨ Features

- 🎤 **Live pitch detection** — `sounddevice` + `librosa` YIN algorithm
- 🎼 **4 Carnatic ragas** — Shankarabharanam, Kalyani, Todi, Bhairavi
- 🥁 **Tala engine** — beat-locked chord changes with live BPM control
- 🎸 **MIDI output** — guitar chords on channel 0, percussion on channel 9
- 🪕 **Tanpura drone** — Sa–Pa–Sa sustained background
- 🖥 **Tkinter UI** — beat counter, scrolling pitch graph, live toggles

## 🏗 Architecture

```
Mic → Pitch Detector → Raga Engine → Chord Engine ← Tala Engine → MIDI Output
                                                 ↓
                                            Tkinter UI
```

| Module | Role |
|--------|------|
| `audio_input.py` | Mic capture, YIN pitch detection, median smoothing |
| `raga_engine.py` | Carnatic raga definitions, swara→chord mapping |
| `chord_engine.py` | Beat-locked & free-play chord selection |
| `tala_engine.py` | Clock master — owns every beat, drives chords + drums |
| `audio_output.py` | MIDI chord playback, drum clicks, drone |
| `ui.py` | Tkinter dashboard |
| `main.py` | Wires everything together |

## 🚀 Quick Start

### 1. Prerequisites

- Python 3.10+
- A working microphone
- A MIDI synthesizer to hear output. Options:
  - **macOS**: built-in IAC + GarageBand
  - **Linux**: install `fluidsynth` and a soundfont (`apt install fluidsynth fluid-soundfont-gm`)
  - **Windows**: enable Windows GS Wavetable Synth, or use [LoopMIDI](http://www.tobias-erichsen.de/software/loopmidi.html) + [VirtualMIDISynth](http://coolsoft.altervista.org/virtualmidisynth)

### 2. Install

```bash
git clone https://github.com/<YOUR_USERNAME>/raga-accompanist.git
cd raga-accompanist
python -m venv venv
source venv/bin/activate           # on Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Run

```bash
python main.py
```

### 4. Use

1. Pick a raga (default: Kalyani)
2. Set Sa (your tonic — e.g., C for low voices, A for high)
3. Set BPM and beats (default: 80 BPM, 8 beats = Adi tala)
4. Click **START** and sing!

## 🎛 UI Controls

| Control | Effect |
|---------|--------|
| **Raga** | Choose from the 4 supported ragas |
| **Sa** | Tonic note (C–B) |
| **BPM** | Tempo (40–200, live) |
| **Beats** | Beats per cycle (3–16, live) |
| **Drone** | Toggle tanpura drone |
| **Tala** | Toggle rhythm engine (drums + beat-locked chords) |
| **Noise Gate** | RMS threshold for silence detection |
| **Confidence** | Min pitch detection confidence |
| **Stability** | Pitch deviation smoothing (0.5 fast → 0.95 slow) |
| **Velocity** | Chord loudness (40–120) |

## 🧠 Music Theory Notes

Each raga encodes:
- **Arohanam / Avarohanam** — ascending and descending scales
- **Swaras** — Carnatic note names mapped to semitones (S, R1–R3, G1–G3, M1–M2, P, D1–D3, N1–N3)
- **Vadi / Samvadi** — primary and secondary emphasized notes
- **Chord palette** — 8–10 weighted chords per raga, chosen via best-fit lookup

## 🔮 Future Work

- Gamaka (ornament) detection
- Full Melakarta library (72 ragas)
- Real guitar samples (replace MIDI)
- ML-based chord prediction (LSTM/Transformer on expert recordings)
- Mobile app port
- Online jugalbandi (WebRTC)

## 👥 Authors

- **Kishore Kumar** — CS22B041
- **Hitesh Kandarpa** — BS22B021

## 📜 License

MIT — see [LICENSE](LICENSE).
