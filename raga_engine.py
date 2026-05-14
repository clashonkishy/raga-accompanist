"""
raga_engine.py
==============
The music theory brain of the Raga Accompanist.

Encodes Carnatic ragas with:
  - Arohanam / Avarohanam (ascending / descending note sets)
  - Swara → semitone mapping (relative to Sa = 0)
  - Vadi & Samvadi (primary/secondary emphasized swaras)
  - Compatible guitar chords per raga (with voicings)
  - Real-time "best chord" selection given the current detected note
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple


# ---------------------------------------------------------------------------
# Swara semitone offsets (relative to Sa = 0)
# Carnatic 12-swara system
# ---------------------------------------------------------------------------
SWARA_SEMITONES: Dict[str, int] = {
    "S":  0,   # Shadjam       (Sa)
    "R1": 1,   # Shuddha Ri
    "R2": 2,   # Chatushruti Ri
    "R3": 3,   # Shatshruti Ri
    "G1": 2,   # Shuddha Ga   (same pitch as R2 in 12-TET)
    "G2": 3,   # Sadharana Ga
    "G3": 4,   # Antara Ga
    "M1": 5,   # Shuddha Ma
    "M2": 6,   # Prati Ma
    "P":  7,   # Panchamam     (Pa)
    "D1": 8,   # Shuddha Da
    "D2": 9,   # Chatushruti Da
    "D3": 10,  # Shatshruti Da
    "N1": 9,   # Shuddha Ni
    "N2": 10,  # Kaisiki Ni
    "N3": 11,  # Kakali Ni
}

# Human-readable swara names
SWARA_NAMES: Dict[str, str] = {
    "S": "Sa", "R1": "Ri₁", "R2": "Ri₂", "R3": "Ri₃",
    "G1": "Ga₁", "G2": "Ga₂", "G3": "Ga₃",
    "M1": "Ma₁", "M2": "Ma₂",
    "P": "Pa",
    "D1": "Da₁", "D2": "Da₂", "D3": "Da₃",
    "N1": "Ni₁", "N2": "Ni₂", "N3": "Ni₃",
}

# Western note names (for display)
SEMITONE_TO_NOTE = ["C", "C#", "D", "D#", "E", "F",
                    "F#", "G", "G#", "A", "A#", "B"]


# ---------------------------------------------------------------------------
# Chord voicings — intervals above root (semitones)
# ---------------------------------------------------------------------------
CHORD_TYPES: Dict[str, List[int]] = {
    "major":       [0, 4, 7],
    "minor":       [0, 3, 7],
    "sus2":        [0, 2, 7],
    "sus4":        [0, 5, 7],
    "major7":      [0, 4, 7, 11],
    "minor7":      [0, 3, 7, 10],
    "dom7":        [0, 4, 7, 10],
    "dim":         [0, 3, 6],
    "aug":         [0, 4, 8],
    "add9":        [0, 2, 4, 7],
    "power":       [0, 7],           # drone-like, raga-friendly
    "drone":       [0, 7, 12],       # Sa-Pa drone
}


@dataclass
class Chord:
    """A chord with a root and type."""
    root_semitone: int          # 0–11 relative to Sa
    chord_type: str
    label: str                  # e.g. "Sa major", "Pa sus4"
    weight: float = 1.0         # higher = preferred

    @property
    def intervals(self) -> List[int]:
        return CHORD_TYPES[self.chord_type]

    @property
    def absolute_semitones(self) -> List[int]:
        return [(self.root_semitone + i) % 12 for i in self.intervals]

    def __str__(self):
        return self.label


@dataclass
class Raga:
    """
    Full representation of a Carnatic raga.
    """
    name: str
    aliases: List[str]
    melakarta: Optional[int]            # Melakarta number if applicable
    arohanam: List[str]                 # Ascending swara sequence (swara codes)
    avarohanam: List[str]               # Descending swara sequence
    vadi: str                           # Primary emphasized swara
    samvadi: str                        # Secondary emphasized swara
    description: str
    mood: str                           # Rasa / mood
    time_of_day: str

    # Chord palette for this raga (ordered by preference)
    chord_palette: List[Chord] = field(default_factory=list)

    # Internal cache: semitone → list of chord indices (best matches)
    _note_chord_map: Dict[int, List[int]] = field(default_factory=dict, repr=False)

    def __post_init__(self):
        self._build_note_chord_map()

    @property
    def scale_semitones(self) -> List[int]:
        """Unique semitone set from arohanam + avarohanam."""
        all_swaras = set(self.arohanam) | set(self.avarohanam)
        return sorted({SWARA_SEMITONES[s] for s in all_swaras})

    @property
    def scale_semitones_set(self) -> set:
        return set(self.scale_semitones)

    def _build_note_chord_map(self):
        """
        Pre-compute: for each scale semitone, which chords in the palette
        contain that note (chord tones), ranked by weight.
        """
        self._note_chord_map = {}
        for note in range(12):
            matches = []
            for idx, chord in enumerate(self.chord_palette):
                if note in chord.absolute_semitones:
                    matches.append((chord.weight, idx))
            matches.sort(reverse=True)
            self._note_chord_map[note] = [idx for _, idx in matches]

    def best_chord_for_note(self, semitone: int) -> Optional[Chord]:
        """
        Given a detected pitch (semitone 0–11 relative to Sa),
        return the best matching chord from the palette.
        """
        semitone = semitone % 12
        candidates = self._note_chord_map.get(semitone, [])
        if candidates:
            return self.chord_palette[candidates[0]]
        # Fallback: chord whose root is closest on the scale
        return self.chord_palette[0] if self.chord_palette else None

    def chord_candidates_for_note(self, semitone: int, top_n: int = 3) -> List[Chord]:
        """Return top N chord candidates for a note."""
        semitone = semitone % 12
        indices = self._note_chord_map.get(semitone, [])[:top_n]
        return [self.chord_palette[i] for i in indices]

    def swara_name_for_semitone(self, semitone: int) -> str:
        """Return swara label for a semitone offset."""
        semitone = semitone % 12
        for swara_code in (self.arohanam + self.avarohanam):
            if SWARA_SEMITONES[swara_code] == semitone:
                return SWARA_NAMES[swara_code]
        return f"({SEMITONE_TO_NOTE[semitone]})"

    def __str__(self):
        scale = " ".join(SWARA_NAMES[s] for s in self.arohanam)
        return f"{self.name} | {scale} | {self.mood}"


# ---------------------------------------------------------------------------
# Helper: build a Chord object
# ---------------------------------------------------------------------------
def _c(root_swara: str, chord_type: str, weight: float = 1.0) -> Chord:
    root = SWARA_SEMITONES[root_swara]
    swara_label = SWARA_NAMES[root_swara]
    label = f"{swara_label} {chord_type}"
    return Chord(root_semitone=root, chord_type=chord_type,
                 label=label, weight=weight)


# ---------------------------------------------------------------------------
# RAGA DEFINITIONS
# ---------------------------------------------------------------------------

RAGAS: Dict[str, Raga] = {}

# ── 1. Shankarabharanam (Melakarta 29) ─────────────────────────────────────
# The Carnatic equivalent of the Western major scale.
# S R2 G3 M1 P D2 N3 S  — all shuddha / natural tones
# Bright, devotional, complete. Vadi: Pa. Samvadi: Sa.
RAGAS["shankarabharanam"] = Raga(
    name="Shankarabharanam",
    aliases=["shankarabharana", "dhirasankarabharanam", "bilaval"],
    melakarta=29,
    arohanam=  ["S", "R2", "G3", "M1", "P", "D2", "N3"],
    avarohanam=["N3", "D2", "P", "M1", "G3", "R2", "S"],
    vadi="P",
    samvadi="S",
    description="The 'crown jewel' raga — equivalent to the Western major scale. "
                "Majestic, complete, and deeply devotional.",
    mood="Devotional, serene, joyful",
    time_of_day="Morning / any time",
    chord_palette=[
        # Sa major is the tonic — highest weight
        _c("S",  "major",  3.0),
        # Pa major — dominant, very strong
        _c("P",  "major",  2.5),
        # Ri minor — ii chord
        _c("R2", "minor",  1.8),
        # Ga minor — iii chord
        _c("G3", "minor",  1.5),
        # Ma major — IV chord
        _c("M1", "major",  2.0),
        # Da minor — vi chord
        _c("D2", "minor",  1.6),
        # Ni diminished — vii° (use sparingly)
        _c("N3", "dim",    0.8),
        # Sus chords for transition
        _c("S",  "sus4",   1.2),
        _c("P",  "sus4",   1.0),
        # Sa drone (for held notes)
        _c("S",  "drone",  1.0),
    ]
)

# ── 2. Kalyani (Melakarta 65) ──────────────────────────────────────────────
# S R2 G3 M2 P D2 N3 S  — Prati Madhyamam (F#) is the signature note.
# Equivalent to Western Lydian. Ethereal, meditative, romantic.
# Vadi: Ma2. Samvadi: Sa.
RAGAS["kalyani"] = Raga(
    name="Kalyani",
    aliases=["mechakalyani", "yaman", "kalyan"],
    melakarta=65,
    arohanam=  ["S", "R2", "G3", "M2", "P", "D2", "N3"],
    avarohanam=["N3", "D2", "P", "M2", "G3", "R2", "S"],
    vadi="M2",
    samvadi="S",
    description="One of the most popular evening ragas. The raised fourth (Prati Ma) "
                "gives it a dreamy, ethereal quality. Every phrase floats.",
    mood="Romantic, meditative, expansive",
    time_of_day="Evening / night",
    chord_palette=[
        # Sa major — tonic
        _c("S",  "major",  3.0),
        # Ma2 (F#) — the characteristic lydian ♯4 chord — very characteristic
        _c("M2", "major",  2.8),
        # Pa major — dominant
        _c("P",  "major",  2.0),
        # Ga major (Lydian III) — bright
        _c("G3", "major",  1.8),
        # Ri minor
        _c("R2", "minor",  1.5),
        # Da minor — vi
        _c("D2", "minor",  1.6),
        # Ni minor7 — flowing into resolve
        _c("N3", "minor7", 1.2),
        # Sus2 on Sa — open, floaty
        _c("S",  "sus2",   1.3),
        # add9 on Ma2 — lush
        _c("M2", "add9",   1.4),
        _c("S",  "drone",  0.9),
    ]
)

# ── 3. Todi (Melakarta 45) ─────────────────────────────────────────────────
# S R1 G2 M2 P D1 N2 S  — multiple komal (flat) swaras + prati Ma.
# Dark, melancholic, intense. One of the most complex ragas.
# Vadi: Da1. Samvadi: Ga2.
RAGAS["todi"] = Raga(
    name="Todi",
    aliases=["subhapantuvarali", "shubhapanthuvarali"],
    melakarta=45,
    arohanam=  ["S", "R1", "G2", "M2", "P", "D1", "N2"],
    avarohanam=["N2", "D1", "P", "M2", "G2", "R1", "S"],
    vadi="D1",
    samvadi="G2",
    description="A profound and difficult raga with multiple flattened notes. "
                "Evokes deep longing and introspection. Considered very auspicious.",
    mood="Melancholic, introspective, intense, devotional",
    time_of_day="Late morning",
    chord_palette=[
        # Sa minor — tonic in minor (due to komal Ga, Ri)
        _c("S",  "minor",  3.0),
        # Da1 (Ab) minor — vadi note chord
        _c("D1", "minor",  2.5),
        # Ga2 (Eb) minor — samvadi
        _c("G2", "minor",  2.2),
        # Ma2 (F#) major — the raised 4th against minor = haunting
        _c("M2", "major",  2.0),
        # Pa power — neutral drone
        _c("P",  "power",  1.8),
        # Ri1 (C#) dim — very dark
        _c("R1", "dim",    1.4),
        # Ni2 (Bb) minor — deep resolution
        _c("N2", "minor",  1.5),
        # Sa minor7 — lush dark tonic
        _c("S",  "minor7", 1.6),
        # Sus4 on Pa — momentary relief
        _c("P",  "sus4",   1.0),
        _c("S",  "drone",  0.8),
    ]
)

# ── 4. Bhairavi (Melakarta 20) ─────────────────────────────────────────────
# S R1 G2 M1 P D1 N2 S  — All komal (flat) notes except Sa, Ma, Pa.
# The "Queen of Ragas" — deeply emotional, used to conclude concerts.
# Equivalent to Phrygian / natural minor. Vadi: Ma. Samvadi: Sa.
RAGAS["bhairavi"] = Raga(
    name="Bhairavi",
    aliases=["hanumatodi", "sindhubhairavi"],
    melakarta=20,
    arohanam=  ["S", "R1", "G2", "M1", "P", "D1", "N2"],
    avarohanam=["N2", "D1", "P", "M1", "G2", "R1", "S"],
    vadi="M1",
    samvadi="S",
    description="The 'Queen of Ragas'. With all five vikrit (flattened) notes, "
                "it expresses the fullest depth of emotion — longing, farewell, devotion. "
                "Traditionally sung last in a concert.",
    mood="Deeply emotional, yearning, tender farewell",
    time_of_day="Early morning / end of concert",
    chord_palette=[
        # Sa minor — home
        _c("S",  "minor",  3.0),
        # Ma1 (F) major — vadi note, bright spot in darkness
        _c("M1", "major",  2.5),
        # Pa minor — v minor (Phrygian flavour)
        _c("P",  "minor",  2.0),
        # Ga2 (Eb) major — bVII Phrygian chord — characteristic
        _c("G2", "major",  2.2),
        # Ri1 (Db) major — bII "Neapolitan" — very Bhairavi
        _c("R1", "major",  2.0),
        # Da1 (Ab) major — bVI — classic minor
        _c("D1", "major",  1.8),
        # Ni2 (Bb) minor7 — bVII colour
        _c("N2", "minor7", 1.4),
        # Sa minor7 — soulful tonic
        _c("S",  "minor7", 1.8),
        # Sus4 on Ma — lingering
        _c("M1", "sus4",   1.1),
        _c("S",  "drone",  0.9),
    ]
)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_raga(name: str) -> Optional[Raga]:
    """
    Retrieve a Raga by name or alias (case-insensitive).
    Returns None if not found.
    """
    key = name.strip().lower().replace(" ", "")
    if key in RAGAS:
        return RAGAS[key]
    # Search aliases
    for raga in RAGAS.values():
        if key in [a.lower().replace(" ", "") for a in raga.aliases]:
            return raga
    return None


def list_ragas() -> List[str]:
    """Return canonical names of all available ragas."""
    return list(RAGAS.keys())


def semitone_to_note_name(semitone: int, sa_midi: int = 60) -> str:
    """Convert absolute MIDI note to Western note name."""
    return SEMITONE_TO_NOTE[(sa_midi + semitone) % 12]


def midi_to_relative_semitone(midi_note: int, sa_midi: int = 60) -> int:
    """Convert absolute MIDI pitch to semitone offset relative to Sa."""
    return (midi_note - sa_midi) % 12


# ---------------------------------------------------------------------------
# Quick self-test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("  RAGA ENGINE — Self Test")
    print("=" * 60)

    for raga_name in list_ragas():
        raga = get_raga(raga_name)
        print(f"\n🎵  {raga.name}")
        print(f"    Melakarta : {raga.melakarta}")
        print(f"    Arohanam  : {' '.join(SWARA_NAMES[s] for s in raga.arohanam)}")
        print(f"    Avarohanam: {' '.join(SWARA_NAMES[s] for s in raga.avarohanam)}")
        print(f"    Scale (semitones): {raga.scale_semitones}")
        print(f"    Mood      : {raga.mood}")
        print(f"    Vadi/Samvadi: {SWARA_NAMES[raga.vadi]} / {SWARA_NAMES[raga.samvadi]}")
        print(f"    Chord palette ({len(raga.chord_palette)} chords):")
        for chord in raga.chord_palette:
            notes = [SEMITONE_TO_NOTE[s] for s in chord.absolute_semitones]
            print(f"      {chord.label:<22} → {notes}  (weight {chord.weight})")

        print(f"\n    Chord suggestions per note:")
        for semitone in raga.scale_semitones:
            best = raga.best_chord_for_note(semitone)
            swara = raga.swara_name_for_semitone(semitone)
            candidates = raga.chord_candidates_for_note(semitone, top_n=2)
            cand_str = " | ".join(str(c) for c in candidates)
            print(f"      {swara:<8} (sem {semitone:2d})  →  {cand_str}")

    print("\n" + "=" * 60)
    print("  Alias lookup test:")
    for alias in ["yaman", "sindhubhairavi", "subhapantuvarali", "bilaval"]:
        r = get_raga(alias)
        print(f"  '{alias}' → {r.name if r else 'NOT FOUND'}")
    print("=" * 60)
