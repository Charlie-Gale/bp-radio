# display.py – high-level display abstraction for the VCO
#
# Two distinct screen layouts depending on menu.context:
#
# MAIN menu (240×240):
#   ┌──────────────────────────────────┐
#   │  CLK0  [IF] [OFF]               │  y=  4  status bar (clk, IF/OUT flags)
#   ├──────────────────────────────────┤
#   │  7.100000 MHz                    │  y= 30  large frequency display
#   │                                  │
#   │  STEP:  10 kHz                   │  y= 90  step row  (active=cyan)
#   │  > CONFIG  (rotate to enter)     │  y=116  config entry row
#   │                                  │
#   │  [CAT] Press to cycle            │  y=200  hint
#   └──────────────────────────────────┘
#
# CONFIG sub-menu (240×240):
#   ┌──────────────────────────────────┐
#   │  ── CONFIG ──                    │  y=  4  header
#   │  CAL:    +0 ppb                  │  y= 30
#   │  CLK:    CLK0                    │  y= 60
#   │  IF:     0 Hz                    │  y= 90
#   │  IF ON:  OFF                     │  y=120
#   │  OUT EN: ON                      │  y=150
#   │  > EXIT                          │  y=180
#   └──────────────────────────────────┘
#
# Colours (RGB565)
#   Background  : white   0xFFFF
#   Default fg  : black   0x0000
#   Active item : magenta 0xF81F  (the row the encoder currently edits)
#   Title/header: cyan    0x0F00
#   Config hdr  : yellow  0xFFE0
#   Hint        : gray    0x4210
#   Disabled    : red     0xF800

from pins import (
    SPI_ID, TFT_SCK, TFT_MOSI, TFT_DC, TFT_CS, TFT_RST, TFT_BL,
    DISPLAY_WIDTH, DISPLAY_HEIGHT
)
from st7789 import ST7789Display

DEBUG = False

# ---- RGB565 colour palette ----
C_FG       = 0x0000   # black
C_BG       = 0xFFFF   # white
C_ACTIVE   = 0xF81F   # magenta – currently-editable field
C_TITLE    = 0x0F00   # cyan    – main status bar / labels
C_CFG_HDR  = 0x07E0   # green   – CONFIG header bar
C_HINT     = 0x4210   # dark gray
C_DISABLED = 0xF800   # red     – clock disabled

# ---- shared layout ----
LABEL_X = 4
VALUE_X = 96
W       = DISPLAY_WIDTH   # 240

# ---- MAIN layout y-positions ----
M_STATUS_Y = 4    # status bar:  "CLK0  [IF] [DIS]"
M_FREQ_Y   = 28   # large freq display
M_STEP_Y   = 90   # step row
M_CFG_Y    = 150  # "> CONFIG" row
M_HINT_Y   = 200  # hint line

# ---- CONFIG layout y-positions ----
C_HDR_Y    = 4
C_CAL_Y    = 32
C_CLK_Y    = 62
C_IF_Y     = 92
C_IFON_Y   = 122
C_ENEN_Y   = 152
C_EXIT_Y   = 182


def _fmt_freq(hz):
    if hz >= 1_000_000:
        whole = hz // 1_000_000
        frac  = hz %  1_000_000
        return "{}.{:06d} MHz".format(whole, frac)
    elif hz >= 1_000:
        whole = hz // 1_000
        frac  = hz %  1_000
        return "{}.{:03d} kHz".format(whole, frac)
    else:
        return "{} Hz".format(hz)


class Display:
    def __init__(self):
        if DEBUG:
            print("[Display] init …")
        try:
            self.tft = ST7789Display(
                width=DISPLAY_WIDTH, height=DISPLAY_HEIGHT,
                spi_id=SPI_ID, sck=TFT_SCK, mosi=TFT_MOSI,
                dc=TFT_DC, cs=TFT_CS, rst=TFT_RST, bl=TFT_BL,
            )
        except Exception as e:
            print("[Display] INIT FAILED: {}".format(e))
            raise
        self._last_context = -1   # force a full clear on first render
        self.clear()

    def clear(self):
        self.tft.fill(C_BG)

    def _cr(self, y, h=22):
        """Clear a horizontal band."""
        self.tft.draw_rect(0, y, W, h, C_BG)

    def _row(self, label, value, y, val_fg, lbl_fg=None, scale=2):
        if lbl_fg is None:
            lbl_fg = C_FG
        self.tft.draw_text(LABEL_X, y, label, lbl_fg, C_BG, scale=scale)
        self.tft.draw_text(VALUE_X, y, value,  val_fg, C_BG, scale=scale)


# ---------------------------------------------------------------------------
_display = None


def get_display():
    global _display
    if _display is None:
        _display = Display()
    return _display


def render(menu):
    d = get_display()
    tft = d.tft

    # Full clear when switching between MAIN and CONFIG to avoid stale pixels
    if menu.context != d._last_context:
        d.clear()
        d._last_context = menu.context

    if menu.context == menu.MAIN:
        _render_main(d, tft, menu)
    else:
        _render_config(d, tft, menu)


# ---------------------------------------------------------------------------
# MAIN screen
# ---------------------------------------------------------------------------
def _render_main(d, tft, menu):
    m = menu.mode   # MAIN_FREQ=0  MAIN_STEP=1  MAIN_CONFIG=2

    # ── Status bar  "CLK0  IF  DIS" ──────────────────────────────────
    d._cr(M_STATUS_Y, 22)
    clk_label = "CLK{}".format(menu.clk)
    if_flag   = "  IF"  if menu.if_on   else ""
    dis_flag  = "  DIS" if not menu.enabled else ""
    status_str = clk_label + if_flag + dis_flag
    tft.draw_text(LABEL_X, M_STATUS_Y, status_str, C_TITLE, C_BG, scale=2)

    # ── Large frequency display ───────────────────────────────────────
    d._cr(M_FREQ_Y, 56)
    freq_color = C_ACTIVE if m == menu.MAIN_FREQ else C_FG
    tft.draw_text(LABEL_X, M_FREQ_Y, _fmt_freq(menu.freq), freq_color, C_BG, scale=3)

    # If IF mode is on, show the actual output freq below in small text
    if menu.if_on and menu.if_freq > 0:
        d._cr(M_FREQ_Y + 40, 18)
        out_str = "OUT: " + _fmt_freq(menu.actual_freq(menu.clk))
        tft.draw_text(LABEL_X, M_FREQ_Y + 40, out_str, C_HINT, C_BG, scale=2)

    # ── Step row ─────────────────────────────────────────────────────
    d._cr(M_STEP_Y, 22)
    step_color = C_ACTIVE if m == menu.MAIN_STEP else C_FG
    d._row("STEP:", _fmt_freq(menu.step), M_STEP_Y, step_color)

    # ── CONFIG entry row ──────────────────────────────────────────────
    d._cr(M_CFG_Y, 22)
    cfg_color = C_ACTIVE if m == menu.MAIN_CONFIG else C_HINT
    tft.draw_text(LABEL_X, M_CFG_Y, "> CONFIG", cfg_color, C_BG, scale=2)

    # ── Hint line ─────────────────────────────────────────────────────
    d._cr(M_HINT_Y, 14)
    if menu.cat_active:
        tft.draw_text(LABEL_X,      M_HINT_Y, "CAT", C_ACTIVE, C_BG, scale=2)
        tft.draw_text(LABEL_X + 44, M_HINT_Y, "  Press:cycle  Rot:enter", C_HINT, C_BG, scale=2)
    else:
        tft.draw_text(LABEL_X, M_HINT_Y, "Press:cycle  Rot:enter", C_HINT, C_BG, scale=2)

    if DEBUG:
        print("[Display] MAIN mode={} freq={} step={} cat={}".format(
            m, menu.freq, menu.step, menu.cat_active))


# ---------------------------------------------------------------------------
# CONFIG screen
# ---------------------------------------------------------------------------
def _render_config(d, tft, menu):
    cm = menu.mode  # CFG_CAL=0 .. CFG_EXIT=5

    # ── Header bar ────────────────────────────────────────────────────
    d._cr(C_HDR_Y, 22)
    tft.draw_text(LABEL_X, C_HDR_Y, "── CONFIG ──", C_CFG_HDR, C_BG, scale=2)

    # helper: colour = C_ACTIVE if this row is selected, else C_FG
    def _vc(idx):
        return C_ACTIVE if cm == idx else C_FG

    # ── CAL ───────────────────────────────────────────────────────────
    d._cr(C_CAL_Y, 22)
    cal_sign = "+" if menu.cal >= 0 else ""
    d._row("CAL:", "{}{} ppb".format(cal_sign, menu.cal), C_CAL_Y, _vc(menu.CFG_CAL))

    # ── CLK ───────────────────────────────────────────────────────────
    d._cr(C_CLK_Y, 22)
    d._row("CLK:", "CLK{}".format(menu.clk), C_CLK_Y, _vc(menu.CFG_CLK))

    # ── IF frequency ──────────────────────────────────────────────────
    d._cr(C_IF_Y, 22)
    d._row("IF:", _fmt_freq(menu.if_freq), C_IF_Y, _vc(menu.CFG_IF))

    # ── IF on/off ─────────────────────────────────────────────────────
    d._cr(C_IFON_Y, 22)
    ifon_label = "ON" if menu.if_on else "OFF"
    d._row("IF ON:", ifon_label, C_IFON_Y, _vc(menu.CFG_IF_ON))

    # ── Output enable ─────────────────────────────────────────────────
    d._cr(C_ENEN_Y, 22)
    en_label = "ON" if menu.enabled else "OFF"
    en_val_fg = _vc(menu.CFG_ENABLED) if cm == menu.CFG_ENABLED else (
                C_FG if menu.enabled else C_DISABLED)
    d._row("OUT EN:", en_label, C_ENEN_Y, en_val_fg)

    # ── EXIT ──────────────────────────────────────────────────────────
    d._cr(C_EXIT_Y, 22)
    exit_color = C_ACTIVE if cm == menu.CFG_EXIT else C_HINT
    tft.draw_text(LABEL_X, C_EXIT_Y, "> EXIT", exit_color, C_BG, scale=2)

    if DEBUG:
        print("[Display] CONFIG mode={} cal={} clk={} if={} if_on={} en={}".format(
            cm, menu.cal, menu.clk, menu.if_freq, menu.if_on, menu.enabled))
