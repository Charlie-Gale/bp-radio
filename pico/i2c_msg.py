# i2c_msg.py – Frequency-band → I2C message dispatcher
#
# Watches the Si5351 CLK0 logical frequency and, whenever the active band
# changes, sends a short byte sequence to an I2C peripheral on I2C1.
#
# ── Configuration (all in settings.json) ─────────────────────────────────────
#
#   "i2c_msg": {
#     "enabled":  true,
#     "addr":     64,          I2C device address (decimal integer, 0-127)
#     "source_clk": 0,         which Si5351 output to watch (0, 1, or 2)
#     "bands": [               up to 8 entries; order does not matter
#       {
#         "enabled": true,
#         "lo":      7000000,  lower edge of band, Hz (inclusive)
#         "hi":      7300000,  upper edge of band, Hz (inclusive)
#         "label":   "40m",    human-readable label (for display / debug only)
#         "message": ["0x01","0x00"]   bytes to send as a list of hex strings
#       },
#       ...
#     ]
#   }
#
# Bands may not overlap. If the frequency falls in a gap between bands, or
# no band is matched, a configurable "no-band" message is sent (or nothing,
# if "no_band_message" is an empty list).
#
#   "no_band_message": []      optional: bytes to send when no band matches
#
# ── Runtime behaviour ─────────────────────────────────────────────────────────
#
# Call BandMessenger.update(menu) from the main loop every time the
# frequency may have changed.  Returns True if a message was sent.
#
# I2C errors are caught silently; self.error_count is available for diagnostics.

from machine import I2C, Pin
import pins


def _parse_bytes(hex_list):
    """Convert a list of hex strings like ['0x01','0xFF'] to a bytes object."""
    if not hex_list:
        return bytes()
    result = []
    for h in hex_list:
        if isinstance(h, int):
            result.append(h & 0xFF)
        else:
            result.append(int(h, 16) & 0xFF)
    return bytes(result)


class BandMessenger:
    # Sentinel: no band is currently active
    _NO_BAND = -1

    def __init__(self, settings):
        cfg = settings.get("i2c_msg", {})

        self.enabled     = cfg.get("enabled", False)
        self._addr       = cfg.get("addr", 0x40)
        self._source     = cfg.get("source_clk", 0)
        self.error_count = 0
        # Human-readable status strings (read by CAT #STATUS? and the UI)
        self.i2c1_status  = "DISABLED"
        self.i2c1_devices = []

        # Parse band table – up to 8 entries
        raw_bands = cfg.get("bands", [])[:8]
        self._bands = []
        for b in raw_bands:
            if not b.get("enabled", True):
                continue
            self._bands.append({
                "lo":      int(b.get("lo", 0)),
                "hi":      int(b.get("hi", 0)),
                "label":   b.get("label", ""),
                "filter":  b.get("filter", ""),
                "message": _parse_bytes(b.get("message", [])),
            })

        # Optional message sent when no band matches
        self._no_band_msg = _parse_bytes(cfg.get("no_band_message", []))

        # Track which band was active last time we checked
        self._last_band_idx = self._NO_BAND

        # Set up I2C1 – only instantiate hardware if the feature is enabled
        if self.enabled:
            print("[i2c_msg] Initialising I2C" + str(pins.I2C1_ID)
                  + " SDA=GP" + str(pins.I2C1_SDA)
                  + " SCL=GP" + str(pins.I2C1_SCL)
                  + " target_addr=0x" + "{:02X}".format(self._addr))
            try:
                self._i2c = I2C(
                    pins.I2C1_ID,
                    scl=Pin(pins.I2C1_SCL),
                    sda=Pin(pins.I2C1_SDA),
                    freq=100_000,
                )
                # Scan immediately and log every device found
                found = self._i2c.scan()
                self.i2c1_devices = found
                if found:
                    hex_addrs = ["0x{:02X}".format(a) for a in found]
                    print("[i2c_msg] I2C1 scan found "
                          + str(len(found)) + " device(s): " + str(hex_addrs))
                    if self._addr in found:
                        print("[i2c_msg] Target device 0x{:02X} FOUND OK".format(self._addr))
                        self.i2c1_status = "OK - target 0x{:02X} found".format(self._addr)
                    else:
                        print("[i2c_msg] WARNING: target 0x{:02X} NOT in scan list!".format(self._addr))
                        self.i2c1_status = ("WARN - 0x{:02X} not found, devices: ".format(self._addr)
                                            + str(hex_addrs))
                else:
                    print("[i2c_msg] WARNING: I2C1 scan found NO devices.")
                    self.i2c1_status = "WARN - no devices on bus"
            except Exception as exc:
                print("[i2c_msg] ERROR initialising I2C1: " + str(exc))
                self._i2c = None
                # no ";" allowed: it would end the #STATUS frame early
                self.i2c1_status = "ERROR: " + str(exc).replace(";", ",")
        else:
            self._i2c = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def source_clk(self):
        """Index of the Si5351 output being watched (0-2)."""
        return self._source

    def update(self, menu):
        """Check the current frequency and send an I2C message if the band changed.

        Returns True if a message was sent, False otherwise.
        """
        if not self.enabled:
            return False

        freq = menu.outputs[self._source]["freq"]
        new_idx = self._match_band(freq)

        if new_idx == self._last_band_idx:
            return False  # Same band as before – nothing to do

        self._last_band_idx = new_idx
        self._send_for_band(new_idx)
        return True

    def force_update(self, menu):
        """Send the current band's message unconditionally (e.g. on startup)."""
        if not self.enabled:
            return
        self._last_band_idx = self._NO_BAND   # reset so update() fires
        self.update(menu)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _match_band(self, freq):
        """Return the index of the matching band, or _NO_BAND."""
        for idx, b in enumerate(self._bands):
            if b["lo"] <= freq <= b["hi"]:
                return idx
        return self._NO_BAND

    def _send_for_band(self, band_idx):
        """Write the appropriate byte sequence to the I2C device."""
        if band_idx == self._NO_BAND:
            payload = self._no_band_msg
            label   = "(no-band)"
        else:
            payload = self._bands[band_idx]["message"]
            label   = self._bands[band_idx].get("label", "?")

        if not payload:
            print("[i2c_msg] band=" + label + ": no payload configured, skipping.")
            return

        print("[i2c_msg] band=" + label
              + ": sending " + str(list(payload))
              + " to 0x{:02X}".format(self._addr))
        try:
            self._i2c.writeto(self._addr, payload)
            print("[i2c_msg] send OK.")
        except OSError as exc:
            self.error_count += 1
            print("[i2c_msg] OSError writing to 0x{:02X}: ".format(self._addr)
                  + str(exc)
                  + " (total errors: " + str(self.error_count) + ")")

    # ------------------------------------------------------------------
    # Diagnostics / display helper
    # ------------------------------------------------------------------

    def current_band_label(self):
        """Return the label of the currently active band, or '' if none."""
        idx = self._last_band_idx
        if idx == self._NO_BAND or idx >= len(self._bands):
            return ""
        return self._bands[idx].get("label", "")

    def current_filter_label(self):
        """Return the filter type of the currently active band, or '' if none."""
        idx = self._last_band_idx
        if idx == self._NO_BAND or idx >= len(self._bands):
            return ""
        return self._bands[idx].get("filter", "")
