#!/usr/bin/env python3
"""Verify that firmware pin constants match the hardware design.

Run with any Python 3 (no KiCad needed):

    python3 hardware/scripts/check_pins.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import design  # noqa: E402

# Waveshare ESP32-S3-Zero edge pads -> ESP32-S3 GPIO number.
PAD_TO_GPIO = {
    4: 1,
    5: 2,
    6: 3,
    7: 4,
    8: 5,
    9: 6,
    10: 43,
    11: 44,
    12: 13,
    13: 12,
    14: 11,
    15: 10,
    16: 9,
    17: 8,
    18: 7,
}

U1 = design.by_ref("U1")
NET_TO_GPIO = {
    net: PAD_TO_GPIO[int(pin)]
    for pin, net in U1.pins.items()
    if int(pin) in PAD_TO_GPIO
}

EXPECTED = {
    "HUE_ENCODER": (
        NET_TO_GPIO["HUE_A"],
        NET_TO_GPIO["HUE_B"],
        NET_TO_GPIO["HUE_SW"],
    ),
    "SATURATION_ENCODER": (
        NET_TO_GPIO["SAT_A"],
        NET_TO_GPIO["SAT_B"],
        NET_TO_GPIO["SAT_SW"],
    ),
    "WHITE_ENCODER": (
        NET_TO_GPIO["WHITE_A"],
        NET_TO_GPIO["WHITE_B"],
        NET_TO_GPIO["WHITE_SW"],
    ),
    "BRIGHTNESS_ENCODER": (
        NET_TO_GPIO["BRIGHT_A"],
        NET_TO_GPIO["BRIGHT_B"],
        NET_TO_GPIO["BRIGHT_SW"],
    ),
    "LED_DATA_GPIO": NET_TO_GPIO["LED_DATA_3V3"],
    "I2C_SDA_GPIO": NET_TO_GPIO["I2C_SDA"],
    "I2C_SCL_GPIO": NET_TO_GPIO["I2C_SCL"],
}

BOARD_RS = ROOT / "crates" / "led-couch-core" / "src" / "board.rs"
text = BOARD_RS.read_text(encoding="utf-8")

found: dict[str, object] = {}
for match in re.finditer(
    r"pub const (HUE|SATURATION|WHITE|BRIGHTNESS)_ENCODER: EncoderPins\s*=\s*"
    r"EncoderPins\s*\{\s*a:\s*(\d+),\s*b:\s*(\d+),\s*sw:\s*(\d+)\s*\};",
    text,
):
    found[f"{match.group(1)}_ENCODER"] = tuple(int(match.group(i)) for i in (2, 3, 4))
for name in ("LED_DATA_GPIO", "I2C_SDA_GPIO", "I2C_SCL_GPIO"):
    match = re.search(rf"pub const {name}: u8 = (\d+);", text)
    if match:
        found[name] = int(match.group(1))

ok = True
for name, expected in EXPECTED.items():
    actual = found.get(name)
    if actual != expected:
        ok = False
        print(f"MISMATCH {name}: design={expected} firmware={actual}")

if ok:
    print("MATCH: firmware GPIO constants match design.py")
else:
    sys.exit(1)
