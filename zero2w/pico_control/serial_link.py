# serial_link.py – Thread-safe RS-232 communication layer
#
# Runs a background reader thread that accumulates bytes until ';' is
# seen, then posts complete frames to a queue.  The GUI thread drains
# the queue on a timer and dispatches responses to registered callbacks.
#
# All writes are serialised through a threading.Lock so that the GUI
# thread and any future worker threads can call send() safely.

from __future__ import annotations
import serial
import threading
import queue
import time
import re
import json

import logging

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Frame parsers
# ---------------------------------------------------------------------------

def _parse_frame(raw: str) -> dict | None:
    """Parse one ';'-terminated frame (the ';' is already stripped)."""
    if not raw:
        return None

    # ── Extended commands (#…) ────────────────────────────────────────────
    if raw.startswith("#"):
        body = raw[1:]  # strip leading '#'

        # #GPIOx=0 | #GPIOx=1 | #GPIOx=OK | #GPIOx=ERR
        m = re.match(r"GPIO(\d+)=(.*)", body, re.IGNORECASE)
        if m:
            return {"type": "gpio_reply",
                    "pin":   int(m.group(1)),
                    "value": m.group(2).strip()}

        # #ADCn=1650mV
        m = re.match(r"ADC(\d+)=(\d+)mV$", body, re.IGNORECASE)
        if m:
            return {"type": "adc_mv",
                    "channel": int(m.group(1)),
                    "mv":      int(m.group(2))}

        # #ADCnRAW=32767
        m = re.match(r"ADC(\d+)RAW=(\d+)$", body, re.IGNORECASE)
        if m:
            return {"type": "adc_raw",
                    "channel": int(m.group(1)),
                    "raw":     int(m.group(2))}

        # #CLKn=<Hz> (query reply) – digits only after '='
        m = re.match(r"CLK(\d+)=(\d+)$", body, re.IGNORECASE)
        if m:
            return {"type": "clk_reply",
                    "clk":  int(m.group(1)),
                    "hz":   int(m.group(2))}

        # #CLKn=OK (set acknowledgement)
        m = re.match(r"CLK(\d+)=OK$", body, re.IGNORECASE)
        if m:
            return {"type": "clk_ack", "clk": int(m.group(1))}

        # #CLKn=ERR
        m = re.match(r"CLK(\d+)=ERR$", body, re.IGNORECASE)
        if m:
            return {"type": "clk_err", "clk": int(m.group(1))}

        # #CLKnON=OK / #CLKnOFF=OK  (enable/disable acknowledgements)
        m = re.match(r"CLK(\d+)(ON|OFF)=OK$", body, re.IGNORECASE)
        if m:
            return {"type": "clk_en_ack",
                    "clk":    int(m.group(1)),
                    "enable": m.group(2).upper() == "ON"}

        # #CLKnIF=<Hz>,<0|1>  (IF query reply: IF freq, IF mode on/off)
        m = re.match(r"CLK(\d+)IF=(\d+),([01])$", body, re.IGNORECASE)
        if m:
            return {"type":  "clk_if_reply",
                    "clk":   int(m.group(1)),
                    "hz":    int(m.group(2)),
                    "if_on": m.group(3) == "1"}

        # #CLKnIF=OK  (IF frequency set acknowledgement)
        m = re.match(r"CLK(\d+)IF=OK$", body, re.IGNORECASE)
        if m:
            return {"type": "clk_if_ack", "clk": int(m.group(1))}

        # #CLKnIFON=OK / #CLKnIFOFF=OK  (IF mode enable/disable)
        m = re.match(r"CLK(\d+)IF(ON|OFF)=OK$", body, re.IGNORECASE)
        if m:
            return {"type": "clk_ifmode_ack",
                    "clk":    int(m.group(1)),
                    "enable": m.group(2).upper() == "ON"}

        # #STATUS={...}
        m = re.match(r"STATUS=(.+)$", body, re.IGNORECASE)
        if m:
            try:
                data = json.loads(m.group(1))
                return {"type": "status_reply", "data": data}
            except (json.JSONDecodeError, ValueError):
                return {"type": "error", "raw": raw}

        # #STATUS=ERR
        if body.upper() == "STATUS=ERR":
            return {"type": "error", "raw": raw}

        # #ERR or #anything=ERR
        return {"type": "error", "raw": raw}

    # ── Kenwood CAT (letter-prefixed) ─────────────────────────────────────
    if len(raw) >= 2:
        op = raw[:2].upper()

        # FA / FB frequency query replies
        if op in ("FA", "FB") and len(raw) == 13:
            try:
                hz = int(raw[2:])
                return {"type": "freq_reply",
                        "vfo":  "A" if op == "FA" else "B",
                        "hz":   hz}
            except ValueError:
                pass

        # FA / FB set acknowledgement
        if op in ("FA", "FB") and len(raw) == 2:
            return {"type": "ack", "op": op}

        # ID reply
        if op == "ID":
            return {"type": "id_reply", "id": raw[2:]}

        # PS reply
        if op == "PS":
            return {"type": "ps_reply", "on": raw[2:] == "1"}

        # Generic CAT reply – pass through
        return {"type": "cat_reply", "op": op, "data": raw[2:]}

    return {"type": "unknown", "raw": raw}


# ---------------------------------------------------------------------------
# SerialLink – main communication object
# ---------------------------------------------------------------------------

class SerialLink:
    POLL_INTERVAL_MS = 50

    def __init__(self, port: str, baud: int = 9600, timeout: float = 1.0):
        self._port    = port
        self._baud    = baud
        self._timeout = timeout

        self._ser:    serial.Serial | None = None
        self._lock    = threading.Lock()
        self._rxqueue: queue.Queue = queue.Queue()
        self._thread:  threading.Thread | None = None
        self._running = False

        self._callbacks: list = []
        self._pending: list = []
        self._pending_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    def connect(self) -> bool:
        try:
            self._ser = serial.Serial(
                self._port,
                baudrate=self._baud,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0.1,
            )
            self._running = True
            self._thread  = threading.Thread(target=self._reader, daemon=True, name="serial-rx")
            self._thread.start()
            log.info("Connected to %s @ %d baud", self._port, self._baud)
            return True
        except serial.SerialException as exc:
            log.error("Cannot open %s: %s", self._port, exc)
            self._ser = None
            return False

    def disconnect(self):
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        if self._ser and self._ser.is_open:
            self._ser.close()
        self._ser = None
        log.info("Disconnected.")

    @property
    def connected(self) -> bool:
        return self._ser is not None and self._ser.is_open

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------

    def send(self, cmd: str):
        if not self.connected:
            log.warning("send() called while disconnected: %r", cmd)
            return
        frame = cmd if cmd.endswith(";") else cmd + ";"
        with self._lock:
            try:
                self._ser.write(frame.encode("ascii"))
                self._ser.flush()
                log.debug("TX: %r", frame)
            except serial.SerialException as exc:
                log.error("Write error: %s", exc)

    # ------------------------------------------------------------------
    # Callbacks
    # ------------------------------------------------------------------

    def add_callback(self, fn):
        self._callbacks.append(fn)

    def remove_callback(self, fn):
        self._callbacks = [f for f in self._callbacks if f is not fn]

    # ------------------------------------------------------------------
    # Queue drain
    # ------------------------------------------------------------------

    def poll(self):
        while not self._rxqueue.empty():
            try:
                frame = self._rxqueue.get_nowait()
            except queue.Empty:
                break

            self._dispatch_pending(frame)

            for cb in self._callbacks:
                try:
                    cb(frame)
                except Exception:
                    log.exception("Callback error for frame %r", frame)

    # ------------------------------------------------------------------
    # Synchronous helper
    # ------------------------------------------------------------------

    def send_and_wait(self, cmd: str, matcher, timeout: float = 1.0) -> dict | None:
        if isinstance(matcher, str):
            match_type = matcher
            matcher_fn = lambda f: f.get("type") == match_type
        else:
            matcher_fn = matcher

        evt    = threading.Event()
        result = [None]

        with self._pending_lock:
            self._pending.append((matcher_fn, evt, result))

        self.send(cmd)
        evt.wait(timeout=timeout)

        with self._pending_lock:
            self._pending = [(m, e, r) for (m, e, r) in self._pending if e is not evt]

        return result[0]

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _reader(self):
        buf = ""
        while self._running:
            try:
                if self._ser and self._ser.in_waiting:
                    data = self._ser.read(self._ser.in_waiting)
                    for byte in data:
                        ch = chr(byte)
                        buf += ch
                        if ch == ";":
                            frame_str = buf[:-1]
                            buf = ""
                            parsed = _parse_frame(frame_str)
                            if parsed:
                                log.debug("RX: %r → %r", frame_str, parsed)
                                self._rxqueue.put(parsed)
                else:
                    time.sleep(0.01)
            except serial.SerialException as exc:
                log.error("Reader error: %s", exc)
                time.sleep(0.5)
            except Exception:
                log.exception("Unexpected reader error")
                time.sleep(0.5)

    def _dispatch_pending(self, frame: dict):
        with self._pending_lock:
            remaining = []
            for (matcher_fn, evt, result) in self._pending:
                if not evt.is_set() and matcher_fn(frame):
                    result[0] = frame
                    evt.set()
                else:
                    remaining.append((matcher_fn, evt, result))
            self._pending = remaining
