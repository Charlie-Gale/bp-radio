# panels/status_panel.py – System Status & Control Tab

PICO_GPIO_LABELS = {6: "GP6", 7: "GP7"}
PI_GPIO_LABELS   = {22: "GPIO1", 23: "GPIO2", 24: "GPIO3",
                    25: "GPIO4", 26: "GPIO5", 27: "PTT"}
PI_GPIO_PINS     = [22, 23, 24, 25, 26, 27]
PICO_GPIO_PINS   = [6, 7]
CLK_LABELS       = {0: "CLK0 (VFO-A)", 1: "CLK1 (VFO-B)", 2: "CLK2  (BFO)"}
AUTO_REFRESH_MS  = 2000

# Column widths (characters) for the clock grid – keeps all three rows aligned
_COL_LABEL  = 14   # "CLK0 (VFO-A)"
_COL_READOUT = 14  # "7,100,000"
_COL_UNIT    = 3   # "Hz"
_COL_ENTRY   = 12  # entry box

import tkinter as tk
import logging
from pico_control.base_panel import BasePanel
from pico_control import theme

log = logging.getLogger(__name__)


def _read_pi_gpio(bcm):
    path = "/sys/class/gpio/gpio{}/value".format(bcm)
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        try:
            with open("/sys/class/gpio/export", "w") as f:
                f.write(str(bcm))
            with open("/sys/class/gpio/gpio{}/direction".format(bcm), "w") as f:
                f.write("in")
            with open("/sys/class/gpio/gpio{}/value".format(bcm)) as f:
                return f.read().strip()
        except Exception:
            return "?"


def _set_pi_gpio(bcm, value):
    base = "/sys/class/gpio/gpio{}".format(bcm)
    try:
        try:
            open("{}/value".format(base)).close()
        except FileNotFoundError:
            with open("/sys/class/gpio/export", "w") as f:
                f.write(str(bcm))
        with open("{}/direction".format(base), "w") as f:
            f.write("out")
        with open("{}/value".format(base), "w") as f:
            f.write(str(value))
        return True
    except Exception as exc:
        log.warning("Pi GPIO %d set error: %s", bcm, exc)
        return False


class StatusPanel(BasePanel):
    TAB_LABEL = "Status"

    def build(self):
        self._connected = False
        self._after_id  = None

        # ── Scrollable canvas ──────────────────────────────────────────
        outer = tk.Frame(self, bg=theme.BG2)
        outer.pack(fill="both", expand=True)

        vsb = tk.Scrollbar(outer, orient="vertical")
        vsb.pack(side="right", fill="y")

        canvas = tk.Canvas(outer, bg=theme.BG2, highlightthickness=0,
                           yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.config(command=canvas.yview)

        self._inner = tk.Frame(canvas, bg=theme.BG2)
        win_id = canvas.create_window((0, 0), window=self._inner, anchor="nw")
        self._inner.bind("<Configure>",
                         lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfig(win_id, width=e.width))

        pad = {"padx": 12, "pady": 6}

        # ── Si5351 Clocks ─────────────────────────────────────────────
        clk_frame = theme.section_frame(self._inner, "Si5351 CLOCK OUTPUTS")
        clk_frame.pack(fill="x", **pad)
        self._clk_rows = {}
        for clk in (0, 1, 2):
            self._build_clk_row(clk_frame, clk)

        # ── Pico GPIO ─────────────────────────────────────────────────
        pico_frame = theme.section_frame(self._inner, "PICO GPIO")
        pico_frame.pack(fill="x", **pad)
        self._pico_gpio_rows = {}
        for pin in PICO_GPIO_PINS:
            self._build_pico_gpio_row(pico_frame, pin)

        # ── Pi Zero 2W GPIO ───────────────────────────────────────────
        pi_frame = theme.section_frame(self._inner, "Pi Zero 2W GPIO  (BCM)")
        pi_frame.pack(fill="x", **pad)
        self._pi_gpio_rows = {}
        for bcm in PI_GPIO_PINS:
            self._build_pi_gpio_row(pi_frame, bcm)

        # ── I2C1 / Band / Filter status ───────────────────────────────
        info_frame = theme.section_frame(self._inner, "I2C1 / BAND STATUS")
        info_frame.pack(fill="x", **pad)
        info_inner = tk.Frame(info_frame, bg=theme.BG2)
        info_inner.pack(fill="x", padx=8, pady=6)

        rows = [("I2C1:", "i2c1"), ("Devices:", "i2c1_dev"),
                ("Band:",  "band"), ("Filter:",  "filter")]
        self._info_vars = {}
        self._i2c1_led  = None
        for r, (lbl, key) in enumerate(rows):
            tk.Label(info_inner, text=lbl, width=10,
                     bg=theme.BG2, fg=theme.FG_DIM,
                     font=theme.FONT_HEADING, anchor="w").grid(
                         row=r, column=0, sticky="w", pady=3)
            if key == "i2c1":
                self._i2c1_led = theme.led(info_inner, theme.FG_DIM, size=14)
                self._i2c1_led.grid(row=r, column=1, padx=(0, 8))
            sv = tk.StringVar(value="\u2014")
            fg = theme.AMBER_GLOW if key == "band" else (
                 theme.GREEN_GOOD  if key == "filter" else theme.FG)
            tk.Label(info_inner, textvariable=sv,
                     bg=theme.BG2, fg=fg,
                     font=theme.FONT_MONO, anchor="w").grid(
                         row=r, column=2, sticky="w")
            self._info_vars[key] = sv

        # ── Bottom toolbar ─────────────────────────────────────────────
        toolbar = tk.Frame(self, bg=theme.BG3)
        toolbar.pack(fill="x", side="bottom")
        self._refresh_btn = tk.Button(
            toolbar, text="\u27f3  REFRESH ALL",
            command=self._refresh_all, **theme.BUTTON_KW)
        self._refresh_btn.pack(side="right", padx=10, pady=6)
        self._status_lbl = tk.Label(
            toolbar, text="", bg=theme.BG3, fg=theme.FG_DIM,
            font=theme.FONT_STATUS)
        self._status_lbl.pack(side="left", padx=10, pady=6)

        self.on_disconnect()

    # ------------------------------------------------------------------
    # Clock row builder  –  uses grid so every column lines up exactly
    # ------------------------------------------------------------------

    def _build_clk_row(self, parent, clk):
        """Two grid rows per clock inside a shared grid container.

        Row 0:  LABEL | readout | Hz | entry | SET | led | ENABLE | DISABLE
        Row 1:  IF:   | readout | Hz | entry | SET IF | IF ON | IF OFF
        Row 2:  thin separator line
        """
        grp = tk.Frame(parent, bg=theme.BG2)
        grp.pack(fill="x", padx=8, pady=(6, 2))

        # ── column 0: fixed-width label ───────────────────────────────
        # ── column 1: fixed-width amber readout ──────────────────────
        # ── column 2: "Hz" unit ───────────────────────────────────────
        # ── column 3: entry box ───────────────────────────────────────
        # ── column 4+: buttons (not fixed, let them wrap naturally) ───

        # Row 0 – frequency
        tk.Label(grp, text=CLK_LABELS[clk], width=_COL_LABEL,
                 bg=theme.BG2, fg=theme.FG_DIM,
                 font=theme.FONT_HEADING, anchor="w").grid(
                     row=0, column=0, sticky="w", padx=(0, 4))

        freq_var = tk.StringVar(value="---")
        tk.Label(grp, textvariable=freq_var, width=_COL_READOUT,
                 bg=theme.BG, fg=theme.AMBER_GLOW,
                 font=theme.FONT_MONO_LG, anchor="e", padx=4).grid(
                     row=0, column=1, sticky="ew", padx=(0, 2))

        tk.Label(grp, text="Hz", width=_COL_UNIT,
                 bg=theme.BG2, fg=theme.FG_DIM,
                 font=theme.FONT_LABEL, anchor="w").grid(
                     row=0, column=2, sticky="w", padx=(0, 6))

        entry_var = tk.StringVar()
        entry = tk.Entry(grp, textvariable=entry_var,
                         width=_COL_ENTRY, **theme.ENTRY_KW)
        entry.grid(row=0, column=3, sticky="w", padx=(0, 4))

        def _send_clk(c, ev):
            try:
                hz = int(ev.get().strip())
            except ValueError:
                return
            self.link.send("#CLK{}={}".format(c, hz))
            self.after(300, self._refresh_clocks)

        btn_set = tk.Button(grp, text="SET",
                            command=lambda c=clk, ev=entry_var: _send_clk(c, ev),
                            **theme.BUTTON_KW)
        btn_set.grid(row=0, column=4, padx=(0, 8))
        entry.bind("<Return>", lambda e, c=clk, ev=entry_var: _send_clk(c, ev))

        en_led = theme.led(grp, theme.GREEN_GOOD, size=12)
        en_led.grid(row=0, column=5, padx=(0, 4))

        btn_en = tk.Button(grp, text="ENABLE",
                           command=lambda c=clk: self._clk_enable(c, True),
                           **theme.BUTTON_KW)
        btn_en.grid(row=0, column=6, padx=2)

        btn_dis = tk.Button(grp, text="DISABLE",
                            command=lambda c=clk: self._clk_enable(c, False),
                            **theme.BUTTON_KW)
        btn_dis.grid(row=0, column=7, padx=2)

        # Row 1 – IF frequency (columns 0-3 aligned with row 0)
        tk.Label(grp, text="  IF:", width=_COL_LABEL,
                 bg=theme.BG2, fg=theme.FG_DIM,
                 font=theme.FONT_LABEL, anchor="w").grid(
                     row=1, column=0, sticky="w", padx=(0, 4), pady=(2, 0))

        if_var = tk.StringVar(value="---")
        if_lbl = tk.Label(grp, textvariable=if_var, width=_COL_READOUT,
                          bg=theme.BG, fg=theme.FG_DIM,
                          font=theme.FONT_MONO_LG, anchor="e", padx=4)
        if_lbl.grid(row=1, column=1, sticky="ew", padx=(0, 2), pady=(2, 0))

        tk.Label(grp, text="Hz", width=_COL_UNIT,
                 bg=theme.BG2, fg=theme.FG_DIM,
                 font=theme.FONT_LABEL, anchor="w").grid(
                     row=1, column=2, sticky="w", padx=(0, 6), pady=(2, 0))

        if_entry_var = tk.StringVar()
        if_entry = tk.Entry(grp, textvariable=if_entry_var,
                            width=_COL_ENTRY, **theme.ENTRY_KW)
        if_entry.grid(row=1, column=3, sticky="w", padx=(0, 4), pady=(2, 0))

        def _send_if(c, ev):
            try:
                hz = int(ev.get().strip())
            except ValueError:
                return
            self.link.send("#CLK{}IF={}".format(c, hz))
            self.after(300, self._refresh_clocks)

        btn_if_set = tk.Button(grp, text="SET IF",
                               command=lambda c=clk, ev=if_entry_var: _send_if(c, ev),
                               **theme.BUTTON_KW)
        btn_if_set.grid(row=1, column=4, padx=(0, 8), pady=(2, 0))
        if_entry.bind("<Return>", lambda e, c=clk, ev=if_entry_var: _send_if(c, ev))

        btn_if_on = tk.Button(grp, text="IF ON",
                              command=lambda c=clk: self._clk_if_enable(c, True),
                              **theme.BUTTON_KW)
        btn_if_on.grid(row=1, column=5, columnspan=2, padx=2, pady=(2, 0))

        btn_if_off = tk.Button(grp, text="IF OFF",
                               command=lambda c=clk: self._clk_if_enable(c, False),
                               **theme.BUTTON_KW)
        btn_if_off.grid(row=1, column=7, padx=2, pady=(2, 0))

        # Row 2 – thin separator
        tk.Frame(grp, bg=theme.BORDER, height=1).grid(
            row=2, column=0, columnspan=8, sticky="ew", pady=(6, 0))

        self._clk_rows[clk] = {
            "freq_var":     freq_var,
            "entry_var":    entry_var,
            "if_var":       if_var,
            "if_lbl":       if_lbl,
            "if_entry_var": if_entry_var,
            "btn_set":      btn_set,
            "entry":        entry,
            "btn_en":       btn_en,
            "btn_dis":      btn_dis,
            "en_led":       en_led,
            "btn_if_set":   btn_if_set,
            "if_entry":     if_entry,
            "btn_if_on":    btn_if_on,
            "btn_if_off":   btn_if_off,
        }

    # ------------------------------------------------------------------
    # GPIO row builders (unchanged)
    # ------------------------------------------------------------------

    def _build_pico_gpio_row(self, parent, pin):
        row = tk.Frame(parent, bg=theme.BG2)
        row.pack(fill="x", padx=8, pady=4)
        label = PICO_GPIO_LABELS.get(pin, "GP{}".format(pin))
        tk.Label(row, text=label, width=10,
                 bg=theme.BG2, fg=theme.FG_DIM,
                 font=theme.FONT_HEADING, anchor="w").pack(side="left")
        led = theme.led(row, theme.FG_DIM, size=14)
        led.pack(side="left", padx=(0, 8))
        sv = tk.StringVar(value="?")
        tk.Label(row, textvariable=sv, width=3,
                 bg=theme.BG, fg=theme.AMBER_GLOW,
                 font=theme.FONT_MONO_LG, anchor="e", padx=6).pack(
                     side="left", padx=(0, 12))
        btn_lo = tk.Button(row, text=" LOW ",
                           command=lambda p=pin: self.link.send("#GPIO{}=0".format(p)),
                           **theme.BUTTON_KW)
        btn_lo.pack(side="left", padx=2)
        btn_hi = tk.Button(row, text=" HIGH ",
                           command=lambda p=pin: self.link.send("#GPIO{}=1".format(p)),
                           **theme.BUTTON_KW)
        btn_hi.pack(side="left", padx=2)
        self._pico_gpio_rows[pin] = {"led": led, "sv": sv,
                                     "btn_lo": btn_lo, "btn_hi": btn_hi}

    def _build_pi_gpio_row(self, parent, bcm):
        row = tk.Frame(parent, bg=theme.BG2)
        row.pack(fill="x", padx=8, pady=4)
        label = PI_GPIO_LABELS.get(bcm, "GPIO{}".format(bcm))
        tk.Label(row, text=label, width=10,
                 bg=theme.BG2, fg=theme.FG_DIM,
                 font=theme.FONT_HEADING, anchor="w").pack(side="left")
        led = theme.led(row, theme.FG_DIM, size=14)
        led.pack(side="left", padx=(0, 8))
        sv = tk.StringVar(value="?")
        tk.Label(row, textvariable=sv, width=3,
                 bg=theme.BG, fg=theme.AMBER_GLOW,
                 font=theme.FONT_MONO_LG, anchor="e", padx=6).pack(
                     side="left", padx=(0, 12))
        btn_lo = tk.Button(row, text=" LOW ",
                           command=lambda b=bcm: self._set_pi_gpio_action(b, 0),
                           **theme.BUTTON_KW)
        btn_lo.pack(side="left", padx=2)
        btn_hi = tk.Button(row, text=" HIGH ",
                           command=lambda b=bcm: self._set_pi_gpio_action(b, 1),
                           **theme.BUTTON_KW)
        btn_hi.pack(side="left", padx=2)
        self._pi_gpio_rows[bcm] = {"led": led, "sv": sv,
                                   "btn_lo": btn_lo, "btn_hi": btn_hi}

    # ------------------------------------------------------------------
    # BasePanel overrides
    # ------------------------------------------------------------------

    def on_connect(self):
        self._connected = True
        self._refresh_btn.configure(state="normal")
        for r in self._clk_rows.values():
            for key in ("btn_set", "entry", "btn_en", "btn_dis",
                        "btn_if_set", "if_entry", "btn_if_on", "btn_if_off"):
                r[key].configure(state="normal")
        for r in self._pico_gpio_rows.values():
            r["btn_lo"].configure(state="normal")
            r["btn_hi"].configure(state="normal")
        for r in self._pi_gpio_rows.values():
            r["btn_lo"].configure(state="normal")
            r["btn_hi"].configure(state="normal")
        # Delay the first refresh by 200 ms so the serial link has time to
        # settle and the Pico has finished sending any boot output.
        self.after(200, self._refresh_all)
        self._schedule_auto_refresh()

    def on_disconnect(self):
        self._connected = False
        self._cancel_auto_refresh()
        self._refresh_btn.configure(state="disabled")
        for r in self._clk_rows.values():
            r["freq_var"].set("---")
            r["if_var"].set("---")
            r["if_lbl"].configure(fg=theme.FG_DIM)
            theme.led_set(r["en_led"], theme.FG_DIM)
            for key in ("btn_set", "entry", "btn_en", "btn_dis",
                        "btn_if_set", "if_entry", "btn_if_on", "btn_if_off"):
                r[key].configure(state="disabled")
        for r in self._pico_gpio_rows.values():
            r["sv"].set("?")
            theme.led_set(r["led"], theme.FG_DIM)
            r["btn_lo"].configure(state="disabled")
            r["btn_hi"].configure(state="disabled")
        for r in self._pi_gpio_rows.values():
            r["sv"].set("?")
            theme.led_set(r["led"], theme.FG_DIM)
            r["btn_lo"].configure(state="disabled")
            r["btn_hi"].configure(state="disabled")
        for sv in self._info_vars.values():
            sv.set("\u2014")
        if self._i2c1_led:
            theme.led_set(self._i2c1_led, theme.FG_DIM)

    def on_frame(self, frame):
        ft = frame.get("type")

        if ft == "clk_reply":
            clk = frame.get("clk")
            if clk in self._clk_rows:
                self._clk_rows[clk]["freq_var"].set(
                    "{:,}".format(frame.get("hz", 0)))

        elif ft == "clk_ack":
            # Frequency SET acknowledged – re-query to confirm new value
            clk = frame.get("clk")
            if clk in self._clk_rows:
                self.link.send("#CLK{}?".format(clk))

        elif ft == "clk_en_ack":
            # ENABLE/DISABLE acknowledged – update LED immediately
            clk     = frame.get("clk")
            enabled = frame.get("enable", True)
            if clk in self._clk_rows:
                theme.led_set(self._clk_rows[clk]["en_led"],
                              theme.GREEN_GOOD if enabled else theme.RED_BAD)

        elif ft == "clk_if_reply":
            # IF frequency readout; green when IF mode is on, dim when off
            clk = frame.get("clk")
            if clk in self._clk_rows:
                r = self._clk_rows[clk]
                r["if_var"].set("{:,}".format(frame.get("hz", 0)))
                r["if_lbl"].configure(
                    fg=theme.GREEN_GOOD if frame.get("if_on") else theme.FG_DIM)

        elif ft in ("clk_if_ack", "clk_ifmode_ack"):
            # IF freq set / IF mode toggle acknowledged – re-query to confirm
            clk = frame.get("clk")
            if clk in self._clk_rows:
                self.link.send("#CLK{}IF?".format(clk))

        elif ft == "gpio_reply":
            pin   = frame.get("pin")
            value = frame.get("value", "?")
            if pin in self._pico_gpio_rows:
                r = self._pico_gpio_rows[pin]
                if value in ("0", "1"):
                    r["sv"].set(value)
                    theme.led_set(r["led"],
                                  theme.GREEN_GOOD if value == "1" else theme.FG_DIM)
                elif value == "OK":
                    self.link.send("#GPIO{}?".format(pin))
                else:
                    r["sv"].set("ERR")
                    theme.led_set(r["led"], theme.RED_BAD)

        elif ft == "status_reply":
            self._handle_status(frame.get("data", {}))

    # ------------------------------------------------------------------
    # Status reply handler
    # ------------------------------------------------------------------

    def _handle_status(self, data):
        # I2C1
        i2c1_enabled = data.get("i2c1_enabled", False)
        i2c1_status  = data.get("i2c1_status",  "DISABLED")
        i2c1_devices = data.get("i2c1_devices", [])

        self._info_vars["i2c1"].set(i2c1_status)
        if not i2c1_enabled:
            theme.led_set(self._i2c1_led, theme.FG_DIM)
        elif "OK" in i2c1_status:
            theme.led_set(self._i2c1_led, theme.GREEN_GOOD)
        elif "WARN" in i2c1_status or "ERROR" in i2c1_status:
            theme.led_set(self._i2c1_led, theme.RED_BAD)
        else:
            theme.led_set(self._i2c1_led, theme.YELLOW_WARN)

        self._info_vars["i2c1_dev"].set(
            ", ".join("0x{:02X}".format(a) for a in i2c1_devices)
            if i2c1_devices else "none")

        band = data.get("band", "")
        self._info_vars["band"].set(band or "\u2014")
        self._info_vars["filter"].set(data.get("filter", "") or "\u2014")

        # GPIO state from status blob
        for pin, key in ((6, "gpio6"), (7, "gpio7")):
            val = data.get(key)
            if val is not None and pin in self._pico_gpio_rows:
                r = self._pico_gpio_rows[pin]
                r["sv"].set(str(val))
                theme.led_set(r["led"],
                              theme.GREEN_GOOD if int(val) == 1 else theme.FG_DIM)

        # Clock data is no longer in the STATUS reply (removed to keep the
        # JSON under the Pico's 256-byte UART TX buffer limit).
        # Clock frequencies and IF values are populated by individual
        # #CLKn? and #CLKnIF? queries sent in _refresh_clocks().

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _clk_enable(self, clk, state):
        self.link.send("#CLK{}{}".format(clk, "ON" if state else "OFF"))
        self.after(300, self._refresh_all)

    def _clk_if_enable(self, clk, state):
        self.link.send("#CLK{}IF{}".format(clk, "ON" if state else "OFF"))
        self.after(300, self._refresh_all)

    def _set_pi_gpio_action(self, bcm, value):
        ok = _set_pi_gpio(bcm, value)
        self._read_pi_gpios()
        self._status_lbl.configure(
            text="GPIO{} -> {} {}".format(bcm, value, "OK" if ok else "ERR"),
            fg=theme.GREEN_GOOD if ok else theme.RED_BAD)

    def _refresh_clocks(self):
        for clk in (0, 1, 2):
            self.link.send("#CLK{}?".format(clk))
            self.link.send("#CLK{}IF?".format(clk))

    def _refresh_pico_gpios(self):
        for pin in PICO_GPIO_PINS:
            self.link.send("#GPIO{}?".format(pin))

    def _read_pi_gpios(self):
        for bcm in PI_GPIO_PINS:
            val = _read_pi_gpio(bcm)
            r = self._pi_gpio_rows[bcm]
            r["sv"].set(val)
            if   val == "1": theme.led_set(r["led"], theme.GREEN_GOOD)
            elif val == "0": theme.led_set(r["led"], theme.FG_DIM)
            else:            theme.led_set(r["led"], theme.YELLOW_WARN)

    def _refresh_all(self):
        if not self._connected:
            return
        # #STATUS? gives clocks, GPIOs, band, and IF state in one round-trip.
        # Individual #CLKn? queries follow immediately as a belt-and-braces
        # fallback so CLK0 is always populated even if the status JSON is large
        # and arrives out of order relative to other frames.
        self.link.send("#STATUS?")
        self._refresh_clocks()
        self._refresh_pico_gpios()
        self._read_pi_gpios()
        self._status_lbl.configure(text="Refreshed.", fg=theme.FG_DIM)

    # ------------------------------------------------------------------
    # Auto-refresh timer
    # ------------------------------------------------------------------

    def _schedule_auto_refresh(self):
        if self._connected:
            self._after_id = self.after(AUTO_REFRESH_MS, self._auto_refresh_tick)

    def _cancel_auto_refresh(self):
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _auto_refresh_tick(self):
        if self._connected:
            self._refresh_all()
            self._schedule_auto_refresh()
