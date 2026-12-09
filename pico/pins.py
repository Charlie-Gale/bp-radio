# pins.py - all GPIO assignments for the VCO project
#
# Pico W SPI1 hardware pins: SCK=GP10, MOSI=GP11, MISO=GP12 (unused), CS=GP9
# The ST7789 section below uses GP14/GP15 for SCK/MOSI which are valid SPI1
# *software* pin assignments on the Pico W; if your board wires SCK/MOSI to
# the hardware SPI1 default pins (10/11) change TFT_SCK/TFT_MOSI accordingly.
#
# Pin conflict note: the original file assigned both ENC_SW and SCK to GP14.
# ENC_SW has been moved to GP10 to resolve this.  Adjust if your hardware
# differs.

from machine import Pin, I2C

# ---- I2C (Si5351) ----
I2C_ID  = 0
I2C_SDA = 4
I2C_SCL = 5

# ---- Rotary encoder ----
ENC_A  = 12
ENC_B  = 13
ENC_SW = 10          # moved from 14 — was colliding with TFT_SCK

# ---- ST7789 TFT (SPI) ----
SPI_ID   = 1
TFT_SCK  = 14        # SPI clock
TFT_MOSI = 15        # SPI data out (MOSI / SDA / DIN)
TFT_DC   = 17        # data/command select
TFT_RST  = 16        # hardware reset (active-low)
TFT_CS   = 9         # chip-select (active-low); set to None to leave CS tied low
TFT_BL   = 19        # backlight enable (active-high); set to None if not wired

# ---- UART0 (CAT serial – TS-480 emulation) ----
# GP0/GP1 are the only UART0 pair that is completely free.
# Wire GP0 (TX) → your CAT adapter RX, GP1 (RX) → adapter TX.
UART_ID  = 0
UART_TX  = 0    # GP0
UART_RX  = 1    # GP1
UART_BAUD = 9600  # TS-480 default; most CAT software matches this

# ---- I2C1 (band-message output – device address set in settings.json) ----
# GP2/GP3 are the default I2C1 pair and are free on this board.
I2C1_ID  = 1
I2C1_SDA = 2
I2C1_SCL = 3

# ---- User GPIO (controllable via serial) ----
# GP6 and GP7 are broken out for general use; direction defaults to OUT.
# Change Pin.OUT to Pin.IN here if you prefer them input-only at startup.
GPIO6_PIN = 6
GPIO7_PIN = 7

# ---- ADC inputs ----
# RP2040 has ADC0-ADC3 on GP26-GP29; ADC4 is the internal temperature sensor.
# ADC_PINS maps logical channel number → GP number (for reference / documentation).
# The ADC objects themselves are created in gpio_adc.py.
ADC_PINS = {0: 26, 1: 27, 2: 28, 3: 29}   # GP26=ADC0 … GP29=ADC3

# ---- Display geometry (pixels) ----
DISPLAY_WIDTH  = 240
DISPLAY_HEIGHT = 240
