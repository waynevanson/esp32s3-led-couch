#!/usr/bin/env python3
"""Generate hardware/kicad/couch-controller.kicad_sch from design.py.

The schematic is drawn with net labels on short pin stubs so connectivity is
unambiguous and verifiable by exporting a netlist with kicad-cli.
"""

from __future__ import annotations

import glob
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
KICAD_DIR = ROOT / "hardware" / "kicad"
CUSTOM_SYM_LIB = KICAD_DIR / "couch-controller.kicad_sym"
OUT_SCH = KICAD_DIR / "couch-controller.kicad_sch"

PROJECT_NAME = "couch-controller"
STUB = 2.54


# ---------------------------------------------------------------------------
# Minimal S-expression parser (enough for KiCad symbol libraries)
# ---------------------------------------------------------------------------


def parse_sexpr(text: str):
    """Parse a single S-expression, returning nested lists of str."""
    pos = 0
    n = len(text)

    def skip_ws() -> None:
        nonlocal pos
        while pos < n and text[pos] in " \t\r\n":
            pos += 1

    def parse_expr():
        nonlocal pos
        skip_ws()
        if text[pos] != "(":
            raise ValueError(f"expected ( at {pos}")
        pos += 1
        items = []
        while True:
            skip_ws()
            if pos >= n:
                raise ValueError("unexpected EOF")
            c = text[pos]
            if c == ")":
                pos += 1
                return items
            if c == "(":
                items.append(parse_expr())
            elif c == '"':
                pos += 1
                buf = []
                while pos < n:
                    c = text[pos]
                    if c == "\\":
                        buf.append(text[pos + 1])
                        pos += 2
                    elif c == '"':
                        pos += 1
                        break
                    else:
                        buf.append(c)
                        pos += 1
                items.append("".join(buf))
            else:
                start = pos
                while pos < n and text[pos] not in ' \t\r\n()"':
                    pos += 1
                items.append(text[start:pos])

    result = parse_expr()
    return result


def find_children(node, head: str):
    return [c for c in node if isinstance(c, list) and c and c[0] == head]


def find_child(node, head: str):
    matches = find_children(node, head)
    return matches[0] if matches else None


def extract_symbol_block(lib_text: str, name: str) -> str:
    """Return the raw text of `(symbol "name" ...)` from a symbol library."""
    marker = f'(symbol "{name}"'
    idx = 0
    while True:
        idx = lib_text.find(marker, idx)
        if idx == -1:
            raise KeyError(f"symbol {name!r} not found")
        # Only accept a top-level symbol (preceded by a newline + tab).
        line_start = lib_text.rfind("\n", 0, idx)
        prefix = lib_text[line_start + 1 : idx]
        if prefix.strip() in ("", "\t") or prefix == "\t":
            break
        idx += 1

    depth = 0
    in_str = False
    escaped = False
    end = None
    for i in range(idx, len(lib_text)):
        c = lib_text[i]
        if in_str:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end is None:
        raise ValueError(f"unbalanced symbol {name}")
    return lib_text[idx:end]


def load_symbol(lib_path: Path, name: str) -> tuple[str, str, list[dict]]:
    """Return (raw_block, flat_block, pins) for a symbol.

    `flat_block` is renamed to the bare symbol `name` (no library prefix),
    resolving a KiCad `extends` parent if necessary.
    """
    lib_text = lib_path.read_text(encoding="utf-8")
    raw = extract_symbol_block(lib_text, name)
    parsed = parse_sexpr(raw)

    extends = find_child(parsed, "extends")
    if extends:
        parent_name = extends[1]
        parent_raw = extract_symbol_block(lib_text, parent_name)
        # Rename the parent symbol and its unit sub-symbols to the child name.
        flat = parent_raw.replace(f'(symbol "{parent_name}"', f'(symbol "{name}"', 1)
        flat = flat.replace(f'"{parent_name}_', f'"{name}_')
    else:
        flat = raw

    # Collect pins from the (flattened) symbol. Pins live inside the
    # per-unit sub-symbols such as `NAME_1_1`, so walk the whole tree.
    parsed_flat = parse_sexpr(flat)
    pins: list[dict] = []

    def collect_pins(node) -> None:
        for child in node:
            if not isinstance(child, list) or not child:
                continue
            if child[0] == "pin":
                at = find_child(child, "at")
                number = find_child(child, "number")
                pname = find_child(child, "name")
                if at is None or number is None:
                    continue
                pins.append(
                    {
                        "number": number[1],
                        "name": pname[1] if pname else "",
                        "x": float(at[1]),
                        "y": float(at[2]),
                        "angle": float(at[3]),
                    }
                )
            else:
                collect_pins(child)

    collect_pins(parsed_flat)
    return raw, flat, pins


# ---------------------------------------------------------------------------
# Locate KiCad libraries
# ---------------------------------------------------------------------------


def find_kicad_dir(env_names: list[str], patterns: list[str]) -> Path:
    for env_name in env_names:
        value = os.environ.get(env_name)
        if value and Path(value).is_dir():
            return Path(value)
    for pattern in patterns:
        hits = sorted(glob.glob(pattern))
        for hit in hits:
            if Path(hit).is_dir():
                return Path(hit)
    raise FileNotFoundError(f"could not locate KiCad library dir (tried {patterns})")


SYMBOL_DIR = find_kicad_dir(
    ["KICAD_SYMBOL_DIR", "KICAD10_SYMBOL_DIR"],
    [
        "/nix/store/*-kicad-symbols-*/share/kicad/symbols",
        "/usr/share/kicad/symbols",
        "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols",
    ],
)

STANDARD_SYMBOL_LIBS = {
    "Device": SYMBOL_DIR / "Device.kicad_sym",
    "power": SYMBOL_DIR / "power.kicad_sym",
    "Connector": SYMBOL_DIR / "Connector.kicad_sym",
    "Mechanical": SYMBOL_DIR / "Mechanical.kicad_sym",
}
CUSTOM_SYMBOL_LIBS = {"couch-controller": CUSTOM_SYM_LIB}


def get_symbol_block(lib_id: str) -> tuple[str, list[dict]]:
    lib_name, sym_name = lib_id.split(":", 1)
    lib_path = CUSTOM_SYMBOL_LIBS.get(lib_name) or STANDARD_SYMBOL_LIBS[lib_name]
    raw, flat, pins = load_symbol(lib_path, sym_name)
    # Rename the outer symbol to "lib:name" for the schematic lib_symbols table.
    renamed = flat.replace(f'(symbol "{sym_name}"', f'(symbol "{lib_id}"', 1)
    return renamed, pins


# ---------------------------------------------------------------------------
# Schematic generation
# ---------------------------------------------------------------------------


def new_uuid() -> str:
    return str(uuid.uuid4())


def escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def make_stub(px: float, py: float, angle: float):
    """Return (dx, dy) of the wire stub outward from a pin connection."""
    if angle == 0:
        d = (1.0, 0.0)
    elif angle == 90:
        d = (0.0, 1.0)
    elif angle == 180:
        d = (-1.0, 0.0)
    elif angle == 270:
        d = (0.0, -1.0)
    else:
        raise ValueError(f"unsupported pin angle {angle}")
    # Symbol library Y is up; schematic Y is down.
    return -d[0], d[1]


def label_angle(dx: float, dy: float) -> tuple[int, str]:
    if dx > 0:
        return 0, "left bottom"
    if dx < 0:
        return 180, "right bottom"
    if dy < 0:
        return 90, "left bottom"
    return 270, "right bottom"


def build():
    root_uuid = new_uuid()
    lib_blocks: dict[str, str] = {}
    symbol_pins: dict[str, list[dict]] = {}

    needed_symbols = {c.symbol for c in design.COMPONENTS}
    for net in design.POWER_NETS:
        if net in ("GND", "+5V", "+3V3"):
            needed_symbols.add(f"power:{net}")
    needed_symbols.add("power:PWR_FLAG")

    for lib_id in sorted(needed_symbols):
        block, pins = get_symbol_block(lib_id)
        lib_blocks[lib_id] = block
        symbol_pins[lib_id] = pins

    # Sanity: every component pin in design.py exists in the symbol.
    for comp in design.COMPONENTS:
        avail = {p["number"] for p in symbol_pins[comp.symbol]}
        missing = sorted(set(comp.pins) - avail)
        if missing:
            raise RuntimeError(
                f"{comp.ref}: design pins {missing} not in symbol {comp.symbol} (has {sorted(avail)})"
            )
        extra = sorted(avail - set(comp.pins))
        if extra:
            raise RuntimeError(
                f"{comp.ref}: symbol pins {extra} not mapped in design.py"
            )

    out: list[str] = []
    out.append("(kicad_sch")
    out.append("\t(version 20260306)")
    out.append('\t(generator "eeschema")')
    out.append('\t(generator_version "10.0")')
    out.append(f'\t(uuid "{root_uuid}")')
    out.append('\t(paper "A3")')
    out.append("\t(title_block")
    out.append('\t\t(title "Couch LED Control Deck")')
    out.append('\t\t(date "2027-01-01")')
    out.append('\t\t(rev "A")')
    out.append('\t\t(company "waynevanson")')
    out.append('\t\t(comment 1 "4x EC11 knobs -> ESP32-S3-Zero -> SK6812 RGBW")')
    out.append(
        '\t\t(comment 2 "5 V 10 A PSU, 8 A firmware current budget, I2C header for VL53L0X (later step)")'
    )
    out.append("\t)")

    # lib_symbols
    out.append("\t(lib_symbols")
    for lib_id in sorted(lib_blocks):
        block = lib_blocks[lib_id]
        for line in block.splitlines():
            out.append("\t\t" + line)
    out.append("\t)")

    power_ref_counter = 0
    body: list[str] = []

    def snap(value: float) -> float:
        return round(value / 1.27) * 1.27

    for comp in design.COMPONENTS:
        sx, sy = snap(comp.sch_x), snap(comp.sch_y)
        pins = symbol_pins[comp.symbol]
        pin_by_number = {p["number"]: p for p in pins}

        # Reference / value property offsets.
        small = comp.symbol in {
            "Device:R",
            "Device:C",
            "Device:C_Polarized",
            "Device:Fuse",
            "Device:LED",
        }
        ref_dy = -6.5 if small else -14.0
        val_dy = 6.5 if small else 14.0

        body.append("\t(symbol")
        body.append(f'\t\t(lib_id "{comp.symbol}")')
        body.append(f"\t\t(at {sx:.3f} {sy:.3f} 0)")
        body.append("\t\t(unit 1)")
        body.append("\t\t(exclude_from_sim no)")
        body.append("\t\t(in_bom yes)")
        body.append("\t\t(on_board yes)")
        body.append("\t\t(dnp no)")
        body.append(f'\t\t(uuid "{new_uuid()}")')
        body.append(f'\t\t(property "Reference" "{escape(comp.ref)}"')
        body.append(f"\t\t\t(at {sx:.3f} {sy + ref_dy:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append(f'\t\t(property "Value" "{escape(comp.value)}"')
        body.append(f"\t\t\t(at {sx:.3f} {sy + val_dy:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        for prop_name, prop_value in (
            ("Footprint", comp.footprint),
            ("Datasheet", "~"),
            ("Description", comp.description),
        ):
            body.append(f'\t\t(property "{prop_name}" "{escape(prop_value)}"')
            body.append(f"\t\t\t(at {sx:.3f} {sy:.3f} 0)")
            body.append("\t\t\t(effects")
            body.append("\t\t\t\t(font")
            body.append("\t\t\t\t\t(size 1.27 1.27)")
            body.append("\t\t\t\t)")
            body.append("\t\t\t\t(hide yes)")
            body.append("\t\t\t)")
            body.append("\t\t)")
        for pin in sorted(pins, key=lambda p: str(p["number"])):
            body.append(f'\t\t(pin "{escape(str(pin["number"]))}"')
            body.append(f'\t\t\t(uuid "{new_uuid()}")')
            body.append("\t\t)")
        body.append("\t\t(instances")
        body.append(f'\t\t\t(project "{PROJECT_NAME}"')
        body.append(f'\t\t\t\t(path "/{root_uuid}"')
        body.append(f'\t\t\t\t\t(reference "{escape(comp.ref)}")')
        body.append("\t\t\t\t\t(unit 1)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append("\t)")

        # Pins, stubs, labels / power symbols.
        for pin_number, net in comp.pins.items():
            pin = pin_by_number[pin_number]
            # Rotate 0: schematic abs = (sx + px, sy - py)
            px = sx + pin["x"]
            py = sy - pin["y"]
            dx, dy = make_stub(px, py, pin["angle"])
            ex = px + dx * STUB
            ey = py + dy * STUB

            if net == "NC":
                body.append(
                    f'\t(no_connect (at {px:.3f} {py:.3f}) (uuid "{new_uuid()}"))'
                )
                continue

            body.append("\t(wire")
            body.append("\t\t(pts")
            body.append(f"\t\t\t(xy {px:.3f} {py:.3f}) (xy {ex:.3f} {ey:.3f})")
            body.append("\t\t)")
            body.append("\t\t(stroke")
            body.append("\t\t\t(width 0)")
            body.append("\t\t\t(type default)")
            body.append("\t\t)")
            body.append(f'\t\t(uuid "{new_uuid()}")')
            body.append("\t)")

            if net in ("GND", "+5V", "+3V3"):
                power_ref_counter += 1
                pref = f"#PWR{power_ref_counter:02d}"
                lib_id = f"power:{net}"
                body.append("\t(symbol")
                body.append(f'\t\t(lib_id "{lib_id}")')
                body.append(f"\t\t(at {ex:.3f} {ey:.3f} 0)")
                body.append("\t\t(unit 1)")
                body.append("\t\t(exclude_from_sim no)")
                body.append("\t\t(in_bom yes)")
                body.append("\t\t(on_board yes)")
                body.append("\t\t(dnp no)")
                body.append(f'\t\t(uuid "{new_uuid()}")')
                body.append(f'\t\t(property "Reference" "{pref}"')
                body.append(f"\t\t\t(at {ex:.3f} {ey + 6.35:.3f} 0)")
                body.append("\t\t\t(effects")
                body.append("\t\t\t\t(font")
                body.append("\t\t\t\t\t(size 1.27 1.27)")
                body.append("\t\t\t\t)")
                body.append("\t\t\t\t(hide yes)")
                body.append("\t\t\t)")
                body.append("\t\t)")
                body.append(f'\t\t(property "Value" "{net}"')
                body.append(f"\t\t\t(at {ex:.3f} {ey:.3f} 0)")
                body.append("\t\t\t(effects")
                body.append("\t\t\t\t(font")
                body.append("\t\t\t\t\t(size 1.27 1.27)")
                body.append("\t\t\t\t)")
                body.append("\t\t\t)")
                body.append("\t\t)")
                body.append('\t\t(property "Footprint" ""')
                body.append(f"\t\t\t(at {ex:.3f} {ey:.3f} 0)")
                body.append("\t\t\t(effects")
                body.append("\t\t\t\t(font")
                body.append("\t\t\t\t\t(size 1.27 1.27)")
                body.append("\t\t\t\t)")
                body.append("\t\t\t\t(hide yes)")
                body.append("\t\t\t)")
                body.append("\t\t)")
                body.append('\t\t(property "Datasheet" ""')
                body.append(f"\t\t\t(at {ex:.3f} {ey:.3f} 0)")
                body.append("\t\t\t(effects")
                body.append("\t\t\t\t(font")
                body.append("\t\t\t\t\t(size 1.27 1.27)")
                body.append("\t\t\t\t)")
                body.append("\t\t\t\t(hide yes)")
                body.append("\t\t\t)")
                body.append("\t\t)")
                body.append('\t\t(property "Description" "Power symbol"')
                body.append(f"\t\t\t(at {ex:.3f} {ey:.3f} 0)")
                body.append("\t\t\t(effects")
                body.append("\t\t\t\t(font")
                body.append("\t\t\t\t\t(size 1.27 1.27)")
                body.append("\t\t\t\t)")
                body.append("\t\t\t\t(hide yes)")
                body.append("\t\t\t)")
                body.append("\t\t)")
                body.append('\t\t(pin "1"')
                body.append(f'\t\t\t(uuid "{new_uuid()}")')
                body.append("\t\t)")
                body.append("\t\t(instances")
                body.append(f'\t\t\t(project "{PROJECT_NAME}"')
                body.append(f'\t\t\t\t(path "/{root_uuid}"')
                body.append(f'\t\t\t\t\t(reference "{pref}")')
                body.append("\t\t\t\t\t(unit 1)")
                body.append("\t\t\t\t)")
                body.append("\t\t\t)")
                body.append("\t\t)")
                body.append("\t)")
            else:
                angle, justify = label_angle(dx, dy)
                body.append(f'\t(label "{escape(net)}"')
                body.append(f"\t\t(at {ex:.3f} {ey:.3f} {angle})")
                body.append("\t\t(effects")
                body.append("\t\t\t(font")
                body.append("\t\t\t\t(size 1.27 1.27)")
                body.append("\t\t\t)")
                body.append(f"\t\t\t(justify {justify})")
                body.append("\t\t)")
                body.append(f'\t\t(uuid "{new_uuid()}")')
                body.append("\t)")

    # Power flags tell ERC that the passive 5V input / ground network is driven.
    flag_counter = 0
    for net in ("+5V", "GND"):
        flag_counter += 1
        fx, fy = snap(30.0 + flag_counter * 15.0), snap(260.0)
        body.append("\t(symbol")
        body.append('\t\t(lib_id "power:PWR_FLAG")')
        body.append(f"\t\t(at {fx:.3f} {fy:.3f} 0)")
        body.append("\t\t(unit 1)")
        body.append("\t\t(exclude_from_sim no)")
        body.append("\t\t(in_bom yes)")
        body.append("\t\t(on_board yes)")
        body.append("\t\t(dnp no)")
        body.append(f'\t\t(uuid "{new_uuid()}")')
        body.append(f'\t\t(property "Reference" "#FLG{flag_counter:02d}"')
        body.append(f"\t\t\t(at {fx:.3f} {fy - 6.35:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(property "Value" "PWR_FLAG"')
        body.append(f"\t\t\t(at {fx:.3f} {fy - 3.81:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(property "Footprint" ""')
        body.append(f"\t\t\t(at {fx:.3f} {fy:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(property "Datasheet" ""')
        body.append(f"\t\t\t(at {fx:.3f} {fy:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(property "Description" "Power flag"')
        body.append(f"\t\t\t(at {fx:.3f} {fy:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(pin "1"')
        body.append(f'\t\t\t(uuid "{new_uuid()}")')
        body.append("\t\t)")
        body.append("\t\t(instances")
        body.append(f'\t\t\t(project "{PROJECT_NAME}"')
        body.append(f'\t\t\t\t(path "/{root_uuid}"')
        body.append(f'\t\t\t\t\t(reference "#FLG{flag_counter:02d}")')
        body.append("\t\t\t\t\t(unit 1)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append("\t)")
        # Wire from the flag pin to a matching power symbol placed 2.54 mm below.
        py = fy + 2.54
        body.append("\t(wire")
        body.append("\t\t(pts")
        body.append(f"\t\t\t(xy {fx:.3f} {fy:.3f}) (xy {fx:.3f} {py:.3f})")
        body.append("\t\t)")
        body.append("\t\t(stroke")
        body.append("\t\t\t(width 0)")
        body.append("\t\t\t(type default)")
        body.append("\t\t)")
        body.append(f'\t\t(uuid "{new_uuid()}")')
        body.append("\t)")
        body.append("\t(symbol")
        body.append(f'\t\t(lib_id "power:{net}")')
        body.append(f"\t\t(at {fx:.3f} {py:.3f} 0)")
        body.append("\t\t(unit 1)")
        body.append("\t\t(exclude_from_sim no)")
        body.append("\t\t(in_bom yes)")
        body.append("\t\t(on_board yes)")
        body.append("\t\t(dnp no)")
        body.append(f'\t\t(uuid "{new_uuid()}")')
        body.append(f'\t\t(property "Reference" "#PWR{90 + flag_counter:02d}"')
        body.append(f"\t\t\t(at {fx:.3f} {py + 6.35:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append(f'\t\t(property "Value" "{net}"')
        body.append(f"\t\t\t(at {fx:.3f} {py:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(property "Footprint" ""')
        body.append(f"\t\t\t(at {fx:.3f} {py:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(property "Datasheet" ""')
        body.append(f"\t\t\t(at {fx:.3f} {py:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(property "Description" "Power symbol"')
        body.append(f"\t\t\t(at {fx:.3f} {py:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append('\t\t(pin "1"')
        body.append(f'\t\t\t(uuid "{new_uuid()}")')
        body.append("\t\t)")
        body.append("\t)\n")

    out.extend(body)
    out.append("\t(sheet_instances")
    out.append('\t\t(path "/"')
    out.append('\t\t\t(page "1")')
    out.append("\t\t)")
    out.append("\t)")
    out.append("\t(embedded_fonts no)")
    out.append(")")

    KICAD_DIR.mkdir(parents=True, exist_ok=True)
    OUT_SCH.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {OUT_SCH} ({len(design.COMPONENTS)} components)")


if __name__ == "__main__":
    build()
