"""
chord_engine.py
===============
Chord selection logic.

Key change from v1:
  - get_chord_now(semitone) returns the best chord IMMEDIATELY —
    no stability gating. The Tala beat IS the stability gate.
  - The old stability-frame logic is kept as update() for free-play mode
    (when tala is off and chords should change smoothly).
  - Thread-safe: audio thread writes current_semitone; tala thread reads it.
"""

import time
import threading
from dataclasses import dataclass
from typing import Optional


@dataclass
class ChordEvent:
    chord_label: str
    chord_obj: object
    timestamp: float


class ChordEngine:
    def __init__(
        self,
        raga,
        min_hold_time: float = 0.5,
        stability_frames: int = 4,
    ):
        self.raga = raga
        self.min_hold_time    = min_hold_time
        self.stability_frames = stability_frames

        self.current_chord: Optional[ChordEvent] = None

        self._candidate       = None
        self._candidate_count = 0

        # Shared state written by audio thread, read by tala thread
        self._lock            = threading.Lock()
        self._current_semitone: Optional[int] = None

    # ------------------------------------------------------------------
    # Called by audio thread — just store the latest semitone
    # ------------------------------------------------------------------
    def set_semitone(self, semitone: Optional[int]):
        with self._lock:
            self._current_semitone = semitone

    # ------------------------------------------------------------------
    # Called by tala thread ON THE BEAT — instant best chord, no gating
    # ------------------------------------------------------------------
    def get_chord_now(self) -> Optional[ChordEvent]:
        with self._lock:
            semitone = self._current_semitone

        now = time.monotonic()

        if semitone is None:
            return self._drone_event(now)

        if semitone not in self.raga.scale_semitones_set:
            # Note outside raga scale — hold current chord
            return self.current_chord or self._drone_event(now)

        candidates = self.raga.chord_candidates_for_note(semitone, top_n=3)
        if not candidates:
            return self.current_chord or self._drone_event(now)

        # Pick candidate closest to current chord (smooth voice leading)
        if self.current_chord:
            chord = min(
                candidates,
                key=lambda c: self._chord_distance(self.current_chord.chord_obj, c)
            )
        else:
            chord = candidates[0]

        self.current_chord = ChordEvent(chord.label, chord, now)
        return self.current_chord

    # ------------------------------------------------------------------
    # Free-play mode (tala off): smooth gated transitions
    # Called by audio thread directly
    # ------------------------------------------------------------------
    def update(self, semitone: Optional[int]) -> Optional[ChordEvent]:
        now = time.monotonic()

        if semitone is None:
            return self._drone_event(now)

        if semitone not in self.raga.scale_semitones_set:
            return self.current_chord

        candidates = self.raga.chord_candidates_for_note(semitone, top_n=3)
        if not candidates:
            return self.current_chord or self._drone_event(now)

        if self.current_chord:
            new_chord = min(
                candidates,
                key=lambda c: self._chord_distance(self.current_chord.chord_obj, c)
            )
        else:
            new_chord = candidates[0]

        if self.current_chord is None:
            self.current_chord = ChordEvent(new_chord.label, new_chord, now)
            return self.current_chord

        if new_chord.label == self.current_chord.chord_label:
            self._candidate = None
            self._candidate_count = 0
            return self.current_chord

        # Stability gate
        if self._candidate and self._candidate.label == new_chord.label:
            self._candidate_count += 1
        else:
            self._candidate = new_chord
            self._candidate_count = 1

        if (
            self._candidate_count >= self.stability_frames
            and (now - self.current_chord.timestamp) >= self.min_hold_time
        ):
            self.current_chord = ChordEvent(new_chord.label, new_chord, now)
            self._candidate = None
            self._candidate_count = 0

        return self.current_chord

    # ------------------------------------------------------------------
    def _chord_distance(self, c1, c2) -> int:
        s1 = set(c1.absolute_semitones)
        s2 = set(c2.absolute_semitones)
        return len(s1.symmetric_difference(s2))

    def _drone_event(self, now: float) -> Optional[ChordEvent]:
        drone = next(
            (c for c in self.raga.chord_palette if c.chord_type == "drone"), None
        )
        if drone is None:
            return None
        if (
            self.current_chord is None
            or self.current_chord.chord_label != drone.label
        ):
            self.current_chord = ChordEvent(drone.label, drone, now)
        return self.current_chord
