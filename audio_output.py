"""
audio_output.py
===============
MIDI output — plays chords and drone via any available MIDI port.

Changes from v1:
  - play_chord() accepts arpeggiate flag (sam beat = arpeggio, others = block)
  - Drone uses sustained note_on only (no re-trigger race)
  - stop_all() is safe to call from any thread
"""

import time
import threading
import mido


class AudioOutput:
    def __init__(self):
        self.port             = None
        self.current_notes    = []
        self.last_chord_label = None
        self.last_play_time   = 0
        self.drone_notes      = []
        self.drone_active     = False
        self._lock            = threading.Lock()

        try:
            outputs = mido.get_output_names()
            print("[AudioOutput] Available MIDI outputs:", outputs)

            if not outputs:
                print("[AudioOutput] No MIDI ports found — running silent.")
                return

            self.port = mido.open_output(outputs[0])
            print(f"[AudioOutput] Connected to: {outputs[0]}")

        except Exception as e:
            print(f"[AudioOutput] Failed to open MIDI port: {e}")

    # ------------------------------------------------------------------
    def play_chord(self, chord, sa_midi, velocity=80, arpeggiate=False):
        """
        Play a chord.
        arpeggiate=True  → strum (sam beat)
        arpeggiate=False → block chord (other beats)
        """
        if self.port is None or chord is None:
            return

        base    = sa_midi
        notes   = [base + s for s in chord.absolute_semitones]
        velocity = max(20, min(127, velocity))

        def _play():
            with self._lock:
                self._send_note_offs(self.current_notes)
                self.current_notes = list(notes)

            if arpeggiate:
                for i, note in enumerate(notes):
                    v = velocity if i == 0 else int(velocity * 0.82)
                    self.port.send(mido.Message("note_on", note=note, velocity=v))
                    time.sleep(0.07)
            else:
                for note in notes:
                    self.port.send(mido.Message("note_on", note=note, velocity=velocity))

            self.last_chord_label = chord.label
            self.last_play_time   = time.time()

        threading.Thread(target=_play, daemon=True).start()

    # ------------------------------------------------------------------
    def play_drum_click(self, beat: int):
        """
        Play a percussion click on MIDI channel 9 (General MIDI drum channel).
          beat 0 (sam) → note 35  Bass Drum 2   (strong thump)
          beat > 0     → note 42  Closed Hi-Hat  (light tick)
        """
        if self.port is None:
            return
        note     = 35  if beat == 0 else 42
        velocity = 110 if beat == 0 else 70
        try:
            self.port.send(mido.Message(
                "note_on", channel=9, note=note, velocity=velocity
            ))
            def _off():
                time.sleep(0.03)
                self.port.send(mido.Message(
                    "note_off", channel=9, note=note, velocity=0
                ))
            threading.Thread(target=_off, daemon=True).start()
        except Exception as e:
            print(f"[AudioOutput] drum click error: {e}")

    # ------------------------------------------------------------------
    def start_drone(self, sa_midi):
        if self.port is None or self.drone_active:
            return
        notes = [sa_midi - 12, sa_midi + 7, sa_midi]
        for note in notes:
            self.port.send(mido.Message("note_on", note=note, velocity=40))
        self.drone_notes  = notes
        self.drone_active = True
        print(f"[AudioOutput] Drone started on Sa={sa_midi}")

    def stop_drone(self):
        if self.port is None:
            return
        self._send_note_offs(self.drone_notes)
        self.drone_notes  = []
        self.drone_active = False
        print("[AudioOutput] Drone stopped.")

    # ------------------------------------------------------------------
    def stop_all(self):
        with self._lock:
            self._send_note_offs(self.current_notes)
            self.current_notes = []
        self.stop_drone()

    def close(self):
        self.stop_all()
        if self.port:
            self.port.close()

    # ------------------------------------------------------------------
    def _send_note_offs(self, notes):
        if self.port is None:
            return
        for note in notes:
            try:
                self.port.send(mido.Message("note_off", note=note, velocity=0))
            except Exception:
                pass
