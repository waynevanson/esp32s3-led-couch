"""Single source of truth for the Couch LED Control Deck hardware.

Both the schematic generator and the PCB generator import this module so the
netlist, BOM and board stay in sync.

Board: 90 x 66 mm, 2-layer, ESP32-S3-Zero + four EC11 encoders + SK6812 RGBW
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
    # PCB placement (mm, origin at top-left of 90 x 66 board).
    pcb_x: float = 0.0
    pcb_y: float = 0.0
    pcb_rot: float = 0.0
    # Optional BOM fields.
    mpn: str = ""


BOARD_WIDTH = 90.0
BOARD_HEIGHT = 66.0
BOARD_THICKNESS = 1.6

# USB-C cable access notch in the bottom edge: (x0, x1, y_inner).
# U1 is rotated 180 deg so its USB connector faces the bottom edge at y ~ 58.
USB_NOTCH = (7.0, 23.0, 60.0)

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
    """Return 'power', 'power_in', 'i2c', or 'signal' for docs/routing."""
    if net in ("+5V", "GND", "5V_IN"):
        return "power"
    if net == "+3V3":
        return "power_3v3"
    if net.startswith("I2C"):
        return "i2c"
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
            "7": "WHITE_SW",
            "8": "WHITE_B",
            "9": "WHITE_A",
            "10": "I2C_SCL",
            "11": "HUE_A",
            "12": "LED_DATA_3V3",
            "13": "I2C_SDA",
            "14": "HUE_B",
            "15": "HUE_SW",
            "16": "SAT_A",
            "17": "SAT_B",
            "18": "SAT_SW",
        },
        sch_x=72.0,
        sch_y=140.0,
        pcb_x=15.0,
        pcb_y=46.0,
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
        pcb_x=49.0,
        pcb_y=34.0,
        pcb_rot=270.0,
    )
)

# ---------------------------------------------------------------------------
# Rotary encoders + RC filters / pull-ups
# ---------------------------------------------------------------------------
# (ref, net prefix, shaft center x, schematic x, refs for R_A/R_B/R_SW, refs
# for C_A/C_B/C_SW)
ENCODER_DEFS = [
    ("SW1", "HUE", "HUE", 15.0, 55.0, ("R5", "R6", "R7"), ("C7", "C8", "C9")),
    ("SW2", "SAT", "SAT", 35.0, 155.0, ("R8", "R9", "R10"), ("C10", "C11", "C12")),
    (
        "SW3",
        "WHITE",
        "WHITE",
        55.0,
        255.0,
        ("R11", "R12", "R13"),
        ("C13", "C14", "C15"),
    ),
    (
        "SW4",
        "BRIGHT",
        "BRIGHT",
        75.0,
        355.0,
        ("R14", "R15", "R16"),
        ("C16", "C17", "C18"),
    ),
]

# PCB origin for an EC11 footprint so the shaft sits at (shaft_x, 11.5 mm).
# Footprint origin is the A pad; shaft is at (7.5, 2.5) local. The RC parts
# sit in a tight 5 mm column pitch directly below each encoder.
for sw_ref, prefix, label, shaft_x, sch_x, r_refs, c_refs in ENCODER_DEFS:
    origin_x = shaft_x - 7.5
    origin_y = 11.5 - 2.5

    add(
        Component(
            ref=sw_ref,
            value=label,
            symbol="Device:RotaryEncoder_Switch",
            footprint="Rotary_Encoder:RotaryEncoder_Alps_EC11E-Switch_Vertical_H20mm",
            description=f"EC11E rotary encoder with push switch, {label.lower()} knob",
            mpn="EC11E15244G1",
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
                pcb_y=21.0,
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
                pcb_y=24.5,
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
        pcb_x=84.05,
        pcb_y=60.26,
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
        pcb_x=66.5,
        pcb_y=49.0,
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
        pcb_x=40.23,
        pcb_y=60.26,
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
        pcb_x=58.23,
        pcb_y=60.26,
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
        pcb_x=71.15,
        pcb_y=60.26,
        pcb_rot=180.0,
    )
)

add(
    Component(
        ref="J5",
        value="I2C TOF",
        symbol="Connector:Conn_01x04_Pin",
        footprint="Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical",
        description="I2C expansion header for VL53L0X sensors: 1=+3V3, 2=GND, 3=SDA, 4=SCL",
        pins={"1": "+3V3", "2": "GND", "3": "I2C_SDA", "4": "I2C_SCL"},
        sch_x=340.0,
        sch_y=125.0,
        pcb_x=2.8,
        pcb_y=46.0,
        pcb_rot=0.0,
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
        pcb_x=40.5,
        pcb_y=45.5,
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
        pcb_x=40.5,
        pcb_y=49.5,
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
        pcb_x=43.0,
        pcb_y=30.5,
        pcb_rot=0.0,
    )
)

# ---------------------------------------------------------------------------
# I2C pull-ups
# ---------------------------------------------------------------------------

add(
    Component(
        ref="R17",
        value="4.7k",
        symbol="Device:R",
        footprint="Resistor_SMD:R_0805_2012Metric",
        description="I2C SDA pull-up to +3V3",
        pins={"1": "+3V3", "2": "I2C_SDA"},
        sch_x=370.0,
        sch_y=115.0,
        pcb_x=7.0,
        pcb_y=30.5,
        pcb_rot=0.0,
    )
)

add(
    Component(
        ref="R18",
        value="4.7k",
        symbol="Device:R",
        footprint="Resistor_SMD:R_0805_2012Metric",
        description="I2C SCL pull-up to +3V3",
        pins={"1": "+3V3", "2": "I2C_SCL"},
        sch_x=370.0,
        sch_y=140.0,
        pcb_x=11.5,
        pcb_y=30.5,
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
        pcb_x=82.0,
        pcb_y=36.5,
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
        pcb_x=46.0,
        pcb_y=52.5,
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
        pcb_x=27.0,
        pcb_y=30.5,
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
        pcb_x=31.5,
        pcb_y=30.5,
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
        pcb_x=36.0,
        pcb_y=30.5,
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
        pcb_x=49.0,
        pcb_y=30.5,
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
        pcb_x=36.0,
        pcb_y=48.0,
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
        pcb_x=29.0,
        pcb_y=48.0,
        pcb_rot=0.0,
    )
)

# ---------------------------------------------------------------------------
# Mounting holes
# ---------------------------------------------------------------------------
for idx, (x, y) in enumerate(
    [(3.2, 36.0), (3.2, 61.5), (27.7, 38.0), (83.5, 49.0)], start=1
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
