#!/usr/bin/env python3
"""Generate the root schematic and reusable encoder sheet from design.py.

`couch-controller.kicad_sch` is the root sheet; the four encoders are
hierarchical instances of `encoder.kicad_sch` (SR1230 + 3 pull-ups + 3 RC
filters). Sheets are drawn with short pin stubs, net labels and orthogonal
wires between signal pins. Power nets (+3V3, +5V, GND) use KiCad power symbols.
"""

from __future__ import annotations

import glob
import heapq
import itertools
import os
import sys
import uuid
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
KICAD_DIR = ROOT / "hardware" / "kicad"
CUSTOM_SYM_LIB = KICAD_DIR / "couch-controller.kicad_sym"
OUT_SCH = KICAD_DIR / "couch-controller.kicad_sch"
ENCODER_SCH = KICAD_DIR / "encoder.kicad_sch"
SHEET_FILE = "encoder.kicad_sch"

PROJECT_NAME = "couch-controller"
STUB = 2.54
GRID = 1.27
POWER_SYMBOL_NETS = {"GND", "+5V", "+3V3"}

# Reusable encoder sheet symbol geometry on the root A3 sheet.
SHEET_W = 55.88
SHEET_H = 55.88
SHEET_TOP = 185.42
SHEET_PIN_LEFT = (("A", 12.7), ("B", 22.86), ("SW", 33.02))
SHEET_PIN_RIGHT = (("+3V3", 17.78), ("GND", 30.48))

# Template layout inside encoder.kicad_sch (A4 landscape).
TEMPLATE_SW_X = 88.9
TEMPLATE_SW_Y = 76.2
TEMPLATE_R_Y = 99.06
TEMPLATE_C_Y = 124.46
TEMPLATE_COL_OFFSETS = (-22.86, 0.0, 22.86)
HIER_LABEL_X = 190.5
HIER_LABELS = (
    ("A", 76.2, "passive"),
    ("B", 88.9, "passive"),
    ("SW", 101.6, "passive"),
    ("+3V3", 114.3, "passive"),
    ("GND", 127.0, "passive"),
)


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


def power_symbol_rotation(net: str, dx: float, dy: float) -> int:
    """Rotation so the power symbol graphic points away from its pin."""
    if net == "GND":
        # GND points down at rotation 0.
        if dy > 0:
            return 0
        if dx > 0:
            return 90
        if dy < 0:
            return 180
        return 270
    # +5V/+3V3 arrows point up at rotation 0.
    if dy < 0:
        return 0
    if dx < 0:
        return 90
    if dy > 0:
        return 180
    return 270


POWER_TEXT_OFFSET = 5.08
VERTICAL_PASSIVE_SYMBOLS = {
    "Device:R",
    "Device:C",
    "Device:C_Polarized",
    "Device:Fuse",
}


def component_property_layout(comp) -> list[tuple[str, str, float, float, str | None]]:
    """Return (property, value, dx, dy, justify) offsets in schematic mm."""
    if (
        comp.symbol in VERTICAL_PASSIVE_SYMBOLS
        or comp.symbol == "Mechanical:MountingHole"
    ):
        return [
            ("Reference", comp.ref, 3.81, -1.27, "left"),
            ("Value", comp.value, 3.81, 1.27, "left"),
        ]
    if comp.symbol == "couch-controller:7405":
        # Keep ref/value inside the empty centre of the body, clear of the
        # VCC/GND power symbols on the top and bottom pins.
        return [
            ("Reference", comp.ref, 0.0, -1.27, None),
            ("Value", comp.value, 0.0, 1.27, None),
        ]
    if comp.symbol == "Device:RotaryEncoder_Switch":
        return [
            ("Reference", comp.ref, 0.0, -8.0, None),
            ("Value", comp.value, 0.0, 8.0, None),
        ]
    if comp.symbol == "Device:LED":
        return [
            ("Reference", comp.ref, 0.0, -6.5, None),
            ("Value", comp.value, 0.0, 6.5, None),
        ]
    return [
        ("Reference", comp.ref, 0.0, -14.0, None),
        ("Value", comp.value, 0.0, 14.0, None),
    ]


def snap_grid(value: float) -> float:
    return round(value / GRID) * GRID


def encoder_instances() -> list[dict]:
    """Stable metadata for the four hierarchical encoder sheet instances."""
    instances = []
    for sw_ref, prefix, label, shaft_x, sch_x, r_refs, c_refs in design.ENCODER_DEFS:
        instances.append(
            {
                "sw_ref": sw_ref,
                "prefix": prefix,
                "label": label,
                "sch_x": sch_x,
                "shaft_x": shaft_x,
                "r_refs": tuple(r_refs),
                "c_refs": tuple(c_refs),
                "uuid": new_uuid(),
                "page": 2 + len(instances),
            }
        )
    return instances


def encoder_component_refs(encoders: list[dict]) -> set[str]:
    refs: set[str] = set()
    for enc in encoders:
        refs.add(enc["sw_ref"])
        refs.update(enc["r_refs"])
        refs.update(enc["c_refs"])
    return refs


def generic_encoder_net(net: str, prefix: str) -> str:
    if net in POWER_SYMBOL_NETS:
        return net
    marker = f"{prefix}_"
    if net.startswith(marker):
        return net[len(marker) :]
    return net


def template_encoder_components(encoders: list[dict]) -> list:
    """The seven components placed once inside encoder.kicad_sch."""
    first = encoders[0]
    prefix = first["prefix"]
    components = []

    sw_src = design.by_ref(first["sw_ref"])
    components.append(
        replace(
            sw_src,
            value="SR1230",
            description=(
                "SR1230 rotary encoder with push switch "
                "(30 detents / 15 pulses per revolution)"
            ),
            pins={
                pin: generic_encoder_net(net, prefix)
                for pin, net in sw_src.pins.items()
            },
            sch_x=TEMPLATE_SW_X,
            sch_y=TEMPLATE_SW_Y,
        )
    )

    for idx, (sig, ref) in enumerate(zip(("A", "B", "SW"), first["r_refs"])):
        src = design.by_ref(ref)
        components.append(
            replace(
                src,
                description=f"Encoder {sig} pull-up to +3V3",
                pins={
                    pin: generic_encoder_net(net, prefix)
                    for pin, net in src.pins.items()
                },
                sch_x=TEMPLATE_SW_X + TEMPLATE_COL_OFFSETS[idx],
                sch_y=TEMPLATE_R_Y,
            )
        )

    for idx, (sig, ref) in enumerate(zip(("A", "B", "SW"), first["c_refs"])):
        src = design.by_ref(ref)
        components.append(
            replace(
                src,
                description=f"Encoder {sig} RC filter / debounce capacitor",
                pins={
                    pin: generic_encoder_net(net, prefix)
                    for pin, net in src.pins.items()
                },
                sch_x=TEMPLATE_SW_X + TEMPLATE_COL_OFFSETS[idx],
                sch_y=TEMPLATE_C_Y,
            )
        )

    return components


def encoder_sheet_pins(enc: dict) -> tuple[float, float, list[dict]]:
    left = snap_grid(enc["sch_x"]) - SHEET_W / 2
    top = SHEET_TOP
    pins = []
    for name, dy in SHEET_PIN_LEFT:
        pins.append(
            {
                "name": name,
                "net": f"{enc['prefix']}_{name}",
                "x": left,
                "y": top + dy,
                "dx": -1.0,
                "dy": 0.0,
                "angle": 180,
                "justify": "left",
            }
        )
    for name, dy in SHEET_PIN_RIGHT:
        pins.append(
            {
                "name": name,
                "net": name,
                "x": left + SHEET_W,
                "y": top + dy,
                "dx": 1.0,
                "dy": 0.0,
                "angle": 0,
                "justify": "right",
            }
        )
    return left, top, pins


def emit_sheet_symbol(
    body: list[str],
    root_uuid: str,
    enc: dict,
    left: float,
    top: float,
    pins: list[dict],
) -> None:
    body.append("\t(sheet")
    body.append(f"\t\t(at {left:.3f} {top:.3f})")
    body.append(f"\t\t(size {SHEET_W:.3f} {SHEET_H:.3f})")
    body.append("\t\t(exclude_from_sim no)")
    body.append("\t\t(in_bom yes)")
    body.append("\t\t(on_board yes)")
    body.append("\t\t(dnp no)")
    body.append("\t\t(fields_autoplaced yes)")
    body.append("\t\t(stroke")
    body.append("\t\t\t(width 0.1524)")
    body.append("\t\t\t(type solid)")
    body.append("\t\t)")
    body.append("\t\t(fill")
    body.append("\t\t\t(color 0 0 0 0.0000)")
    body.append("\t\t)")
    body.append(f'\t\t(uuid "{enc["uuid"]}")')
    body.append(f'\t\t(property "Sheetname" "{escape(enc["label"])}"')
    body.append(f"\t\t\t(at {left:.3f} {top - 0.7116:.3f} 0)")
    body.append("\t\t\t(effects")
    body.append("\t\t\t\t(font")
    body.append("\t\t\t\t\t(size 1.27 1.27)")
    body.append("\t\t\t\t)")
    body.append("\t\t\t\t(justify left bottom)")
    body.append("\t\t\t)")
    body.append("\t\t)")
    body.append(f'\t\t(property "Sheetfile" "{SHEET_FILE}"')
    body.append(f"\t\t\t(at {left:.3f} {top + SHEET_H + 0.5846:.3f} 0)")
    body.append("\t\t\t(effects")
    body.append("\t\t\t\t(font")
    body.append("\t\t\t\t\t(size 1.27 1.27)")
    body.append("\t\t\t\t)")
    body.append("\t\t\t\t(justify left top)")
    body.append("\t\t\t)")
    body.append("\t\t)")
    body.append('\t\t(property "Field2" ""')
    body.append(f"\t\t\t(at {left:.3f} {top:.3f} 0)")
    body.append("\t\t\t(effects")
    body.append("\t\t\t\t(font")
    body.append("\t\t\t\t\t(size 1.27 1.27)")
    body.append("\t\t\t\t)")
    body.append("\t\t\t\t(hide yes)")
    body.append("\t\t\t)")
    body.append("\t\t)")
    for pin in pins:
        body.append(f'\t\t(pin "{escape(pin["name"])}" passive')
        body.append(f"\t\t\t(at {pin['x']:.3f} {pin['y']:.3f} {pin['angle']})")
        body.append(f'\t\t\t(uuid "{new_uuid()}")')
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append(f"\t\t\t\t(justify {pin['justify']})")
        body.append("\t\t\t)")
        body.append("\t\t)")
    body.append("\t\t(instances")
    body.append(f'\t\t\t(project "{PROJECT_NAME}"')
    body.append(f'\t\t\t\t(path "/{root_uuid}"')
    body.append(f'\t\t\t\t\t(page "{enc["page"]}")')
    body.append("\t\t\t\t)")
    body.append("\t\t\t)")
    body.append("\t\t)")
    body.append("\t)")


def emit_polyline(body: list[str], points: list[tuple[float, float]]) -> None:
    body.append("\t(polyline")
    body.append("\t\t(pts")
    for x, y in points:
        body.append(f"\t\t\t(xy {x:.3f} {y:.3f})")
    body.append("\t\t)")
    body.append("\t\t(stroke")
    body.append("\t\t\t(width 0.1524)")
    body.append("\t\t\t(type default)")
    body.append("\t\t)")
    body.append("\t\t(fill")
    body.append("\t\t\t(type none)")
    body.append("\t\t)")
    body.append(f'\t\t(uuid "{new_uuid()}")')
    body.append("\t)")


def emit_rectangle(body: list[str], x0: float, y0: float, x1: float, y1: float) -> None:
    body.append("\t(rectangle")
    body.append(f"\t\t(start {x0:.3f} {y0:.3f})")
    body.append(f"\t\t(end {x1:.3f} {y1:.3f})")
    body.append("\t\t(stroke")
    body.append("\t\t\t(width 0.1524)")
    body.append("\t\t\t(type default)")
    body.append("\t\t)")
    body.append("\t\t(fill")
    body.append("\t\t\t(type none)")
    body.append("\t\t)")
    body.append(f'\t\t(uuid "{new_uuid()}")')
    body.append("\t)")


def circle_points(
    cx: float, cy: float, radius: float, segments: int = 16
) -> list[tuple[float, float]]:
    import math

    points = []
    for i in range(segments + 1):
        angle = 2.0 * math.pi * i / segments
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


def emit_sheet_preview(body: list[str], left: float, top: float) -> None:
    """Draw a small vector preview of the encoder sheet inside its rectangle."""

    def xy(dx: float, dy: float) -> tuple[float, float]:
        return left + dx, top + dy

    # Three pull-up / RC columns on the right.
    for dx in (30.5, 36.5, 42.5):
        # +3V3 rail to resistor top, resistor, signal net down to capacitor.
        emit_polyline(body, [xy(dx, 13.0), xy(dx, 15.2)])
        emit_rectangle(body, *xy(dx - 0.6, 15.2), *xy(dx + 0.6, 18.8))
        emit_polyline(body, [xy(dx, 18.8), xy(dx, 29.2)])
        # Capacitor plates and connection down to the GND rail.
        emit_polyline(body, [xy(dx - 1.2, 29.2), xy(dx + 1.2, 29.2)])
        emit_polyline(body, [xy(dx - 1.2, 30.4), xy(dx + 1.2, 30.4)])
        emit_polyline(body, [xy(dx, 30.4), xy(dx, 37.0)])

    emit_polyline(body, [xy(30.5, 13.0), xy(42.5, 13.0)])
    emit_polyline(body, [xy(30.5, 37.0), xy(42.5, 37.0)])

    # Miniature rotary encoder on the left.
    cx, cy = 17.5, 25.0
    emit_polyline(body, circle_points(left + cx, top + cy, 4.2))
    emit_polyline(body, circle_points(left + cx, top + cy, 1.2, segments=10))
    for dy in (20.5, 25.0, 29.5):
        emit_polyline(body, [xy(21.7, dy), xy(25.0, dy)])


def emit_hierarchical_label(
    body: list[str], name: str, shape: str, x: float, y: float
) -> None:
    body.append(f'\t(hierarchical_label "{escape(name)}"')
    body.append(f"\t\t(shape {shape})")
    body.append(f"\t\t(at {x:.3f} {y:.3f} 0)")
    body.append("\t\t(effects")
    body.append("\t\t\t(font")
    body.append("\t\t\t\t(size 1.27 1.27)")
    body.append("\t\t\t)")
    body.append("\t\t\t(justify left)")
    body.append("\t\t)")
    body.append(f'\t\t(uuid "{new_uuid()}")')
    body.append("\t)")


def template_ref_instances(
    root_uuid: str, template_ref: str, encoders: list[dict]
) -> list[tuple[str, str]]:
    """Return (sheet path, reference) for one template component."""
    first = encoders[0]
    result = []
    for enc in encoders:
        if template_ref == first["sw_ref"]:
            actual = enc["sw_ref"]
        elif template_ref in first["r_refs"]:
            actual = enc["r_refs"][first["r_refs"].index(template_ref)]
        elif template_ref in first["c_refs"]:
            actual = enc["c_refs"][first["c_refs"].index(template_ref)]
        else:
            raise KeyError(template_ref)
        result.append((f"/{root_uuid}/{enc['uuid']}", actual))
    return result


def emit_wire(body: list[str], px: float, py: float, ex: float, ey: float) -> None:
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


def emit_net_label(
    body: list[str], net: str, ex: float, ey: float, dx: float, dy: float
) -> None:
    if dy != 0:
        # Horizontal text on a vertical stub stays clear of the stacked
        # labels and passives in the same column.
        angle, justify = 180, "right bottom"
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


def emit_component_symbol(
    body: list[str],
    comp,
    sx: float,
    sy: float,
    pins: list[dict],
    instances: list[tuple[str, str]],
) -> None:
    body.append("\t(symbol")
    body.append(f'\t\t(lib_id "{comp.symbol}")')
    body.append(f"\t\t(at {sx:.3f} {sy:.3f} 0)")
    body.append("\t\t(unit 1)")
    body.append("\t\t(exclude_from_sim no)")
    body.append("\t\t(in_bom yes)")
    body.append("\t\t(on_board yes)")
    body.append("\t\t(dnp no)")
    body.append(f'\t\t(uuid "{new_uuid()}")')
    for prop_name, prop_value, dx, dy, justify in component_property_layout(comp):
        body.append(f'\t\t(property "{prop_name}" "{escape(prop_value)}"')
        body.append(f"\t\t\t(at {sx + dx:.3f} {sy + dy:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        if justify is not None:
            body.append(f"\t\t\t\t(justify {justify})")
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
    for path, ref in instances:
        body.append(f'\t\t\t\t(path "{path}"')
        body.append(f'\t\t\t\t\t(reference "{escape(ref)}")')
        body.append("\t\t\t\t\t(unit 1)")
        body.append("\t\t\t\t)")
    body.append("\t\t\t)")
    body.append("\t\t)")
    body.append("\t)")


def to_grid(value: float) -> int:
    return int(round(value / GRID))


def from_grid(value: int) -> float:
    return round(value * GRID, 3)


def mark_line(
    cells: set[tuple[int, int]], a: tuple[int, int], b: tuple[int, int]
) -> None:
    """Mark all grid cells along an orthogonal line segment."""
    x0, y0 = a
    x1, y1 = b
    if x0 == x1:
        step = 1 if y1 >= y0 else -1
        for y in range(y0, y1 + step, step):
            cells.add((x0, y))
    elif y0 == y1:
        step = 1 if x1 >= x0 else -1
        for x in range(x0, x1 + step, step):
            cells.add((x, y0))
    else:
        raise ValueError(f"non-orthogonal line {a} -> {b}")


def route_manhattan(
    start: tuple[int, int],
    goal: tuple[int, int],
    blocked: set[tuple[int, int]],
    h_wires: set[tuple[int, int]],
    v_wires: set[tuple[int, int]],
    wire_vertices: set[tuple[int, int]],
    max_x: int = 330,
    max_y: int = 234,
) -> list[tuple[int, int]] | None:
    """A* orthogonal router on the schematic grid.

    Existing wires may only be crossed perpendicularly through a straight
    interior cell; crossings do not create junctions in KiCad.
    """
    if start == goal:
        return [start]

    blocked = blocked - {start, goal}
    dirs = ((1, 0), (-1, 0), (0, 1), (0, -1))
    # Directions 0/1 are horizontal, 2/3 are vertical.

    def heuristic(p: tuple[int, int]) -> int:
        return abs(p[0] - goal[0]) + abs(p[1] - goal[1])

    start_state = (start[0], start[1], -1)
    frontier: list[tuple[int, int, int, int, int]] = [
        (heuristic(start), 0, start[0], start[1], -1)
    ]
    came: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    cost_so_far: dict[tuple[int, int, int], int] = {start_state: 0}

    while frontier:
        _, cost, x, y, direction = heapq.heappop(frontier)
        state = (x, y, direction)
        if cost > cost_so_far.get(state, 10**9):
            continue
        if (x, y) == goal:
            path = [(x, y)]
            while state != start_state:
                state = came[state]
                path.append((state[0], state[1]))
            path.reverse()
            return path

        # A wire that entered a crossed cell must continue straight through it.
        if (x, y) in h_wires or (x, y) in v_wires:
            if (x, y) in h_wires and (x, y) in v_wires:
                continue
            if direction < 0:
                continue
            if (x, y) in h_wires and direction < 2:
                continue
            if (x, y) in v_wires and direction >= 2:
                continue
        else:
            pass

        for nd, (dx, dy) in enumerate(dirs):
            nx, ny = x + dx, y + dy
            if not (0 <= nx <= max_x and 0 <= ny <= max_y):
                continue
            if (nx, ny) in blocked:
                continue
            if (nx, ny) == goal:
                pass
            else:
                if (nx, ny) in wire_vertices:
                    continue
                if (nx, ny) in h_wires and (nx, ny) in v_wires:
                    continue
                if (nx, ny) in h_wires and nd < 2:
                    continue
                if (nx, ny) in v_wires and nd >= 2:
                    continue

            turn_cost = 0 if nd == direction else 1
            crossing_cost = 8 if (nx, ny) in h_wires or (nx, ny) in v_wires else 0
            new_cost = cost + 1 + turn_cost + crossing_cost
            nstate = (nx, ny, nd)
            if new_cost < cost_so_far.get(nstate, 10**9):
                cost_so_far[nstate] = new_cost
                came[nstate] = state
                heapq.heappush(
                    frontier,
                    (new_cost + heuristic((nx, ny)), new_cost, nx, ny, nd),
                )
    return None


def simplify_path(path: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Drop intermediate collinear grid points."""
    if len(path) <= 2:
        return path
    result = [path[0]]
    for prev, cur, nxt in zip(path, path[1:], path[2:]):
        d1 = (cur[0] - prev[0], cur[1] - prev[1])
        d2 = (nxt[0] - cur[0], nxt[1] - cur[1])
        if d1 == d2:
            continue
        result.append(cur)
    result.append(path[-1])
    return result


def build_encoder_sheet(root_uuid: str, encoders: list[dict]) -> None:
    """Generate the shared encoder sub-schematic instantiated four times."""
    file_uuid = new_uuid()
    components = template_encoder_components(encoders)
    lib_blocks: dict[str, str] = {}
    symbol_pins: dict[str, list[dict]] = {}

    needed_symbols = {c.symbol for c in components}
    for lib_id in sorted(needed_symbols):
        block, pins = get_symbol_block(lib_id)
        lib_blocks[lib_id] = block
        symbol_pins[lib_id] = pins

    for comp in components:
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
    out.append(f'\t(uuid "{file_uuid}")')
    out.append('\t(paper "A4")')
    out.append("\t(title_block")
    out.append('\t\t(title "SR1230 encoder assembly")')
    out.append('\t\t(date "2027-01-01")')
    out.append('\t\t(rev "A")')
    out.append('\t\t(company "waynevanson")')
    out.append(
        '\t\t(comment 1 "Reusable hierarchical encoder block: SR1230 + 3 pull-ups + 3 RC filters")'
    )
    out.append("\t)")

    out.append("\t(lib_symbols")
    for lib_id in sorted(lib_blocks):
        for line in lib_blocks[lib_id].splitlines():
            out.append("\t\t" + line)
    out.append("\t)")

    body: list[str] = []
    pin_records: dict[str, list[dict]] = {}
    stub_cells: set[tuple[int, int]] = set()
    hard_blocked: set[tuple[int, int]] = set()

    for comp in components:
        sx, sy = snap_grid(comp.sch_x), snap_grid(comp.sch_y)
        pins = symbol_pins[comp.symbol]
        pin_positions = [(sx + pin["x"], sy - pin["y"]) for pin in pins]
        if pin_positions:
            xs = [p[0] for p in pin_positions]
            ys = [p[1] for p in pin_positions]
            gx0, gx1 = to_grid(min(xs)) - 1, to_grid(max(xs)) + 1
            gy0, gy1 = to_grid(min(ys)) - 1, to_grid(max(ys)) + 1
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    hard_blocked.add((gx, gy))

    for comp in components:
        sx, sy = snap_grid(comp.sch_x), snap_grid(comp.sch_y)
        pins = symbol_pins[comp.symbol]
        pin_by_number = {p["number"]: p for p in pins}
        emit_component_symbol(
            body,
            comp,
            sx,
            sy,
            pins,
            template_ref_instances(root_uuid, comp.ref, encoders),
        )
        pin_records[comp.ref] = []
        for pin_number, net in comp.pins.items():
            pin = pin_by_number[pin_number]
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
            pin_records[comp.ref].append(
                {
                    "ref": comp.ref,
                    "pin": pin_number,
                    "net": net,
                    "ex": ex,
                    "ey": ey,
                }
            )
            mark_line(
                stub_cells,
                (to_grid(px), to_grid(py)),
                (to_grid(ex), to_grid(ey)),
            )
            emit_wire(body, px, py, ex, ey)
            if net not in POWER_SYMBOL_NETS:
                emit_net_label(body, net, ex, ey, dx, dy)

    hier_records = []
    for name, y, shape in HIER_LABELS:
        x = HIER_LABEL_X
        emit_hierarchical_label(body, name, shape, x, y)
        # Wires for other nets must not cross a hierarchy label anchor.
        hard_blocked.add((to_grid(x), to_grid(y)))
        hier_records.append({"ref": "hier", "pin": name, "net": name, "ex": x, "ey": y})

    def endpoint_mm(record: dict) -> tuple[int, int]:
        return to_grid(record["ex"]), to_grid(record["ey"])

    hard_blocked |= stub_cells
    nets: dict[str, list[dict]] = {}
    for records in pin_records.values():
        for record in records:
            nets.setdefault(record["net"], []).append(record)
    for record in hier_records:
        nets.setdefault(record["net"], []).append(record)

    h_wires: set[tuple[int, int]] = set()
    v_wires: set[tuple[int, int]] = set()
    wire_vertices: set[tuple[int, int]] = set()
    routed_wire_entries: list[str] = []
    junction_cells: set[tuple[int, int]] = set()
    endpoint_count: dict[tuple[int, int], int] = {}

    def add_wire(a: tuple[int, int], b: tuple[int, int]) -> None:
        if a == b:
            return
        ax, ay = from_grid(a[0]), from_grid(a[1])
        bx, by = from_grid(b[0]), from_grid(b[1])
        routed_wire_entries.extend(
            [
                "\t(wire",
                "\t\t(pts",
                f"\t\t\t(xy {ax:.3f} {ay:.3f}) (xy {bx:.3f} {by:.3f})",
                "\t\t)",
                "\t\t(stroke",
                "\t\t\t(width 0)",
                "\t\t\t(type default)",
                "\t\t)",
                f'\t\t(uuid "{new_uuid()}")',
                "\t)",
            ]
        )
        wire_vertices.add(a)
        wire_vertices.add(b)
        if a[1] == b[1]:
            step = 1 if b[0] > a[0] else -1
            for x in range(a[0] + step, b[0], step):
                h_wires.add((x, a[1]))
        elif a[0] == b[0]:
            step = 1 if b[1] > a[1] else -1
            for y in range(a[1] + step, b[1], step):
                v_wires.add((a[0], y))
        else:
            raise ValueError(f"non-orthogonal wire {a} -> {b}")

    def order_pins(records: list[dict]) -> list[dict]:
        if len(records) <= 2:
            return records
        best: list[dict] | None = None
        best_cost = None
        for perm in itertools.permutations(records):
            cost = 0
            for a, b in zip(perm, perm[1:]):
                ga, gb = endpoint_mm(a), endpoint_mm(b)
                cost += abs(ga[0] - gb[0]) + abs(ga[1] - gb[1])
            if best_cost is None or cost < best_cost:
                best_cost = cost
                best = list(perm)
        assert best is not None
        return best

    net_order = sorted(
        nets.items(),
        key=lambda item: (
            max(
                abs(endpoint_mm(a)[0] - endpoint_mm(b)[0])
                + abs(endpoint_mm(a)[1] - endpoint_mm(b)[1])
                for a in item[1]
                for b in item[1]
            ),
            len(item[1]),
        ),
        reverse=True,
    )

    for net, records in net_order:
        ordered = order_pins(records)
        for a_rec, b_rec in zip(ordered, ordered[1:]):
            start, goal = endpoint_mm(a_rec), endpoint_mm(b_rec)
            path = route_manhattan(
                start,
                goal,
                hard_blocked,
                h_wires,
                v_wires,
                wire_vertices,
                max_x=233,
                max_y=165,
            )
            if path is None:
                raise RuntimeError(
                    f"could not route encoder sheet {net}: "
                    f"{a_rec['ref']}.{a_rec['pin']} -> {b_rec['ref']}.{b_rec['pin']}"
                )
            simplified = simplify_path(path)
            for p, q in zip(simplified, simplified[1:]):
                add_wire(p, q)
            for endpoint in (start, goal):
                endpoint_count[endpoint] = endpoint_count.get(endpoint, 0) + 1

    for records in pin_records.values():
        for record in records:
            cell = endpoint_mm(record)
            endpoint_count[cell] = endpoint_count.get(cell, 0) + 1
    for cell, count in endpoint_count.items():
        if count >= 3:
            junction_cells.add(cell)

    body.extend(routed_wire_entries)
    for gx, gy in sorted(junction_cells):
        x, y = from_grid(gx), from_grid(gy)
        body.append("\t(junction")
        body.append(f"\t\t(at {x:.3f} {y:.3f})")
        body.append("\t\t(diameter 0)")
        body.append("\t\t(color 0 0 0 0)")
        body.append(f'\t\t(uuid "{new_uuid()}")')
        body.append("\t)")

    out.extend(body)
    out.append("\t(embedded_fonts no)")
    out.append(")")

    KICAD_DIR.mkdir(parents=True, exist_ok=True)
    ENCODER_SCH.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {ENCODER_SCH} ({len(components)} template components)")


def build():
    root_uuid = new_uuid()
    encoders = encoder_instances()
    encoder_refs = encoder_component_refs(encoders)
    root_components = [c for c in design.COMPONENTS if c.ref not in encoder_refs]
    lib_blocks: dict[str, str] = {}
    symbol_pins: dict[str, list[dict]] = {}

    needed_symbols = {c.symbol for c in root_components}
    for net in design.POWER_NETS:
        if net in ("GND", "+5V", "+3V3"):
            needed_symbols.add(f"power:{net}")
    needed_symbols.add("power:PWR_FLAG")

    for lib_id in sorted(needed_symbols):
        block, pins = get_symbol_block(lib_id)
        lib_blocks[lib_id] = block
        symbol_pins[lib_id] = pins

    # Sanity: every component pin in design.py exists in the symbol.
    for comp in root_components:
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
    out.append('\t\t(comment 1 "4x SR1230 knobs -> ESP32-S3-Zero -> SK6812 RGBW")')
    out.append(
        '\t\t(comment 2 "5 V 10 A PSU, 8 A firmware current budget, 83 x 100 mm carrier board")'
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

    def append_power_symbol(
        net: str, ex: float, ey: float, dx: float, dy: float
    ) -> None:
        nonlocal power_ref_counter
        power_ref_counter += 1
        pref = f"#PWR{power_ref_counter:02d}"
        lib_id = f"power:{net}"
        rot = power_symbol_rotation(net, dx, dy)
        prop_angle = (-rot) % 360
        tx = ex + dx * POWER_TEXT_OFFSET
        ty = ey + dy * POWER_TEXT_OFFSET
        body.append("\t(symbol")
        body.append(f'\t\t(lib_id "{lib_id}")')
        body.append(f"\t\t(at {ex:.3f} {ey:.3f} {rot})")
        body.append("\t\t(unit 1)")
        body.append("\t\t(exclude_from_sim no)")
        body.append("\t\t(in_bom yes)")
        body.append("\t\t(on_board yes)")
        body.append("\t\t(dnp no)")
        body.append(f'\t\t(uuid "{new_uuid()}")')
        body.append(f'\t\t(property "Reference" "{pref}"')
        body.append(f"\t\t\t(at {ex:.3f} {ey:.3f} 0)")
        body.append("\t\t\t(effects")
        body.append("\t\t\t\t(font")
        body.append("\t\t\t\t\t(size 1.27 1.27)")
        body.append("\t\t\t\t)")
        body.append("\t\t\t\t(hide yes)")
        body.append("\t\t\t)")
        body.append("\t\t)")
        body.append(f'\t\t(property "Value" "{net}"')
        body.append(f"\t\t\t(at {tx:.3f} {ty:.3f} {prop_angle})")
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

    # Routing bookkeeping: existing stubs and symbol bodies are obstacles.
    pin_records: dict[str, list[dict]] = {}
    stub_cells: set[tuple[int, int]] = set()
    hard_blocked: set[tuple[int, int]] = set()

    for comp in root_components:
        sx, sy = snap(comp.sch_x), snap(comp.sch_y)
        pins = symbol_pins[comp.symbol]
        pin_positions = []
        for pin in pins:
            px = sx + pin["x"]
            py = sy - pin["y"]
            pin_positions.append((px, py))
        if pin_positions:
            xs = [p[0] for p in pin_positions]
            ys = [p[1] for p in pin_positions]
            gx0, gx1 = to_grid(min(xs)) - 1, to_grid(max(xs)) + 1
            gy0, gy1 = to_grid(min(ys)) - 1, to_grid(max(ys)) + 1
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    hard_blocked.add((gx, gy))

    # Hierarchical encoder sheet boxes are obstacles for root routing too.
    sheet_layouts: list[tuple[dict, float, float, list[dict]]] = []
    for enc in encoders:
        left, top, sheet_pins = encoder_sheet_pins(enc)
        sheet_layouts.append((enc, left, top, sheet_pins))
        gx0, gx1 = to_grid(left), to_grid(left + SHEET_W)
        gy0, gy1 = to_grid(top), to_grid(top + SHEET_H)
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                hard_blocked.add((gx, gy))

    for comp in root_components:
        sx, sy = snap(comp.sch_x), snap(comp.sch_y)
        pins = symbol_pins[comp.symbol]
        pin_by_number = {p["number"]: p for p in pins}
        pin_records[comp.ref] = []
        for pin_number, net in comp.pins.items():
            if net == "NC":
                continue
            pin = pin_by_number[pin_number]
            px = sx + pin["x"]
            py = sy - pin["y"]
            dx, dy = make_stub(px, py, pin["angle"])
            ex = px + dx * STUB
            ey = py + dy * STUB
            pin_records[comp.ref].append(
                {
                    "ref": comp.ref,
                    "pin": pin_number,
                    "net": net,
                    "ex": ex,
                    "ey": ey,
                }
            )
            mark_line(
                stub_cells,
                (to_grid(px), to_grid(py)),
                (to_grid(ex), to_grid(ey)),
            )

    for enc, left, top, sheet_pins in sheet_layouts:
        key = f"sheet_{enc['label']}"
        pin_records[key] = []
        for sheet_pin in sheet_pins:
            px, py = sheet_pin["x"], sheet_pin["y"]
            dx, dy = sheet_pin["dx"], sheet_pin["dy"]
            ex = px + dx * STUB
            ey = py + dy * STUB
            pin_records[key].append(
                {
                    "ref": enc["label"],
                    "pin": sheet_pin["name"],
                    "net": sheet_pin["net"],
                    "ex": ex,
                    "ey": ey,
                }
            )
            mark_line(
                stub_cells,
                (to_grid(px), to_grid(py)),
                (to_grid(ex), to_grid(ey)),
            )

    for comp in root_components:
        sx, sy = snap(comp.sch_x), snap(comp.sch_y)
        pins = symbol_pins[comp.symbol]
        pin_by_number = {p["number"]: p for p in pins}

        emit_component_symbol(body, comp, sx, sy, pins, [(f"/{root_uuid}", comp.ref)])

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

            emit_wire(body, px, py, ex, ey)

            if net in POWER_SYMBOL_NETS:
                append_power_symbol(net, ex, ey, dx, dy)
            else:
                emit_net_label(body, net, ex, ey, dx, dy)

    for enc, left, top, sheet_pins in sheet_layouts:
        emit_sheet_symbol(body, root_uuid, enc, left, top, sheet_pins)
        emit_sheet_preview(body, left, top)
        for sheet_pin in sheet_pins:
            px, py = sheet_pin["x"], sheet_pin["y"]
            dx, dy = sheet_pin["dx"], sheet_pin["dy"]
            ex = px + dx * STUB
            ey = py + dy * STUB
            emit_wire(body, px, py, ex, ey)
            if sheet_pin["net"] in POWER_SYMBOL_NETS:
                append_power_symbol(sheet_pin["net"], ex, ey, dx, dy)
            else:
                emit_net_label(body, sheet_pin["net"], ex, ey, dx, dy)

    # ---- Routed signal wires ------------------------------------------
    def endpoint_mm(record: dict) -> tuple[int, int]:
        return to_grid(record["ex"]), to_grid(record["ey"])

    hard_blocked |= stub_cells

    # Power flags at the bottom of the sheet are fixed obstacles too.
    for flag_counter in (1, 2):
        fx = snap(30.0 + flag_counter * 15.0)
        fy = snap(264.0)
        mark_line(
            hard_blocked,
            (to_grid(fx), to_grid(fy)),
            (to_grid(fx), to_grid(fy + 2.54)),
        )

    nets: dict[str, list[dict]] = {}
    for records in pin_records.values():
        for record in records:
            if record["net"] in POWER_SYMBOL_NETS:
                continue
            nets.setdefault(record["net"], []).append(record)

    h_wires: set[tuple[int, int]] = set()
    v_wires: set[tuple[int, int]] = set()
    wire_vertices: set[tuple[int, int]] = set()
    routed_wire_entries: list[str] = []
    junction_cells: set[tuple[int, int]] = set()
    endpoint_count: dict[tuple[int, int], int] = {}

    def add_wire(a: tuple[int, int], b: tuple[int, int]) -> None:
        if a == b:
            return
        ax, ay = from_grid(a[0]), from_grid(a[1])
        bx, by = from_grid(b[0]), from_grid(b[1])
        routed_wire_entries.extend(
            [
                "\t(wire",
                "\t\t(pts",
                f"\t\t\t(xy {ax:.3f} {ay:.3f}) (xy {bx:.3f} {by:.3f})",
                "\t\t)",
                "\t\t(stroke",
                "\t\t\t(width 0)",
                "\t\t\t(type default)",
                "\t\t)",
                f'\t\t(uuid "{new_uuid()}")',
                "\t)",
            ]
        )
        # Record interior cells by orientation; endpoints/bends are vertices.
        wire_vertices.add(a)
        wire_vertices.add(b)
        if a[1] == b[1]:
            step = 1 if b[0] > a[0] else -1
            for x in range(a[0] + step, b[0], step):
                h_wires.add((x, a[1]))
        elif a[0] == b[0]:
            step = 1 if b[1] > a[1] else -1
            for y in range(a[1] + step, b[1], step):
                v_wires.add((a[0], y))
        else:
            raise ValueError(f"non-orthogonal wire {a} -> {b}")

    def order_pins(records: list[dict]) -> list[dict]:
        if len(records) <= 2:
            return records
        best: list[dict] | None = None
        best_cost = None

        for perm in itertools.permutations(records):
            cost = 0
            for a, b in zip(perm, perm[1:]):
                ga, gb = endpoint_mm(a), endpoint_mm(b)
                cost += abs(ga[0] - gb[0]) + abs(ga[1] - gb[1])
            if best_cost is None or cost < best_cost:
                best_cost = cost
                best = list(perm)
        assert best is not None
        return best

    # Route short/isolated nets first; longer nets can bend around them.
    net_order = sorted(
        nets.items(),
        key=lambda item: (
            max(
                abs(endpoint_mm(a)[0] - endpoint_mm(b)[0])
                + abs(endpoint_mm(a)[1] - endpoint_mm(b)[1])
                for a in item[1]
                for b in item[1]
            ),
            len(item[1]),
        ),
        reverse=True,
    )

    for net, records in net_order:
        ordered = order_pins(records)
        for a_rec, b_rec in zip(ordered, ordered[1:]):
            start, goal = endpoint_mm(a_rec), endpoint_mm(b_rec)
            path = route_manhattan(
                start, goal, hard_blocked, h_wires, v_wires, wire_vertices
            )
            if path is None:
                raise RuntimeError(
                    f"could not route {net}: {a_rec['ref']}.{a_rec['pin']} -> "
                    f"{b_rec['ref']}.{b_rec['pin']}"
                )
            simplified = simplify_path(path)
            for p, q in zip(simplified, simplified[1:]):
                add_wire(p, q)
            for endpoint in (start, goal):
                endpoint_count[endpoint] = endpoint_count.get(endpoint, 0) + 1

    # Existing stubs contribute one wire endpoint at each pin's stub end.
    for records in pin_records.values():
        for record in records:
            if record["net"] in POWER_SYMBOL_NETS:
                continue
            cell = endpoint_mm(record)
            endpoint_count[cell] = endpoint_count.get(cell, 0) + 1
    for cell, count in endpoint_count.items():
        # A stub plus two routed wires meet at an intermediate chain pin.
        if count >= 3:
            junction_cells.add(cell)

    body.extend(routed_wire_entries)
    for gx, gy in sorted(junction_cells):
        x, y = from_grid(gx), from_grid(gy)
        body.append("\t(junction")
        body.append(f"\t\t(at {x:.3f} {y:.3f})")
        body.append("\t\t(diameter 0)")
        body.append("\t\t(color 0 0 0 0)")
        body.append(f'\t\t(uuid "{new_uuid()}")')
        body.append("\t)")

    # Power flags tell ERC that the passive 5V input / ground network is driven.
    flag_counter = 0
    for net in ("+5V", "GND"):
        flag_counter += 1
        fx, fy = snap(30.0 + flag_counter * 15.0), snap(264.0)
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
        append_power_symbol(net, fx, py, 0.0, 1.0)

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
    print(
        f"wrote {OUT_SCH} ({len(root_components)} root components, "
        f"{len(encoders)} hierarchical encoder sheets)"
    )
    build_encoder_sheet(root_uuid, encoders)


if __name__ == "__main__":
    build()
