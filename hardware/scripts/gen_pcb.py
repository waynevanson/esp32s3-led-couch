#!/usr/bin/env python3
"""Generate hardware/kicad/couch-controller.kicad_pcb from design.py.

Usage (inside `nix shell nixpkgs#kicad nixpkgs#python3 nixpkgs#freerouting`):

    sh hardware/scripts/with_kicad_python.sh hardware/scripts/gen_pcb.py --route

The script places every footprint from `design.py`, assigns nets, pre-routes
the high-current power paths and the SMD ground-return vias, then (with
--route) lets freerouting complete the remaining signal nets through a
Specctra DSN/SES round-trip. Freerouting's routing of the power nets is
discarded and replaced by the fixed power routing and copper pours. Finally
the +5V and GND zones are refilled and the board is saved.
"""

from __future__ import annotations

import argparse
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
KICAD_DIR = ROOT / "hardware" / "kicad"
OUT_PCB = KICAD_DIR / "couch-controller.kicad_pcb"
CUSTOM_PRETTY = KICAD_DIR / "couch-controller.pretty"
TMP_DIR = ROOT / ".tmp"
DSN_PATH = TMP_DIR / "couch-controller.dsn"
SES_PATH = TMP_DIR / "couch-controller.ses"
SES_FILTERED_PATH = TMP_DIR / "couch-controller-filtered.ses"

VIA_SIZE = 0.60
VIA_DRILL = 0.30

# Nominal signal track width requested from freerouting (um in the DSN).
# Freerouting necks down to 60% of this near pads, so 0.35 mm keeps every
# track above the board's 0.20 mm minimum width.
SIGNAL_TRACK_WIDTH_UM = 350

# High-current nets that are routed by hand and must not be touched by the
# autorouter's result.
POWER_NETS = ("GND", "+5V", "5V_IN")

# Reference designators whose silkscreen reference stays visible.
SHOW_REF = {
    "U1",
    "U2",
    "J1",
    "J2",
    "J3",
    "J4",
    "J5",
    "F1",
    "C1",
    "D1",
    "SW1",
    "SW2",
    "SW3",
    "SW4",
}

# Encoder filter capacitor refs, used for the ground-return vias.
ENCODER_CAPS = {
    "HUE": ("C7", "C8", "C9"),
    "SAT": ("C10", "C11", "C12"),
    "WHITE": ("C13", "C14", "C15"),
    "BRIGHT": ("C16", "C17", "C18"),
}


def find_footprint_dir() -> Path:
    for env_name in ("KICAD_FOOTPRINT_DIR", "KICAD10_FOOTPRINT_DIR"):
        value = os.environ.get(env_name)
        if value and Path(value).is_dir():
            return Path(value)
    for pattern in (
        "/nix/store/*-kicad-footprints-*/share/kicad/footprints",
        "/usr/share/kicad/footprints",
        "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints",
    ):
        for hit in sorted(glob.glob(pattern)):
            if Path(hit).is_dir():
                return Path(hit)
    raise FileNotFoundError("could not locate KiCad footprint directory")


FP_BASE = find_footprint_dir()


def V(x: float, y: float):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))


def poly(points: list[tuple[float, float]]):
    vec = pcbnew.VECTOR_VECTOR2I()
    for x, y in points:
        vec.append(V(x, y))
    return vec


def load_footprint(footprint_id: str):
    lib_name, fp_name = footprint_id.split(":", 1)
    if lib_name == "couch-controller":
        lib_dir = CUSTOM_PRETTY
    else:
        lib_dir = FP_BASE / f"{lib_name}.pretty"
    fp = pcbnew.FootprintLoad(str(lib_dir), fp_name)
    if fp is None:
        raise RuntimeError(f"footprint not found: {footprint_id} in {lib_dir}")
    return fp


def add_track(board, net, start, end, width, layer):
    track = pcbnew.PCB_TRACK(board)
    track.SetStart(V(*start))
    track.SetEnd(V(*end))
    track.SetWidth(pcbnew.FromMM(width))
    track.SetLayer(layer)
    track.SetNet(net)
    board.Add(track)
    return track


def add_via(board, net, x, y, size=VIA_SIZE, drill=VIA_DRILL):
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(V(x, y))
    via.SetWidth(pcbnew.FromMM(size))
    via.SetDrill(pcbnew.FromMM(drill))
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetNet(net)
    board.Add(via)
    return via


def add_edge_cuts(board):
    w, h = design.BOARD_WIDTH, design.BOARD_HEIGHT
    nx0, nx1, ny = design.USB_NOTCH
    pts = [
        (0.0, 0.0),
        (w, 0.0),
        (w, h),
        (nx1, h),
        (nx1, ny),
        (nx0, ny),
        (nx0, h),
        (0.0, h),
        (0.0, 0.0),
    ]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(V(x1, y1))
        seg.SetEnd(V(x2, y2))
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(pcbnew.FromMM(0.10))
        board.Add(seg)


def add_text(board, text, x, y, size=1.0, angle=0.0):
    item = pcbnew.PCB_TEXT(board)
    item.SetText(text)
    item.SetPosition(V(x, y))
    item.SetLayer(pcbnew.F_SilkS)
    item.SetTextSize(V(size, size))
    item.SetTextThickness(pcbnew.FromMM(size * 0.15))
    item.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
    item.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
    if angle:
        item.SetTextAngleDegrees(angle)
    board.Add(item)
    return item


def build_board():
    board = pcbnew.BOARD()
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(pcbnew.FromMM(design.BOARD_THICKNESS))

    nets: dict[str, pcbnew.NETINFO_ITEM] = {}

    def get_net(name: str):
        if name not in nets:
            net = pcbnew.NETINFO_ITEM(board, name)
            board.Add(net)
            nets[name] = net
        return nets[name]

    for net_name in design.all_nets():
        get_net(net_name)

    pads: dict[tuple[str, str], pcbnew.PAD] = {}

    for comp in design.COMPONENTS:
        fp = load_footprint(comp.footprint)
        fp.SetPosition(V(comp.pcb_x, comp.pcb_y))
        fp.SetOrientationDegrees(comp.pcb_rot)
        fp.SetReference(comp.ref)
        fp.SetValue(comp.value)
        fp.Reference().SetVisible(comp.ref in SHOW_REF)
        fp.Value().SetVisible(False)
        if comp.ref in SHOW_REF:
            fp.Reference().SetTextSize(V(0.8, 0.8))
            fp.Reference().SetTextThickness(pcbnew.FromMM(0.15))
        board.Add(fp)

        for pad in fp.Pads():
            number = pad.GetNumber()
            if number:
                pads[(comp.ref, number)] = pad
            net_name = comp.pins.get(number)
            if net_name and net_name != "NC":
                pad.SetNet(get_net(net_name))

    add_edge_cuts(board)

    # ---- Silkscreen labels --------------------------------------------
    for shaft_x, label in (
        (25.0, "HUE"),
        (55.0, "SAT"),
        (85.0, "WHITE MIX"),
        (115.0, "BRIGHT"),
    ):
        add_text(board, label, shaft_x, 3.0, size=1.2)
    add_text(board, "5V IN", 132.0, 89.2, size=0.8)
    add_text(board, "STRIP 1", 132.0, 19.0, size=0.9)
    add_text(board, "STRIP 2", 132.0, 39.0, size=0.9)
    add_text(board, "5V AUX", 132.0, 74.5, size=0.8)
    add_text(board, "I2C TOF", 18.0, 57.5, size=0.9)
    add_text(board, "ESP32-S3-ZERO", 70.0, 56.0, size=0.8)
    add_text(board, "74AHCT125", 86.2, 35.5, size=0.8)
    add_text(board, "5V 8A BUDGET", 55.0, 87.5, size=0.8)

    return board, nets, pads


def route_fixed_power(board, nets, pads):
    """Route the high-current paths and SMD ground return vias."""

    def pad_xy(ref: str, number: str) -> tuple[float, float]:
        pos = pads[(ref, number)].GetPosition()
        return pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)

    v5 = nets["+5V"]

    # ---- J1 (5V_IN) -> F1 pin 1 (5V_IN) ------------------------------
    j1_5v = pad_xy("J1", "1")
    f1_in = pad_xy("F1", "1")
    add_track(board, nets["5V_IN"], j1_5v, f1_in, design.TRACK_5V_IN, pcbnew.F_Cu)

    # ---- +5V feeds to the ESP32, level shifter and decoupling --------
    u1_5v = pad_xy("U1", "1")
    c2_5v = pad_xy("C2", "1")
    c3_5v = pad_xy("C3", "1")
    r1_5v = pad_xy("R1", "1")

    add_track(board, v5, u1_5v, c2_5v, design.TRACK_5V, pcbnew.F_Cu)
    # Hop over the GND pads of C2/C3, then head up and right to R1.
    add_track(board, v5, c2_5v, (c2_5v[0], 82.2), design.TRACK_5V, pcbnew.F_Cu)
    add_track(
        board,
        v5,
        (c2_5v[0], 82.2),
        (c3_5v[0], 82.2),
        design.TRACK_5V,
        pcbnew.F_Cu,
    )
    add_track(board, v5, (c3_5v[0], 82.2), c3_5v, design.TRACK_5V, pcbnew.F_Cu)
    add_track(
        board, v5, (c3_5v[0], 82.2), (c3_5v[0], 79.5), design.TRACK_5V, pcbnew.F_Cu
    )
    add_track(
        board, v5, (c3_5v[0], 79.5), (r1_5v[0], 78.5), design.TRACK_5V, pcbnew.F_Cu
    )
    add_track(board, v5, (r1_5v[0], 78.5), r1_5v, design.TRACK_5V, pcbnew.F_Cu)
    add_track(board, v5, r1_5v, (112.5, r1_5v[1]), design.TRACK_5V, pcbnew.F_Cu)

    c5_5v = pad_xy("C5", "1")
    # C5 pin 1 goes up over its GND pad and into the pour, and down to a
    # via for U2 VCC (pin 14).
    add_track(board, v5, c5_5v, (c5_5v[0], 47.5), design.TRACK_5V, pcbnew.F_Cu)
    add_track(board, v5, (c5_5v[0], 47.5), (113.0, 47.5), design.TRACK_5V, pcbnew.F_Cu)
    add_track(board, v5, c5_5v, (c5_5v[0], 52.0), design.TRACK_5V, pcbnew.F_Cu)
    add_via(board, v5, c5_5v[0], 52.0)
    u2_vcc = pad_xy("U2", "14")
    add_track(board, v5, (c5_5v[0], 52.0), (95.0, 56.0), design.TRACK_5V, pcbnew.B_Cu)
    add_track(
        board,
        v5,
        (95.0, 56.0),
        (u2_vcc[0] + 0.6, 56.0),
        design.TRACK_5V,
        pcbnew.B_Cu,
    )
    add_track(board, v5, (u2_vcc[0] + 0.6, 56.0), u2_vcc, design.TRACK_5V, pcbnew.B_Cu)

    # ---- SMD ground return vias --------------------------------------
    gnd = nets["GND"]

    def gnd_via_from_pad(ref: str, number: str, via_xy: tuple[float, float]):
        px, py = pad_xy(ref, number)
        vx, vy = via_xy
        if (vx, vy) != (px, py):
            add_track(board, gnd, (px, py), (vx, vy), design.TRACK_3V3, pcbnew.F_Cu)
        add_via(board, gnd, vx, vy)

    # Encoder filter capacitors: a common F.Cu ground bus below the whole
    # capacitor row, tied to a via at each capacitor and to U2 pin 13.
    cap_gnd_x = []
    for enc in ("HUE", "SAT", "WHITE", "BRIGHT"):
        for c_ref in ENCODER_CAPS[enc]:
            px, py = pad_xy(c_ref, "1")
            cap_gnd_x.append(px)
            add_track(board, gnd, (px, py), (px, 31.5), design.TRACK_3V3, pcbnew.F_Cu)
            add_via(board, gnd, px, 29.6)
    bus_y = 31.5
    add_track(
        board,
        gnd,
        (min(cap_gnd_x), bus_y),
        (max(cap_gnd_x), bus_y),
        design.TRACK_3V3,
        pcbnew.F_Cu,
    )
    u2_gnd = pad_xy("U2", "13")
    add_track(
        board, gnd, (69.0, bus_y), (69.0, u2_gnd[1]), design.TRACK_3V3, pcbnew.F_Cu
    )
    add_track(board, gnd, (69.0, u2_gnd[1]), u2_gnd, design.TRACK_3V3, pcbnew.F_Cu)

    # ESP32 / level-shifter decoupling and the LED data pulldown.
    gnd_via_from_pad("C2", "2", (84.95, 86.0))
    gnd_via_from_pad("C3", "2", (89.45, 86.0))
    gnd_via_from_pad("C4", "2", (86.5, 75.0))
    gnd_via_from_pad("C5", "2", (104.5, 50.0))
    gnd_via_from_pad("C6", "2", (117.05, 76.0))
    # R4's ground pad joins the F.Cu ground trunk directly.
    r4_px, r4_py = pad_xy("R4", "2")
    add_track(board, gnd, (r4_px, r4_py), (69.0, r4_py), design.TRACK_3V3, pcbnew.F_Cu)


def _skip_ws(text: str, i: int, end: int) -> int:
    while i < end and text[i] in " \t\r\n":
        i += 1
    return i


def _read_token(text: str, i: int, end: int) -> tuple[str, int]:
    if text[i] == '"':
        j = i + 1
        buf = []
        while j < end:
            c = text[j]
            if c == "\\":
                buf.append(text[j + 1])
                j += 2
            elif c == '"':
                j += 1
                break
            else:
                buf.append(c)
                j += 1
        return "".join(buf), j
    j = i
    while j < end and text[j] not in ' \t\r\n()"':
        j += 1
    return text[i:j], j


def _block_end(text: str, start: int) -> int:
    """Return the index just past the closing paren matching text[start]."""
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        c = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
            continue
        if c == '"':
            in_string = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
    raise ValueError("unbalanced S-expression")


def filter_ses(src: Path, dst: Path, drop_nets: set[str]) -> None:
    """Copy a Specctra session file without the given nets' routes."""
    text = src.read_text(encoding="utf-8")
    marker = "(network_out"
    net_out = text.find(marker)
    if net_out == -1:
        raise ValueError(f"no network_out section in {src}")
    net_out_end = _block_end(text, net_out)
    body_end = net_out_end - 1

    children: list[tuple[int, int, bool]] = []
    i = net_out + len(marker)
    while True:
        i = _skip_ws(text, i, body_end)
        if i >= body_end:
            break
        if text[i] != "(":
            raise ValueError(f"unexpected token in network_out at {i}")
        child_end = _block_end(text, i)
        j = _skip_ws(text, i + 1, child_end)
        head, j = _read_token(text, j, child_end)
        keep = True
        if head == "net":
            j = _skip_ws(text, j, child_end)
            name, _ = _read_token(text, j, child_end)
            keep = name not in drop_nets
        children.append((i, child_end, keep))
        i = child_end

    out = [text[: net_out + len(marker)]]
    cursor = net_out + len(marker)
    for start, end, keep in children:
        out.append(text[cursor:start])
        if keep:
            out.append(text[start:end])
        cursor = end
    out.append(text[cursor:])
    dst.write_text("".join(out), encoding="utf-8")


def collect_nets(board):
    """Re-fetch net objects after ImportSpecctraSES invalidates old ones."""
    nets = {}
    for name in design.all_nets():
        net = board.FindNet(name)
        if net is None:
            raise RuntimeError(f"net {name!r} missing after SES import")
        nets[name] = net
    return nets


def collect_pads(board):
    """Re-fetch pad objects after ImportSpecctraSES invalidates old ones."""
    pads = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            number = pad.GetNumber()
            if number:
                pads[(ref, number)] = pad
    return pads


def set_dsn_track_width(dsn_path: Path, width_um: int) -> None:
    """Raise the Specctra default/class rule track width before routing."""
    text = dsn_path.read_text(encoding="utf-8")
    old = "(width 200)"
    new = f"(width {width_um})"
    if old not in text:
        raise RuntimeError("DSN did not contain the expected width rule")
    dsn_path.write_text(text.replace(old, new), encoding="utf-8")


def add_zones(board, nets):
    # +5V copper pour for the strip outputs, bulk capacitor and fuse output.
    # Main rectangle plus a lower-left tab that reaches F1 pin 2.
    zone_5v = pcbnew.ZONE(board)
    zone_5v.SetLayer(pcbnew.F_Cu)
    zone_5v.SetNet(nets["+5V"])
    zone_5v.SetAssignedPriority(0)
    zone_5v.SetLocalClearance(pcbnew.FromMM(0.30))
    zone_5v.SetMinThickness(pcbnew.FromMM(0.25))
    zone_5v.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    zone_5v.AddPolygon(
        poly(
            [
                (112.0, 16.0),
                (138.5, 16.0),
                (138.5, 78.0),
                (116.0, 78.0),
                (116.0, 88.5),
                (108.0, 88.5),
                (108.0, 78.0),
                (112.0, 78.0),
            ]
        )
    )
    zone_5v.SetZoneName("+5V pour")
    board.Add(zone_5v)

    # GND plane on the bottom layer.
    zone_gnd = pcbnew.ZONE(board)
    zone_gnd.SetLayer(pcbnew.B_Cu)
    zone_gnd.SetNet(nets["GND"])
    zone_gnd.SetAssignedPriority(0)
    zone_gnd.SetLocalClearance(pcbnew.FromMM(0.30))
    zone_gnd.SetMinThickness(pcbnew.FromMM(0.25))
    # Solid connection avoids starved thermal spokes on crowded THT pads.
    zone_gnd.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    zone_gnd.AddPolygon(
        poly(
            [
                (1.0, 1.0),
                (design.BOARD_WIDTH - 1.0, 1.0),
                (design.BOARD_WIDTH - 1.0, design.BOARD_HEIGHT - 1.0),
                (1.0, design.BOARD_HEIGHT - 1.0),
            ]
        )
    )
    zone_gnd.SetZoneName("GND plane")
    board.Add(zone_gnd)


def run_freerouting(dsn_path: Path, ses_path: Path):
    freerouting = shutil.which("freerouting")
    if freerouting is None:
        raise RuntimeError("freerouting not found in PATH")
    if ses_path.exists():
        ses_path.unlink()
    cmd = [
        freerouting,
        "-de",
        str(dsn_path),
        "-do",
        str(ses_path),
        "-mp",
        "100",
        "-mt",
        "8",
    ]
    print("running:", " ".join(cmd))
    subprocess.run(cmd, check=True)
    if not ses_path.exists():
        raise RuntimeError(f"freerouting did not produce {ses_path}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--route",
        action="store_true",
        help="run freerouting via DSN/SES after placement",
    )
    args = parser.parse_args()

    TMP_DIR.mkdir(exist_ok=True)
    board, nets, pads = build_board()
    route_fixed_power(board, nets, pads)

    if args.route:
        pcbnew.ExportSpecctraDSN(board, str(DSN_PATH))
        set_dsn_track_width(DSN_PATH, SIGNAL_TRACK_WIDTH_UM)
        print(f"wrote {DSN_PATH}")
        run_freerouting(DSN_PATH, SES_PATH)
        # Drop the autorouter's power-net routes before importing so the fixed
        # power routing and pours remain exactly as built above.
        filter_ses(SES_PATH, SES_FILTERED_PATH, set(POWER_NETS))
        ok = pcbnew.ImportSpecctraSES(board, str(SES_FILTERED_PATH))
        print(f"ImportSpecctraSES (filtered) -> {ok}")
        # ImportSpecctraSES replaces the board's wiring; re-fetch the SWIG
        # wrappers and restore our fixed power routing.
        nets = collect_nets(board)
        pads = collect_pads(board)
        route_fixed_power(board, nets, pads)

    add_zones(board, nets)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())

    KICAD_DIR.mkdir(parents=True, exist_ok=True)
    pcbnew.SaveBoard(str(OUT_PCB), board)
    print(f"wrote {OUT_PCB}")


if __name__ == "__main__":
    main()
