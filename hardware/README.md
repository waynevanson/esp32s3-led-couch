# Couch LED Control Deck — hardware

Carrier board, schematic and PCB for the step 1 ESP32-S3 LED couch controller.

![Routed board, top view](preview-top.png)

The project is a KiCad 10 project:

```text
hardware/kicad/
├── couch-controller.kicad_pro         # project settings
├── couch-controller.kicad_sch         # schematic (generated from design.py)
├── couch-controller.kicad_pcb         # routed 2-layer board (generated)
├── couch-controller.kicad_sym         # custom symbols (ESP32-S3-Zero, 74AHCT125)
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

- **Size / stackup:** 83 × 60.5 mm, 1.6 mm FR4, 2 copper layers (1 oz assumed),
  1.5 mm copper-to-edge clearance for pours.
- **Mounting:** 4 × M3 holes (3.2 mm) at (3.1, 36.0), (3.1, 55.5), (27.4, 34.5)
  and (75.0, 44.5) mm.
- **USB access:** 14 × 6 mm notch in the bottom edge (x = 7.5..21.5 mm,
  y = 54.5..60.5 mm) in front of the ESP32-S3-Zero USB-C connector.
- **Knob row:** 4 × SR1230 rotary encoders (30 detents / 15 pulses per
  revolution) with push switches, shaft centres at x = 13.25, 32.25, 51.25,
  70.25 mm and y = 10.0 mm (19 mm spacing).
- **Connectors (bottom edge, 5.08 mm pitch Phoenix MKDS 1.5, wire entries
  facing the bottom edge):**
  - J2 `STRIP 1`: 1 = +5V (37.835, 54.765), 2 = DATA 1 (32.755, 54.765),
    3 = GND (27.675, 54.765) mm
  - J3 `STRIP 2`: 1 = +5V (54.925, 54.765), 2 = DATA 2 (49.845, 54.765),
    3 = GND (44.765, 54.765) mm
  - J4 `5V AUX`: 1 = +5V (66.945, 54.765), 2 = GND (61.865, 54.765) mm
  - J1 `5V IN`: 1 = 5V_IN (78.965, 54.765), 2 = GND (73.885, 54.765) mm
  - F1: 10 A ATO blade fuse holder at (61.5, 45.5) mm; pin 1 = 5V_IN at
    (61.5, 45.5), pin 2 = +5V at (52.3, 45.5)

- **Power path:** J1 → 3.0 mm B.Cu 5V_IN trace → F1 (10 A) → `+5V` F.Cu copper
  pour (x = 23.8..81.5 mm, y = 26.5..59.0 mm) → J2/J3/J4 pin 1. A B.Cu +5V
  bridge (0.8 mm) ties the pour regions through the C2/C3 via at
  (25.05, 33.4), U2 pin 14 and F1 pin 2. Return path is a full B.Cu GND plane
  plus an F.Cu GND bus at y = 25.5 mm under the encoder capacitors, tied to U2
  pin 7 with stubs to the GND pads of C2/C3/C4/C5/R4, vias at y = 24.6 mm for
  the encoder capacitors, and a via for C6 at (45.35, 46.0) mm.
- **Level shifter:** U2 SN74AHCT125N (DIP-14). Buffers 1 and 2 both take
  `LED_DATA_3V3` (with 10 kΩ pulldown R4) and drive `LED1_DATA` / `LED2_DATA`
  through 330 Ω resistors R2 / R3. All four /OE pins are grounded; unused
  inputs 3A/4A are grounded; unused outputs 3Y/4Y are left open.
- **Decoupling:** C1 1000 µF 16 V bulk at (64.5, 34.0) mm; C2 100 nF, C3 10 µF
  and C4 100 nF in the row above U2 (y = 28 mm); C5 100 nF at U2 VCC; C6
  100 nF near the fuse at (44.4, 44.6) mm; R1 1 kΩ + D1 5 mm power LED at
  (26.5, 43.8) mm between U1 and the strip terminals.
- **Routing:** signal traces nominal 0.35 mm, 3V3/GND buses/stubs 0.5 mm,
  +5V bridges/feeds 0.8 mm, 5V_IN 3.0 mm; vias 0.6 mm drill 0.3 mm.
  DRC: **0 violations, 0 unconnected pads**.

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
|   7 | IO4        |    4 | VALUE_SW     | Value knob push switch                           |
|   8 | IO5        |    5 | VALUE_B      | Value knob B                                     |
|   9 | IO6        |    6 | VALUE_A      | Value knob A                                     |
|  10 | IO43       |   43 | —            | Unconnected (UART0 TX — keep UART0 disabled)     |
|  11 | IO44       |   44 | HUE_A        | Hue knob A (also UART0 RX — keep UART0 disabled) |
|  12 | IO13       |   13 | LED_DATA_3V3 | SK6812 data into U2 pin 2/5 (RMT)                |
|  13 | IO12       |   12 | —            | Unconnected                                      |
|  14 | IO11       |   11 | HUE_B        | Hue knob B                                       |
|  15 | IO10       |   10 | HUE_SW       | Hue knob push switch                             |
|  16 | IO9        |    9 | SAT_A        | Saturation knob A                                |
|  17 | IO8        |    8 | SAT_B        | Saturation knob B                                |
|  18 | IO7        |    7 | SAT_SW       | Saturation knob push switch                      |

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

| Encoder      | Net prefix |      A |      B |     SW | Firmware behaviour                   |
| ------------ | ---------- | -----: | -----: | -----: | ------------------------------------ |
| SW1 `HUE`    | HUE        | GPIO44 | GPIO11 | GPIO10 | Endless OKLCH hue scroll, 12°/detent |
| SW2 `SAT`    | SAT        |  GPIO9 |  GPIO8 |  GPIO7 | OKLCH chroma 0..255, step 8          |
| SW3 `VALUE`  | VALUE      |  GPIO6 |  GPIO5 |  GPIO4 | OKLCH lightness 0..255, step 8       |
| SW4 `BRIGHT` | BRIGHT     |  GPIO3 |  GPIO2 |  GPIO1 | Brightness 0..255, step 8            |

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

| Refs    | Value         | Footprint                                         | Notes                                                   |
| ------- | ------------- | ------------------------------------------------- | ------------------------------------------------------- |
| U1      | ESP32-S3-Zero | custom 2×9 THT pads, 2.54 mm pitch, 15.24 mm rows | Waveshare ESP32-S3-Zero (ESP32-S3FH4R2)                 |
| U2      | SN74AHCT125N  | Package_DIP:DIP-14_W7.62mm                        | 3.3 V → 5 V level shifter                               |
| SW1–SW4 | SR1230        | couch-controller:SR1230 (custom)                  | Jaycar SR1230, 30 detents / 15 pulses, with push switch |
| R5–R16  | 10 kΩ         | R_0805_2012Metric                                 | Encoder A/B/SW pull-ups                                 |
| R2, R3  | 330 Ω         | R_0805_2012Metric                                 | Strip data series resistors                             |
| R4      | 10 kΩ         | R_0805_2012Metric                                 | LED data pulldown                                       |

| R1 | 1 kΩ | R_0805_2012Metric | Power LED series resistor |
| C7–C18 | 10 nF (A/B), 100 nF (SW) | C_0805_2012Metric | Encoder filter capacitors (8 × 10 nF, 4 × 100 nF) |
| C1 | 1000 µF 16 V | CP_Radial_D12.5mm_P5.00mm | Bulk 5 V reservoir |
| C2, C4, C5, C6 | 100 nF | C_0805_2012Metric | 5 V / 3V3 / U2 decoupling |
| C3 | 10 µF | C_0805_2012Metric | 5 V decoupling near ESP32 |
| D1 | 5 mm LED (red) | LED_D5.0mm | 5 V power indicator |
| F1 | 10 A ATO blade fuse holder + fuse | Fuseholder_Blade_ATO_Littelfuse_Pudenz_2_Pin | Protects the 5 V rail |
| J1, J4 | MKDS 1,5/2-5,08 | TerminalBlock_Phoenix …1x02 | 5V IN, 5V AUX |
| J2, J3 | MKDS 1,5/3-5,08 | TerminalBlock_Phoenix …1x03 | STRIP 1, STRIP 2 |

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
kicadsexpr` matches `design.py`: **MATCH 22 design nets, 22 netlist nets**.
- `kicad-cli pcb drc`: **0 violations, 0 unconnected pads**.
- `kicad-cli sch erc`: only environment library-table lookup warnings
  (`lib_symbol_issues` / `footprint_link_issues`) because the Nix KiCad
  installation's global libraries are not in the project library tables; there
  are no design/connectivity ERC errors.

Notes on `gen_pcb.py`:

- Placement, the `5V_IN`/`+5V` feeds, the SMD ground vias, the F.Cu GND bus and
  the copper pours are generated deterministically from `design.py`. The
  `+5V` pour polygon and the fixed power routes are tied to the current compact
  placement, so update their coordinates in `gen_pcb.py` if `design.py`
  placement changes.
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
3. Solder the connectors, 74AHCT125, encoders, passives and the 2×9 headers for
   the ESP32-S3-Zero; verify C1 and D1 polarity.
4. Flash the firmware with the strip outputs disconnected and confirm the
   Wi-Fi/ESP32 module boots and prints over USB Serial/JTAG.
5. Insert the 10 A fuse, connect the 5 V supply (with J1 polarity correct) and
   confirm the D1 power LED lights.
6. Connect the strips to J2/J3 (pin 1 = +5V, pin 2 = DATA, pin 3 = GND) and
   test each knob. Use J4 for extra power injection on long 5 m runs.
7. If a knob's rotation direction is reversed, adjust the firmware A/B decoding
   as noted above.
