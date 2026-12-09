#!/usr/bin/env python3
# app.py – Pico Control Panel  (main entry point)
#
# Run with:   python3 app.py
# Or:         python3 app.py --port /dev/ttyUSB0 --baud 9600
#
# ── Architecture ──────────────────────────────────────────────────────────────
#
#   app.py              ← you are here
#   pico_control/
#     serial_link.py    ← background RX thread + frame parser
#     theme.py          ← colour / font constants
#     base_panel.py     ← abstract base class for all feature panels
#     panels/
#       gpio_panel.py   ← GPIO 6 & 7 set/read
#       adc_panel.py    ← ADC channels 0-3 display
#       vfo_panel.py    ← Kenwood CAT VFO frequency display + raw console
#
# ── Adding a new feature panel ────────────────────────────────────────────────
#
#   1.  Create pico_control/panels/my_panel.py
#   2.  Subclass BasePanel; set TAB_LABEL; override build(), on_frame(),
#       on_connect(), on_disconnect()
#   3.  Add an entry to PANEL_REGISTRY below – that's it.
#
# ── Dependencies (Pi Zero 2W) ──────────────────────────────────────────────────
#
#   sudo apt install python3-tk
#   pip3 install pyserial

import argparse
import logging
import sys
import tkinter as tk
from tkinter import ttk, messagebox

from pico_control import theme
from pico_control.serial_link import SerialLink

# ── Panel registry – add new panels here ─────────────────────────────────────
#from pico_control.panels.gpio_panel import GPIOPanel
from pico_control.panels.adc_panel  import ADCPanel
from pico_control.panels.vfo_panel    import VFOPanel
from pico_control.panels.status_panel import StatusPanel

PANEL_REGISTRY = [
    StatusPanel,
    VFOPanel,
    ADCPanel,
]

# ── Defaults ──────────────────────────────────────────────────────────────────
DEFAULT_PORT  = "/dev/serial0"
DEFAULT_BAUD  = 9600
POLL_MS       = 50      # GUI serial poll interval
RECONNECT_MS  = 3000    # retry connection this often if disconnected


log = logging.getLogger(__name__)


# =============================================================================
class App(tk.Tk):
    def __init__(self, port: str, baud: int):
        super().__init__()

        self._port = port
        self._baud = baud
        self._link = SerialLink(port, baud)

        self.title("Pico Control Panel")
        self.resizable(True, True)
        self.minsize(560, 460)
        theme.apply_global(self)
        self._build_ui()
        self._panels: list = []
        self._add_panels()

        # Wire the serial link's frame dispatch to all panels
        self._link.add_callback(self._dispatch_frame)

        # Start GUI poll loop
        self._poll()

        # Attempt initial connection
        self._try_connect()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        # ── Title bar ─────────────────────────────────────────────────
        titlebar = tk.Frame(self, bg=theme.BG3, height=38)
        titlebar.pack(fill="x")
        titlebar.pack_propagate(False)

        tk.Label(
            titlebar,
            text="◈  PICO CONTROL PANEL",
            bg=theme.BG3, fg=theme.AMBER_GLOW,
            font=("Courier New", 13, "bold"),
            padx=12,
        ).pack(side="left", pady=6)

        # Connection status LED + label
        self._conn_led = theme.led(titlebar, theme.RED_BAD, size=12)
        self._conn_led.pack(side="right", padx=(0, 8), pady=12)

        self._conn_label = tk.Label(
            titlebar, text="DISCONNECTED",
            bg=theme.BG3, fg=theme.RED_BAD,
            font=theme.FONT_STATUS,
        )
        self._conn_label.pack(side="right", padx=(0, 4))

        # ── Connection bar ─────────────────────────────────────────────
        connbar = tk.Frame(self, bg=theme.BG3, bd=0)
        connbar.pack(fill="x")

        tk.Label(connbar, text="PORT:", bg=theme.BG3,
                 fg=theme.FG_DIM, font=theme.FONT_LABEL).pack(side="left", padx=(10, 2), pady=4)

        self._port_var = tk.StringVar(value=self._port)
        port_entry = tk.Entry(connbar, textvariable=self._port_var,
                              width=16, **theme.ENTRY_KW)
        port_entry.pack(side="left", padx=(0, 8), pady=4)

        tk.Label(connbar, text="BAUD:", bg=theme.BG3,
                 fg=theme.FG_DIM, font=theme.FONT_LABEL).pack(side="left", padx=(0, 2))

        self._baud_var = tk.StringVar(value=str(self._baud))
        baud_entry = tk.Entry(connbar, textvariable=self._baud_var,
                              width=7, **theme.ENTRY_KW)
        baud_entry.pack(side="left", padx=(0, 8))

        self._conn_btn = tk.Button(
            connbar, text="CONNECT",
            command=self._toggle_connect,
            **theme.BUTTON_KW,
        )
        self._conn_btn.pack(side="left", padx=4, pady=4)

        # Thin separator
        tk.Frame(self, bg=theme.BORDER, height=1).pack(fill="x")

        # ── Notebook (tabs) ────────────────────────────────────────────
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("Dark.TNotebook",
                         background=theme.BG,
                         borderwidth=0,
                         tabmargins=[0, 0, 0, 0])
        style.configure("Dark.TNotebook.Tab",
                         background=theme.BG3,
                         foreground=theme.FG_DIM,
                         font=theme.FONT_HEADING,
                         padding=[14, 5],
                         borderwidth=0)
        style.map("Dark.TNotebook.Tab",
                  background=[("selected", theme.BG2)],
                  foreground=[("selected", theme.AMBER_GLOW)])

        self._notebook = ttk.Notebook(self, style="Dark.TNotebook")
        self._notebook.pack(fill="both", expand=True, padx=0, pady=0)

        # ── Status bar ────────────────────────────────────────────────
        tk.Frame(self, bg=theme.BORDER, height=1).pack(fill="x")
        statusbar = tk.Frame(self, bg=theme.BG3)
        statusbar.pack(fill="x")

        self._status_var = tk.StringVar(value="Ready.")
        tk.Label(statusbar, textvariable=self._status_var,
                 bg=theme.BG3, fg=theme.FG_DIM,
                 font=theme.FONT_STATUS, anchor="w",
                 padx=10).pack(side="left", pady=3)

        tk.Label(statusbar, text="Pico VCO Control  v1.0",
                 bg=theme.BG3, fg=theme.FG_DIM,
                 font=theme.FONT_STATUS, anchor="e",
                 padx=10).pack(side="right", pady=3)

    def _add_panels(self):
        for PanelClass in PANEL_REGISTRY:
            try:
                panel = PanelClass(self._notebook, self._link)
                self._notebook.add(panel, text=f"  {panel.TAB_LABEL}  ")
                self._panels.append(panel)
            except Exception:
                log.exception("Failed to build panel %s", PanelClass.__name__)

    # ------------------------------------------------------------------
    # Serial connection management
    # ------------------------------------------------------------------

    def _try_connect(self):
        port = self._port_var.get().strip()
        baud = int(self._baud_var.get().strip())

        if self._link.connected:
            return

        # Recreate link if port/baud changed
        if port != self._link._port or baud != self._link._baud:
            self._link.disconnect()
            self._link = SerialLink(port, baud)
            self._link.add_callback(self._dispatch_frame)

        ok = self._link.connect()
        if ok:
            self._set_connected(True)
        else:
            self._set_connected(False)

    def _toggle_connect(self):
        if self._link.connected:
            self._link.disconnect()
            self._set_connected(False)
            self._status("Disconnected by user.")
        else:
            self._try_connect()

    def _set_connected(self, state: bool):
        if state:
            theme.led_set(self._conn_led, theme.GREEN_GOOD)
            self._conn_label.configure(text="CONNECTED", fg=theme.GREEN_GOOD)
            self._conn_btn.configure(text="DISCONNECT")
            self._status(f"Connected to {self._link._port} @ {self._link._baud} baud")
            for p in self._panels:
                p.on_connect()
        else:
            theme.led_set(self._conn_led, theme.RED_BAD)
            self._conn_label.configure(text="DISCONNECTED", fg=theme.RED_BAD)
            self._conn_btn.configure(text="CONNECT")
            for p in self._panels:
                p.on_disconnect()

    # ------------------------------------------------------------------
    # Poll loop
    # ------------------------------------------------------------------

    def _poll(self):
        """Called every POLL_MS ms – drains the serial RX queue."""
        if self._link.connected:
            self._link.poll()
        self.after(POLL_MS, self._poll)

    # ------------------------------------------------------------------
    # Frame dispatch
    # ------------------------------------------------------------------

    def _dispatch_frame(self, frame: dict):
        """Called on the GUI thread for every parsed frame."""
        for p in self._panels:
            try:
                p.on_frame(frame)
            except Exception:
                log.exception("Panel error on frame %r", frame)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _status(self, msg: str):
        self._status_var.set(msg)
        log.info(msg)

    def _on_close(self):
        self._link.disconnect()
        self.destroy()


# =============================================================================
def main():
    parser = argparse.ArgumentParser(description="Pico Control Panel")
    parser.add_argument("--port", default=DEFAULT_PORT,
                        help=f"Serial port (default: {DEFAULT_PORT})")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD,
                        help=f"Baud rate (default: {DEFAULT_BAUD})")
    parser.add_argument("--debug", action="store_true",
                        help="Enable debug logging to console")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )

    app = App(port=args.port, baud=args.baud)
    app.mainloop()


if __name__ == "__main__":
    main()
