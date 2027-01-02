# ESP32-S3 LED Couch Controller

Embedded lighting controller for an SK6812 RGBW LED couch. Step 1 is a
four-knob control deck that drives two 5 m / 300-LED SK6812 RGBW strips from a
5 V 10 A supply. The carrier board for a Waveshare ESP32-S3-Zero lives in
[`hardware/`](hardware/README.md).

![Routed board, top view](hardware/preview-top.png)

## What works in step 1

| Knob | Silkscreen  | Turn                                                                            | Push                    |
| ---- | ----------- | ------------------------------------------------------------------------------- | ----------------------- |
| SW1  | `HUE`       | Endless OKLCH hue scroll; 12° per detent (30 detents = 360°; 1° in sniper mode) | Single: arm sniper mode |
| SW2  | `CHROMA`    | OKLCH chroma 0..255, step 8 (1 in sniper mode)                                  | Single: arm sniper mode |
| SW3  | `LIGHTNESS` | OKLCH lightness 0..255, step 8 (1 in sniper mode)                               | Single: arm sniper mode |
| SW4  | `BRIGHT`    | Master brightness 0..255, step 8 (1 in sniper mode; applies to RGB and W)       | Single: arm sniper mode |

All four knobs are SR1230 encoders (30 detents / 15 pulses per revolution)
with push switches, RC filtering and 10 kΩ pull-ups on the board. The encoder
quadrature signals are decoded in hardware with the ESP32-S3 PCNT peripheral;
button presses are debounced in firmware.

Pressing a knob's button once arms sniper mode for that knob, making each
detent adjust by the smallest step. Sniper mode exits after 3 seconds without
encoder input or if the knob is turned in the opposite direction from its
first sniper movement. Pressing any knob's button twice within one second
resets all lighting values (hue, chroma, lightness and brightness) to their
initial defaults and exits sniper mode.

The firmware converts hue, chroma and lightness to sRGB through the OKLCH
colour space with the [`palette`](https://crates.io/crates/palette) crate and
renders it into an RGBW pipeline that automatically moves the achromatic part
of the colour to the dedicated warm-white emitter (so zero chroma lights
only W, while vivid colours use only RGB). Chroma blends from white to the
most chromatic in-gamut colour for the hue, and lightness scales the result
from black to full colour. A separate perceptual (gamma ≈ 2.0) brightness knob
and an integer current limiter keep the estimated draw inside the 8 A firmware
budget (the supplied transformer is rated 10 A). RGB + W are sent in the strip's
`GRBW` byte order.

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
GPIO44 (which the carrier board uses for the hue encoder).

### Editor setup

The dev shell from `flake.nix` provides the ESP32-S3 Rust toolchain (`rustc`,
`cargo`, `rust-src`, `rust-analyzer`); `.envrc` loads it with direnv.
`.zed/settings.json` passes `cargo.target = "xtensa-esp32s3-none-elf"` and
`-Zbuild-std=alloc,core` to rust-analyzer via `initialization_options` so
`src/main.rs` resolves the target-gated ESP hardware crates, while host
`cargo test` runs still work. The `cargo firmware` and `cargo flash` aliases in
`.cargo/config.toml` pass the same `-Zbuild-std` flag; keeping it scoped to the
firmware avoids clashing with the prebuilt host `std` now that a `no_std`
dependency (`palette`) is in the graph. Restart the language server once after
opening the project for the settings to take effect.

### Pin constants and tuning

- Library modules: `src/lib.rs`
- Hardware pin map and current budget: `src/board.rs` (with `EncoderPins` in
  `src/encoder_pins.rs`)
- Knob steps, defaults, palette-based OKLCH → sRGB conversion, RGBW white
  extraction, gamma and current limiting: `src/control.rs`,
  `src/control/rgbw.rs`, `src/control/limits.rs`,
  `src/control/lighting_state.rs`
- SK6812 timing and byte order: `src/sk6812.rs`, `src/sk6812/timing_ticks.rs`
- Firmware wiring, RMT output and encoder/button setup: `src/main.rs`,
  `src/rotary_encoder.rs`, `src/debounced_button.rs`
- Hardware source of truth: `hardware/scripts/design.py`

If a knob turns in the opposite direction from what feels natural, swap the
A/B decoding in `setup_encoder()` in `src/rotary_encoder.rs` (or swap A/B in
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
- Frame buffer is 300 pixels × 32 bits + reset = 38.4 KiB in a static `.bss`
  buffer (`static_cell`); the firmware has no heap allocator.
- SR1230 encoders produce 15 quadrature pulses (30 detents) per revolution;
  `ENCODER_COUNTS_PER_DETENT` is therefore 2 PCNT counts per detent.
- Both strip outputs share the same data signal, so one 300-pixel frame is
  sent per update and both 5 m strips show the same colours.
- Knob mutators report whether the value changed; the main loop tracks a dirty
  flag and only sends an RMT frame when the rendered RGBW pixel differs from
  the previous frame.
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

The design uses through-hole parts and a `7405` open-collector level shifter.
For the solderless-breadboard layout and Jaycar shopping list, see
[`hardware/breadboard.md`](hardware/breadboard.md).

Summary (carrier PCB):

- 83 × 100 mm, 2-layer, 1.6 mm FR4 carrier PCB
- Waveshare ESP32-S3-Zero module (2 × 9 pads, 2.54 mm pitch, 15.24 mm row
  spacing, USB-C at the bottom-edge notch)
- 4 × SR1230 rotary encoders with push switches (30 detents / 15 pulses per revolution, 19 mm shaft spacing)
- 7405 open-collector 3.3 V → 5 V level shifter for SK6812 data (two gates
  per output, 470 Ω pull-ups, two outputs through 330 Ω series resistors)
- 5 V PSU input terminal → 10 A ATO blade fuse → `+5V` copper pour powering
  the ESP32-S3-Zero, 7405 level shifter/pull-ups, STRIP 1, STRIP 2 and 5V AUX
  terminals (USB is data/console only; do not connect USB power while the PSU
  rail is live)
- 1000 µF bulk capacitor, 10 µF + 100 nF decoupling, 5 V power LED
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
├── src/board.rs                      # pin map, budgets and encoder constants
├── src/encoder_pins.rs               # EncoderPins struct
├── src/control.rs                    # colour/current maths, constants, tests
├── src/control/
│   ├── brightness.rs                 # Brightness struct
│   ├── brightness_state.rs           # BrightnessState struct
│   ├── chroma.rs                     # Chroma struct
│   ├── detents.rs                    # Detents struct
│   ├── hue.rs                        # Hue struct
│   ├── hue_state.rs                  # HueState struct
│   ├── lightness.rs                  # Lightness struct
│   ├── lighting_state.rs             # LightingState struct
│   ├── limits.rs                     # Limits struct
│   ├── rgbw.rs                       # Rgbw struct
│   └── sniper.rs                     # Sniper mode/button timing struct
├── src/sk6812.rs                     # SK6812 protocol helpers and tests
├── src/sk6812/
│   └── timing_ticks.rs               # TimingTicks struct
├── src/rotary_encoder.rs             # RotaryEncoder + PCNT setup
├── src/debounced_button.rs           # DebouncedButton
├── src/input_binding.rs              # InputBinding + PhysicalInput
├── src/pulse_codes.rs                # PulseCodes RMT frame buffer
├── src/pulse_patterns.rs             # PulsePatterns RMT bit and reset pulse codes
├── src/main.rs                       # ESP32-S3 firmware entry point
└── hardware/
    ├── README.md                     # board description, BOM, pinout
    ├── breadboard.md                 # breadboard build with Jaycar through-hole parts
    ├── preview-top.png               # rendered board preview
    ├── kicad/                        # KiCad 10 project
    └── scripts/                      # design.py + schematic/PCB generators
```

## Next steps

- Power injection and wire gauge for the 5 m strips; test real-world current
  draw and adjust the firmware budget.
- Enclosure/panel design for the 19 mm knob spacing (shaft centres at 13.25,
  32.25, 51.25 and 70.25 mm from the left board edge, y = 10 mm) and the USB-C
  service cutout (x = 7.5..21.5 mm in the bottom edge).
- Module pads 10 (GPIO43) and 13 (GPIO12) are intentionally unconnected, and
  the firmware leaves those GPIOs unused, if a peripheral is wanted later.
