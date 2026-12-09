# menu.py – menu state for the VCO
#
# Two-level menu structure
# ─────────────────────────
# MAIN menu – press cycles freely between all 3 items, never entering CONFIG:
#   FREQ   – tune the active output's logical frequency
#   STEP   – change the tuning step size
#   CONFIG – highlighted item; rotate (any direction) to enter sub-menu
#
# CONFIG sub-menu – press cycles through items; rotate or press EXIT to leave:
#   CAL    – global crystal calibration (ppb)
#   CLK    – select which Si5351 output is active (0-2)
#   IF     – set the intermediate frequency value
#   IF ON  – toggle IF mode on/off
#   OUT EN – toggle the active clock output on/off
#   EXIT   – press or rotate to return to main menu at FREQ
#
# Interaction summary:
#   Main menu:   press  → cycle FREQ / STEP / CONFIG
#                rotate → edit active item (or enter CONFIG if CONFIG highlighted)
#   Config menu: press  → cycle CAL / CLK / IF / IF ON / OUT EN / EXIT
#                rotate → edit active item (or exit if EXIT highlighted)
#
# State is captured in two fields:
#   self.context  – MAIN or CONFIG
#   self.mode     – current item within the active context

class Menu:
    # ── Context ──────────────────────────────────────────────────────
    MAIN   = 0
    CONFIG = 1

    # ── Main-menu mode indices ────────────────────────────────────────
    MAIN_FREQ   = 0
    MAIN_STEP   = 1
    MAIN_CONFIG = 2   # "enter config" sentinel
    _NUM_MAIN   = 3

    # ── Config-menu mode indices ──────────────────────────────────────
    CFG_CAL     = 0
    CFG_CLK     = 1
    CFG_IF      = 2
    CFG_IF_ON   = 3
    CFG_ENABLED = 4
    CFG_EXIT    = 5   # "exit config" sentinel
    _NUM_CFG    = 6

    VALID_STEPS = [1, 10, 100, 1000, 10000, 100000, 1000000]

    def __init__(self, settings):
        self.context = self.MAIN
        self.mode    = self.MAIN_FREQ
        self.cal     = settings.get("cal_ppb", 0)
        self.clk     = settings.get("clk", 0) % 3
        self.cat_active = False

        self.outputs = []
        for i in range(3):
            if i < len(settings.get("outputs", [])):
                o = settings["outputs"][i]
                freq    = o.get("freq",    7_000_000)
                step    = o.get("step",    1000)
                if_freq = o.get("if_freq", 0)
                if_on   = o.get("if_on",   False)
                enabled = o.get("enabled", True)
            else:
                freq    = 7_000_000
                step    = 1000
                if_freq = 0
                if_on   = False
                enabled = True
            if step not in self.VALID_STEPS:
                step = 1000
            self.outputs.append({
                "freq": freq, "step": step,
                "if_freq": if_freq, "if_on": if_on,
                "enabled": enabled,
            })

    # ------------------------------------------------------------------
    # Convenience properties – always refer to the active output
    # ------------------------------------------------------------------
    @property
    def freq(self):
        return self.outputs[self.clk]["freq"]

    @freq.setter
    def freq(self, value):
        self.outputs[self.clk]["freq"] = value

    @property
    def step(self):
        return self.outputs[self.clk]["step"]

    @step.setter
    def step(self, value):
        self.outputs[self.clk]["step"] = value

    @property
    def if_freq(self):
        return self.outputs[self.clk]["if_freq"]

    @if_freq.setter
    def if_freq(self, value):
        self.outputs[self.clk]["if_freq"] = value

    @property
    def if_on(self):
        return self.outputs[self.clk]["if_on"]

    @if_on.setter
    def if_on(self, value):
        self.outputs[self.clk]["if_on"] = value

    @property
    def enabled(self):
        return self.outputs[self.clk]["enabled"]

    @enabled.setter
    def enabled(self, value):
        self.outputs[self.clk]["enabled"] = value

    # ------------------------------------------------------------------
    # Actual Si5351 output frequency
    # ------------------------------------------------------------------
    def actual_freq(self, clk):
        """Return the frequency to program on Si5351 output *clk*.

        If IF mode is on:  actual = if_freq + logical
        Otherwise:         actual = logical
        Result is clamped to the Si5351 rated range.
        """
        o = self.outputs[clk]
        if o["if_on"] and o["if_freq"] > 0:
            f = o["if_freq"] + o["freq"]
        else:
            f = o["freq"]
        return max(1_000, min(160_000_000, f))

    # ------------------------------------------------------------------
    # Encoder actions
    # ------------------------------------------------------------------
    def rotate(self, delta):
        if self.context == self.MAIN:
            if self.mode == self.MAIN_FREQ:
                self.freq += delta * self.step
                self._clamp_freq()
            elif self.mode == self.MAIN_STEP:
                idx = self.VALID_STEPS.index(self.step)
                idx = max(0, min(len(self.VALID_STEPS) - 1, idx + delta))
                self.step = self.VALID_STEPS[idx]
            elif self.mode == self.MAIN_CONFIG:
                # Rotating while CONFIG is highlighted enters the sub-menu.
                # This keeps the main menu freely cyclable by press alone,
                # while still giving quick access to config when needed.
                self.context = self.CONFIG
                self.mode    = self.CFG_CAL

        else:  # CONFIG context
            if self.mode == self.CFG_CAL:
                self.cal += delta * 5
            elif self.mode == self.CFG_CLK:
                self.clk = (self.clk + delta) % 3
            elif self.mode == self.CFG_IF:
                self.if_freq = max(0, self.if_freq + delta * self.step)
            elif self.mode == self.CFG_IF_ON:
                self.if_on = not self.if_on
            elif self.mode == self.CFG_ENABLED:
                self.enabled = not self.enabled
            elif self.mode == self.CFG_EXIT:
                # Rotating on EXIT returns to main menu.
                self.context = self.MAIN
                self.mode    = self.MAIN_FREQ

    def press(self):
        if self.context == self.MAIN:
            # Press freely cycles all 3 main items without entering CONFIG.
            self.mode = (self.mode + 1) % self._NUM_MAIN

        else:  # CONFIG context
            if self.mode == self.CFG_EXIT:
                # Press on EXIT returns to main menu at FREQ.
                self.context = self.MAIN
                self.mode    = self.MAIN_FREQ
            else:
                self.mode = (self.mode + 1) % self._NUM_CFG

    # ------------------------------------------------------------------
    # CAT interface
    # ------------------------------------------------------------------
    def set_freq_by_clk(self, clk, hz):
        hz = max(1_000, min(160_000_000, hz))
        self.outputs[clk]["freq"] = hz

    def set_enabled_by_clk(self, clk, state):
        self.outputs[clk]["enabled"] = bool(state)

    # ------------------------------------------------------------------
    # Clamping
    # ------------------------------------------------------------------
    def _clamp_freq(self):
        self.outputs[self.clk]["freq"] = max(
            1_000, min(160_000_000, self.outputs[self.clk]["freq"])
        )
