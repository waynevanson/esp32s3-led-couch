# AGENTS.md

Instructions for agents working in this repository.

## Project overview

ESP32-S3 firmware and host-testable logic for an SK6812 RGBW LED couch
controller:

- `src/lib.rs` + `src/control/`, `src/sk6812.rs`, `src/board.rs`,
  `src/encoder_pins.rs`: `no_std` library, unit tested on the host.
- `src/main.rs`, `src/pulse_codes.rs`, `src/pulse_patterns.rs`,
  `src/input_binding.rs`, `src/rotary_encoder.rs`, `src/debounced_button.rs`:
  firmware binary for `xtensa-esp32s3-none-elf`.
- `hardware/`: KiCad project and Python generators; `hardware/scripts/design.py`
  is the single source of truth for pins, nets and the board layout.

Four SR1230 rotary encoder knobs (30 detents / 15 pulses per revolution, with
push switches): `HUE`, `CHROMA`, `LIGHTNESS`, `BRIGHT`. RGBW output goes to two
300-LED SK6812 strips (600 LEDs total) with an 8 A firmware current budget.

## Toolchain and commands

There is no host `cargo`/`rustc` outside the Nix dev shell. Run everything
through:

```sh
nix --extra-experimental-features 'nix-command flakes' develop --command sh -c '<command>'
```

The dev shell provides the Xtensa Rust toolchain (Rust 1.100 nightly with
`rust-src`, clippy, rustfmt), rust-analyzer, espflash/probe-rs, KiCad, Python
and freerouting. `.envrc` loads it with direnv.

Cargo targets the host by default so `cargo test` runs on the host. Use the
aliases for firmware:

- `cargo firmware` = `cargo build --release --target xtensa-esp32s3-none-elf -Zbuild-std=alloc,core`
- `cargo flash` = `cargo run --release --target xtensa-esp32s3-none-elf -Zbuild-std=alloc,core`

## Required validation

Run before considering a code change complete:

```sh
nix --extra-experimental-features 'nix-command flakes' develop --command sh -c '
  cargo fmt --check &&
  cargo test &&
  cargo clippy --lib -- -D warnings &&
  cargo firmware &&
  cargo clippy --release --target xtensa-esp32s3-none-elf -Zbuild-std=alloc,core -- -D warnings &&
  python3 hardware/scripts/check_pins.py
'
```

Notes:

- `cargo test` tests the library on the host; the binary has `test = false`.
  Always run the firmware clippy target too — it catches issues in
  `src/main.rs`, `src/pulse_codes.rs`, etc. that host clippy does not.
- `check_pins.py` must print `MATCH: firmware GPIO constants match design.py`.
- Rust-analyzer must run inside the dev shell and should report 0
  diagnostics. `.zed/settings.json` supplies
  `cargo.target = "xtensa-esp32s3-none-elf"` and
  `cargo.extraArgs = ["-Zbuild-std=alloc,core"]`.

## Cargo / target constraints

- Keep `-Zbuild-std=alloc,core` scoped to the firmware target (aliases and
  rust-analyzer `extraArgs`). A global `[unstable] build-std` rebuilds `core`
  for host builds and conflicts with the prebuilt host `std` because
  `palette`/`palette_math` are `no_std`, breaking `cargo test`.
- `palette` is a regular dependency with `default-features = false,
features = ["libm"]`. Do not enable its `std` or `alloc` features: the
  library and firmware must stay `no_std` with no allocator.
- The firmware intentionally has **no global allocator**. The RMT frame buffer
  is a fixed `[PulseCode; FRAME_LEN]` in a static `ConstStaticCell` placed in
  `.bss` (~38.4 KiB). Do not introduce `extern crate alloc`, `Vec`, `Box` or
  `esp-alloc`; use static storage instead.
- `clippy::mem_forget` is denied in `src/main.rs` for esp-hal buffer safety.

## Code layout and style

- One file per struct under `src/control/` (`brightness.rs`,
  `brightness_state.rs`, `detents.rs`, `hue.rs`, `hue_state.rs`,
  `lighting_state.rs`, `limits.rs`, `rgbw.rs`, `chroma.rs`, `sniper.rs`,
  `lightness.rs`) and `src/sk6812/` (`timing_ticks.rs`). Re-export public types
  from `src/control.rs`. Give new structs their own file.
- Knob values are strict newtypes with private inner values (`Hue`,
  `Chroma`, `Lightness`, `Brightness`, `Detents`). Preserve their invariants
  and pass them through the pipeline rather than raw integers.
- `LightingState` fields are public and mutated directly through their
  newtype methods:
  - `state.hue.angle.adjust(detents)` / `adjust_fine(detents)`
  - `state.chroma.adjust(detents)` / `adjust_fine(detents)`
  - `state.lightness.adjust(detents)` / `adjust_fine(detents)`
  - `state.brightness.level.adjust(detents)` / `adjust_fine(detents)`
    Do not add single-field forwarding methods to `LightingState`.
    `LightingState::reset()` restores all defaults and clears sniper modes.
- Per-knob sniper mode and button timing live in `Sniper`
  (`state.hue_sniper`, `state.chroma_sniper`, `state.lightness_sniper`,
  `state.brightness_sniper`). A single press arms fine stepping; a double
  press within 1 s triggers reset; fine mode exits after 3 s idle or on
  reversing the first direction.
- Color pipeline is **OKLCH** (hue, chroma, lightness). `src/control.rs` has
  `oklch_color`/`oklch_to_rgb` (palette crate, sRGB gamut cusp search,
  white→cusp chroma blend, gamut clamping). Keep hue exact, stay in the
  sRGB gamut, and keep the tests covering all 360 hues. The achromatic part
  is extracted as `min(r, g, b)` for the dedicated W emitter.
- Brightness curve and current limiting are integer math so host tests and
  firmware behave identically. `LIMITS` comes from `board::TOTAL_LEDS` (600)
  and `board::FIRMWARE_CURRENT_BUDGET_MA` (8000 mA).
- SK6812 output is GRBW order; RMT timing ticks are derived from the
  peripheral tick rate at runtime. `PulseCodes` encodes one LED pattern once
  and blits it into all 300 LED chunks.

## Hardware rules

- `hardware/scripts/design.py` is the source of truth for pin assignments,
  nets and board geometry. The encoders use the project-local custom footprint
  `couch-controller:SR1230` in `hardware/kicad/couch-controller.pretty`.
  `src/board.rs` constants must mirror it; the
  `check_pins.py` regex expects:
  `pub const (HUE|CHROMA|LIGHTNESS|BRIGHTNESS)_ENCODER: EncoderPins = EncoderPins { a: N, b: N, sw: N };`
- Do not edit generated KiCad files by hand. After changing hardware scripts,
  regenerate and verify:
  ```sh
  python3 hardware/scripts/check_pins.py
  python3 hardware/scripts/gen_sch.py
  python3 hardware/scripts/check_netlist.py
  sh hardware/scripts/with_kicad_python.sh hardware/scripts/gen_pcb.py --route
  kicad-cli pcb drc --format report --severity-all -o drc.rpt hardware/kicad/couch-controller.kicad_pcb
  ```
  Expected: netlist matches `design.py` (24 nets), DRC 0 violations /
  0 unconnected pads.
- Reserved/constraint notes: GPIO44 is UART0 RX (console must stay on USB
  Serial/JTAG via `esp-println` `jtag-serial`), GPIO12/43 are unused module
  pads, GPIO0/19/20 and GPIO33..37 are reserved by the module.

## Docs and scratch files

- Update `README.md` and `hardware/README.md` when behavior, APIs, wiring or
  scripts change. Keep the repository layout section in `README.md` in sync
  when adding files under `src/control/`.
- `.tmp/` is git-ignored scratch space; do not commit generated temp files.
- Commit messages use short conventional-style prefixes (`feat:`, `fix:`,
  `refactor:`, `build:`, `docs:`, `chore:`).
