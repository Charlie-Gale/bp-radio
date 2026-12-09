# panels/vfo_panel.py – VFO frequency display (read-only via Kenwood CAT)
#
# Queries FA; and FB; to read CLK0 and CLK1 frequencies from the Pico.
# Displays them as large phosphor-style readouts.
# Also shows the rig ID and a raw command console for development use.

import tkinter as tk
from pico_control.base_panel import BasePanel
from pico_control import theme


class VFOPanel(BasePanel):
    TAB_LABEL = "CAT"

    def build(self):
        self._connected = False

        # ── Frequency readouts ─────────────────────────────────────────
        hdr = tk.Frame(self, bg=theme.BG3)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Si5351 FREQUENCY MONITOR",
                 bg=theme.BG3, fg=theme.FG_DIM,
                 font=theme.FONT_HEADING, anchor="w",
                 padx=10, pady=6).pack(side="left")

        body = tk.Frame(self, bg=theme.BG2)
        body.pack(fill="both", expand=True, padx=12, pady=8)

        self._vfo_vars = {}
        for vfo, label, clk in [("A", "VFO-A  (CLK0)", "FA"),
                                  ("B", "VFO-B  (CLK1)", "FB")]:
            grp = theme.section_frame(body, label)
            grp.pack(fill="x", pady=6)
            inner = tk.Frame(grp, bg=theme.BG2)
            inner.pack(fill="x", padx=10, pady=8)

            hz_var = tk.StringVar(value="--- --- --- Hz")
            tk.Label(inner, textvariable=hz_var,
                     bg=theme.BG, fg=theme.AMBER_GLOW,
                     font=("Courier New", 20, "bold"),
                     anchor="e", padx=10, width=18).pack(side="left")

            mhz_var = tk.StringVar(value="")
            tk.Label(inner, textvariable=mhz_var,
                     bg=theme.BG2, fg=theme.FG_DIM,
                     font=theme.FONT_MONO, anchor="w",
                     padx=8).pack(side="left")

            self._vfo_vars[vfo] = {"hz": hz_var, "mhz": mhz_var}

        # ── Rig identity strip ─────────────────────────────────────────
        id_row = tk.Frame(body, bg=theme.BG2)
        id_row.pack(fill="x", pady=(4, 0))
        tk.Label(id_row, text="RIG ID:", bg=theme.BG2,
                 fg=theme.FG_DIM, font=theme.FONT_LABEL).pack(side="left")
        self._id_var = tk.StringVar(value="—")
        tk.Label(id_row, textvariable=self._id_var, bg=theme.BG2,
                 fg=theme.FG, font=theme.FONT_MONO).pack(side="left", padx=6)

        # ── Raw command console ────────────────────────────────────────
        console_grp = theme.section_frame(body, "RAW COMMAND CONSOLE")
        console_grp.pack(fill="x", pady=(12, 0))

        console_inner = tk.Frame(console_grp, bg=theme.BG2)
        console_inner.pack(fill="x", padx=8, pady=6)

        self._cmd_entry = tk.Entry(console_inner, width=28, **theme.ENTRY_KW)
        self._cmd_entry.pack(side="left", padx=(0, 6))
        self._cmd_entry.bind("<Return>", lambda e: self._send_raw())

        send_btn = tk.Button(console_inner, text="SEND",
                             command=self._send_raw, **theme.BUTTON_KW)
        send_btn.pack(side="left")

        # Response log
        log_frame = tk.Frame(console_grp, bg=theme.BG)
        log_frame.pack(fill="both", expand=True, padx=8, pady=(0, 6))

        scrollbar = tk.Scrollbar(log_frame)
        scrollbar.pack(side="right", fill="y")

        self._log = tk.Text(
            log_frame, height=6, bg=theme.BG, fg=theme.FG,
            font=theme.FONT_MONO, relief="flat",
            yscrollcommand=scrollbar.set,
            state="disabled",
        )
        self._log.pack(fill="both", expand=True)
        scrollbar.config(command=self._log.yview)
        self._log.tag_config("tx", foreground=theme.AMBER)
        self._log.tag_config("rx", foreground=theme.GREEN_GOOD)
        self._log.tag_config("err", foreground=theme.RED_BAD)

        # ── Bottom toolbar ─────────────────────────────────────────────
        toolbar = tk.Frame(self, bg=theme.BG3)
        toolbar.pack(fill="x", side="bottom")

        self._refresh_btn = tk.Button(
            toolbar, text="⟳  REFRESH",
            command=self._refresh,
            **theme.BUTTON_KW,
        )
        self._refresh_btn.pack(side="right", padx=10, pady=6)

        self.on_disconnect()

    # ------------------------------------------------------------------
    # BasePanel overrides
    # ------------------------------------------------------------------

    def on_connect(self):
        self._connected = True
        self._refresh_btn.configure(state="normal")
        self._refresh()

    def on_disconnect(self):
        self._connected = False
        self._refresh_btn.configure(state="disabled")
        for vfo in self._vfo_vars.values():
            vfo["hz"].set("--- --- --- Hz")
            vfo["mhz"].set("")
        self._id_var.set("—")

    def on_frame(self, frame: dict):
        ft = frame.get("type")

        if ft == "freq_reply":
            vfo = frame.get("vfo")
            hz  = frame.get("hz", 0)
            if vfo in self._vfo_vars:
                mhz = hz / 1_000_000
                self._vfo_vars[vfo]["hz"].set(self._fmt_hz(hz))
                self._vfo_vars[vfo]["mhz"].set(f"({mhz:.6f} MHz)")

        elif ft == "id_reply":
            self._id_var.set(f"TS-{frame.get('id', '?')} emulation")

        # Log everything to the raw console
        raw_str = frame.get("raw", "")
        if frame.get("type") not in ("freq_reply", "id_reply", "ps_reply"):
            # Only log truly raw / unknown frames here to avoid noise
            pass

    def log_tx(self, text: str):
        self._append_log(f"TX: {text}", "tx")

    def log_rx(self, text: str):
        self._append_log(f"RX: {text}", "rx")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _refresh(self):
        self.link.send("FA")
        self.link.send("FB")
        self.link.send("ID")

    def _send_raw(self):
        cmd = self._cmd_entry.get().strip()
        if not cmd:
            return
        self._append_log(f"TX: {cmd}", "tx")
        self.link.send(cmd)
        self._refresh() #************************************************************
        self._cmd_entry.delete(0, "end")

    def _append_log(self, text: str, tag: str = ""):
        self._log.configure(state="normal")
        self._log.insert("end", text + "\n", tag)
        self._log.see("end")
        self._log.configure(state="disabled")

    @staticmethod
    def _fmt_hz(hz: int) -> str:
        """Format Hz as  '14  225  000 Hz'  style with thin spaces."""
        s = f"{hz:,}".replace(",", " ")
        return f"{s} Hz"
