"""
main.py
=======
Wires all engines together.

Data flow (refactored):
  Mic → AudioInputThread → PitchSmoother → ChordEngine.set_semitone()
                                                        ↓
                                        TalaEngine (on each beat)
                                          → ChordEngine.get_chord_now()
                                          → AudioOutput.play_chord()
                                          → UI.on_beat()

Tala off mode:
  ChordEngine.update() is called directly from audio thread → AudioOutput
"""

from ui import AppUI
from audio_input import AudioInputThread, PitchSmoother
from raga_engine import get_raga, midi_to_relative_semitone
from chord_engine import ChordEngine
from audio_output import AudioOutput
from tala_engine import TalaEngine

# --------------------------------------------------
# Global session state
# --------------------------------------------------
_session = {
    "audio_in":    None,
    "audio_out":   None,
    "chord_engine": None,
    "tala_engine": None,
    "sa_midi":     60,
    "raga":        None,
}


# --------------------------------------------------
def start_system(config: dict, ui: "AppUI"):
    global _session

    if _session["audio_in"] is not None:
        print("[main] Already running — stop first.")
        return

    sa_midi = config["sa_midi"]
    raga    = get_raga(config["raga"])

    if not raga:
        print(f"[main] Unknown raga: {config['raga']}")
        return

    print(f"\n🎵  Raga  : {raga.name}")
    print(f"🎯  Sa    : MIDI {sa_midi}")
    print(f"🥁  BPM   : {config['bpm']}  |  Beats: {config['beats']}")
    print("-" * 40)

    # Persist
    _session["sa_midi"] = sa_midi
    _session["raga"]    = raga

    ui.root.after(0, ui.set_raga, raga)

    # ── Engines ────────────────────────────────────────────────────────
    smoother     = PitchSmoother(window=4)
    chord_engine = ChordEngine(raga)
    audio_out    = AudioOutput()

    _session["chord_engine"] = chord_engine
    _session["audio_out"]    = audio_out

    # ── Drone ──────────────────────────────────────────────────────────
    if config["drone"]:
        audio_out.start_drone(sa_midi)

    # ── Tala engine ────────────────────────────────────────────────────
    tala = None
    if config["tala"]:
        def get_chord_for_beat():
            ce = _session["chord_engine"]
            if ce is None:
                return None
            event = ce.get_chord_now()
            if event is None:
                return None
            # Velocity from UI, modulated by recent RMS
            base_vel = ui.velocity_var.get()
            vel = max(40, min(120, base_vel))
            return (event.chord_obj, vel)

        def on_beat(beat_index: int):
            # Schedule UI beat update on Tk main thread
            live_beats = _session["tala_engine"]._beats if _session["tala_engine"] else config["beats"]
            ui.root.after(0, ui.update_beat, beat_index, live_beats)

        tala = TalaEngine(
            bpm=config["bpm"],
            beats=config["beats"],
            on_beat=on_beat,
            get_chord=get_chord_for_beat,
            audio_out=audio_out,
            sa_midi=sa_midi,
        )
        tala.start()

    _session["tala_engine"] = tala

    # ── Audio input thread ─────────────────────────────────────────────
    def handle_pitch(event):
        # Gate: noise + confidence
        if event.rms < ui.noise_var.get():
            chord_engine.set_semitone(None)
            return
        if event.confidence < ui.conf_var.get():
            return

        smoothed = smoother.update(event)

        if smoothed is None:
            chord_engine.set_semitone(None)
            semitone   = None
            swara_str  = "—"
            note_str   = "—"
            chord_str  = "—"
        else:
            semitone  = midi_to_relative_semitone(smoothed, sa_midi)
            swara_str = raga.swara_name_for_semitone(semitone)
            note_str  = event.note_name

            # Tell chord engine about the current note
            chord_engine.set_semitone(semitone)

            # Free-play mode (tala off): chord engine drives audio directly
            if _session["tala_engine"] is None or not _session["tala_engine"].enabled:
                ce_event = chord_engine.update(semitone)
                if ce_event:
                    base_vel = ui.velocity_var.get()
                    scale    = min(1.4, max(0.6, event.rms * 18))
                    vel      = max(40, min(120, int(base_vel * scale)))
                    audio_out.play_chord(ce_event.chord_obj, sa_midi, vel)

            chord_str = (
                chord_engine.current_chord.chord_label
                if chord_engine.current_chord else "—"
            )

        ui.root.after(0, ui.update_display, note_str, swara_str, chord_str)
        ui.root.after(0, ui.update_pitch_graph, semitone)

    audio_in = AudioInputThread(
        on_pitch=handle_pitch,
        sa_midi=sa_midi,
        silence_rms=config["noise_gate"],
        confidence_floor=config["confidence"],
    )
    audio_in.start()
    _session["audio_in"] = audio_in

    print("🎤  Listening…\n")


# --------------------------------------------------
def stop_system():
    s = _session

    if s["audio_in"]:
        s["audio_in"].stop()
        s["audio_in"] = None

    if s["tala_engine"]:
        s["tala_engine"].stop()
        s["tala_engine"] = None

    if s["audio_out"]:
        s["audio_out"].stop_all()
        s["audio_out"] = None

    s["chord_engine"] = None
    print("[main] Stopped.")


# --------------------------------------------------
def toggle_drone(enabled: bool):
    ao = _session["audio_out"]
    sa = _session["sa_midi"]
    if ao is None:
        return
    if enabled:
        ao.start_drone(sa)
    else:
        ao.stop_drone()


def toggle_tala(enabled: bool, ui: "AppUI"):
    """Live-toggle tala on/off without restarting the session."""
    tala = _session["tala_engine"]
    if tala is None:
        return
    tala.enabled = enabled
    if not enabled:
        ui.root.after(0, ui.clear_beat)


def update_bpm(bpm: int):
    tala = _session["tala_engine"]
    if tala:
        tala.bpm = bpm


def update_beats(beats: int):
    tala = _session["tala_engine"]
    if tala:
        tala.beats = beats


# --------------------------------------------------
if __name__ == "__main__":
    ui = AppUI(
        on_start        = lambda cfg: start_system(cfg, ui),
        on_stop         = stop_system,
        on_toggle_drone = toggle_drone,
        on_toggle_tala  = lambda enabled: toggle_tala(enabled, ui),
        on_bpm_change   = update_bpm,
        on_beats_change = update_beats,
    )
    ui.run()
