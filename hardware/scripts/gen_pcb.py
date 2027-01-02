#!/usr/bin/env python3
"""Generate hardware/kicad/couch-controller.kicad_pcb from design.py.

Usage (inside `nix shell nixpkgs#kicad nixpkgs#python3 nixpkgs#freerouting`):

    sh hardware/scripts/with_kicad_python.sh hardware/scripts/gen_pcb.py --route

The script places every footprint from `design.py`, assigns nets, pre-routes
the high-current 5V_IN path, then (with --route) lets freerouting complete
the remaining nets through a Specctra DSN/SES round-trip. The fixed power
tracks are protected in the session so freerouting routes around them.
Finally the +5V and GND copper pours are added, refilled and the board is
saved.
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

VIA_SIZE = 0.60
VIA_DRILL = 0.30

# Nominal track width requested from freerouting (um in the DSN).
# Freerouting may neck down near pads; 0.35 mm keeps every track above the
# board's 0.20 mm minimum width.
SIGNAL_TRACK_WIDTH_UM = 350

# Reference designators whose silkscreen reference stays visible.
SHOW_REF = {"U1", "U2", "F1", "C1", "D1"}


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

    # Keep the rotated module / bulk-cap references clear of the board edge
    # and the fuse body, and out of the USB cable notch.
    for fp in board.GetFootprints():
        if fp.GetReference() == "U1":
            fp.Reference().SetPosition(V(14.5, design.BOARD_HEIGHT - 7.1))
        elif fp.GetReference() == "C1":
            fp.Reference().SetPosition(V(70.5, 72.5))

    # ---- Silkscreen labels --------------------------------------------
    for shaft_x, label in (
        (13.25, "HUE"),
        (32.25, "CHROMA"),
        (51.25, "LIGHTNESS"),
        (70.25, "BRIGHT"),
    ):
        add_text(board, label, shaft_x, 1.35, size=1.0)
    terminal_label_y = design.BOARD_HEIGHT - 11.7
    add_text(board, "STRIP 1", 32.75, terminal_label_y, size=0.8)
    add_text(board, "STRIP 2", 49.84, terminal_label_y, size=0.8)
    add_text(board, "5V AUX", 64.40, terminal_label_y, size=0.8)
    add_text(board, "5V IN", 76.42, terminal_label_y, size=0.8)
    add_text(board, "ESP32-S3-ZERO", 14.5, design.BOARD_HEIGHT - 33.05, size=0.8)

    return board, nets, pads


def route_fixed_power(board, nets, pads):
    """Route the high-current 5V_IN path; THT GND pads use the B.Cu plane."""

    def pad_xy(ref: str, number: str) -> tuple[float, float]:
        pos = pads[(ref, number)].GetPosition()
        return pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)

    v5 = nets["+5V"]

    # ---- J1 (5V_IN) -> F1 pin 1 (5V_IN) ------------------------------
    # Route on B.Cu so the F.Cu +5V pour is not cut; both pads are THT.
    j1_5v = pad_xy("J1", "1")
    f1_in = pad_xy("F1", "1")
    jog_y = design.BOARD_HEIGHT - 10.0
    add_track(
        board,
        nets["5V_IN"],
        j1_5v,
        (j1_5v[0], jog_y),
        design.TRACK_5V_IN,
        pcbnew.B_Cu,
    )
    add_track(
        board,
        nets["5V_IN"],
        (j1_5v[0], jog_y),
        (f1_in[0], jog_y),
        design.TRACK_5V_IN,
        pcbnew.B_Cu,
    )
    add_track(
        board,
        nets["5V_IN"],
        (f1_in[0], jog_y),
        f1_in,
        design.TRACK_5V_IN,
        pcbnew.B_Cu,
    )

    # ---- +5V feed to the ESP32 module --------------------------------
    # Every other +5V pad sits inside the F.Cu +5V pour.
    u1_5v = pad_xy("U1", "1")
    add_track(board, v5, u1_5v, (24.0, u1_5v[1]), design.TRACK_5V, pcbnew.F_Cu)


def set_dsn_track_width(dsn_path: Path, width_um: int) -> None:
    """Raise the Specctra default/class rule track width before routing."""
    text = dsn_path.read_text(encoding="utf-8")
    old = "(width 200)"
    new = f"(width {width_um})"
    if old not in text:
        raise RuntimeError("DSN did not contain the expected width rule")
    dsn_path.write_text(text.replace(old, new), encoding="utf-8")


def add_zones(board, nets):
    # +5V copper pour covering the level shifter, bulk capacitor, fuse output,
    # power LED and all +5V terminal pins. Different-net pads/tracks are
    # cleared automatically by the zone filler.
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
                (23.8, 34.0),
                (design.BOARD_WIDTH - 1.5, 34.0),
                (design.BOARD_WIDTH - 1.5, design.BOARD_HEIGHT - 1.5),
                (23.8, design.BOARD_HEIGHT - 1.5),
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
        # Import the full session. The fixed power tracks are exported as
        # protected wires and survive the round-trip; the autorouter's
        # GND/+5V tracks multiply with the copper pours to connect every pad
        # across routing splits in the planes.
        ok = pcbnew.ImportSpecctraSES(board, str(SES_PATH))
        print(f"ImportSpecctraSES -> {ok}")

    add_zones(board, nets)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())

    KICAD_DIR.mkdir(parents=True, exist_ok=True)
    pcbnew.SaveBoard(str(OUT_PCB), board)
    print(f"wrote {OUT_PCB}")


if __name__ == "__main__":
    main()
