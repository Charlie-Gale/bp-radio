# main.py – VCO with encoder + TS-480 CAT control + I2C band messaging
from machine import I2C
import time
import pins
from encoder  import Encoder
from si5351   import Si5351
from menu     import Menu
from storage  import load, save
from display  import get_display, render
from cat      import CAT
from i2c_msg  import BandMessenger

# 1. Settings & State
settings = load()
menu     = Menu(settings)
needs_update  = False
needs_save    = False
_last_save_ms = 0
SAVE_INTERVAL_MS = 30000


def _make_save_dict():
    return {
        "cal_ppb": menu.cal,
        "clk":     menu.clk,
        "outputs": menu.outputs,
        "i2c_msg": settings.get("i2c_msg", {}),
    }


# 2. Si5351 clock generator (I2C0)
#    Scan BEFORE init() so the device list is always printed even if init
#    fails.  This is the first thing to check when debugging a timeout.
i2c    = I2C(pins.I2C_ID, scl=pins.I2C_SCL, sda=pins.I2C_SDA)
found  = i2c.scan()
print("[main] I2C0 scan: " + str(["0x{:02X}".format(a) for a in found]))
if not found:
    print("[main] WARNING: no I2C devices found – check wiring and pull-ups")
elif 0x60 not in found and 0x61 not in found:
    print("[main] WARNING: Si5351 not found (expected 0x60 or 0x61)")
    print("[main]   Found: " + str(["0x{:02X}".format(a) for a in found]))

si5351 = Si5351(i2c)
si5351.init()                       # sets si5351.ready; never raises
si5351.set_calibration(menu.cal)

if not si5351.ready:
    print("[main] Si5351 unavailable – running without RF output")
    print("[main] Last error: " + si5351.error)

# 3. Force display init
get_display()

# 4. Band messenger (I2C1)
band_msg = BandMessenger(settings)

# 5. Encoder callbacks
def update_hardware():
    global needs_save
    si5351.set_calibration(menu.cal)
    for clk in range(3):
        if menu.outputs[clk]["enabled"]:
            si5351.set_freq(menu.actual_freq(clk), clk)
        else:
            si5351.enable_output(clk, False)
    render(menu)
    band_msg.update(menu)
    needs_save = True


def on_rotate(delta):
    global needs_update
    menu.rotate(delta)
    needs_update = True

def on_press():
    global needs_update
    menu.press()
    needs_update = True

enc = Encoder(pins.ENC_A, pins.ENC_B, pins.ENC_SW, on_rotate, on_press)

# 6. CAT interface
cat = CAT(menu, band_msg)

# Initial render and band-message
update_hardware()
band_msg.force_update(menu)

save(_make_save_dict())
needs_save = False
_last_save_ms = time.ticks_ms()
print("[main] boot complete. Si5351 ready={}".format(si5351.ready))

# 7. Main loop
try:
    while True:
        now_ms = time.ticks_ms()

        if cat.poll():
            needs_update = True

        if needs_update:
            update_hardware()
            needs_update = False

        if needs_save and time.ticks_diff(now_ms, _last_save_ms) >= SAVE_INTERVAL_MS:
            save(_make_save_dict())
            needs_save    = False
            _last_save_ms = now_ms
            print("[main] auto-saved settings.")

        time.sleep(0.01)

except KeyboardInterrupt:
    save(_make_save_dict())
    print("[main] settings saved on exit.")
