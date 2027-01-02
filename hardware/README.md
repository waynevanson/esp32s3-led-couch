# Couch LED Control Deck — hardware

Carrier board, schematic and PCB for the step 1 ESP32-S3 LED couch controller.

Both the carrier board and the breadboard build use through-hole parts and a
7405 open-collector level shifter (no SMD parts). For the breadboard layout and
Jaycar shopping list, see [`breadboard.md`](breadboard.md). The carrier board
below uses PCB-mount terminal blocks and fuse holder; the breadboard build uses
off-board fuse/distribution hardware.

![Routed board, top view](preview-top.png)

The project is a KiCad 10 project:

```text
hardware/kicad/
├── couch-controller.kicad_pro         # project settings
├── couch-controller.kicad_sch         # root schematic (generated from design.py)
├── encoder.kicad_sch                  # reusable hierarchical encoder sheet (generated)
├── couch-controller.kicad_pcb         # routed 2-layer board (generated)
├── couch-controller.kicad_sym         # custom symbols (ESP32-S3-Zero, 7405)
├── couch-controller.pretty/           # custom ESP32-S3-Zero + SR1230 footprints
├── sym-lib-table / fp-lib-table       # project-local libraries
└── ...
hardware/scripts/
├── design.py                          # single source of truth for components/pins/placement
├── gen_sch.py                         # design.py -> .kicad_sch
├── gen_pcb.py                         # design.py -> placement + power routing + freerouting -> .kicad_pcb
├── check_pins.py                      # verifies board.rs constants match design.py
├── check_netlist.py                   # exports the schematic netlist and compares with design.py
└── with_kicad_python.sh               # runs Python with KiCad's bundled pcbnew
```

## Board summary

- **Size / stackup:** 83 × 100 mm, 1.6 mm FR4, 2 copper layers (1 oz assumed),
  1.5 mm copper-to-edge clearance for pours.
- **Mounting:** 4 × M3 holes (3.2 mm) at (3.1, 36.0), (3.1, 55.5), (25.0, 56.0)
  and (75.0, 44.5) mm.
- **USB access:** 14 × 6 mm notch in the bottom edge (x = 7.5..21.5 mm,
  y = 94.0..100.0 mm) in front of the ESP32-S3-Zero USB-C connector.
- **Knob row:** 4 × SR1230 rotary encoders (30 detents / 15 pulses per
  revolution) with push switches, shaft centres at x = 13.25, 32.25, 51.25,
  70.25 mm and y = 10.0 mm (19 mm spacing).
- **Connectors (bottom edge, 5.08 mm pitch Phoenix MKDS 1.5, wire entries
  facing the bottom edge):**
  - J2 `STRIP 1`: 1 = +5V (37.835, 94.265), 2 = DATA 1 (32.755, 94.265),
    3 = GND (27.675, 94.265) mm
  - J3 `STRIP 2`: 1 = +5V (54.925, 94.265), 2 = DATA 2 (49.845, 94.265),
    3 = GND (44.765, 94.265) mm
  - J4 `5V AUX`: 1 = +5V (66.945, 94.265), 2 = GND (61.865, 94.265) mm
  - J1 `5V IN`: 1 = 5V_IN (78.965, 94.265), 2 = GND (73.885, 94.265) mm
  - F1: 10 A ATO blade fuse holder at (61.5, 85.0) mm; pin 1 = 5V_IN at
    (61.5, 85.0), pin 2 = +5V at (52.3, 85.0)

- **Power path:** J1 → 4.0 mm B.Cu 5V_IN trace → F1 (10 A) → `+5V` F.Cu copper
  pour (x = 23.8..81.5 mm, y = 34.0..98.5 mm) → ESP32-S3-Zero pad 1, U2 7405
  VCC/pull-ups, and J2/J3/J4 pin 1. The PSU therefore powers the whole
  controller (the ESP32's onboard regulator makes `+3V3` for the encoders).
  Return path is the full B.Cu GND plane; all GND pads are through-hole and
  connect directly to the plane.
  **USB is data/console only:** the ESP32-S3-Zero ties USB VBUS directly to its
  5V pad, so never connect USB power while the fused PSU 5 V rail is present.
- **Level shifter:** U2 7405 (DIP-14, open-collector hex inverter, 16 mA sink; the 470 Ω pull-ups draw ~10.6 mA per gate). Gates 1–2
  level-shift strip 1 and gates 3–4 level-shift strip 2 from `LED_DATA_3V3`
  (with 10 kΩ pulldown R4). R17–R20 are 470 Ω pull-ups to +5V on the four gate
  outputs (`LED1_PRE`, `LED_DATA_OUT1`, `LED2_PRE`, `LED_DATA_OUT2`); R2/R3 are
  330 Ω series resistors to `LED1_DATA` / `LED2_DATA`. Unused inputs 5A/6A
  (pins 11/13) are grounded; unused outputs 5Y/6Y (pins 10/12) are open.
- **Decoupling:** C1 1000 µF 16 V bulk at (64.5, 72.5) mm; C2 100 nF at
  (9.0, 41.0) mm, C3 10 µF at (16.5, 41.0) mm, C4 100 nF at (9.0, 49.0) mm,
  C5 100 nF at (54.5, 48.0) mm near U2 VCC, C6 100 nF near the fuse at
  (40.0, 82.0) mm; R1 1 kΩ + D1 5 mm power LED at (39.0, 64.0) /
  (31.0, 64.0) mm.
- **Routing:** signal traces nominal 0.35 mm, +5V feed 0.8 mm, 5V_IN 4.0 mm;
  vias 0.6 mm drill 0.3 mm. DRC: **0 violations, 0 unconnected pads**.

## ESP32-S3-Zero pin map

The module is placed at 180° rotation: its USB end faces the bottom notch, and
its two pad rows face the knob and power areas as shown below. Pad numbers are
the physical edge pads (1 = 5V, USB end of the left row when viewed with USB at
the top of the module).

| Pad | Module pin | GPIO | Net          | Function                                         |
| --: | ---------- | ---: | ------------ | ------------------------------------------------ |
|   1 | 5V         |    — | +5V          | 5 V input from the fused carrier rail            |
|   2 | GND        |    — | GND          | Ground                                           |
|   3 | 3V3        |    — | +3V3         | Module LDO output; encoder pull-ups              |
|   4 | IO1        |    1 | BRIGHT_SW    | Brightness knob push switch                      |
|   5 | IO2        |    2 | BRIGHT_B     | Brightness knob B                                |
|   6 | IO3        |    3 | BRIGHT_A     | Brightness knob A                                |
|   7 | IO4        |    4 | LIGHTNESS_SW | Lightness knob push switch                       |
|   8 | IO5        |    5 | LIGHTNESS_B  | Lightness knob B                                 |
|   9 | IO6        |    6 | LIGHTNESS_A  | Lightness knob A                                 |
|  10 | IO43       |   43 | —            | Unconnected (UART0 TX — keep UART0 disabled)     |
|  11 | IO44       |   44 | HUE_A        | Hue knob A (also UART0 RX — keep UART0 disabled) |
|  12 | IO13       |   13 | LED_DATA_3V3 | SK6812 data into U2 pin 2/5 (RMT)                |
|  13 | IO12       |   12 | —            | Unconnected                                      |
|  14 | IO11       |   11 | HUE_B        | Hue knob B                                       |
|  15 | IO10       |   10 | HUE_SW       | Hue knob push switch                             |
|  16 | IO9        |    9 | CHROMA_A     | Chroma knob A                                    |
|  17 | IO8        |    8 | CHROMA_B     | Chroma knob B                                    |
|  18 | IO7        |    7 | CHROMA_SW    | Chroma knob push switch                          |

**Important:** GPIO43 and GPIO44 are the ESP32-S3 UART0 TX/RX pins. The carrier
leaves GPIO43 unconnected and uses GPIO44 for the hue encoder A input. The
firmware therefore keeps `esp-println` on the USB Serial/JTAG controller
(`jtag-serial` feature) and must not enable UART0 on GPIO44. Flashing and the
console go over the native USB-C port (GPIO19/20), which is why the module has
no USB-UART bridge.

## Knobs and encoders

Each SR1230 has A/B quadrature contacts with common C to GND and a push
switch S1/S2 with S2 to GND. Each signal has a 10 kΩ pull-up to +3V3, a 10 nF
capacitor for A/B and a 100 nF capacitor for the push switch. The ESP32-S3
PCNT peripheral decodes quadrature in hardware (with a 10 µs glitch filter);
the firmware also debounces push buttons over 20 ms.

The SR1230 has 30 detents / 15 quadrature pulses per revolution (two PCNT
counts per detent). Its custom `couch-controller:SR1230` footprint uses five
Ø1 mm signal holes (A/C/B row and S1/S2 row 14.6 mm apart, A–B and S1–S2
5 mm apart) and two rectangular mechanical-lug slots.

| Encoder         | Net prefix |      A |      B |     SW | Firmware behaviour                   |
| --------------- | ---------- | -----: | -----: | -----: | ------------------------------------ |
| SW1 `HUE`       | HUE        | GPIO44 | GPIO11 | GPIO10 | Endless OKLCH hue scroll, 12°/detent |
| SW2 `CHROMA`    | CHROMA     |  GPIO9 |  GPIO8 |  GPIO7 | OKLCH chroma 0..255, step 8          |
| SW3 `LIGHTNESS` | LIGHTNESS  |  GPIO6 |  GPIO5 |  GPIO4 | OKLCH lightness 0..255, step 8       |
| SW4 `BRIGHT`    | BRIGHT     |  GPIO3 |  GPIO2 |  GPIO1 | Brightness 0..255, step 8            |

All four push switches share the same firmware gestures: a single press arms
sniper mode for that knob, where each detent moves by the smallest step (1°
for hue, 1 level for the others); sniper mode exits after 3 seconds without
encoder input or on reversing direction. A double press within one second
resets all lighting values to their initial defaults.

> If a knob moves in the opposite direction from what feels natural, swap the
> A/B decoding in `setup_encoder()` in `src/rotary_encoder.rs` (or swap A/B in
> `design.py` and regenerate the hardware). `hardware/scripts/check_pins.py`
> only checks GPIO assignment, not rotation polarity.

## Power budget and strip wiring

The supplied transformer must be set to **5 V** (check the voltage selector
before connecting; 12 V or 24 V will destroy the LEDs and the ESP32 module) and
is rated up to 10 A. F1 is a 10 A ATO blade fuse; the firmware limits the
estimated LED draw to **8 A** to leave headroom for the ESP32-S3-Zero, the
level shifter and wiring.

- Two SK6812 RGBW strips, 5 m / 300 LEDs each, 600 LEDs total.
- Both outputs are driven in parallel from the same 300-pixel frame, so both
  strips display the same pattern. Both strip DATA inputs connect to their
  respective J2/J3 pin 2; the ESP32 does not need to daisy-chain the visual
  data from strip 1 to strip 2.
- Use J4 `5V AUX` (or additional 5 V injection points along the strips) to
  reduce voltage drop on the 5 m runs. Keep wire gauge adequate for the current
  and fuse only the input.
- Firmware current model at full channel scale: R 12 mA, G 12 mA, B 18 mA,
  W 18 mA per pixel; the limiter scales all four channels down proportionally
  if the estimate exceeds 8 A. Real strips vary — measure yours and adjust
  `CHANNEL_CURRENT_MA` in `src/control.rs` and
  `FIRMWARE_CURRENT_BUDGET_MA` in `src/board.rs`.
- `+5V` is carried by an F.Cu pour over the middle/right/bottom area of the
  board; GND returns through the B.Cu plane. Keep the USB cable and SELV wiring
  away from mains.

## BOM

For a breadboard build, see the Jaycar through-hole BOM and wiring in
[`breadboard.md`](breadboard.md).

| Refs           | Value                             | Footprint                                                                 | Notes                                                                            |
| -------------- | --------------------------------- | ------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| U1             | ESP32-S3-Zero                     | custom 2×9 THT pads, 2.54 mm pitch, 15.24 mm rows                         | Waveshare ESP32-S3-Zero (ESP32-S3FH4R2)                                          |
| U2             | 7405                              | Package_DIP:DIP-14_W7.62mm                                                | Open-collector hex inverter, 3.3 V → 5 V level shifter                           |
| SW1–SW4        | SR1230                            | couch-controller:SR1230 (custom)                                          | Jaycar SR1230, 30 detents / 15 pulses, with push switch                          |
| R5–R16         | 10 kΩ                             | Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal             | Encoder A/B/SW pull-ups (mounted vertically)                                     |
| R2, R3         | 330 Ω                             | Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal             | Strip data series resistors                                                      |
| R4             | 10 kΩ                             | Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal             | LED data pulldown                                                                |
| R1             | 1 kΩ                              | Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal             | Power LED series resistor                                                        |
| R17–R20        | 470 Ω                             | Resistor_THT:R_Axial_DIN0411_L9.9mm_D3.6mm_P12.70mm_Horizontal            | 7405 open-collector pull-ups (4 ×)                                               |
| C7–C18         | 10 nF (A/B), 100 nF (SW)          | Capacitor_THT:C_Disc_D3.0mm_W2.0mm_P2.50mm / C_Disc_D5.0mm_W2.5mm_P2.50mm | Encoder filter capacitors (8 × 10 nF, 4 × 100 nF)                                |
| C1             | 1000 µF 16 V                      | Capacitor_THT:CP_Radial_D12.5mm_P5.00mm                                   | Bulk 5 V reservoir                                                               |
| C2, C4, C5, C6 | 100 nF                            | Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P2.50mm                                | 5 V / 3V3 / U2 decoupling                                                        |
| C3             | 10 µF                             | Capacitor_THT:CP_Radial_D5.0mm_P2.50mm                                    | 5 V decoupling near ESP32                                                        |
| D1             | 5 mm LED (red)                    | LED_THT:LED_D5.0mm                                                        | 5 V power indicator                                                              |
| F1             | 10 A ATO blade fuse holder + fuse | Fuseholder_Blade_ATO_Littelfuse_Pudenz_2_Pin                              | Protects the 5 V rail (PCB-mount holder; breadboard guide uses off-board holder) |
| J1, J4         | MKDS 1,5/2-5,08                   | TerminalBlock_Phoenix …1x02                                               | 5V IN, 5V AUX (PCB-mount terminals)                                              |
| J2, J3         | MKDS 1,5/3-5,08                   | TerminalBlock_Phoenix …1x03                                               | STRIP 1, STRIP 2 (PCB-mount terminals)                                           |

| H1–H4 | M3 mounting hole | MountingHole_3.2mm_M3 | 3.2 mm drill |

## Regenerating the KiCad project

The schematic and PCB are generated from `hardware/scripts/design.py` so
component data, nets and placement stay in sync. Use the Nix dev shell
(KiCad 10 + Python + freerouting are included alongside the firmware tools):

```sh
nix develop

# 1. Verify firmware GPIO constants still match design.py
python3 hardware/scripts/check_pins.py

# 2. Regenerate schematic and verify its netlist against design.py
python3 hardware/scripts/gen_sch.py
python3 hardware/scripts/check_netlist.py

# 3. Rebuild PCB placement/power + run freerouting + refill zones
sh hardware/scripts/with_kicad_python.sh hardware/scripts/gen_pcb.py --route

# 4. Check the result
kicad-cli pcb drc --format report --severity-all \
  -o drc.rpt hardware/kicad/couch-controller.kicad_pcb
kicad-cli sch erc --format report --severity-all \
  -o erc.rpt hardware/kicad/couch-controller.kicad_sch

# 5. Open the project in the KiCad GUI
kicad hardware/kicad/couch-controller.kicad_pro
```

Verification status for the committed board:

- Schematic netlist exported with `kicad-cli sch export netlist --format
kicadsexpr` matches `design.py`: **MATCH 24 design nets, 24 netlist nets**.
- `kicad-cli pcb drc`: **0 violations, 0 unconnected pads**.
- `kicad-cli sch erc`: only environment library-table lookup warnings
  (`lib_symbol_issues` / `footprint_link_issues`) because the Nix KiCad
  installation's global libraries are not in the project library tables; there
  are no design/connectivity ERC errors.

Notes on `gen_pcb.py`:

- `gen_sch.py` writes the root `couch-controller.kicad_sch` and the reusable
  hierarchical `encoder.kicad_sch` (SR1230 + 3 pull-ups + 3 RC filters,
  instantiated four times as HUE/CHROMA/LIGHTNESS/BRIGHT). Each sheet symbol
  includes a small generated vector preview of the encoder assembly inside the
  placeholder. The exported hierarchical netlist still matches `design.py`
  (24 nets).
- Placement, the `5V_IN` feed, the `+5V` pour and the GND plane are generated
  deterministically from `design.py`. All GND pads are through-hole and connect
  directly to the B.Cu plane. The `+5V` pour polygon and the fixed `5V_IN`
  route are tied to the current placement, so update their coordinates in
  `gen_pcb.py` if `design.py` placement changes.
- `--route` exports a Specctra DSN, runs `freerouting`, imports the session
  and adds/refills the copper pours. The hand-routed power tracks are marked
  protected in the DSN so they survive the round-trip; freerouting's GND/+5V
  traces combine with the pours for connectivity. Freerouting is not
  deterministic, so rerunning `--route` can change routing; always rerun DRC
  afterward.
- The generated board and schematic are committed; you only need to rerun the
  scripts when you change `design.py` or the custom symbol/footprint.

## Bring-up checklist

1. Confirm the LED transformer is switched to **5 V** (never 12 V/24 V).
2. Check for shorts between `5V_IN`/`+5V` and `GND` before inserting the fuse.
3. Solder the connectors, 7405, encoders, through-hole passives and the 2×9
   headers for the ESP32-S3-Zero; verify C1, C3 and D1 polarity.
4. With the PSU disconnected and strip outputs disconnected, flash the firmware
   over USB and confirm the ESP32 module boots and prints over USB
   Serial/JTAG. Unplug USB.
5. Insert the 10 A fuse and connect the 5 V supply (with J1 polarity correct).
   Confirm the D1 power LED lights, the ESP32-S3-Zero `+3V3` rail reads 3.3 V
   and the controller is powered from the PSU.
6. Connect the strips to J2/J3 (pin 1 = +5V, pin 2 = DATA, pin 3 = GND) and
   test each knob. Use J4 for extra power injection on long 5 m runs.
7. If a knob's rotation direction is reversed, adjust the firmware A/B decoding
   as noted above.
