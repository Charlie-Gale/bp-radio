# Pico Control Panel

A desktop GUI application for the Raspberry Pi Zero 2W that controls and
monitors a Raspberry Pi Pico running the VCO firmware over RS-232.

## Requirements

**Hardware**
- Raspberry Pi Zero 2W (or any Pi) running Raspberry Pi OS desktop
- RS-232 adapter wired to the Pico's GP0 (TX) and GP1 (RX)
- Common ground between Pi and Pico

**Software**
```bash
sudo apt install python3-tk
pip3 install -r requirements.txt
```

## Running

```bash
python3 app.py                          # default: /dev/ttyUSB0 @ 9600 baud
python3 app.py --port /dev/ttyAMA0      # built-in Pi UART
python3 app.py --port /dev/ttyUSB0 --baud 9600
python3 app.py --debug                  # verbose logging to terminal
```

## Port names

| Adapter type              | Typical device     |
|---------------------------|--------------------|
| USB-to-serial dongle      | /dev/ttyUSB0       |
| Pi built-in UART (GPIO14/15) | /dev/ttyAMA0    |
| CP2102 / CH340            | /dev/ttyUSB0       |

If you get a permission error: `sudo usermod -aG dialout $USER` then log out and back in.

## Features

### VFO tab
Reads and displays CLK0 (VFO-A) and CLK1 (VFO-B) frequencies from the Pico
using the Kenwood CAT `FA;` and `FB;` queries.  Includes a raw command console
for typing any CAT or extended command directly.

### GPIO tab
Controls Pico GP6 and GP7 as push-pull outputs.
- **HIGH / LOW** buttons send `#GPIO6=1;` / `#GPIO6=0;`
- Reads back the state with `#GPIO6?;` after each set command
- LED indicator shows current output level

### ADC tab
Reads ADC channels 0–3 (GP26–GP29) using `#ADC0?;` … `#ADC3?;`.
- Large voltage readout in volts
- Horizontal bar graph (colour-coded: green / amber / red)
- Raw 16-bit value displayed alongside
- Auto-poll from 500 ms to 5 s, or manual Read All button

## Serial protocol

The app uses the extended Kenwood protocol running on the Pico's UART0
(GP0/GP1, 9600 baud, 8N1):

```
Kenwood CAT commands:  FA;  FB;  ID;  IF;  …
Extended commands:     #GPIO6?;  #GPIO7=1;  #ADC0?;  …
```

The two protocol types coexist on the same UART; CAT software connected at
the same time (different physical cable, or time-shared) is not disrupted by
extended commands because the `#` prefix is never used by Kenwood.

## Extending the application

Adding a new feature panel takes four steps:

1. Create `pico_control/panels/my_panel.py`:

```python
from pico_control.base_panel import BasePanel
from pico_control import theme
import tkinter as tk

class MyPanel(BasePanel):
    TAB_LABEL = "My Feature"

    def build(self):
        # lay out your widgets here
        tk.Label(self, text="Hello", **theme.LABEL_KW).pack()

    def on_connect(self):
        # called when serial link comes up – send initial queries, enable buttons
        pass

    def on_disconnect(self):
        # called when serial link drops – grey out controls
        pass

    def on_frame(self, frame: dict):
        # called for every parsed frame from the Pico
        # frame["type"] is one of:
        #   "gpio_reply"  → pin, value ("0"/"1"/"OK"/"ERR")
        #   "adc_mv"      → channel, mv
        #   "adc_raw"     → channel, raw
        #   "freq_reply"  → vfo ("A"/"B"), hz
        #   "id_reply"    → id
        #   "cat_reply"   → op, data
        #   "error"       → raw
        pass
```

2. Register it in `app.py`:

```python
from pico_control.panels.my_panel import MyPanel

PANEL_REGISTRY = [
    VFOPanel,
    GPIOPanel,
    ADCPanel,
    MyPanel,   # ← add here
]
```

That's it – the tab appears automatically.

## File layout

```
zero2w_app/
├── app.py                          Main entry point
├── requirements.txt
├── README.md
└── pico_control/
    ├── __init__.py
    ├── serial_link.py              RS-232 thread + frame parser
    ├── theme.py                    Colour / font constants
    ├── base_panel.py               Abstract panel base class
    └── panels/
        ├── __init__.py
        ├── gpio_panel.py           GPIO 6 & 7 control
        ├── adc_panel.py            ADC 0-3 readout
        └── vfo_panel.py            Kenwood CAT VFO display + console
```
