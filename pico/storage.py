# storage.py – persistent settings over JSON
#
# Settings schema (v4 — 3-output + per-output IF + per-output enable):
#   {
#     "cal_ppb": <int>,          global crystal calibration offset in ppb
#     "clk":     <int 0-2>,      which output is currently selected in the menu
#     "outputs": [               one entry per Si5351 output
#       {
#         "freq":    <int Hz>,
#         "step":    <int Hz>,
#         "if_freq": <int Hz>,   intermediate frequency (0 = not set)
#         "if_on":   <bool>      whether IF mode is active
#         "enabled": <bool>      whether this clock output is active
#       },
#       ...                      (x3)
#     ]
#   }
#
# Migration:
#   v1 -> v2: "last_freq" present, no "outputs" -> single freq becomes CLK0.
#   v2 -> v3: "outputs" entries missing "offset"/"offset_on" -> defaults filled in.
#   v3 -> v4: "offset"/"offset_on" renamed to "if_freq"/"if_on"; "enabled" added.
#             _validate() handles all missing keys transparently.

import json

FILE = "settings.json"

# Default per-output settings
_OUTPUT_DEFAULTS = [
    {"freq": 7_000_000, "step": 1000,  "if_freq": 0, "if_on": False, "enabled": True},  # CLK0
    {"freq": 1_000_000, "step":  100,  "if_freq": 0, "if_on": False, "enabled": True},  # CLK1
    {"freq":   500_000, "step":   10,  "if_freq": 0, "if_on": False, "enabled": True},  # CLK2
]

DEFAULTS = {
    "cal_ppb": 0,
    "clk": 0,
    "outputs": [d.copy() for d in _OUTPUT_DEFAULTS],
    # ---- I2C band-message feature ----------------------------------------
    "i2c_msg": {
        "enabled": False,
        "addr": 64,
        "source_clk": 0,
        "no_band_message": [],
        "bands": [
            {"enabled": False, "lo": 1800000,  "hi": 2000000,  "label": "160m", "message": ["0x01"]},
            {"enabled": False, "lo": 3500000,  "hi": 4000000,  "label": "80m",  "message": ["0x02"]},
            {"enabled": False, "lo": 7000000,  "hi": 7300000,  "label": "40m",  "message": ["0x03"]},
            {"enabled": False, "lo": 10100000, "hi": 10150000, "label": "30m",  "message": ["0x04"]},
            {"enabled": False, "lo": 14000000, "hi": 14350000, "label": "20m",  "message": ["0x05"]},
            {"enabled": False, "lo": 18068000, "hi": 18168000, "label": "17m",  "message": ["0x06"]},
            {"enabled": False, "lo": 21000000, "hi": 21450000, "label": "15m",  "message": ["0x07"]},
            {"enabled": False, "lo": 28000000, "hi": 29700000, "label": "10m",  "message": ["0x08"]},
        ],
    },
}


def _migrate_v1(old):
    """Convert a v1 (single-output) settings dict into v2 format."""
    new = {
        "cal_ppb": old.get("cal_ppb", 0),
        "clk": 0,
        "outputs": [d.copy() for d in _OUTPUT_DEFAULTS],
    }
    new["outputs"][0]["freq"] = old.get("last_freq", _OUTPUT_DEFAULTS[0]["freq"])
    new["outputs"][0]["step"] = old.get("step",      _OUTPUT_DEFAULTS[0]["step"])
    return new


def _validate(data):
    """Return a safe v4 dict, filling in any missing keys with defaults.

    Also handles v3 -> v4 migration: if an output has "offset"/"offset_on"
    but not "if_freq"/"if_on", the old values are carried over transparently.
    """
    out = {}
    out["cal_ppb"] = data.get("cal_ppb", 0)
    out["clk"]     = data.get("clk", 0) % 3

    saved_outputs = data.get("outputs", [])
    out["outputs"] = []
    for i in range(3):
        if i < len(saved_outputs) and isinstance(saved_outputs[i], dict):
            o = saved_outputs[i]
            # v3->v4: migrate old offset/offset_on keys if present
            if_freq = o.get("if_freq", o.get("offset", 0))
            if_on   = o.get("if_on",   o.get("offset_on", False))
            # if_freq must be non-negative
            if isinstance(if_freq, (int, float)) and if_freq < 0:
                if_freq = abs(if_freq)
            out["outputs"].append({
                "freq":    o.get("freq",    _OUTPUT_DEFAULTS[i]["freq"]),
                "step":    o.get("step",    _OUTPUT_DEFAULTS[i]["step"]),
                "if_freq": if_freq,
                "if_on":   if_on,
                "enabled": o.get("enabled", True),
            })
        else:
            out["outputs"].append(_OUTPUT_DEFAULTS[i].copy())

    out["i2c_msg"] = data.get("i2c_msg", DEFAULTS["i2c_msg"])
    return out


def load():
    """Load and return a validated v4 settings dict."""
    try:
        with open(FILE, "r") as f:
            raw = json.load(f)
    except:
        return {k: (v.copy() if isinstance(v, list) else v) for k, v in DEFAULTS.items()}

    if "last_freq" in raw and "outputs" not in raw:
        raw = _migrate_v1(raw)
        save(raw)

    return _validate(raw)


def save(data):
    """Write the settings dict to disk."""
    with open(FILE, "w") as f:
        json.dump(data, f)
