# cat.py – Kenwood TS-480 CAT emulation + Extended GPIO/ADC/Si5351 commands
#
# Standard Kenwood CAT commands:
#   FA;  FA<11dig>;   VFO-A (CLK0) get/set
#   FB;  FB<11dig>;   VFO-B (CLK1) get/set
#   MD;  ID;  IF;  PS;  PC;
#
# Extended commands (# prefix, end with ;):
#   #GPIOx?;        Read Pico GPIO x (6 or 7)    → #GPIOx=0; or 1;
#   #GPIOx=v;       Set  Pico GPIO x             → #GPIOx=OK;
#   #ADCn?;         Read ADC channel n (0-3)     → #ADCn=<mV>mV; + RAW
#   #CLKn?;         Query Si5351 clock n (0-2)   → #CLKn=<Hz>;
#   #CLKn=<Hz>;     Set   Si5351 clock n          → #CLKn=OK;
#   #CLKnON;        Enable  Si5351 clock n        → #CLKnON=OK;
#   #CLKnOFF;       Disable Si5351 clock n        → #CLKnOFF=OK;
#   #CLKnIF=<Hz>;   Set IF frequency for clock n  → #CLKnIF=OK;
#   #CLKnIFON;      Enable  IF mode for clock n   → #CLKnIFON=OK;
#   #CLKnIFOFF;     Disable IF mode for clock n   → #CLKnIFOFF=OK;
#   #CLKnIF?;       Query IF freq + IF mode       → #CLKnIF=<Hz>,<0|1>;
#   #STATUS?;       System status JSON           → #STATUS={...};

from machine import UART
import time
import pins
import gpio_adc
import json


class CAT:
    _ID   = "019"
    _MODE = "02"

    def __init__(self, menu, band_msg=None):
        self.menu     = menu
        self.band_msg = band_msg
        self._buf     = ""

        self.uart = UART(
            pins.UART_ID,
            baudrate=pins.UART_BAUD,
            tx=pins.UART_TX,
            rx=pins.UART_RX,
            timeout=0,
            timeout_char=0,
            txbuf=1024,   # room for a burst of replies (default is 256)
        )

    # ------------------------------------------------------------------
    # public API
    # ------------------------------------------------------------------
    def poll(self):
        did_work = False
        while self.uart.any():
            raw = self.uart.read(1)
            if raw is None:
                break
            ch = chr(raw[0])
            self._buf += ch
            if ch == ";":
                if self._buf.startswith("#"):
                    did_work |= self._process_extended(self._buf)
                else:
                    did_work |= self._process(self._buf)
                self._buf = ""
        return did_work

    # ------------------------------------------------------------------
    # Kenwood CAT dispatcher
    # ------------------------------------------------------------------
    def _process(self, frame):
        cmd = frame[:-1].upper()
        if len(cmd) < 2:
            return False
        opcode = cmd[:2]
        param  = cmd[2:]
        if not self.menu.cat_active:
            self.menu.cat_active = True
        if   opcode == "FA": return self._cmd_fa(param)
        elif opcode == "FB": return self._cmd_fb(param)
        elif opcode == "MD": self._reply("MD" + self._MODE); return False
        elif opcode == "ID": self._reply("ID" + self._ID);   return False
        elif opcode == "IF": return self._cmd_if()
        elif opcode == "PS": self._reply("PS1");              return False
        elif opcode == "PC": self._reply("PC050");            return False
        else:                self._reply(opcode);             return False

    def _cmd_fa(self, param):
        if param == "":
            self._reply("FA" + self._fmt_freq(self.menu.outputs[0]["freq"]))
            return False
        try:
            self.menu.set_freq_by_clk(0, int(param))
        except ValueError:
            pass
        self._reply("FA")
        return True

    def _cmd_fb(self, param):
        if param == "":
            self._reply("FB" + self._fmt_freq(self.menu.outputs[1]["freq"]))
            return False
        try:
            self.menu.set_freq_by_clk(1, int(param))
        except ValueError:
            pass
        self._reply("FB")
        return True

    def _cmd_if(self):
        freq_a = self._fmt_freq(self.menu.outputs[0]["freq"])
        self._reply("IF{} 00000 0 0 0 0 0 0 {} {} 0".format(freq_a, self._MODE, "A"))
        return False

    # ------------------------------------------------------------------
    # Extended command dispatcher
    # ------------------------------------------------------------------
    def _process_extended(self, frame):
        """Returns True if the command changed hardware state."""
        cmd = frame[1:-1].upper()   # strip # and ;

        # ── GPIO ──────────────────────────────────────────────────────
        if cmd.startswith("GPIO"):
            rest = cmd[4:]
            if not rest:
                self._reply("#ERR"); return False
            try:
                pin_num = int(rest[0])
            except (ValueError, IndexError):
                self._reply("#ERR"); return False
            op = rest[1:]
            if op == "?":
                val = gpio_adc.get_gpio(pin_num)
                self._reply("#GPIO{}={}".format(pin_num, "ERR" if val is None else val))
            elif op.startswith("="):
                try:
                    ok = gpio_adc.set_gpio(pin_num, int(op[1:]))
                except ValueError:
                    ok = False
                self._reply("#GPIO{}={}".format(pin_num, "OK" if ok else "ERR"))
                return ok
            else:
                self._reply("#ERR")
            return False

        # ── ADC ───────────────────────────────────────────────────────
        if cmd.startswith("ADC"):
            rest = cmd[3:]
            if not rest or rest[1:] != "?":
                self._reply("#ERR"); return False
            try:
                ch = int(rest[0])
            except (ValueError, IndexError):
                self._reply("#ERR"); return False
            raw = gpio_adc.read_adc_raw(ch)
            if raw is None:
                self._reply("#ADC{}=ERR".format(ch)); return False
            mv = int(gpio_adc.read_adc_voltage(ch) * 1000 + 0.5)
            self._reply("#ADC{}={}mV".format(ch, mv))
            self._reply("#ADC{}RAW={}".format(ch, raw))
            return False

        # ── CLK ───────────────────────────────────────────────────────
        if cmd.startswith("CLK"):
            rest = cmd[3:]
            if not rest:
                self._reply("#ERR"); return False
            try:
                clk_num = int(rest[0])
            except (ValueError, IndexError):
                self._reply("#ERR"); return False
            if clk_num not in (0, 1, 2):
                self._reply("#CLK{}=ERR".format(clk_num)); return False

            op = rest[1:]

            # Enable/disable clock output
            if op == "ON":
                self.menu.set_enabled_by_clk(clk_num, True)
                self._reply("#CLK{}ON=OK".format(clk_num))
                return True
            if op == "OFF":
                self.menu.set_enabled_by_clk(clk_num, False)
                self._reply("#CLK{}OFF=OK".format(clk_num))
                return True

            # IF frequency set
            if op.startswith("IF="):
                try:
                    hz = int(op[3:])
                except ValueError:
                    self._reply("#CLK{}=ERR".format(clk_num)); return False
                self.menu.outputs[clk_num]["if_freq"] = max(0, hz)
                self._reply("#CLK{}IF=OK".format(clk_num))
                return True

            # IF mode enable/disable
            if op == "IFON":
                self.menu.outputs[clk_num]["if_on"] = True
                self._reply("#CLK{}IFON=OK".format(clk_num))
                return True
            if op == "IFOFF":
                self.menu.outputs[clk_num]["if_on"] = False
                self._reply("#CLK{}IFOFF=OK".format(clk_num))
                return True

            # Query IF frequency and IF mode
            if op == "IF?":
                o = self.menu.outputs[clk_num]
                self._reply("#CLK{}IF={},{}".format(
                    clk_num, o["if_freq"], 1 if o["if_on"] else 0))
                return False

            # Query frequency
            if op == "?":
                self._reply("#CLK{}={}".format(clk_num, self.menu.outputs[clk_num]["freq"]))
                return False

            # Set frequency
            if op.startswith("="):
                try:
                    hz = int(op[1:])
                except ValueError:
                    self._reply("#CLK{}=ERR".format(clk_num)); return False
                self.menu.set_freq_by_clk(clk_num, hz)
                self._reply("#CLK{}=OK".format(clk_num))
                return True

            self._reply("#ERR")
            return False

        # ── STATUS ────────────────────────────────────────────────────
        # NOTE: the Pico UART TX buffer is 256 bytes.  Clock/IF/enable
        # data is intentionally omitted here – the Pi queries each clock
        # individually with #CLKn? so those values always arrive intact.
        # Keeping STATUS small (< 200 bytes worst-case) guarantees the
        # JSON is never truncated.
        if cmd == "STATUS?":
            try:
                g6 = gpio_adc.get_gpio(6)
                g7 = gpio_adc.get_gpio(7)
                status = {
                    "gpio6":  g6,
                    "gpio7":  g7,
                    "band":   "",
                    "filter": "",
                }
                if self.band_msg is not None:
                    status["i2c1_enabled"] = self.band_msg.enabled
                    status["i2c1_status"]  = self.band_msg.i2c1_status
                    status["i2c1_devices"] = self.band_msg.i2c1_devices
                    status["band"]         = self.band_msg.current_band_label()
                    status["filter"]       = self.band_msg.current_filter_label()
                else:
                    status["i2c1_enabled"] = False
                    status["i2c1_status"]  = "not initialised"
                    status["i2c1_devices"] = []
                self._reply("#STATUS=" + json.dumps(status))
            except Exception:
                self._reply("#STATUS=ERR")
            return False

        self._reply("#ERR")
        return False

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _fmt_freq(hz):
        return "{:011d}".format(hz)

    def _reply(self, text):
        # With timeout_char=0, UART.write() returns early when the TX buffer
        # is full, dropping the rest of the reply.  Keep writing until every
        # byte is queued (bounded so a stuck UART can't hang the main loop).
        data = (text + ";").encode()
        deadline = time.ticks_add(time.ticks_ms(), 500)
        while data:
            n = self.uart.write(data)
            if n:
                data = data[n:]
            elif time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                break
            else:
                time.sleep_ms(1)
