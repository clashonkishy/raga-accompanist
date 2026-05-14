"""
audio_input.py
==============
Live microphone capture + real-time pitch detection.

Pipeline:
  Mic → PyAudio buffer → aubio pitch detector → PitchEvent → callback

Design goals:
  - Runs in a background thread; never blocks the main app
  - Emits clean PitchEvent objects (frequency, MIDI note, confidence, silence flag)
  - Configurable silence threshold and confidence floor
  - Graceful start / stop
"""

import sys
import threading
import queue
import time
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
import aubio

# PyAudio may be installed as a system package
try:
    import pyaudio
except ImportError:
    sys.path.insert(0, "/usr/lib/python3/dist-packages")
    import pyaudio


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class PitchEvent:
    """
    One pitch reading from the microphone.

    Attributes
    ----------
    frequency   : Hz  (0.0 = silence / unvoiced)
    midi_note   : nearest MIDI note number (0 = silence)
    confidence  : aubio confidence 0.0–1.0
    is_silent   : True when RMS energy is below the silence threshold
    rms         : raw RMS energy of the frame
    timestamp   : time.monotonic() when this event was created
    """
    frequency:  float
    midi_note:  int
    confidence: float
    is_silent:  bool
    rms:        float
    timestamp:  float

    @property
    def note_name(self) -> str:
        """Western note name, e.g. 'A4', 'C#3'."""
        if self.midi_note <= 0:
            return "—"
        names = ["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"]
        octave = (self.midi_note // 12) - 1
        return f"{names[self.midi_note % 12]}{octave}"

    def __str__(self):
        if self.is_silent:
            return f"[silence] rms={self.rms:.4f}"
        return (f"{self.note_name:>4} ({self.frequency:7.2f} Hz)  "
                f"conf={self.confidence:.2f}  rms={self.rms:.4f}")


# ---------------------------------------------------------------------------
# Constants / defaults
# ---------------------------------------------------------------------------

DEFAULT_SAMPLE_RATE   = 44100   # Hz
DEFAULT_BUFFER_SIZE   = 2048    # frames per read (~46 ms at 44100)
DEFAULT_HOP_SIZE      = 512     # aubio hop (must divide buffer_size)
SILENCE_RMS_THRESHOLD = 0.01    # below this → silent frame
CONFIDENCE_FLOOR      = 0.7     # below this → pitch reading unreliable
PITCH_METHOD          = "yin"   # "yin" | "yinfft" | "mcomb" | "fcomb" | "schmitt"


# ---------------------------------------------------------------------------
# PitchDetector
# ---------------------------------------------------------------------------

class PitchDetector:
    """
    Wraps aubio's pitch tracker.

    Parameters
    ----------
    sample_rate   : audio sample rate in Hz
    buffer_size   : frames per PyAudio read
    hop_size      : aubio analysis hop size (≤ buffer_size)
    method        : aubio pitch algorithm
    silence_rms   : RMS threshold below which frame is "silent"
    confidence_floor : min aubio confidence to trust a reading
    """

    def __init__(
        self,
        sample_rate:      int   = DEFAULT_SAMPLE_RATE,
        buffer_size:      int   = DEFAULT_BUFFER_SIZE,
        hop_size:         int   = DEFAULT_HOP_SIZE,
        method:           str   = PITCH_METHOD,
        silence_rms:      float = SILENCE_RMS_THRESHOLD,
        confidence_floor: float = CONFIDENCE_FLOOR,
    ):
        self.sample_rate      = sample_rate
        self.buffer_size      = buffer_size
        self.hop_size         = hop_size
        self.silence_rms      = silence_rms
        self.confidence_floor = confidence_floor

        # aubio pitch object
        self._pitch_o = aubio.pitch(
            method,
            buffer_size,
            hop_size,
            sample_rate,
        )
        self._pitch_o.set_unit("Hz")
        self._pitch_o.set_silence(-40)   # dBFS silence floor inside aubio

    def process(self, raw_bytes: bytes) -> Optional[PitchEvent]:
        """
        Process one buffer of raw PCM bytes (int16 mono).

        Returns a PitchEvent, or None if the buffer is malformed.
        """
        try:
            # Convert int16 PCM → float32 in [-1, 1]
            samples = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32)
            samples /= 32768.0

            # RMS energy
            rms = float(np.sqrt(np.mean(samples ** 2)))
            is_silent = rms < self.silence_rms

            # Run aubio on the hop window (use first hop_size samples)
            hop = samples[:self.hop_size]
            frequency  = float(self._pitch_o(hop)[0])
            confidence = float(self._pitch_o.get_confidence())

            # Convert Hz → MIDI
            if frequency > 20.0 and confidence >= self.confidence_floor and not is_silent:
                midi_note = int(round(aubio.freqtomidi(frequency)))
                midi_note = max(0, min(127, midi_note))
            else:
                frequency = 0.0
                midi_note = 0

            return PitchEvent(
                frequency=frequency,
                midi_note=midi_note,
                confidence=confidence,
                is_silent=is_silent,
                rms=rms,
                timestamp=time.monotonic(),
            )

        except Exception as exc:
            print(f"[PitchDetector] process error: {exc}", file=sys.stderr)
            return None


# ---------------------------------------------------------------------------
# AudioInputThread
# ---------------------------------------------------------------------------

class AudioInputThread(threading.Thread):
    """
    Background thread that:
      1. Opens the microphone via PyAudio
      2. Reads audio in chunks
      3. Runs PitchDetector on each chunk
      4. Calls on_pitch(PitchEvent) in the background thread
         OR puts events into self.event_queue for the main thread to poll

    Usage
    -----
        def handle(event: PitchEvent):
            print(event)

        t = AudioInputThread(on_pitch=handle, sa_midi=60)
        t.start()
        ...
        t.stop()

    Parameters
    ----------
    on_pitch        : callback(PitchEvent) called from background thread
                      (set to None to use .event_queue instead)
    device_index    : PyAudio device index; None = system default
    sa_midi         : MIDI note number for Sa (tonic). Default 60 = C4.
    sample_rate     : audio sample rate
    buffer_size     : frames per read
    hop_size        : aubio hop size
    silence_rms     : RMS below which frame is silent
    confidence_floor: min aubio confidence to trust
    """

    def __init__(
        self,
        on_pitch:         Optional[Callable[[PitchEvent], None]] = None,
        device_index:     Optional[int]  = None,
        sa_midi:          int   = 60,
        sample_rate:      int   = DEFAULT_SAMPLE_RATE,
        buffer_size:      int   = DEFAULT_BUFFER_SIZE,
        hop_size:         int   = DEFAULT_HOP_SIZE,
        silence_rms:      float = SILENCE_RMS_THRESHOLD,
        confidence_floor: float = CONFIDENCE_FLOOR,
    ):
        super().__init__(daemon=True, name="AudioInputThread")

        self.on_pitch         = on_pitch
        self.device_index     = device_index
        self.sa_midi          = sa_midi
        self.sample_rate      = sample_rate
        self.buffer_size      = buffer_size

        self.event_queue: queue.Queue[PitchEvent] = queue.Queue(maxsize=64)

        self._detector = PitchDetector(
            sample_rate=sample_rate,
            buffer_size=buffer_size,
            hop_size=hop_size,
            silence_rms=silence_rms,
            confidence_floor=confidence_floor,
        )

        self._stop_event = threading.Event()
        self._stream     = None
        self._pa         = None

        # Stats
        self.frames_processed = 0
        self.frames_silent    = 0
        self.frames_voiced    = 0

    # ------------------------------------------------------------------
    def run(self):
        """Main loop — runs in the background thread."""
        try:
            self._pa = pyaudio.PyAudio()
            self._open_stream()
            print(f"[AudioInput] Listening on device {self.device_index or 'default'} "
                  f"@ {self.sample_rate} Hz  buffer={self.buffer_size}")

            while not self._stop_event.is_set():
                try:
                    raw = self._stream.read(
                        self.buffer_size,
                        exception_on_overflow=False,
                    )
                except OSError as e:
                    print(f"[AudioInput] Read error: {e}", file=sys.stderr)
                    time.sleep(0.05)
                    continue

                event = self._detector.process(raw)
                if event is None:
                    continue

                self.frames_processed += 1
                if event.is_silent or event.midi_note == 0:
                    self.frames_silent += 1
                else:
                    self.frames_voiced += 1

                # Deliver event
                if self.on_pitch:
                    try:
                        self.on_pitch(event)
                    except Exception as exc:
                        print(f"[AudioInput] on_pitch callback error: {exc}",
                              file=sys.stderr)
                else:
                    try:
                        self.event_queue.put_nowait(event)
                    except queue.Full:
                        pass  # drop oldest — we care about real-time

        except Exception as exc:
            print(f"[AudioInput] Fatal error: {exc}", file=sys.stderr)
        finally:
            self._close_stream()

    # ------------------------------------------------------------------
    def stop(self):
        """Signal the thread to stop and wait for it."""
        print("[AudioInput] Stopping…")
        self._stop_event.set()
        self.join(timeout=2.0)
        print(f"[AudioInput] Stopped. "
              f"Frames: {self.frames_processed} total, "
              f"{self.frames_voiced} voiced, "
              f"{self.frames_silent} silent.")

    # ------------------------------------------------------------------
    def relative_semitone(self, midi_note: int) -> int:
        """Convert MIDI note to semitone offset relative to Sa."""
        return (midi_note - self.sa_midi) % 12

    # ------------------------------------------------------------------
    def _open_stream(self):
        self._stream = self._pa.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=self.sample_rate,
            input=True,
            input_device_index=self.device_index,
            frames_per_buffer=self.buffer_size,
        )

    def _close_stream(self):
        if self._stream:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
        if self._pa:
            try:
                self._pa.terminate()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Device listing utility
# ---------------------------------------------------------------------------

def list_audio_devices() -> list[dict]:
    """
    Return a list of available input audio devices.
    Useful for letting the user pick a mic.
    """
    pa = pyaudio.PyAudio()
    devices = []
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        if info["maxInputChannels"] > 0:
            devices.append({
                "index":    i,
                "name":     info["name"],
                "channels": info["maxInputChannels"],
                "rate":     int(info["defaultSampleRate"]),
            })
    pa.terminate()
    return devices


def print_audio_devices():
    """Print all available input devices to stdout."""
    devices = list_audio_devices()
    if not devices:
        print("No input devices found.")
        return
    print(f"{'IDX':>4}  {'CHANNELS':>8}  {'RATE':>8}  NAME")
    print("-" * 60)
    for d in devices:
        print(f"{d['index']:>4}  {d['channels']:>8}  {d['rate']:>8}  {d['name']}")


# ---------------------------------------------------------------------------
# Pitch smoothing helper (optional, use in main app)
# ---------------------------------------------------------------------------

class PitchSmoother:
    """
    Median-filter over a short window to reduce pitch jitter.
    Keeps a rolling buffer of the last N voiced MIDI notes
    and returns the median.
    """

    def __init__(self, window: int = 5):
        self.window = window
        self._buf: list[int] = []

    def update(self, event: PitchEvent) -> Optional[int]:
        """
        Feed a PitchEvent; returns smoothed MIDI note or None if silent.
        """
        if event.is_silent or event.midi_note == 0:
            return None
        self._buf.append(event.midi_note)
        if len(self._buf) > self.window:
            self._buf.pop(0)
        return int(np.median(self._buf))

    def reset(self):
        self._buf.clear()


# ---------------------------------------------------------------------------
# Self-test (runs without hardware — tests detector logic with a sine wave)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("  AUDIO INPUT — Synthetic self-test (no mic needed)")
    print("=" * 60)

    SR   = 44100
    BUF  = 2048
    HOP  = 512
    det  = PitchDetector(sample_rate=SR, buffer_size=BUF, hop_size=HOP)
    smoother = PitchSmoother(window=5)

    # Test with synthetic sine waves at known frequencies
    test_cases = [
        ("A4 = 440 Hz",  440.0),
        ("C4 = 261.6 Hz", 261.626),
        ("G4 = 392 Hz",  392.0),
        ("silence",       0.0),
    ]

    t = np.linspace(0, BUF / SR, BUF, endpoint=False)

    for label, freq in test_cases:
        if freq > 0:
            sine = (np.sin(2 * np.pi * freq * t) * 16000).astype(np.int16)
        else:
            sine = (np.zeros(BUF) * 0.0001).astype(np.int16)

        raw = sine.tobytes()
        event = det.process(raw)
        smoothed = smoother.update(event)

        print(f"\n  Input : {label}")
        print(f"  Event : {event}")
        print(f"  Smoothed MIDI: {smoothed}")

    print()
    print("  Device listing (if hardware available):")
    print_audio_devices()

    print()
    print("  PitchSmoother test (noisy A4 sequence):")
    smoother.reset()
    noisy_midis = [69, 70, 69, 68, 69, 69, 71, 69]  # A4 = MIDI 69
    for m in noisy_midis:
        fake = PitchEvent(frequency=440.0, midi_note=m, confidence=0.9,
                          is_silent=False, rms=0.1, timestamp=time.monotonic())
        result = smoother.update(fake)
        print(f"    raw={m}  smoothed={result}")

    print("\n" + "=" * 60)
    print("  Self-test complete. Run with a real mic to test live input.")
    print("=" * 60)
