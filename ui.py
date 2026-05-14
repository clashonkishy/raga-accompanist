"""
ui.py
=====
Tkinter UI for the Raga Accompanist.

Changes from v1:
  - Beat counter: visual row of beat indicators, lights up on current beat
  - BPM: slider + live numeric readout, changes take effect immediately
  - Tala toggle works live (calls on_toggle_tala callback)
  - Drone toggle works live (calls on_toggle_drone callback)
  - Beats spinbox changes live (calls on_beats_change callback)
  - Beat display rebuilds automatically when beat count changes
"""

import tkinter as tk
from tkinter import ttk
from raga_engine import list_ragas

NOTE_TO_MIDI = {
    "C": 60, "C#": 61, "D": 62, "D#": 63,
    "E": 64, "F": 65, "F#": 66, "G": 67,
    "G#": 68, "A": 69, "A#": 70, "B": 71,
}

# Colour palette
CLR_BG       = "#1a1a2e"
CLR_PANEL    = "#16213e"
CLR_ACCENT   = "#e94560"
CLR_TEXT     = "#eaeaea"
CLR_MUTED    = "#888888"
CLR_BEAT_OFF = "#2a2a4a"
CLR_BEAT_SAM = "#e94560"   # beat 0 (sam)
CLR_BEAT_ON  = "#f5a623"   # other active beats
CLR_GREEN    = "#2ecc71"


class AppUI:
    def __init__(
        self,
        on_start,
        on_stop,
        on_toggle_drone=None,
        on_toggle_tala=None,
        on_bpm_change=None,
        on_beats_change=None,
    ):
        self.on_start        = on_start
        self.on_stop         = on_stop
        self.on_toggle_drone = on_toggle_drone
        self.on_toggle_tala  = on_toggle_tala
        self.on_bpm_change   = on_bpm_change
        self.on_beats_change = on_beats_change

        self.root = tk.Tk()
        self.root.title("🎸 Raga Accompanist")
        self.root.configure(bg=CLR_BG)
        self.root.resizable(False, False)

        # ── Tk variables ───────────────────────────────────────────────
        self.raga_var     = tk.StringVar(value="kalyani")
        self.sa_note_var  = tk.StringVar(value="C")
        self.velocity_var = tk.IntVar(value=80)
        self.drone_var    = tk.BooleanVar(value=True)
        self.arpeggio_var = tk.BooleanVar(value=True)
        self.tala_var     = tk.BooleanVar(value=True)
        self.bpm_var      = tk.IntVar(value=80)
        self.beats_var    = tk.IntVar(value=8)
        self.noise_var    = tk.DoubleVar(value=0.01)
        self.conf_var     = tk.DoubleVar(value=0.65)
        self.stability_var= tk.DoubleVar(value=0.8)

        self.status_var   = tk.StringVar(value="Stopped")
        self.note_var     = tk.StringVar(value="—")
        self.swara_var    = tk.StringVar(value="—")
        self.chord_var    = tk.StringVar(value="—")
        self.bpm_label_var= tk.StringVar(value="80")

        # Beat display state
        self._beat_buttons: list[tk.Label] = []
        self._current_beat  = -1
        self._beat_count    = self.beats_var.get()

        # Pitch graph state
        self.graph_width  = 420
        self.graph_height = 180
        self.graph_x      = 0
        self.raga_set     = set()

        self._build()
        self._wire_live_callbacks()

    # ==================================================================
    # Build UI
    # ==================================================================
    def _build(self):
        root = self.root

        # ── Header ────────────────────────────────────────────────────
        hdr = tk.Frame(root, bg=CLR_ACCENT, pady=6)
        hdr.pack(fill="x")
        tk.Label(
            hdr, text="🎸  Raga Accompanist",
            font=("Helvetica", 16, "bold"),
            fg="white", bg=CLR_ACCENT
        ).pack()

        # ── Two-column body ───────────────────────────────────────────
        body = tk.Frame(root, bg=CLR_BG, padx=12, pady=10)
        body.pack(fill="both")

        left  = tk.Frame(body, bg=CLR_BG)
        right = tk.Frame(body, bg=CLR_BG)
        left.grid(row=0, column=0, sticky="n", padx=(0, 16))
        right.grid(row=0, column=1, sticky="n")

        # ── LEFT: Config ──────────────────────────────────────────────
        self._section(left, "🎼  Raga & Sa", 0)
        self._labeled_combo(left, "Raga", self.raga_var, list_ragas(), 1)
        self._labeled_combo(left, "Sa (Note)", self.sa_note_var,
                            list(NOTE_TO_MIDI.keys()), 2)

        self._section(left, "🥁  Tala", 3)

        # BPM row: label + slider + numeric readout
        tk.Label(left, text="BPM", bg=CLR_BG, fg=CLR_TEXT,
                 font=("Helvetica", 9)).grid(row=4, column=0, sticky="w")
        bpm_row = tk.Frame(left, bg=CLR_BG)
        bpm_row.grid(row=4, column=1, sticky="ew")
        tk.Scale(
            bpm_row, from_=40, to=200, variable=self.bpm_var,
            orient="horizontal", showvalue=False,
            bg=CLR_BG, fg=CLR_TEXT, highlightthickness=0,
            troughcolor=CLR_PANEL, activebackground=CLR_ACCENT,
            command=self._on_bpm_slider,
            length=140,
        ).pack(side="left")
        tk.Label(
            bpm_row, textvariable=self.bpm_label_var,
            bg=CLR_BG, fg=CLR_ACCENT,
            font=("Helvetica", 12, "bold"), width=4
        ).pack(side="left", padx=4)

        # Beats row
        tk.Label(left, text="Beats", bg=CLR_BG, fg=CLR_TEXT,
                 font=("Helvetica", 9)).grid(row=5, column=0, sticky="w")
        beats_sb = tk.Spinbox(
            left, from_=3, to=16, textvariable=self.beats_var,
            width=5, bg=CLR_PANEL, fg=CLR_TEXT,
            buttonbackground=CLR_PANEL,
            command=self._on_beats_change,
        )
        beats_sb.grid(row=5, column=1, sticky="w", pady=2)
        # Also fire on keyboard entry + focus-out so typing a number works
        beats_sb.bind("<Return>",    lambda _: self._on_beats_change())
        beats_sb.bind("<FocusOut>",  lambda _: self._on_beats_change())

        # Toggles row
        tgl_row = tk.Frame(left, bg=CLR_BG)
        tgl_row.grid(row=6, column=0, columnspan=2, sticky="w", pady=4)
        self._toggle(tgl_row, "Tala",   self.tala_var,   self._on_tala_toggle)
        self._toggle(tgl_row, "Drone",  self.drone_var,  self._on_drone_toggle)
        self._toggle(tgl_row, "Arpeggio", self.arpeggio_var, None)

        self._section(left, "🎚  Sensitivity", 7)
        self._slider_row(left, "Noise Gate",  self.noise_var,    0.001, 0.05,  8)
        self._slider_row(left, "Confidence",  self.conf_var,     0.3,   1.0,   9)
        self._slider_row(left, "Stability",   self.stability_var, 0.5,  0.95, 10)
        self._slider_row(left, "Velocity",    self.velocity_var,  40,   120,  11,
                         int_scale=True)

        # Start / Stop
        btn_row = tk.Frame(left, bg=CLR_BG)
        btn_row.grid(row=12, column=0, columnspan=2, pady=10)
        tk.Button(
            btn_row, text="▶  START", command=self._start,
            bg="#27ae60", fg="white", font=("Helvetica", 11, "bold"),
            relief="raised", bd=2,
            activebackground="#2ecc71", activeforeground="white",
            padx=16, pady=6, cursor="hand2",
        ).pack(side="left", padx=6)
        tk.Button(
            btn_row, text="■  STOP", command=self._stop,
            bg="#c0392b", fg="white", font=("Helvetica", 11, "bold"),
            relief="raised", bd=2,
            activebackground="#e74c3c", activeforeground="white",
            padx=16, pady=6, cursor="hand2",
        ).pack(side="left", padx=6)

        tk.Label(
            left, textvariable=self.status_var,
            bg=CLR_BG, fg=CLR_MUTED, font=("Helvetica", 9, "italic")
        ).grid(row=13, column=0, columnspan=2)

        # ── RIGHT: Live display ───────────────────────────────────────
        self._section(right, "🎤  Live", 0)

        disp = tk.Frame(right, bg=CLR_PANEL, padx=10, pady=8)
        disp.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0,8))
        for i, (lbl, var) in enumerate([
            ("Note",  self.note_var),
            ("Swara", self.swara_var),
            ("Chord", self.chord_var),
        ]):
            tk.Label(disp, text=lbl, bg=CLR_PANEL, fg=CLR_MUTED,
                     font=("Helvetica", 8)).grid(row=i, column=0, sticky="w")
            tk.Label(disp, textvariable=var, bg=CLR_PANEL, fg=CLR_TEXT,
                     font=("Helvetica", 13, "bold"), width=18,
                     anchor="w").grid(row=i, column=1, sticky="w")

        # Beat display
        self._section(right, "🥁  Beat", 2)
        self._beat_frame = tk.Frame(right, bg=CLR_BG)
        self._beat_frame.grid(row=3, column=0, columnspan=2,
                               sticky="ew", pady=(0, 8))
        self._build_beat_display(self.beats_var.get())

        # Pitch graph
        self._section(right, "📈  Pitch", 4)
        self.pitch_graph = tk.Canvas(
            right,
            width=self.graph_width, height=self.graph_height,
            bg="#0d0d1a", highlightthickness=1,
            highlightbackground=CLR_PANEL,
        )
        self.pitch_graph.grid(row=5, column=0, columnspan=2, pady=(0, 4))

    # ------------------------------------------------------------------
    def _build_beat_display(self, n: int):
        """Create n beat indicator labels."""
        for w in self._beat_buttons:
            w.destroy()
        self._beat_buttons.clear()
        self._beat_count   = n
        self._current_beat = -1

        for i in range(n):
            lbl = tk.Label(
                self._beat_frame,
                text=str(i + 1),
                width=3, height=1,
                bg=CLR_BEAT_OFF,
                fg=CLR_MUTED,
                font=("Helvetica", 9, "bold"),
                relief="flat",
            )
            lbl.grid(row=0, column=i, padx=2, pady=2)
            self._beat_buttons.append(lbl)

    # ==================================================================
    # Widget helpers
    # ==================================================================
    def _section(self, parent, title, row):
        tk.Label(
            parent, text=title,
            bg=CLR_BG, fg=CLR_ACCENT,
            font=("Helvetica", 10, "bold")
        ).grid(row=row, column=0, columnspan=2, sticky="w", pady=(10, 2))

    def _labeled_combo(self, parent, label, var, values, row):
        tk.Label(parent, text=label, bg=CLR_BG, fg=CLR_TEXT,
                 font=("Helvetica", 9)).grid(row=row, column=0, sticky="w")
        cb = ttk.Combobox(parent, textvariable=var, values=values,
                          state="readonly", width=16)
        cb.grid(row=row, column=1, sticky="w", pady=2)

    def _slider_row(self, parent, label, var, from_, to, row, int_scale=False):
        tk.Label(parent, text=label, bg=CLR_BG, fg=CLR_TEXT,
                 font=("Helvetica", 9)).grid(row=row, column=0, sticky="w")
        tk.Scale(
            parent, from_=from_, to=to, variable=var,
            orient="horizontal", showvalue=True,
            resolution=1 if int_scale else 0.001,
            bg=CLR_BG, fg=CLR_TEXT, highlightthickness=0,
            troughcolor=CLR_PANEL, activebackground=CLR_ACCENT,
            length=160,
        ).grid(row=row, column=1, sticky="w", pady=2)

    def _toggle(self, parent, label, var, cmd):
        tk.Checkbutton(
            parent, text=label, variable=var, command=cmd,
            bg=CLR_BG, fg=CLR_TEXT, selectcolor=CLR_PANEL,
            activebackground=CLR_BG, font=("Helvetica", 9),
        ).pack(side="left", padx=4)

    # ==================================================================
    # Live callbacks (wired AFTER build so widgets exist)
    # ==================================================================
    def _wire_live_callbacks(self):
        # BPM label syncs to var even when changed programmatically
        self.bpm_var.trace_add("write", lambda *_: self.bpm_label_var.set(
            str(self.bpm_var.get())
        ))

    def _on_bpm_slider(self, val):
        bpm = int(float(val))
        self.bpm_label_var.set(str(bpm))
        if self.on_bpm_change:
            self.on_bpm_change(bpm)

    def _on_beats_change(self):
        n = self.beats_var.get()
        self._build_beat_display(n)
        if self.on_beats_change:
            self.on_beats_change(n)

    def _on_drone_toggle(self):
        if self.on_toggle_drone:
            self.on_toggle_drone(self.drone_var.get())

    def _on_tala_toggle(self):
        if self.on_toggle_tala:
            self.on_toggle_tala(self.tala_var.get())

    # ==================================================================
    # Public update methods (called from main via root.after)
    # ==================================================================
    def update_beat(self, beat_index: int, total_beats: int):
        """Light up the current beat indicator."""
        # Rebuild if beat count changed
        if total_beats != self._beat_count:
            self._build_beat_display(total_beats)

        # Dim previous
        if 0 <= self._current_beat < len(self._beat_buttons):
            self._beat_buttons[self._current_beat].configure(
                bg=CLR_BEAT_OFF, fg=CLR_MUTED
            )

        # Light current
        if 0 <= beat_index < len(self._beat_buttons):
            color = CLR_BEAT_SAM if beat_index == 0 else CLR_BEAT_ON
            self._beat_buttons[beat_index].configure(
                bg=color, fg="white"
            )

        self._current_beat = beat_index

    def clear_beat(self):
        """Dim all beat indicators (tala toggled off)."""
        for btn in self._beat_buttons:
            btn.configure(bg=CLR_BEAT_OFF, fg=CLR_MUTED)
        self._current_beat = -1

    def update_display(self, note: str, swara: str, chord: str):
        self.note_var.set(note)
        self.swara_var.set(swara)
        self.chord_var.set(chord)

    def set_raga(self, raga):
        self.raga_set = raga.scale_semitones_set
        self.pitch_graph.delete("dot")   # clear old pitch history
        self.graph_x = 0
        self._draw_scale(raga)

    def update_pitch_graph(self, semitone):
        if semitone is None:
            return
        h   = self.graph_height
        x   = self.graph_x
        y   = h - int((semitone / 12) * h)
        color = CLR_GREEN if semitone in self.raga_set else CLR_ACCENT

        # Every dot gets the "dot" tag so canvas.move("dot",...) can find them
        self.pitch_graph.create_oval(
            x - 3, y - 3, x + 3, y + 3,
            fill=color, outline="", tags="dot"
        )

        self.graph_x += 4

        # When we reach the right edge, scroll everything left by one step
        # instead of clearing — this gives a true rolling ticker effect
        if self.graph_x >= self.graph_width:
            shift = 40   # scroll left in small jumps to keep it smooth
            self.pitch_graph.move("dot", -shift, 0)
            self.graph_x -= shift
            # Prune dots that have scrolled off the left edge
            for item in self.pitch_graph.find_withtag("dot"):
                coords = self.pitch_graph.coords(item)
                if coords and coords[2] < 0:   # right edge of oval < 0
                    self.pitch_graph.delete(item)

    def _draw_scale(self, raga):
        self.pitch_graph.delete("scale")
        h = self.graph_height
        for semitone in raga.scale_semitones:
            y = h - int((semitone / 12) * h)
            self.pitch_graph.create_line(
                0, y, self.graph_width, y,
                fill="#2a3a5a", dash=(3, 3), tags="scale"
            )
            swara = raga.swara_name_for_semitone(semitone)
            self.pitch_graph.create_text(
                4, y - 6, text=swara, fill="#4a6a9a",
                anchor="w", font=("Helvetica", 7), tags="scale"
            )

    # ==================================================================
    # Start / Stop
    # ==================================================================
    def _start(self):
        config = {
            "raga":       self.raga_var.get(),
            "sa_midi":    NOTE_TO_MIDI[self.sa_note_var.get()],
            "velocity":   self.velocity_var.get(),
            "drone":      self.drone_var.get(),
            "arpeggio":   self.arpeggio_var.get(),
            "noise_gate": self.noise_var.get(),
            "confidence": self.conf_var.get(),
            "stability":  self.stability_var.get(),
            "bpm":        self.bpm_var.get(),
            "beats":      self.beats_var.get(),
            "tala":       self.tala_var.get(),
        }
        self.status_var.set("🎤 Running")
        self.on_start(config)

    def _stop(self):
        self.status_var.set("Stopped")
        self.clear_beat()
        self.on_stop()

    def run(self):
        self.root.mainloop()
