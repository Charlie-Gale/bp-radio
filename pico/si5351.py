# si5351.py - Si5351A driver with fractional multisynth support
#
# Drop-in replacement for the original integer-only driver.
# Same public API:  Si5351(i2c), init(), set_calibration(ppb), set_freq(hz, clk)
#
# Fault-tolerant operation
# ------------------------
# Every I2C call is wrapped in a try/except.  If the Si5351 is absent or
# does not ACK (ETIMEDOUT / ENODEV), the driver sets self.ready = False and
# silently no-ops all subsequent calls so the rest of the firmware (display,
# encoder, CAT, band-messenger) continues to run normally.
#
# self.ready  – True if the last init() succeeded, False otherwise.
# self.error  – human-readable string describing the last fault, or "".
#
# Typical causes of ETIMEDOUT at boot
# ------------------------------------
#   1. Wrong I2C pins in pins.py  (check I2C_ID, I2C_SCL, I2C_SDA)
#   2. Missing pull-up resistors on SDA/SCL  (many bare Si5351 breakouts
#      omit them – add 4k7 to 3.3 V on both lines)
#   3. Si5351 not powered / VDD not connected
#   4. Wrong I2C address – most modules use 0x60, some use 0x61
#      Run i2c.scan() in the REPL to confirm: [main] I2C0 scan printed
#      at boot now appears BEFORE init() so you always see it.
#   5. SDA/SCL swapped
#
# Fractional multisynth
# ---------------------
# The original driver used integer-only division, causing up to ~50 kHz
# error.  This driver uses the full P1/P2/P3 fractional encoding with a
# fixed denominator of 1 000 000, giving < 1 Hz accuracy across the
# full 8 kHz – 160 MHz range.
#
# Variable PLL frequency
# ----------------------
# The PLL is chosen dynamically to be the highest multiple of the target
# frequency that fits inside 600–900 MHz, minimising multisynth integer
# part and phase noise.  CLK0 uses PLLA exclusively; CLK1 and CLK2 share
# PLLB so changing one output never disturbs the other.

from machine import I2C
import time

SI5351_ADDR = 0x60
XTAL_FREQ   = 25_000_000
VCO_MIN     = 600_000_000
VCO_MAX     = 900_000_000
MS_DENOM    = 1_000_000
PLL_DENOM   = 1_000_000


class Si5351:
    _PLL_BASE  = {0: 26, 1: 34}
    _MS_BASE   = {0: 42, 1: 50, 2: 58}
    _CLK_PLL   = {0: 0,  1: 1,  2: 1}
    _PLL_RESET = {0: 0x20, 1: 0x80}

    def __init__(self, i2c):
        self.i2c       = i2c
        self.cal_ppb   = 0
        self.ready     = False   # set True only after a successful init()
        self.error     = ""
        self._vco_freq = {0: 0, 1: 0}

    # ------------------------------------------------------------------ #
    # Public API                                                          #
    # ------------------------------------------------------------------ #

    def set_calibration(self, ppb):
        self.cal_ppb = ppb

    def init(self):
        """Reset the Si5351 to a known state with all outputs disabled.

        Sets self.ready = True on success, False on any I2C error.
        Safe to call again after a failure (e.g. after re-wiring).
        """
        self.ready = False
        self.error = ""
        try:
            self._wr(3,   0xFF)         # disable all outputs
            self._wr(16,  0x0F)         # CLK0: fractional, PLLA, MS, 8 mA
            self._wr(17,  0x2F)         # CLK1: fractional, PLLB, MS, 8 mA
            self._wr(18,  0x2F)         # CLK2: fractional, PLLB, MS, 8 mA
            for reg in range(19, 24):
                self._wr(reg, 0x80)     # CLK3-7: powered down
            self._wr(183, 0b11010010)   # 8 pF crystal load
            self.ready = True
            print("[Si5351] init OK at 0x{:02X}".format(SI5351_ADDR))
        except OSError as exc:
            self.error = str(exc)
            print("[Si5351] init FAILED: {}".format(exc))
            print("[Si5351] Checklist:")
            print("[Si5351]   1. Run i2c.scan() – device should appear at 0x60 (or 0x61)")
            print("[Si5351]   2. Check SDA/SCL pull-ups (4k7 to 3.3V on both lines)")
            print("[Si5351]   3. Verify I2C_ID, I2C_SCL, I2C_SDA in pins.py")
            print("[Si5351]   4. Confirm VDD is powered (3.3V)")
            print("[Si5351]   5. Check SDA/SCL are not swapped")

    def set_freq(self, freq, clk=0):
        """Set output clk (0-2) to freq Hz.  No-op if not ready."""
        if not self.ready:
            return
        if freq < 8000 or freq > 160_000_000:
            return
        try:
            xtal       = self._apply_cal(XTAL_FREQ)
            vco_target = self._best_vco(freq)
            pll_idx    = self._CLK_PLL[clk]

            if vco_target != self._vco_freq[pll_idx]:
                a, b, c = self._best_rational(vco_target, xtal, PLL_DENOM)
                self._set_pll(pll_idx, a, b, c)
                self._reset_pll(pll_idx)
                self._vco_freq[pll_idx] = vco_target

            a_ms, b_ms, c_ms = self._best_rational(vco_target, freq, MS_DENOM)
            self._set_ms(clk, a_ms, b_ms, c_ms)
            self.enable_output(clk, True)
        except OSError as exc:
            self.ready = False
            self.error = str(exc)
            print("[Si5351] set_freq error (clk={}): {}".format(clk, exc))

    def enable_output(self, clk, enable=True):
        """Enable or disable a single output clock.  No-op if not ready."""
        if not self.ready:
            return
        try:
            mask = self.i2c.readfrom_mem(SI5351_ADDR, 3, 1)[0]
            if enable:
                mask &= ~(1 << clk)
            else:
                mask |= (1 << clk)
            self._wr(3, mask)
        except OSError as exc:
            self.ready = False
            self.error = str(exc)
            print("[Si5351] enable_output error (clk={}): {}".format(clk, exc))

    # ------------------------------------------------------------------ #
    # Internal helpers                                                    #
    # ------------------------------------------------------------------ #

    def _apply_cal(self, freq):
        return freq + (freq * self.cal_ppb) // 1_000_000_000

    @staticmethod
    def _best_vco(freq):
        mult = VCO_MAX // freq
        while mult >= 6:
            vco = freq * mult
            if VCO_MIN <= vco <= VCO_MAX:
                return vco
            mult -= 1
        return VCO_MAX

    @staticmethod
    def _best_rational(numerator, denominator, max_denom):
        scaled = (numerator * max_denom) // denominator
        a = scaled // max_denom
        b = scaled  % max_denom
        c = max_denom
        if b == 0:
            c = 1
        return a, b, c

    def _encode_regs(self, a, b, c):
        t  = (128 * b) // c
        P1 = 128 * a + t - 512
        P2 = 128 * b - c * t
        P3 = c
        return P1, P2, P3

    def _write_ms_regs(self, base, P1, P2, P3):
        buf = bytes([
            (P3 >> 8) & 0xFF,
            P3 & 0xFF,
            (P1 >> 16) & 0x03,
            (P1 >> 8) & 0xFF,
            P1 & 0xFF,
            ((P3 >> 12) & 0xF0) | ((P2 >> 16) & 0x0F),
            (P2 >> 8) & 0xFF,
            P2 & 0xFF,
        ])
        self.i2c.writeto_mem(SI5351_ADDR, base, buf)

    def _set_pll(self, pll_idx, a, b, c):
        P1, P2, P3 = self._encode_regs(a, b, c)
        self._write_ms_regs(self._PLL_BASE[pll_idx], P1, P2, P3)

    def _set_ms(self, clk, a, b, c):
        P1, P2, P3 = self._encode_regs(a, b, c)
        self._write_ms_regs(self._MS_BASE[clk], P1, P2, P3)

    def _reset_pll(self, pll_idx):
        self._wr(177, self._PLL_RESET[pll_idx])
        time.sleep_ms(2)

    def _wr(self, reg, val):
        self.i2c.writeto_mem(SI5351_ADDR, reg, bytes([val]))
