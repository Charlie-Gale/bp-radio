# encoder.py – quadrature rotary encoder with push-button
#
# Quadrature detection uses a 4-state Gray-code state machine that fires
# exactly once per physical detent, regardless of noise or missed edges.
#
# How it works:
#   A standard quadrature encoder steps through states in Gray-code order:
#     CW:  00 → 01 → 11 → 10 → 00 → …
#     CCW: 00 → 10 → 11 → 01 → 00 → …
#   Most encoders have one detent (click) per full 4-state cycle.
#
#   We track two things:
#     self._state  – the last *valid* state we observed (only updated on
#                    transitions that are legal Gray-code neighbours).
#                    Illegal transitions (noise / missed edges) are ignored
#                    and do NOT corrupt _state.
#     self._accum  – a signed accumulator of quarter-steps.  Each valid
#                    Gray-code transition adds +1 (CW) or -1 (CCW).  When
#                    the accumulator reaches +4 or -4 we have completed one
#                    full cycle (= one physical detent), so we fire the
#                    callback and reset.  Partial motion in the opposite
#                    direction cancels out naturally.
#
# Button presses are debounced with a 200 ms dead-time.

from machine import Pin
import time


class Encoder:
    # Legal single-step Gray-code neighbours.
    # Key = (old_state << 2) | new_state
    # Value = +1 (CW quarter-step) or -1 (CCW quarter-step)
    _STEP = {
        # old  new
        0b00_01: +1,   # 0 → 1
        0b01_11: +1,   # 1 → 3
        0b11_10: +1,   # 3 → 2
        0b10_00: +1,   # 2 → 0  (wraps)

        0b01_00: -1,   # 1 → 0
        0b11_01: -1,   # 3 → 1
        0b10_11: -1,   # 2 → 3
        0b00_10: -1,   # 0 → 2  (wraps)
    }

    def __init__(self, a, b, sw, rotate_cb, press_cb):
        self.a  = Pin(a,  Pin.IN, Pin.PULL_UP)
        self.b  = Pin(b,  Pin.IN, Pin.PULL_UP)
        self.sw = Pin(sw, Pin.IN, Pin.PULL_UP)

        self.rotate_cb  = rotate_cb
        self.press_cb   = press_cb

        raw            = self._read()
        self._state    = raw   # last valid Gray-code state
        self._accum    = 0     # signed quarter-step accumulator
        self._last_press = 0

        self.a.irq(trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING, handler=self._irq)
        self.b.irq(trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING, handler=self._irq)
        self.sw.irq(trigger=Pin.IRQ_FALLING, handler=self._press)

    def _read(self):
        return (self.a.value() << 1) | self.b.value()

    def _irq(self, pin):
        raw = self._read()

        # Only accept legal single-step Gray-code transitions.
        # This filters out noise and out-of-order edge arrivals entirely.
        key = (self._state << 2) | raw
        if key not in self._STEP:
            return                          # illegal move — ignore, keep _state

        self._state = raw                   # valid move — advance state
        self._accum += self._STEP[key]      # accumulate the quarter-step

        # A full detent = 4 quarter-steps in the same direction.
        if self._accum >= 4:
            self._accum = 0
            self.rotate_cb(+1)
        elif self._accum <= -4:
            self._accum = 0
            self.rotate_cb(-1)

    def _press(self, pin):
        """Debounced button – ignores presses within 200 ms of the last."""
        now = time.ticks_ms()
        if time.ticks_diff(now, self._last_press) > 200:
            self._last_press = now
            self.press_cb()
