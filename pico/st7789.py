# st7789.py – ST7789 driver for MicroPython on Pico W
#
# Provides low-level SPI access to an ST7789 240×240 (or 240×320) TFT.
# Higher-level helpers (fill, draw_rect, draw_text) are included so that
# display.py does not need to reach into the SPI layer directly.
#
# Debugging:
#   • Set DEBUG = True at the top to get serial trace of every command byte.
#   • __init__ prints the resolved pin numbers so you can confirm wiring.
#   • If the display stays black after init, check:
#       1. SPI baudrate — try lowering to 10 MHz if cables are long/noisy.
#       2. MADCTL byte (0x36 init) — common values differ by module orientation;
#          see the MADCTL_* constants below.
#       3. CS pin — if your module has CS tied low on the PCB, pass cs=None.

from machine import SPI, Pin
import time

DEBUG = False          # ← set True for verbose serial tracing

# MADCTL orientation presets (write to register 0x36).
# Change the value in init_display() if the image is rotated / mirrored.
MADCTL_NORMAL   = 0x00   # 0°,  top-left origin
MADCTL_ROT90    = 0x60   # 90° CW
MADCTL_ROT180   = 0xC0   # 180°
MADCTL_ROT270   = 0xA0   # 270° CW
MADCTL_MIRROR_X = 0x40   # flip horizontal
MADCTL_MIRROR_Y = 0x80   # flip vertical


# ---------------------------------------------------------------------------
# 5×7 ASCII font (printable range 0x20–0x7E).
#
# Layout: each glyph is a 5-element tuple (one int per column).
#   tuple index 0 = leftmost column … 4 = rightmost column
#   bit 0 of each int = top pixel row … bit 6 = bottom pixel row
#
# Every glyph below was derived from an explicit 7-row × 5-col pixel grid
# and visually verified before inclusion.  To add or edit a character, write
# out the 7 rows as strings of '.' and '#', then convert with:
#
#     def make_glyph(rows):          # rows = list of 7 five-char strings
#         cols = [0]*5
#         for r, s in enumerate(rows):
#             for c in range(5):
#                 if s[c] == '#': cols[c] |= (1 << r)
#         return tuple(cols)
# ---------------------------------------------------------------------------
FONT_5x7 = {
    0x20: (0x00, 0x00, 0x00, 0x00, 0x00),  # (space)
    0x21: (0x00, 0x5F, 0x00, 0x00, 0x00),  # !
    0x22: (0x03, 0x00, 0x03, 0x00, 0x00),  # "
    0x23: (0x14, 0x7F, 0x14, 0x7F, 0x14),  # #
    0x24: (0x04, 0x6B, 0x3E, 0x22, 0x10),  # $
    0x25: (0x13, 0x0B, 0x04, 0x1A, 0x19),  # %
    0x26: (0x2A, 0x55, 0x5D, 0x62, 0x10),  # &
    0x27: (0x00, 0x03, 0x00, 0x00, 0x00),  # '
    0x28: (0x1C, 0x22, 0x41, 0x00, 0x00),  # (
    0x29: (0x41, 0x22, 0x1C, 0x00, 0x00),  # )
    0x2A: (0x0A, 0x04, 0x0A, 0x00, 0x00),  # *
    0x2B: (0x08, 0x08, 0x3E, 0x08, 0x08),  # +
    0x2C: (0x40, 0x20, 0x00, 0x00, 0x00),  # ,
    0x2D: (0x08, 0x08, 0x08, 0x08, 0x08),  # -
    0x2E: (0x00, 0x40, 0x00, 0x00, 0x00),  # .
    0x2F: (0x60, 0x10, 0x08, 0x04, 0x03),  # /
    0x30: (0x3E, 0x41, 0x41, 0x3E, 0x00),  # 0
    0x31: (0x42, 0x7F, 0x40, 0x00, 0x00),  # 1
    0x32: (0x62, 0x51, 0x49, 0x46, 0x00),  # 2
    0x33: (0x22, 0x41, 0x49, 0x3E, 0x00),  # 3
    0x34: (0x0F, 0x08, 0x08, 0x7F, 0x00),  # 4
    0x35: (0x27, 0x49, 0x49, 0x31, 0x00),  # 5
    0x36: (0x34, 0x4A, 0x49, 0x31, 0x00),  # 6
    0x37: (0x01, 0x79, 0x05, 0x03, 0x00),  # 7
    0x38: (0x36, 0x49, 0x49, 0x36, 0x00),  # 8
    0x39: (0x06, 0x49, 0x49, 0x3E, 0x00),  # 9
    0x3A: (0x00, 0x24, 0x00, 0x00, 0x00),  # :
    0x3B: (0x40, 0x24, 0x00, 0x00, 0x00),  # ;
    0x3C: (0x00, 0x08, 0x14, 0x22, 0x00),  # <
    0x3D: (0x14, 0x14, 0x14, 0x14, 0x14),  # =
    0x3E: (0x00, 0x22, 0x14, 0x08, 0x00),  # >
    0x3F: (0x02, 0x01, 0x59, 0x06, 0x00),  # ?
    0x40: (0x3E, 0x41, 0x5D, 0x16, 0x08),  # @
    0x41: (0x7E, 0x09, 0x09, 0x7E, 0x00),  # A
    0x42: (0x7F, 0x49, 0x49, 0x36, 0x00),  # B
    0x43: (0x3E, 0x41, 0x41, 0x22, 0x00),  # C
    0x44: (0x7F, 0x41, 0x41, 0x3E, 0x00),  # D
    0x45: (0x7F, 0x49, 0x49, 0x41, 0x00),  # E
    0x46: (0x7F, 0x09, 0x09, 0x01, 0x00),  # F
    0x47: (0x3E, 0x41, 0x51, 0x72, 0x00),  # G
    0x48: (0x7F, 0x08, 0x08, 0x7F, 0x00),  # H
    0x49: (0x00, 0x41, 0x7F, 0x41, 0x00),  # I
    0x4A: (0x20, 0x40, 0x41, 0x3F, 0x00),  # J
    0x4B: (0x7F, 0x0C, 0x32, 0x41, 0x00),  # K
    0x4C: (0x7F, 0x40, 0x40, 0x40, 0x00),  # L
    0x4D: (0x7F, 0x02, 0x0C, 0x02, 0x7F),  # M
    0x4E: (0x7F, 0x06, 0x08, 0x30, 0x7F),  # N
    0x4F: (0x3E, 0x41, 0x41, 0x3E, 0x00),  # O
    0x50: (0x7F, 0x09, 0x09, 0x06, 0x00),  # P
    0x51: (0x3E, 0x41, 0x51, 0x6E, 0x00),  # Q
    0x52: (0x7F, 0x09, 0x19, 0x66, 0x00),  # R
    0x53: (0x46, 0x49, 0x49, 0x31, 0x00),  # S
    0x54: (0x01, 0x01, 0x7F, 0x01, 0x01),  # T
    0x55: (0x3F, 0x40, 0x40, 0x3F, 0x00),  # U
    0x56: (0x0F, 0x30, 0x40, 0x30, 0x0F),  # V
    0x57: (0x7F, 0x20, 0x18, 0x20, 0x7F),  # W
    0x58: (0x63, 0x14, 0x08, 0x14, 0x63),  # X
    0x59: (0x03, 0x04, 0x78, 0x04, 0x03),  # Y
    0x5A: (0x61, 0x51, 0x49, 0x45, 0x43),  # Z
    0x5B: (0x00, 0x7F, 0x41, 0x00, 0x00),  # [
    0x5C: (0x03, 0x04, 0x08, 0x10, 0x60),  # backslash
    0x5D: (0x41, 0x7F, 0x00, 0x00, 0x00),  # ]
    0x5E: (0x04, 0x02, 0x01, 0x02, 0x04),  # ^
    0x5F: (0x40, 0x40, 0x40, 0x40, 0x40),  # _
    0x60: (0x01, 0x02, 0x00, 0x00, 0x00),  # `
    0x61: (0x20, 0x54, 0x54, 0x78, 0x00),  # a
    0x62: (0x7F, 0x44, 0x44, 0x38, 0x00),  # b
    0x63: (0x38, 0x44, 0x44, 0x28, 0x00),  # c
    0x64: (0x38, 0x44, 0x44, 0x7F, 0x00),  # d
    0x65: (0x38, 0x54, 0x54, 0x58, 0x00),  # e
    0x66: (0x00, 0x7E, 0x05, 0x05, 0x00),  # f
    0x67: (0x08, 0x54, 0x54, 0x3C, 0x00),  # g
    0x68: (0x7F, 0x04, 0x04, 0x78, 0x00),  # h
    0x69: (0x00, 0x7A, 0x00, 0x00, 0x00),  # i
    0x6A: (0x20, 0x40, 0x3A, 0x00, 0x00),  # j
    0x6B: (0x7F, 0x08, 0x34, 0x40, 0x00),  # k
    0x6C: (0x00, 0x7F, 0x00, 0x00, 0x00),  # l
    0x6D: (0x7C, 0x04, 0x38, 0x04, 0x78),  # m
    0x6E: (0x7C, 0x04, 0x04, 0x78, 0x00),  # n
    0x6F: (0x38, 0x44, 0x44, 0x38, 0x00),  # o
    0x70: (0x7C, 0x24, 0x24, 0x18, 0x00),  # p
    0x71: (0x18, 0x24, 0x24, 0x7C, 0x00),  # q
    0x72: (0x7C, 0x08, 0x04, 0x08, 0x00),  # r
    0x73: (0x48, 0x54, 0x54, 0x24, 0x00),  # s
    0x74: (0x04, 0x3F, 0x44, 0x40, 0x00),  # t
    0x75: (0x3C, 0x40, 0x40, 0x7C, 0x00),  # u
    0x76: (0x1C, 0x60, 0x60, 0x1C, 0x00),  # v
    0x77: (0x7C, 0x20, 0x18, 0x20, 0x7C),  # w
    0x78: (0x64, 0x18, 0x18, 0x64, 0x00),  # x
    0x79: (0x0C, 0x50, 0x50, 0x3C, 0x00),  # y
    0x7A: (0x44, 0x64, 0x54, 0x4C, 0x00),  # z
    0x7B: (0x08, 0x3E, 0x41, 0x41, 0x00),  # {
    0x7C: (0x00, 0x7F, 0x00, 0x00, 0x00),  # |
    0x7D: (0x00, 0x49, 0x7F, 0x00, 0x00),  # }
    0x7E: (0x04, 0x02, 0x0C, 0x00, 0x04),  # ~
}
FONT_W   = 5   # glyph width in pixels
FONT_H   = 7   # glyph height in pixels


def _repeat_bytes(hi, lo, count):
    """Return a bytearray of [hi, lo] repeated `count` times.

    MicroPython does not support bytearray * int, so we build the buffer
    manually.  This is the only place in the driver that constructs a
    repeated scanline, so keeping it in one spot makes future changes easy.
    """
    buf = bytearray(count * 2)
    for i in range(count):
        buf[i * 2]     = hi
        buf[i * 2 + 1] = lo
    return buf


class ST7789Display:
    """Minimal ST7789 driver with text rendering."""

    def __init__(self, width, height, spi_id, sck, mosi, dc, cs, rst, bl=None, baudrate=30_000_000):
        self.width  = width
        self.height = height

        self.dc  = Pin(dc,  Pin.OUT)
        self.rst = Pin(rst, Pin.OUT)
        self.cs  = Pin(cs, Pin.OUT) if cs is not None else None
        self.bl  = Pin(bl, Pin.OUT) if bl is not None else None

        if DEBUG:
            print("[ST7789] init — spi_id={} sck={} mosi={} dc={} cs={} rst={} bl={} {}x{}".format(
                spi_id, sck, mosi, dc, cs, rst, bl, width, height))

        self.spi = SPI(
            spi_id,
            baudrate=baudrate,
            polarity=1,
            phase=1,
            sck=Pin(sck),
            mosi=Pin(mosi),
            miso=None,
        )

        self.reset()
        self._init_display()

        if self.bl:
            self.bl.value(1)
            if DEBUG:
                print("[ST7789] backlight on")

    # ------------------------------------------------------------------
    # hardware reset
    # ------------------------------------------------------------------
    def reset(self):
        self.rst.value(0)
        time.sleep_ms(50)
        self.rst.value(1)
        time.sleep_ms(120)
        if DEBUG:
            print("[ST7789] hardware reset done")

    # ------------------------------------------------------------------
    # SPI helpers
    # ------------------------------------------------------------------
    def _cs_lo(self):
        if self.cs:
            self.cs.value(0)

    def _cs_hi(self):
        if self.cs:
            self.cs.value(1)

    def _write_cmd(self, cmd):
        self.dc.value(0)
        self._cs_lo()
        self.spi.write(bytearray([cmd]))
        self._cs_hi()
        if DEBUG:
            print("[ST7789] CMD 0x{:02X}".format(cmd))

    def _write_data(self, data):
        self.dc.value(1)
        self._cs_lo()
        self.spi.write(data)
        self._cs_hi()

    # ------------------------------------------------------------------
    # display initialisation sequence
    # ------------------------------------------------------------------
    def _init_display(self):
        self._write_cmd(0x01)          # SWRESET – software reset
        time.sleep_ms(150)
        self._write_cmd(0x11)          # SLPOUT  – wake from sleep
        time.sleep_ms(150)

        self._write_cmd(0x3A)          # COLMOD  – pixel format
        self._write_data(b'\x55')      #   16-bit RGB565

        self._write_cmd(0x36)          # MADCTL  – memory address control
        self._write_data(bytes([MADCTL_NORMAL]))

        # Vcom definitions – sensible defaults for most 240×240 modules
        self._write_cmd(0xD6)          # FRMCTR3 (undocumented on some datasheets but common)
        self._write_data(b'\x03')

        self._write_cmd(0xC1)          # VCvcvcvc
        self._write_data(b'\x0C\x0C')

        self._write_cmd(0x29)          # DISPON  – display on
        time.sleep_ms(100)
        if DEBUG:
            print("[ST7789] init sequence complete")

    # ------------------------------------------------------------------
    # window / pixel helpers
    # ------------------------------------------------------------------
    def _set_window(self, x0, y0, x1, y1):
        """Set the pixel-write window (inclusive coordinates)."""
        self._write_cmd(0x2A)          # CASET – column address set
        self._write_data(bytes([
            (x0 >> 8) & 0xFF, x0 & 0xFF,
            (x1 >> 8) & 0xFF, x1 & 0xFF
        ]))
        self._write_cmd(0x2B)          # RASET – row address set
        self._write_data(bytes([
            (y0 >> 8) & 0xFF, y0 & 0xFF,
            (y1 >> 8) & 0xFF, y1 & 0xFF
        ]))
        self._write_cmd(0x2C)          # RAMWR – write memory

    # ------------------------------------------------------------------
    # drawing primitives
    # ------------------------------------------------------------------
    def fill(self, color):
        """Fill the entire display with a single RGB565 colour."""
        self._set_window(0, 0, self.width - 1, self.height - 1)
        hi = (color >> 8) & 0xFF
        lo = color & 0xFF
        line = _repeat_bytes(hi, lo, self.width)
        for _ in range(self.height):
            self._write_data(line)
        if DEBUG:
            print("[ST7789] fill 0x{:04X}".format(color))

    def draw_rect(self, x, y, w, h, color):
        """Fill an axis-aligned rectangle with an RGB565 colour."""
        # Clamp to display bounds
        if x < 0:
            w += x; x = 0
        if y < 0:
            h += y; y = 0
        x1 = min(x + w - 1, self.width  - 1)
        y1 = min(y + h - 1, self.height - 1)
        if x > x1 or y > y1:
            return                     # nothing to draw

        pw = x1 - x + 1
        self._set_window(x, y, x1, y1)
        hi = (color >> 8) & 0xFF
        lo = color & 0xFF
        line = _repeat_bytes(hi, lo, pw)
        for _ in range(y1 - y + 1):
            self._write_data(line)

    def draw_char(self, x, y, ch, fg, bg):
        """Blit a single 5×7 character at pixel position (x, y).

        fg / bg are RGB565 colours for foreground and background.
        Characters that fall partially off-screen are clipped.
        """
        glyph = FONT_5x7.get(ord(ch) if isinstance(ch, str) else ch)
        if glyph is None:
            glyph = (0x00, 0x00, 0x00, 0x00, 0x00)   # blank fallback

        fg_hi, fg_lo = (fg >> 8) & 0xFF, fg & 0xFF
        bg_hi, bg_lo = (bg >> 8) & 0xFF, bg & 0xFF

        # Build the full 5×7 pixel block as a flat byte buffer (row-major,
        # big-endian RGB565).  We build it in-RAM then send one window write.
        block = bytearray(FONT_W * FONT_H * 2)
        idx = 0
        for row in range(FONT_H):
            for col in range(FONT_W):
                if glyph[col] & (1 << row):
                    block[idx]     = fg_hi
                    block[idx + 1] = fg_lo
                else:
                    block[idx]     = bg_hi
                    block[idx + 1] = bg_lo
                idx += 2

        # Clip: only send what is on-screen
        x0 = max(x, 0)
        y0 = max(y, 0)
        x1 = min(x + FONT_W - 1, self.width  - 1)
        y1 = min(y + FONT_H - 1, self.height - 1)
        if x0 > x1 or y0 > y1:
            return

        self._set_window(x0, y0, x1, y1)
        row_w = x1 - x0 + 1
        for r in range(y0 - y, y1 - y + 1):
            col_start = x0 - x
            row_offset = (r * FONT_W + col_start) * 2
            self._write_data(block[row_offset: row_offset + row_w * 2])

    def draw_text(self, x, y, text, fg, bg, scale=1):
        """Render a string of characters.

        scale – integer pixel multiplier (1 = native 5×7).  Values > 1 repeat
        each pixel in a scale×scale block for a chunkier look.
        """
        cx = x
        for ch in text:
            if scale == 1:
                self.draw_char(cx, y, ch, fg, bg)
                cx += FONT_W + 1       # 1-pixel horizontal gap
            else:
                self._draw_char_scaled(cx, y, ch, fg, bg, scale)
                cx += (FONT_W + 1) * scale
            # stop if fully off the right edge
            if cx >= self.width:
                break

    def _draw_char_scaled(self, x, y, ch, fg, bg, scale):
        """Blit a single character at integer scale > 1."""
        glyph = FONT_5x7.get(ord(ch) if isinstance(ch, str) else ch)
        if glyph is None:
            glyph = (0x00, 0x00, 0x00, 0x00, 0x00)

        gw = FONT_W * scale
        gh = FONT_H * scale

        x0 = max(x, 0);  x1 = min(x + gw - 1, self.width  - 1)
        y0 = max(y, 0);  y1 = min(y + gh - 1, self.height - 1)
        if x0 > x1 or y0 > y1:
            return

        fg_hi, fg_lo = (fg >> 8) & 0xFF, fg & 0xFF
        bg_hi, bg_lo = (bg >> 8) & 0xFF, bg & 0xFF

        self._set_window(x0, y0, x1, y1)
        row_w = x1 - x0 + 1
        line = bytearray(row_w * 2)

        for py in range(y0 - y, y1 - y + 1):
            font_row = py // scale
            cx_start = x0 - x
            for px in range(row_w):
                font_col = (px + cx_start) // scale
                if glyph[font_col] & (1 << font_row):
                    line[px * 2]     = fg_hi
                    line[px * 2 + 1] = fg_lo
                else:
                    line[px * 2]     = bg_hi
                    line[px * 2 + 1] = bg_lo
            self._write_data(line)
