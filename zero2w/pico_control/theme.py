# theme.py – Centralised visual style for the Pico Control Panel
#
# Industrial / test-equipment aesthetic:
#   • Near-black background, like a rack-mount instrument
#   • Amber / green phosphor-style readouts
#   • Sharp, high-contrast panel borders
#   • Monospaced digits throughout
#   • Flat, dense layout — no wasted space

# ── Palette ──────────────────────────────────────────────────────────────────
BG          = "#0d0f0e"      # main background – almost black with a green tint
BG2         = "#141714"      # panel background
BG3         = "#1c201c"      # slightly raised surface (section header rows)
BORDER      = "#2a342a"      # subtle panel border
BORDER_HI   = "#3d5c3d"      # highlighted / active border

FG          = "#c8d8c0"      # primary text – desaturated sage green
FG_DIM      = "#5a7055"      # secondary / label text
FG_BRIGHT   = "#e8f0e0"      # headings, important values

AMBER       = "#f0a030"      # amber accent – buttons, active states
AMBER_DARK  = "#7a4800"      # amber pressed / shadow
AMBER_GLOW  = "#ffc060"      # bright amber for LED indicators ON

GREEN_GOOD  = "#40c060"      # status OK / connected
RED_BAD     = "#d04040"      # error / disconnected / OFF
YELLOW_WARN = "#c8b030"      # warning

# ── Typography ────────────────────────────────────────────────────────────────
# Pi Zero 2W ships with these fonts; all are safe to use without installing.
FONT_MONO    = ("Courier New", 11)
FONT_MONO_LG = ("Courier New", 14, "bold")
FONT_MONO_XL = ("Courier New", 18, "bold")
FONT_LABEL   = ("Courier New", 9)
FONT_HEADING = ("Courier New", 10, "bold")
FONT_STATUS  = ("Courier New", 9)

# ── Widget defaults dict (pass as **ENTRY_KW etc.) ────────────────────────────
ENTRY_KW = dict(
    bg=BG3, fg=FG_BRIGHT, insertbackground=AMBER,
    relief="flat", bd=1, highlightthickness=1,
    highlightbackground=BORDER, highlightcolor=AMBER,
    font=FONT_MONO,
)

BUTTON_KW = dict(
    bg=BG3, fg=AMBER, activebackground=AMBER_DARK, activeforeground=AMBER_GLOW,
    relief="flat", bd=0, highlightthickness=0,
    highlightbackground=BORDER, highlightcolor=AMBER,
    font=FONT_HEADING, cursor="hand2", padx=8, pady=4,
    takefocus=0
)

LABEL_KW = dict(bg=BG2, fg=FG_DIM, font=FONT_LABEL)
HEADING_KW = dict(bg=BG3, fg=FG_BRIGHT, font=FONT_HEADING)

READOUT_KW = dict(bg=BG, fg=AMBER_GLOW, font=FONT_MONO_LG, anchor="e")


def apply_global(root):
    """Set root window and ttk/tk-wide defaults."""
    root.configure(bg=BG)
    root.option_add("*Background",       BG2)
    root.option_add("*Foreground",       FG)
    root.option_add("*Font",             FONT_MONO)
    root.option_add("*relief",           "flat")
    root.option_add("*highlightThickness", 0)


def section_frame(parent, title: str, **kw):
    """Return a LabelFrame styled as a titled panel section."""
    import tkinter as tk
    lf = tk.LabelFrame(
        parent, text=f"  {title}  ",
        bg=BG2, fg=FG_DIM,
        font=FONT_HEADING,
        bd=1, relief="groove",
        highlightbackground=BORDER,
        **kw,
    )
    return lf


def led(parent, color: str, size: int = 12) -> "tk.Canvas":
    """Return a small circular LED canvas widget."""
    import tkinter as tk
    c = tk.Canvas(parent, width=size, height=size, bg=BG2,
                  highlightthickness=0)
    pad = 2
    c._oval = c.create_oval(pad, pad, size - pad, size - pad,
                             fill=color, outline="")
    c._size = size
    return c


def led_set(canvas, color: str):
    """Change the colour of a led() canvas widget."""
    canvas.itemconfig(canvas._oval, fill=color)
