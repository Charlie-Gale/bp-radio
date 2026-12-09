# gpio_adc.py – GPIO output control and ADC read helpers
#
# GPIO 6 & 7 are configured as push-pull outputs by default.
# ADC channels 0-3 map to GP26-GP29 on the RP2040.
#
# This module intentionally contains no CAT / UART logic; it is a
# thin wrapper around machine.Pin and machine.ADC so that the same
# objects can be reused from both the serial command handler and any
# future menu / display code.

from machine import Pin, ADC
import pins as _pins


# ---------------------------------------------------------------------------
# GPIO outputs
# ---------------------------------------------------------------------------

_gpio = {
    6: Pin(_pins.GPIO6_PIN, Pin.OUT),
    7: Pin(_pins.GPIO7_PIN, Pin.OUT),
}


def set_gpio(num, value):
    """Set GPIO *num* (6 or 7) to *value* (0 or 1).

    Returns True on success, False if *num* is not a managed GPIO.
    """
    if num not in _gpio:
        return False
    _gpio[num].value(value)
    return True


def get_gpio(num):
    """Return the current output value of GPIO *num*, or None if invalid."""
    if num not in _gpio:
        return None
    return _gpio[num].value()


# ---------------------------------------------------------------------------
# ADC inputs
# ---------------------------------------------------------------------------

# Build ADC objects once; channel number → machine.ADC instance.
_adc = {ch: ADC(Pin(gp)) for ch, gp in _pins.ADC_PINS.items()}


def read_adc_raw(channel):
    """Return the 16-bit raw ADC reading for *channel* (0-3), or None."""
    if channel not in _adc:
        return None
    return _adc[channel].read_u16()


def read_adc_voltage(channel, vref=3.3):
    """Return the ADC reading as a float voltage (0.0 – *vref*), or None."""
    raw = read_adc_raw(channel)
    if raw is None:
        return None
    return raw * vref / 65535.0
