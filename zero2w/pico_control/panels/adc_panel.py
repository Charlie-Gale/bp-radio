# panels/adc_panel.py – ADC readout panel (channels 0-3)
#
# Polls each channel on demand or on a configurable auto-refresh timer.
# Displays millivolts, raw 16-bit value, and a horizontal bar graph.
# Parses the two-frame ADC reply (#ADCn=<mV>mV; then #ADCnRAW=<u16>;).

import tkinter as tk
from pico_control.base_panel import BasePanel
from pico_control import theme

ADC_CHANNELS  = [0, 1, 2]
VREF_MV       = 3300          # RP2040 ADC reference in mV
BAR_WIDTH_PX  = 240           # canvas width for the bar graph

# Auto-poll intervals available in the dropdown (ms)
POLL_INTERVALS = {
    "Off":    0,
    "500 ms": 500,
    "1 s":    1000,
    "2 s":    2000,
    "5 s":    5000,
}


class ADCPanel(BasePanel):
    TAB_LABEL = "ADC"

    def build(self):
        self._after_id   = None    # for the auto-poll timer
        self._poll_ms    = 0       # 0 = disabled
        self._connected  = False

        # ── Header ────────────────────────────────────────────────────
        hdr = tk.Frame(self, bg=theme.BG3)
        hdr.pack(fill="x")
        tk.Label(hdr, text="ADC INPUT MONITOR",
                 bg=theme.BG3, fg=theme.FG_DIM,
                 font=theme.FONT_HEADING, anchor="w",
                 padx=10, pady=6).pack(side="left")

        # ── Channel rows ───────────────────────────────────────────────
        self._chans = {}   # ch → {mv_var, raw_var, canvas, bar_rect}
        body = tk.Frame(self, bg=theme.BG2)
        body.pack(fill="both", expand=True, padx=12, pady=8)

        for ch in ADC_CHANNELS:
            grp = theme.section_frame(body, f"ADC{ch}  (GP{26 + ch})")
            grp.pack(fill="x", pady=4)

            inner = tk.Frame(grp, bg=theme.BG2)
            inner.pack(fill="x", padx=8, pady=6)

            # Voltage readout
            mv_var = tk.StringVar(value="  -.--- V")
            tk.Label(inner, textvariable=mv_var,
                     bg=theme.BG, fg=theme.AMBER_GLOW,
                     font=theme.FONT_MONO_XL,
                     width=10, anchor="e",
                     padx=6).pack(side="left")

            # Raw value
            raw_var = tk.StringVar(value="raw: -----")
            tk.Label(inner, textvariable=raw_var,
                     bg=theme.BG2, fg=theme.FG_DIM,
                     font=theme.FONT_STATUS,
                     width=14, anchor="w",
                     padx=6).pack(side="left")

            # Bar graph canvas
            cv = tk.Canvas(inner, width=BAR_WIDTH_PX, height=14,
                           bg=theme.BG, highlightthickness=1,
                           highlightbackground=theme.BORDER)
            cv.pack(side="left", padx=8)
            # Background track
            cv.create_rectangle(0, 0, BAR_WIDTH_PX, 14,
                                 fill=theme.BG3, outline="")
            # Foreground bar (starts at 0 width)
            bar = cv.create_rectangle(0, 2, 0, 12,
                                       fill=theme.AMBER, outline="")

            self._chans[ch] = {
                "mv_var":  mv_var,
                "raw_var": raw_var,
                "canvas":  cv,
                "bar":     bar,
            }

        # ── Bottom toolbar ─────────────────────────────────────────────
        toolbar = tk.Frame(self, bg=theme.BG3)
        toolbar.pack(fill="x", side="bottom")

        tk.Label(toolbar, text="AUTO-POLL:", bg=theme.BG3,
                 fg=theme.FG_DIM, font=theme.FONT_LABEL).pack(side="left", padx=(10, 4), pady=6)

        self._poll_var = tk.StringVar(value="Off")
        poll_menu = tk.OptionMenu(
            toolbar, self._poll_var,
            *POLL_INTERVALS.keys(),
            command=self._on_poll_change,
        )
        poll_menu.config(bg=theme.BG3, fg=theme.AMBER, activebackground=theme.AMBER_DARK,
                         activeforeground=theme.AMBER_GLOW, relief="flat",
                         font=theme.FONT_LABEL, highlightthickness=0, bd=0)
        poll_menu["menu"].config(bg=theme.BG3, fg=theme.AMBER, font=theme.FONT_LABEL)
        poll_menu.pack(side="left", pady=6)

        self._read_btn = tk.Button(
            toolbar, text="⟳  READ ALL",
            command=self._read_all,
            **theme.BUTTON_KW,
        )
        self._read_btn.pack(side="right", padx=10, pady=6)

        self.on_disconnect()

    # ------------------------------------------------------------------
    # BasePanel overrides
    # ------------------------------------------------------------------

    def on_connect(self):
        self._connected = True
        self._read_btn.configure(state="normal")
        self._read_all()
        # Restart auto-poll if it was set
        self._on_poll_change(self._poll_var.get())

    def on_disconnect(self):
        self._connected = False
        self._read_btn.configure(state="disabled")
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None
        for ch, w in self._chans.items():
            w["mv_var"].set("  -.--- V")
            w["raw_var"].set("raw: -----")
            w["canvas"].coords(w["bar"], 0, 2, 0, 12)

    def on_frame(self, frame: dict):
        ft = frame.get("type")

        if ft == "adc_mv":
            ch = frame.get("channel")
            mv = frame.get("mv", 0)
            if ch in self._chans:
                volts = mv / 1000.0
                self._chans[ch]["mv_var"].set(f"  {volts:5.3f} V")
                # Update bar graph
                bar_w = int(BAR_WIDTH_PX * mv / VREF_MV)
                bar_w = max(0, min(BAR_WIDTH_PX, bar_w))
                # Colour: green < 80%, yellow 80-95%, red > 95%
                pct = mv / VREF_MV
                colour = (theme.GREEN_GOOD  if pct < 0.80 else
                          theme.YELLOW_WARN if pct < 0.95 else
                          theme.RED_BAD)
                cv = self._chans[ch]["canvas"]
                cv.coords(self._chans[ch]["bar"], 0, 2, bar_w, 12)
                cv.itemconfig(self._chans[ch]["bar"], fill=colour)

        elif ft == "adc_raw":
            ch = frame.get("channel")
            raw = frame.get("raw", 0)
            if ch in self._chans:
                self._chans[ch]["raw_var"].set(f"raw:{raw:6d}")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _read_all(self):
        for ch in ADC_CHANNELS:
            self.link.send(f"#ADC{ch}?")

    def _on_poll_change(self, choice: str):
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None

        self._poll_ms = POLL_INTERVALS.get(choice, 0)
        if self._poll_ms > 0 and self._connected:
            self._schedule_poll()

    def _schedule_poll(self):
        self._read_all()
        if self._poll_ms > 0 and self._connected:
            self._after_id = self.after(self._poll_ms, self._schedule_poll)
