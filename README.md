# ESP32-S3 LED Couch Controller

Embedded lighting controller for an SK6812 RGBW LED couch. Step 1 is a
four-knob control deck that drives two 5 m / 300-LED SK6812 RGBW strips from a
5 V 10 A supply. The carrier board for a Waveshare ESP32-S3-Zero lives in
[`hardware/`](hardware/README.md), and the I2C header is reserved for the
VL53L0X ToF sensors in a later step.

![Routed board, top view](hardware/preview-top.png)

## What works in step 1

| Knob | Silkscreen  | Turn                                                                | Push                                              |
| ---- | ----------- | ------------------------------------------------------------------- | ------------------------------------------------- |
| SW1  | `HUE`       | Endless RGB hue scroll; 18° per detent (20 detents = 360°)          | Cycle colour presets                              |
| SW2  | `SAT`       | Saturation 0..255, step 8                                           | Toggle vivid colour / RGB white                   |
| SW3  | `WHITE MIX` | Blend between the RGB emitters and the dedicated warm-white emitter | Toggle all-colour / all-warm-white                |
| SW4  | `BRIGHT`    | Master brightness 0..255, step 8 (applies to RGB and W)             | Toggle all lights on/off, restore last brightness |

All four knobs have push switches, RC filtering and 10 kΩ pull-ups on the
board. The encoder quadrature signals are decoded in hardware with the
ESP32-S3 PCNT peripheral; button presses are debounced in firmware.

The firmware renders the state to an integer-only RGBW pipeline with a
perceptual (gamma ≈ 2.0) brightness curve and a current limiter that keeps the
estimated draw inside the 8 A firmware budget (the supplied transformer is
rated 10 A). RGB + W are sent in the strip's `GRBW` byte order.

## Quick start (firmware)

Requires Nix with flakes enabled. The dev shell uses
[`waynevanson/nixpkgs-esp-dev`](https://github.com/waynevanson/nixpkgs-esp-dev)
(updated to Rust 1.100.0.0 and LLVM 22.1.4; esp-hal 1.3.0 and the other
Espressif crates are on their latest releases).

```sh
nix develop

# Pure logic tests (no hardware needed; runs on the host architecture)
cargo test

# Firmware build (alias for cargo build --release --target xtensa-esp32s3-none-elf)
cargo firmware

# Flash over the ESP32-S3 native USB port and open the console
cargo flash
```

The ESP32-S3-Zero has no USB-to-UART chip. If flashing does not start
automatically, hold the **BOOT** button (GPIO0) while plugging in USB. The
console runs over the USB Serial/JTAG controller, so it does not collide with
GPIO43/GPIO44 (which the carrier board uses for I2C and the hue encoder).

### Pin constants and tuning

- Library modules: `src/lib.rs`
- Hardware pin map and current budget: `src/board.rs`
- Knob steps, defaults, colour/white mixing, gamma and current limiting:
  `src/control.rs`
- SK6812 timing and byte order: `src/sk6812.rs`
- Firmware wiring, RMT output and encoder/button setup: `src/main.rs`
- Hardware source of truth: `hardware/scripts/design.py`

If a knob turns in the opposite direction from what feels natural, swap the
A/B decoding in `setup_encoder()` in `src/main.rs` (or swap A/B in
`design.py` and regenerate the hardware). Firmware GPIO constants must stay in
sync with the schematic; run:

```sh
python3 hardware/scripts/check_pins.py
```

### Firmware implementation notes

- `esp-hal 1.3.0` with a manual RMT pulse encoder for SK6812. At the time of
  writing, `esp-hal-smartled 0.18.0` targets `esp-hal ~1.2`, so the firmware
  drives the RMT channel directly. The RMT tick rate is read from the
  peripheral and converted to `PulseCode` ticks at runtime (80 MHz default).
- Frame buffer is 300 pixels × 32 bits + reset = 38.4 KiB, allocated on a
  64 KiB heap (`esp-alloc`).
- Both strip outputs share the same data signal, so one 300-pixel frame is
  sent per update and both 5 m strips show the same colours.
- Estimated LED current model (full scale): R 12 mA, G 12 mA, B 18 mA,
  W 18 mA per pixel. The limiter scales all channels proportionally to keep
  `estimated_current_ma <= 8000 mA`. Measure your actual strips and adjust
  `CHANNEL_CURRENT_MA` in `control.rs` and
  `FIRMWARE_CURRENT_BUDGET_MA` in `board.rs` if you want to use more of the
  10 A supply.

## Hardware

The KiCad project lives in [`hardware/kicad/`](hardware/kicad/) with the full
description, BOM, pinout and regeneration instructions in
[`hardware/README.md`](hardware/README.md).

Summary:

- 90 × 66 mm, 2-layer, 1.6 mm FR4 carrier PCB
- Waveshare ESP32-S3-Zero module (2 × 9 pads, 2.54 mm pitch, 15.24 mm row
  spacing, USB-C at the bottom-edge notch)
- 4 × EC11E rotary encoders with push switches
- 74AHCT125N 3.3 V → 5 V level shifter for SK6812 data (two buffered outputs
  through 330 Ω series resistors)
- 5 V input terminal → 10 A ATO blade fuse → `+5V` copper pour →
  STRIP 1, STRIP 2 and 5V AUX terminals
- 1000 µF bulk capacitor, 10 µF + 100 nF decoupling, 5 V power LED
- 1 × 4-pin I2C header (`3V3`, `GND`, `SDA`, `SCL`) with 4.7 kΩ pull-ups for
  the VL53L0X sensors
- 4 × M3 mounting holes

Hardware tooling (same dev shell):

```sh
nix develop

python3 hardware/scripts/check_pins.py
python3 hardware/scripts/gen_sch.py
python3 hardware/scripts/check_netlist.py
sh hardware/scripts/with_kicad_python.sh hardware/scripts/gen_pcb.py --route
kicad-cli pcb drc --format report --severity-all \
  -o drc.rpt hardware/kicad/couch-controller.kicad_pcb
kicad hardware/kicad/couch-controller.kicad_pro
```

The generated schematic netlist matches `design.py` (24 nets) and the routed
PCB passes DRC with 0 violations and 0 unconnected pads. See
`hardware/README.md` for details.

## Repository layout

```text
.
├── Cargo.toml / Cargo.lock           # Single package: library + firmware binary
├── build.rs                          # linkall.x + nicer lld diagnostics
├── flake.nix / flake.lock            # single dev shell (firmware + hardware tools)
├── src/lib.rs                        # host-testable no_std logic (library target)
├── src/{board,control,sk6812}.rs     # pins, lighting math, SK6812 protocol
├── src/main.rs                       # ESP32-S3 firmware entry point
└── hardware/
    ├── README.md                     # board description, BOM, pinout
    ├── preview-top.png               # rendered board preview
    ├── kicad/                        # KiCad 10 project
    └── scripts/                      # design.py + schematic/PCB generators
```

## Next steps

- **Step 2: VL53L0X ToF sensors.** J5 exposes 3.3 V, GND and the shared I2C bus
  (SDA = GPIO12, SCL = GPIO43). All 5 × GY-530 modules default to I2C address
  0x29, so multiple sensors will need XSHUT sequencing or an I2C mux
  (e.g. TCA9548A). Check whether your GY-530 module wants 3.3 V or 5 V on VIN
  and whether it has onboard pull-ups before connecting.
- Power injection and wire gauge for the 5 m strips; test real-world current
  draw and adjust the firmware budget.
- Enclosure/panel design for the 20 mm knob spacing (shaft centres at 15, 35,
  55 and 75 mm from the left board edge) and the USB-C service cutout
  (x = 7..23 mm in the bottom edge).
