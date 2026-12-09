# panels/gpio_panel.py – GPIO 6 & 7 control panel
#
# Sends #GPIOx=0; / #GPIOx=1; to set outputs.
# Sends #GPIOx?; to read them back.
# Auto-refreshes on connect and every time the user clicks Refresh.

import tkinter as tk
from pico_control.base_panel import BasePanel
from pico_control import theme


# Which GPIO pins the Pico exposes over the extended protocol
GPIO_PINS = [6, 7]


class GPIOPanel(BasePanel):
    TAB_LABEL = "GPIO"

    def build(self):
        # Header row
        hdr = tk.Frame(self, bg=theme.BG3)
        hdr.pack(fill="x", padx=0, pady=0)
        tk.Label(hdr, text="GPIO OUTPUT CONTROL",
                 bg=theme.BG3, fg=theme.FG_DIM,
                 font=theme.FONT_HEADING, anchor="w",
                 padx=10, pady=6).pack(side="left")

        # One row per GPIO pin
        self._rows = {}   # pin → {button_on, button_off, led, status_var}

        body = tk.Frame(self, bg=theme.BG2)
        body.pack(fill="both", expand=True, padx=12, pady=12)

        for pin in GPIO_PINS:
            row = tk.Frame(body, bg=theme.BG2)
            row.pack(fill="x", pady=5)

            # Pin label
            tk.Label(row, text=f"GP{pin}", width=5,
                     bg=theme.BG2, fg=theme.FG_DIM,
                     font=theme.FONT_HEADING, anchor="w").pack(side="left", padx=(0, 8))

            # LED indicator
            led = theme.led(row, theme.FG_DIM, size=14)
            led.pack(side="left", padx=(0, 10))

            # Status text (0 / 1 / ?)
            sv = tk.StringVar(value="?")
            tk.Label(row, textvariable=sv, width=4,
                     bg=theme.BG, fg=theme.AMBER_GLOW,
                     font=theme.FONT_MONO_LG, anchor="e",
                     relief="flat", padx=6).pack(side="left", padx=(0, 14))

            # Buttons
            btn_off = tk.Button(row, text=" LOW ",
                                command=lambda p=pin: self._set(p, 0),
                                **theme.BUTTON_KW)
            btn_off.pack(side="left", padx=3)

            btn_on = tk.Button(row, text=" HIGH ",
                               command=lambda p=pin: self._set(p, 1),
                               **theme.BUTTON_KW)
            btn_on.pack(side="left", padx=3)

            self._rows[pin] = {
                "led":    led,
                "sv":     sv,
                "btn_on": btn_on,
                "btn_off":btn_off,
            }

        # Bottom toolbar
        toolbar = tk.Frame(self, bg=theme.BG3)
        toolbar.pack(fill="x", side="bottom", padx=0, pady=0)

        self._refresh_btn = tk.Button(
            toolbar, text="⟳  REFRESH",
            command=self._refresh_all,
            **theme.BUTTON_KW,
        )
        self._refresh_btn.pack(side="right", padx=10, pady=6)

        self._last_err = tk.Label(toolbar, text="", bg=theme.BG3,
                                   fg=theme.RED_BAD, font=theme.FONT_STATUS)
        self._last_err.pack(side="left", padx=10, pady=6)

        self.on_disconnect()   # start greyed-out

    # ------------------------------------------------------------------
    # BasePanel overrides
    # ------------------------------------------------------------------

    def on_connect(self):
        for pin, r in self._rows.items():
            r["btn_on"].configure(state="normal")
            r["btn_off"].configure(state="normal")
        self._refresh_btn.configure(state="normal")
        self._last_err.configure(text="")
        self._refresh_all()

    def on_disconnect(self):
        for pin, r in self._rows.items():
            r["sv"].set("?")
            theme.led_set(r["led"], theme.FG_DIM)
            r["btn_on"].configure(state="disabled")
            r["btn_off"].configure(state="disabled")
        self._refresh_btn.configure(state="disabled")

    def on_frame(self, frame: dict):
        if frame.get("type") != "gpio_reply":
            return

        pin   = frame.get("pin")
        value = frame.get("value", "?")

        if pin not in self._rows:
            return

        r = self._rows[pin]

        if value == "ERR":
            r["sv"].set("ERR")
            theme.led_set(r["led"], theme.RED_BAD)
            self._last_err.configure(text=f"GP{pin}: error from Pico")
        elif value in ("0", "1"):
            r["sv"].set(value)
            theme.led_set(r["led"],
                          theme.GREEN_GOOD if value == "1" else theme.FG_DIM)
            self._last_err.configure(text="")
        elif value == "OK":
            # Acknowledge of a set command – read back to confirm
            self.link.send(f"#GPIO{pin}?")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _set(self, pin: int, value: int):
        self.link.send(f"#GPIO{pin}={value}")

    def _refresh_all(self):
        for pin in GPIO_PINS:
            self.link.send(f"#GPIO{pin}?")
