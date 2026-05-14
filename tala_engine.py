"""
tala_engine.py
==============
The Tala Engine is the CLOCK MASTER of the system.

Key design decisions:
  - TalaEngine owns the beat. Every chord plays ON a beat, not whenever
    the audio thread happens to compute one.
  - It reads current chord via get_chord() right at beat time.
  - BPM and beats-per-cycle can be changed LIVE without stopping.
  - on_beat(beat_number) callback lets the UI update the beat counter.
  - Tala can be toggled on/off live.
"""

import threading
import time
from typing import Callable, Optional


class TalaEngine(threading.Thread):
    def __init__(
        self,
        bpm: int = 80,
        beats: int = 8,
        on_beat: Optional[Callable[[int], None]] = None,
        get_chord: Optional[Callable] = None,
        audio_out=None,
        sa_midi: int = 60,
    ):
        super().__init__(daemon=True, name="TalaEngine")

        self._bpm    = bpm
        self._beats  = beats
        self.on_beat = on_beat
        self.get_chord  = get_chord
        self.audio_out  = audio_out
        self.sa_midi    = sa_midi

        self.current_beat = 0
        self.enabled      = True

        self._stop_event  = threading.Event()
        self._bpm_lock    = threading.Lock()
        self._last_chord  = None
        self._last_vel    = 80

    # ------------------------------------------------------------------
    @property
    def bpm(self) -> int:
        return self._bpm

    @bpm.setter
    def bpm(self, value: int):
        with self._bpm_lock:
            self._bpm = max(20, min(300, int(value)))

    @property
    def beats(self) -> int:
        return self._beats

    @beats.setter
    def beats(self, value: int):
        self._beats = max(1, int(value))
        self.current_beat = 0

    # ------------------------------------------------------------------
    def run(self):
        print(f"[TalaEngine] Started — {self._bpm} BPM, {self._beats} beats/cycle")

        while not self._stop_event.is_set():
            tick_start = time.monotonic()

            with self._bpm_lock:
                interval = 60.0 / self._bpm

            beat = self.current_beat

            # 1. Notify UI
            if self.on_beat:
                try:
                    self.on_beat(beat)
                except Exception as e:
                    print(f"[TalaEngine] on_beat error: {e}")

            # 2. Play chord on beat
            if self.enabled and self.audio_out and self.get_chord:
                self._play_beat(beat)

            # 3. Advance
            self.current_beat = (beat + 1) % self._beats

            # 4. Sleep until next beat (precise)
            elapsed = time.monotonic() - tick_start
            sleep_time = interval - elapsed
            if sleep_time > 0:
                self._stop_event.wait(timeout=sleep_time)

    def _play_beat(self, beat: int):
        # Always play drum click first — on channel 9, never melodic
        self.audio_out.play_drum_click(beat)

        data = self.get_chord()

        if data:
            chord, velocity = data
            self._last_chord = chord
            self._last_vel   = velocity
        elif self._last_chord:
            chord    = self._last_chord
            velocity = int(self._last_vel * 0.65)
        else:
            return

        # Sam (beat 0) gets stronger attack
        if beat == 0:
            velocity = min(127, int(velocity * 1.25))

        self.audio_out.play_chord(
            chord, self.sa_midi, velocity, arpeggiate=(beat == 0)
        )

    def stop(self):
        print("[TalaEngine] Stopping…")
        self._stop_event.set()
        self.join(timeout=2.0)
        print("[TalaEngine] Stopped.")
