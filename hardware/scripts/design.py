"""Single source of truth for the Couch LED Control Deck hardware.

Both the schematic generator and the PCB generator import this module so the
netlist, BOM and board stay in sync.

Board: 83 x 60.5 mm, 2-layer, ESP32-S3-Zero + four SR1230 encoders + SK6812 RGBW
level-shifted outputs rated for an 8 A firmware current budget (10 A PSU).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Component:
    ref: str
    value: str
    symbol: str
    footprint: str
    pins: dict[str, str] = field(default_factory=dict)
    description: str = ""
    # Schematic placement (mm, A3 sheet).
    sch_x: float = 0.0
    sch_y: float = 0.0
    # PCB placement (mm, origin at top-left of 83 x 60.5 board).
    pcb_x: float = 0.0
    pcb_y: float = 0.0
    pcb_rot: float = 0.0
    # Optional BOM fields.
    mpn: str = ""


BOARD_WIDTH = 83.0
BOARD_HEIGHT = 60.5
BOARD_THICKNESS = 1.6

# USB-C cable access notch in the bottom edge: (x0, x1, y_inner).
# U1 is rotated 180 deg so its USB connector faces the bottom edge at y ~ 52.5.
USB_NOTCH = (7.5, 21.5, 54.5)

POWER_NETS = {"GND", "+5V", "+3V3", "5V_IN"}

# Approximate design rule values used by the generator and documented in the
# hardware README. Track widths are in mm.
TRACK_SIGNAL = 0.30
TRACK_3V3 = 0.50
TRACK_5V = 0.80
TRACK_5V_BUS = 4.00
TRACK_5V_IN = 3.00

COMPONENTS: list[Component] = []


def add(comp: Component) -> Component:
    COMPONENTS.append(comp)
    return comp


def net_class(net: str) -> str:
    """Return 'power', 'power_3v3', or 'signal' for docs/routing."""
    if net in ("+5V", "GND", "5V_IN"):
        return "power"
    if net == "+3V3":
        return "power_3v3"
    return "signal"


def by_ref(ref: str) -> Component:
    for c in COMPONENTS:
        if c.ref == ref:
            return c
    raise KeyError(ref)


# ---------------------------------------------------------------------------
# Module + logic
# ---------------------------------------------------------------------------

add(
    Component(
        ref="U1",
        value="ESP32-S3-Zero",
        symbol="couch-controller:ESP32-S3-Zero",
        footprint="couch-controller:ESP32-S3-Zero",
        description="Waveshare ESP32-S3-Zero (ESP32-S3FH4R2, 4 MB flash, 2 MB PSRAM)",
        # Pads 4..18 are IO1..IO6, IO43, IO44, IO13, IO12, IO11, IO10,
        # IO9, IO8, IO7 on the Waveshare ESP32-S3-Zero (USB end = pads 1/10).
        pins={
            "1": "+5V",
            "2": "GND",
            "3": "+3V3",
            "4": "BRIGHT_SW",
            "5": "BRIGHT_B",
            "6": "BRIGHT_A",
            "7": "VALUE_SW",
            "8": "VALUE_B",
            "9": "VALUE_A",
            "10": "NC",
            "11": "HUE_A",
            "12": "LED_DATA_3V3",
            "13": "NC",
            "14": "HUE_B",
            "15": "HUE_SW",
            "16": "SAT_A",
            "17": "SAT_B",
            "18": "SAT_SW",
        },
        sch_x=72.0,
        sch_y=140.0,
        pcb_x=14.5,
        pcb_y=40.75,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="U2",
        value="74AHCT125N",
        symbol="couch-controller:74AHCT125",
        footprint="Package_DIP:DIP-14_W7.62mm",
        description="Quad 3-state buffer, TTL inputs, 3.3 V to 5 V level shifter for SK6812 data",
        mpn="SN74AHCT125N",
        pins={
            "1": "GND",  # 1OE# enabled
            "2": "LED_DATA_3V3",
            "3": "LED_DATA_OUT1",
            "4": "GND",  # 2OE# enabled
            "5": "LED_DATA_3V3",
            "6": "LED_DATA_OUT2",
            "7": "GND",
            "8": "NC",  # 3Y unused
            "9": "GND",  # 3A tied low
            "10": "GND",  # 3OE# active, 3A tied low
            "11": "NC",  # 4Y unused
            "12": "GND",  # 4A tied low
            "13": "GND",  # 4OE# active, 4A tied low
            "14": "+5V",
        },
        sch_x=210.0,
        sch_y=140.0,
        # Rotated 270 deg so the DIP lies horizontally between the knobs and
        # the strip terminals, with the two outputs facing the data resistors.
        pcb_x=48.0,
        pcb_y=31.5,
        pcb_rot=270.0,
    )
)

# ---------------------------------------------------------------------------
# Rotary encoders + RC filters / pull-ups
# ---------------------------------------------------------------------------
# (ref, net prefix, shaft center x, schematic x, refs for R_A/R_B/R_SW, refs
# for C_A/C_B/C_SW)
ENCODER_DEFS = [
    ("SW1", "HUE", "HUE", 13.25, 55.0, ("R5", "R6", "R7"), ("C7", "C8", "C9")),
    ("SW2", "SAT", "SAT", 32.25, 155.0, ("R8", "R9", "R10"), ("C10", "C11", "C12")),
    (
        "SW3",
        "VALUE",
        "VALUE",
        51.25,
        255.0,
        ("R11", "R12", "R13"),
        ("C13", "C14", "C15"),
    ),
    (
        "SW4",
        "BRIGHT",
        "BRIGHT",
        70.25,
        355.0,
        ("R14", "R15", "R16"),
        ("C16", "C17", "C18"),
    ),
]

# PCB origin for an SR1230 footprint so the shaft sits at (shaft_x, 10.0 mm).
# Footprint origin is the A pad; shaft is at (7.6, 2.5) local. The RC parts
# sit in a tight 5 mm column pitch directly below each encoder.
for sw_ref, prefix, label, shaft_x, sch_x, r_refs, c_refs in ENCODER_DEFS:
    origin_x = shaft_x - 7.6
    origin_y = 10.0 - 2.5

    add(
        Component(
            ref=sw_ref,
            value=label,
            symbol="Device:RotaryEncoder_Switch",
            footprint="couch-controller:SR1230",
            description=(
                "SR1230 rotary encoder with push switch (30 detents / 15 pulses "
                f"per revolution), {label.lower()} knob"
            ),
            mpn="SR1230",
            pins={
                "A": f"{prefix}_A",
                "B": f"{prefix}_B",
                "C": "GND",
                "S1": f"{prefix}_SW",
                "S2": "GND",
            },
            sch_x=sch_x,
            sch_y=205.0,
            pcb_x=origin_x,
            pcb_y=origin_y,
            pcb_rot=0.0,
        )
    )

    # Pull-ups: pin 1 -> +3V3, pin 2 -> signal.
    for idx, (r_ref, sig) in enumerate(zip(r_refs, ("A", "B", "SW"))):
        add(
            Component(
                ref=r_ref,
                value="10k",
                symbol="Device:R",
                footprint="Resistor_SMD:R_0805_2012Metric",
                description=f"{label} encoder {sig} pull-up to +3V3",
                pins={"1": "+3V3", "2": f"{prefix}_{sig}"},
                sch_x=sch_x - 18.0 + idx * 18.0,
                sch_y=228.0,
                pcb_x=origin_x + 2.0 + idx * 5.0,
                pcb_y=19.5,
                pcb_rot=0.0,
            )
        )

    # RC capacitors: pin 1 -> GND, pin 2 -> signal.
    # A/B use 10 nF (fast enough for encoder edges through the 10k pull-up);
    # the push switch uses 100 nF for contact debounce.
    for idx, (c_ref, sig) in enumerate(zip(c_refs, ("A", "B", "SW"))):
        cap_value = "100nF" if sig == "SW" else "10nF"
        add(
            Component(
                ref=c_ref,
                value=cap_value,
                symbol="Device:C",
                footprint="Capacitor_SMD:C_0805_2012Metric",
                description=f"{label} encoder {sig} RC filter / debounce capacitor",
                pins={"1": "GND", "2": f"{prefix}_{sig}"},
                sch_x=sch_x - 18.0 + idx * 18.0,
                sch_y=245.0,
                pcb_x=origin_x + 2.0 + idx * 5.0,
                pcb_y=22.5,
                pcb_rot=0.0,
            )
        )

# ---------------------------------------------------------------------------
# Power input, fuse, terminals
# ---------------------------------------------------------------------------

add(
    Component(
        ref="J1",
        value="5V IN",
        symbol="Connector:Screw_Terminal_01x02",
        footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
        description="5 V DC input from the LED transformer (set PSU to 5 V)",
        mpn="1711026 (MKDS 1,5/2-5,08)",
        pins={"1": "5V_IN", "2": "GND"},
        sch_x=30.0,
        sch_y=50.0,
        pcb_x=78.965,
        pcb_y=54.765,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="F1",
        value="10A ATO",
        symbol="Device:Fuse",
        footprint="Fuse:Fuseholder_Blade_ATO_Littelfuse_Pudenz_2_Pin",
        description="10 A automotive blade fuse protecting the 5 V rail (PSU max 10 A)",
        pins={"1": "5V_IN", "2": "+5V"},
        sch_x=70.0,
        sch_y=50.0,
        # Pin 1 (5V_IN) faces the 5V IN terminal; pin 2 (+5V) faces the
        # +5V copper pour that feeds the strip outputs.
        pcb_x=61.5,
        pcb_y=45.5,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="J2",
        value="STRIP 1",
        symbol="Connector:Screw_Terminal_01x03",
        footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
        description="SK6812 strip output 1: 1=+5V, 2=DATA, 3=GND",
        pins={"1": "+5V", "2": "LED1_DATA", "3": "GND"},
        sch_x=270.0,
        sch_y=50.0,
        pcb_x=37.835,
        pcb_y=54.765,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="J3",
        value="STRIP 2",
        symbol="Connector:Screw_Terminal_01x03",
        footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
        description="SK6812 strip output 2 (parallel data): 1=+5V, 2=DATA, 3=GND",
        pins={"1": "+5V", "2": "LED2_DATA", "3": "GND"},
        sch_x=305.0,
        sch_y=50.0,
        pcb_x=54.925,
        pcb_y=54.765,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="J4",
        value="5V AUX",
        symbol="Connector:Screw_Terminal_01x02",
        footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
        description="Auxiliary 5 V / GND output for strip power injection",
        pins={"1": "+5V", "2": "GND"},
        sch_x=235.0,
        sch_y=50.0,
        pcb_x=66.945,
        pcb_y=54.765,
        pcb_rot=180.0,
    )
)

# ---------------------------------------------------------------------------
# LED data level shifter support
# ---------------------------------------------------------------------------

add(
    Component(
        ref="R2",
        value="330R",
        symbol="Device:R",
        footprint="Resistor_SMD:R_0805_2012Metric",
        description="Strip 1 data series resistor",
        pins={"1": "LED_DATA_OUT1", "2": "LED1_DATA"},
        sch_x=250.0,
        sch_y=120.0,
        pcb_x=40.3,
        pcb_y=43.0,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="R3",
        value="330R",
        symbol="Device:R",
        footprint="Resistor_SMD:R_0805_2012Metric",
        description="Strip 2 data series resistor",
        pins={"1": "LED_DATA_OUT2", "2": "LED2_DATA"},
        sch_x=250.0,
        sch_y=145.0,
        pcb_x=40.3,
        pcb_y=46.6,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="R4",
        value="10k",
        symbol="Device:R",
        footprint="Resistor_SMD:R_0805_2012Metric",
        description="LED data pulldown keeps SK6812 data low while ESP32-S3 boots",
        pins={"1": "LED_DATA_3V3", "2": "GND"},
        sch_x=250.0,
        sch_y=170.0,
        pcb_x=40.5,
        pcb_y=28.0,
        pcb_rot=0.0,
    )
)

# ---------------------------------------------------------------------------
# Capacitors
# ---------------------------------------------------------------------------

add(
    Component(
        ref="C1",
        value="1000uF 16V",
        symbol="Device:C_Polarized",
        footprint="Capacitor_THT:CP_Radial_D12.5mm_P5.00mm",
        description="Bulk 5 V reservoir capacitor",
        pins={"1": "+5V", "2": "GND"},
        sch_x=110.0,
        sch_y=50.0,
        pcb_x=64.5,
        pcb_y=34.0,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="C6",
        value="100nF",
        symbol="Device:C",
        footprint="Capacitor_SMD:C_0805_2012Metric",
        description="100 nF 5 V decoupling near fuse / input",
        pins={"1": "+5V", "2": "GND"},
        sch_x=140.0,
        sch_y=50.0,
        pcb_x=44.4,
        pcb_y=44.6,
        pcb_rot=0.0,
    )
)

add(
    Component(
        ref="C2",
        value="100nF",
        symbol="Device:C",
        footprint="Capacitor_SMD:C_0805_2012Metric",
        description="100 nF 5 V decoupling near ESP32-S3-Zero",
        pins={"1": "+5V", "2": "GND"},
        sch_x=340.0,
        sch_y=50.0,
        pcb_x=26.0,
        pcb_y=28.0,
        pcb_rot=0.0,
    )
)

add(
    Component(
        ref="C3",
        value="10uF",
        symbol="Device:C",
        footprint="Capacitor_SMD:C_0805_2012Metric",
        description="10 uF 5 V decoupling near ESP32-S3-Zero",
        pins={"1": "+5V", "2": "GND"},
        sch_x=365.0,
        sch_y=50.0,
        pcb_x=30.5,
        pcb_y=28.0,
        pcb_rot=0.0,
    )
)

add(
    Component(
        ref="C4",
        value="100nF",
        symbol="Device:C",
        footprint="Capacitor_SMD:C_0805_2012Metric",
        description="100 nF 3.3 V decoupling near ESP32-S3-Zero",
        pins={"1": "+3V3", "2": "GND"},
        sch_x=340.0,
        sch_y=85.0,
        pcb_x=35.0,
        pcb_y=28.0,
        pcb_rot=0.0,
    )
)

add(
    Component(
        ref="C5",
        value="100nF",
        symbol="Device:C",
        footprint="Capacitor_SMD:C_0805_2012Metric",
        description="100 nF decoupling for 74AHCT125 VCC",
        pins={"1": "+5V", "2": "GND"},
        sch_x=370.0,
        sch_y=85.0,
        pcb_x=45.0,
        pcb_y=28.0,
        pcb_rot=0.0,
    )
)

# ---------------------------------------------------------------------------
# Power indicator LED
# ---------------------------------------------------------------------------

add(
    Component(
        ref="R1",
        value="1k",
        symbol="Device:R",
        footprint="Resistor_SMD:R_0805_2012Metric",
        description="Power LED series resistor",
        pins={"1": "+5V", "2": "PWR_LED_A"},
        sch_x=200.0,
        sch_y=50.0,
        pcb_x=34.5,
        pcb_y=44.0,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="D1",
        value="PWR 5mm",
        symbol="Device:LED",
        footprint="LED_THT:LED_D5.0mm",
        description="5 mm 5 V power indicator LED",
        pins={"1": "GND", "2": "PWR_LED_A"},
        sch_x=170.0,
        sch_y=50.0,
        pcb_x=26.5,
        pcb_y=43.8,
        pcb_rot=0.0,
    )
)

# ---------------------------------------------------------------------------
# Mounting holes
# ---------------------------------------------------------------------------
for idx, (x, y) in enumerate(
    [(3.1, 36.0), (3.1, 55.5), (27.4, 34.5), (75.0, 44.5)], start=1
):
    add(
        Component(
            ref=f"H{idx}",
            value="M3",
            symbol="Mechanical:MountingHole",
            footprint="MountingHole:MountingHole_3.2mm_M3",
            description="M3 mounting hole",
            pins={},
            sch_x=390.0,
            sch_y=30.0 + 30.0 * (idx - 1),
            pcb_x=x,
            pcb_y=y,
        )
    )


# ---------------------------------------------------------------------------
# Derived net information
# ---------------------------------------------------------------------------


def all_nets() -> list[str]:
    nets: set[str] = set()
    for comp in COMPONENTS:
        for net in comp.pins.values():
            if net != "NC":
                nets.add(net)
    return sorted(nets)


def pins_by_net() -> dict[str, list[tuple[str, str]]]:
    result: dict[str, list[tuple[str, str]]] = {}
    for comp in COMPONENTS:
        for pin, net in comp.pins.items():
            if net == "NC":
                continue
            result.setdefault(net, []).append((comp.ref, pin))
    return result


if __name__ == "__main__":
    print(f"{len(COMPONENTS)} components, {len(all_nets())} nets")
    for net, pins in sorted(pins_by_net().items()):
        print(f"  {net}: {', '.join(f'{r}.{p}' for r, p in pins)}")
